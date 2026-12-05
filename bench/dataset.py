"""Quản lý bộ câu kiểm thử và bản ghi.

  python -m bench.dataset validate                     # kiểm tra sentences.csv
  python -m bench.dataset status  --session spk01_quiet
  python -m bench.dataset check   --session spk01_quiet # đọc lại từng WAV, đối chiếu manifest
  python -m bench.dataset export  --session spk01_quiet # xuất manifest.jsonl cho benchmark
  python -m bench.dataset show TEN016
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import soundfile as sf

from .config import RECORDINGS_DIR, TARGET_SR, TESTSET_CSV, setup_console
from .recorder import analyze, quality_warnings
from .textnorm import canonical_tones

GROUPS = {"HC": 30, "TEN": 25, "SO": 20, "MA": 15, "DC": 15, "LENH": 15}
GROUP_NAMES = {"HC": "Hành chính thông thường", "TEN": "Họ tên", "SO": "Ngày, tiền, điện thoại",
               "MA": "Mã, MST, ký hiệu văn bản", "DC": "Địa chỉ, phòng ban, chức vụ", "LENH": "Lệnh Excel"}
MANIFEST_FIELDS = ["id", "group", "file", "take", "recorded_at", "device", "hostapi", "native_sr", "capture", "duration_s",
                   "peak_dbfs", "rms_dbfs", "speech_dbfs", "noise_floor_dbfs", "snr_db", "clip_pct",
                   "lead_silence_s", "trail_silence_s", "overflows", "status", "note"]


@dataclass
class Sentence:
    id: str
    group: str
    text: str
    spoken: str
    entities: list[str]
    notes: str

    @property
    def read_aloud(self) -> str:
        return self.spoken or self.text

    @property
    def entity_values(self) -> list[str]:
        """Giá trị cần xuất hiện trong văn bản: bỏ 'intent:', lấy phần sau 'key:'."""
        vals = []
        for e in self.entities:
            if ":" in e and e.split(":", 1)[0].isidentifier() and not e.startswith("http"):
                k, v = e.split(":", 1)
                if k != "intent":
                    vals.append(v.strip())
            else:
                vals.append(e)
        return vals

    @property
    def intent(self) -> str | None:
        for e in self.entities:
            if e.startswith("intent:"):
                return e.split(":", 1)[1].strip()
        return None


def load_sentences(path: Path = TESTSET_CSV) -> list[Sentence]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [Sentence(
            id=r["id"].strip(), group=r["group"].strip(), text=canonical_tones(r["text"].strip()),
            spoken=canonical_tones(r["spoken"].strip()),
            entities=[canonical_tones(e.strip()) for e in r["entities"].split("|") if e.strip()],
            notes=r["notes"].strip(),
        ) for r in csv.DictReader(f)]


def validate_sentences(sents: list[Sentence]) -> list[str]:
    problems = []
    ids = Counter(s.id for s in sents)
    problems += [f"Trùng id {i}" for i, c in ids.items() if c > 1]
    counts = Counter(s.group for s in sents)
    for g, want in GROUPS.items():
        if counts.get(g, 0) != want:
            problems.append(f"Nhóm {g}: có {counts.get(g, 0)} câu, cần {want}")
    for g in counts:
        if g not in GROUPS:
            problems.append(f"Nhóm lạ: {g}")
    for s in sents:
        if not s.text:
            problems.append(f"{s.id}: thiếu nội dung chuẩn")
        if not s.id.startswith(s.group):
            problems.append(f"{s.id}: id không khớp nhóm {s.group}")
        if s.group == "LENH" and not s.intent:
            problems.append(f"{s.id}: câu lệnh thiếu intent")
        for v in s.entity_values:
            if v not in s.text:
                problems.append(f"{s.id}: thực thể '{v}' không có trong nội dung chuẩn")
        if any(ch.isdigit() for ch in s.text) and not s.spoken and s.group != "LENH":
            problems.append(f"{s.id}: có chữ số nhưng thiếu cách đọc (spoken)")
    return problems


def session_dir(session: str) -> Path:
    return RECORDINGS_DIR / session


def load_manifest(session: str) -> dict[str, dict]:
    path = session_dir(session) / "manifest.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def save_manifest(session: str, rows: dict[str, dict]) -> None:
    path = session_dir(session) / "manifest.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS, extrasaction="ignore")
        w.writeheader()
        for k in sorted(rows):
            w.writerow(rows[k])
    tmp.replace(path)  # ghi nguyên tử, tránh hỏng manifest khi bị ngắt giữa chừng


def check_session(session: str, sents: list[Sentence]) -> list[str]:
    rows = load_manifest(session)
    ids = {s.id for s in sents}
    problems = []
    for sid, r in rows.items():
        if sid not in ids:
            problems.append(f"{sid}: có trong manifest nhưng không có trong bộ câu")
        path = session_dir(session) / r["file"]
        if not path.exists():
            problems.append(f"{sid}: thiếu file {r['file']}")
            continue
        info = sf.info(str(path))
        if info.samplerate != TARGET_SR or info.channels != 1 or info.subtype != "PCM_16":
            problems.append(f"{sid}: sai định dạng {info.samplerate} Hz, {info.channels} kênh, {info.subtype}")
        audio, sr = sf.read(str(path), dtype="float32")
        st = analyze(audio, sr)
        if abs(st["duration_s"] - float(r["duration_s"])) > 0.05:
            problems.append(f"{sid}: thời lượng file {st['duration_s']}s khác manifest {r['duration_s']}s")
        for w in quality_warnings(st):
            problems.append(f"{sid}: {w}")
    return problems


def unrecorded(session: str, sents: list[Sentence]) -> list[str]:
    rows = load_manifest(session)
    return [s.id for s in sents if s.id not in rows]


def export(session: str, sents: list[Sentence]) -> Path:
    rows = load_manifest(session)
    out = session_dir(session) / "manifest.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for s in sents:
            r = rows.get(s.id)
            if not r or r.get("status") == "bad":
                continue
            f.write(json.dumps({
                "id": s.id, "group": s.group, "audio": str((session_dir(session) / r["file"]).resolve()),
                "duration_s": float(r["duration_s"]), "text": s.text, "spoken": s.read_aloud,
                "entities": s.entity_values, "intent": s.intent,
            }, ensure_ascii=False) + "\n")
    return out


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser(description="Quản lý bộ dữ liệu kiểm thử")
    p.add_argument("--file", type=Path, default=TESTSET_CSV, help="file câu CSV (mặc định: bộ 120 câu)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    for name in ("status", "check", "export"):
        s = sub.add_parser(name); s.add_argument("--session", required=True)
    s = sub.add_parser("show"); s.add_argument("id")
    args = p.parse_args()
    sents = load_sentences(args.file)

    if args.cmd == "validate":
        counts = Counter(s.group for s in sents)
        print(f"{len(sents)} câu: " + ", ".join(f"{g}={counts.get(g, 0)}" for g in GROUPS))
        print(f"Thực thể: {sum(len(s.entity_values) for s in sents)}; câu có cách đọc riêng: {sum(1 for s in sents if s.spoken)}")
        problems = validate_sentences(sents)
        for pr in problems:
            print(f"  LỖI: {pr}")
        print("OK" if not problems else f"{len(problems)} lỗi")
    elif args.cmd == "status":
        rows = load_manifest(args.session)
        total_s = sum(float(r["duration_s"]) for r in rows.values())
        print(f"Phiên {args.session}: {len(rows)}/{len(sents)} câu, tổng {total_s/60:.1f} phút")
        from .recorder import CAPTURE_VERSION
        synthetic = sum(1 for r in rows.values() if r.get("capture") == "synthetic")
        if synthetic:
            print(f"  LƯU Ý: {synthetic} bản ghi là giọng TỔNG HỢP (TTS), không phải người thật – không dùng để chốt model.")
        legacy = sorted(sid for sid, r in rows.items() if r.get("capture") not in (CAPTURE_VERSION, "synthetic"))
        if legacy:
            print(f"  Ghi bằng công cụ cũ (còn tiếng phím): {len(legacy)} câu – {', '.join(legacy)}")
            print(f"  → ghi lại: python -m bench.record_dataset --session {args.session} --legacy")
        for g, want in GROUPS.items():
            done = sum(1 for s in sents if s.group == g and s.id in rows)
            bad = sum(1 for s in sents if s.group == g and rows.get(s.id, {}).get("status") == "bad")
            print(f"  {g:<5} {GROUP_NAMES[g]:<28} {done:>3}/{want}" + (f"  (đánh dấu lỗi: {bad})" if bad else ""))
    elif args.cmd == "check":
        problems = check_session(args.session, sents)
        for pr in problems:
            print(f"  {pr}")
        missing = unrecorded(args.session, sents)
        done = len(sents) - len(missing)
        print(f"Đã ghi {done}/{len(sents)} câu; chưa ghi {len(missing)}.")
        print(f"{len(problems)} vấn đề chất lượng/định dạng" if problems
              else "Các bản ghi hiện có: đúng định dạng và đạt kiểm tra chất lượng")
    elif args.cmd == "export":
        print(f"Đã xuất: {export(args.session, sents)}")
    else:
        s = next((x for x in sents if x.id == args.id), None)
        if not s:
            raise SystemExit(f"Không có câu {args.id}")
        print(json.dumps(s.__dict__ | {"entity_values": s.entity_values}, ensure_ascii=False, indent=2))


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


if __name__ == "__main__":
    main()
