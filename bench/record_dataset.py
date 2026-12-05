"""Ghi âm bộ câu kiểm thử, kiểu giữ-để-nói (push-to-talk), có chọn câu tự do.

  python -m bench.record_dataset --session spk01_quiet            # mở đúng câu chưa ghi đầu tiên
  python -m bench.record_dataset --session spk01_quiet --group TEN
  python -m bench.record_dataset --session spk01_quiet --redo SO004 --redo TEN016
  python -m bench.record_dataset --session spk01_quiet --legacy    # ghi lại câu ghi bằng bản công cụ cũ
  python -m bench.record_dataset --session extra01 --file data/testset/my_sentences.csv   # bộ câu khác
  python -m bench.record_dataset --session spk01_noisy --ids HC001,TEN001,SO001

Ở màn hình mỗi câu:
  GIỮ [Space] ghi (thả = dừng) · [n]/[→] câu sau · [b]/[←] câu trước · [g] nhảy tới id hoặc nhóm
  [m] menu chọn nhóm · [l] liệt kê câu trong nhóm hiện tại · [q] thoát
Sau khi ghi: [Enter] lưu & tiếp · [r] ghi lại · [p] nghe lại · [b] lưu, đánh dấu lỗi · [s] bỏ qua
"""
from __future__ import annotations

import argparse
import ctypes
import msvcrt
import time
from pathlib import Path

from . import audio_devices as ad
from .config import TARGET_SR, TESTSET_CSV, setup_console
from .dataset import (GROUP_NAMES, GROUPS, Sentence, load_manifest, load_sentences, now, save_manifest,
                      session_dir)
from .recorder import CAPTURE_VERSION, Recorder, analyze, play, quality_warnings, save_wav

BOLD, DIM, YEL, GRN, RED, RST = "\033[1m", "\033[2m", "\033[33m", "\033[32m", "\033[31m", "\033[0m"
VK_SPACE = 0x20
MIN_HOLD_S = 0.6
MAX_HOLD_S = 60.0
_user32 = ctypes.windll.user32


def flush_keys() -> None:
    while msvcrt.kbhit():
        msvcrt.getwch()


def getkey() -> str:
    """Chờ một phím từ cửa sổ console. Trả về 'right'/'left' cho phím mũi tên."""
    flush_keys()
    ch = msvcrt.getwch()
    if ch in ("\x00", "\xe0"):
        code = msvcrt.getwch()
        return {"M": "right", "K": "left"}.get(code, "")
    return ch.lower()


def space_held() -> bool:
    # Trạng thái phím vật lý – để biết lúc THẢ phím (msvcrt chỉ báo lúc nhấn và tự lặp).
    return bool(_user32.GetAsyncKeyState(VK_SPACE) & 0x8000)


# ---- chọn câu (thuần logic, có thể kiểm thử không cần bàn phím) -----------------------------------------

def first_pending(pool: list[Sentence], rows: dict) -> int:
    for i, s in enumerate(pool):
        if s.id not in rows:
            return i
    return 0


def resolve_target(text: str, pool: list[Sentence], rows: dict) -> int | None:
    """'TEN016' → vị trí câu đó; 'TEN' → câu chưa ghi đầu tiên của nhóm (hoặc câu đầu nhóm nếu đã ghi hết)."""
    t = text.strip().upper()
    if not t:
        return None
    for i, s in enumerate(pool):
        if s.id == t:
            return i
    in_group = [i for i, s in enumerate(pool) if s.group == t]
    if not in_group:
        return None
    for i in in_group:
        if pool[i].id not in rows:
            return i
    return in_group[0]


def group_progress(pool: list[Sentence], rows: dict) -> list[tuple[str, int, int]]:
    out = []
    for g in GROUPS:
        members = [s for s in pool if s.group == g]
        if members:
            out.append((g, sum(1 for s in members if s.id in rows), len(members)))
    return out


def mark(s: Sentence, rows: dict) -> str:
    r = rows.get(s.id)
    if not r:
        return " "
    return {"ok": "✓", "warn": "!", "bad": "✗"}.get(r.get("status", ""), "✓")


def show_menu(pool: list[Sentence], rows: dict) -> None:
    print(f"\n  {BOLD}Nhóm câu{RST}")
    for g, done, total in group_progress(pool, rows):
        print(f"    {g:<5} {GROUP_NAMES[g]:<28} {done:>3}/{total}")
    print(f"  {DIM}Gõ [g] rồi nhập mã nhóm (vd TEN) hoặc id câu (vd TEN016).{RST}\n")


def list_group(pool: list[Sentence], rows: dict, group: str) -> None:
    print(f"\n  {BOLD}{group} – {GROUP_NAMES.get(group, '')}{RST}   (✓ đã ghi · ! có cảnh báo · ✗ đánh dấu lỗi)")
    for s in pool:
        if s.group == group:
            print(f"    [{mark(s, rows)}] {s.id:<8} {s.text[:72]}")
    print()


# ---- chương trình chính ---------------------------------------------------------------------------------

def main() -> None:
    setup_console()
    p = argparse.ArgumentParser(description="Ghi âm bộ câu kiểm thử")
    p.add_argument("--session", required=True, help="tên phiên, ví dụ spk01_quiet")
    p.add_argument("--file", type=Path, default=TESTSET_CSV, help="file câu CSV (mặc định: bộ 120 câu)")
    p.add_argument("--group", help="chỉ hiện một nhóm: HC, TEN, SO, MA, DC, LENH")
    p.add_argument("--ids", help="danh sách id cách nhau bằng dấu phẩy")
    p.add_argument("--redo", action="append", default=[], help="ghi lại id này (dùng nhiều lần)")
    p.add_argument("--legacy", action="store_true", help="ghi lại các câu ghi bằng công cụ phiên bản cũ (còn tiếng phím)")
    p.add_argument("--from-start", action="store_true", help="bắt đầu từ câu đầu tiên thay vì câu chưa ghi đầu tiên")
    p.add_argument("--device"); p.add_argument("--hostapi")
    args = p.parse_args()

    pool = load_sentences(args.file)
    if args.group:
        pool = [s for s in pool if s.group == args.group.upper()]
    if args.ids:
        wanted = {x.strip().upper() for x in args.ids.split(",")}
        pool = [s for s in pool if s.id in wanted]
    rows = load_manifest(args.session)
    redo = {r.upper() for r in args.redo}
    if args.legacy:
        redo |= {sid for sid, r in rows.items() if r.get("capture") != CAPTURE_VERSION}
    if redo:
        pool = [s for s in pool if s.id in redo]
    if not pool:
        print("Không có câu nào khớp bộ lọc."); return
    i = 0 if (args.from_start or redo) else first_pending(pool, rows)

    dev = ad.resolve(args.device, args.hostapi)
    print(f"Thiết bị: {dev.label}")
    for w in dev.warnings:
        print(f"{RED}CẢNH BÁO: {w}{RST}")
    done = sum(1 for s in pool if s.id in rows)
    print(f"Phiên: {args.session} · {len(pool)} câu trong danh sách, đã ghi {done} · lưu tại {session_dir(args.session)}")
    print(f"{DIM}GIỮ Space → đợi nửa giây → đọc → đợi nửa giây → THẢ Space. Gõ [m] để xem menu nhóm.{RST}\n")

    with Recorder(dev) as rec:
        while 0 <= i < len(pool):
            s = pool[i]
            prev = rows.get(s.id)
            tag = f"  {GRN}✓ đã ghi lần {prev['take']} ({prev['duration_s']}s, {prev['status']}){RST}" if prev else ""
            print(f"{BOLD}[{i+1}/{len(pool)}] {s.id}{RST} {DIM}({GROUP_NAMES.get(s.group, s.group)}){RST}{tag}")
            print(f"  Nội dung:  {s.text}")
            if s.spoken:
                print(f"  {YEL}Cách đọc:  {s.spoken}{RST}")
            print(f"  {DIM}GIỮ [Space] ghi · [n]/[→] sau · [b]/[←] trước · [g] nhảy tới · [m] menu · [l] liệt kê nhóm · [q] thoát{RST}")
            k = getkey()
            if k == "q":
                break
            if k in ("n", "right", "s"):
                if i + 1 < len(pool):
                    i += 1
                else:
                    print(f"  {DIM}(đây là câu cuối){RST}")
                print(); continue
            if k in ("b", "left"):
                i = max(i - 1, 0); print(); continue
            if k == "m":
                show_menu(pool, rows); continue
            if k == "l":
                list_group(pool, rows, s.group); continue
            if k == "g":
                flush_keys()
                target = resolve_target(input("  Nhảy tới (id hoặc nhóm, vd TEN016 / TEN): "), pool, rows)
                if target is None:
                    print(f"  {YEL}Không tìm thấy trong danh sách hiện tại.{RST}\n")
                else:
                    i = target; print()
                continue
            if k != " ":
                continue

            rec.begin()
            t0 = time.time()
            print(f"  {RED}● ĐANG GHI{RST} – thả Space khi nói xong", end="", flush=True)
            while space_held() and time.time() - t0 < MAX_HOLD_S:
                time.sleep(0.01)
            held = time.time() - t0
            take = rec.end(trim_clicks=True)
            flush_keys()  # bỏ các ký tự Space do bàn phím tự lặp khi giữ
            if held < MIN_HOLD_S:
                print(f"\r  {YEL}Thả phím sau {held:.1f}s – quá ngắn, bản ghi bị bỏ. Giữ Space trong suốt lúc nói.{RST}\n")
                continue

            audio = take.to_target()
            st = analyze(audio, TARGET_SR)
            print(f"\r  Đã ghi {st['duration_s']}s (giữ phím {held:.1f}s, cắt tiếng phím {take.trimmed_s:.2f}s) · "
                  f"tiếng {st['speech_dbfs']} dBFS · SNR {st['snr_db']} dB · peak {st['peak_dbfs']} dBFS · overflow {take.overflows}")
            warns = quality_warnings(st) + ([f"mất {take.overflows} khối âm thanh"] if take.overflows else [])
            for w in warns:
                print(f"  {YEL}! {w}{RST}")
            print(f"  {DIM}[Enter] lưu & tiếp · [r] ghi lại · [p] nghe lại · [b] lưu, đánh dấu lỗi · [s] bỏ qua{RST}")
            while True:
                k = getkey()
                if k == "p":
                    play(audio, TARGET_SR); continue
                if k in ("\r", "r", "s", "b"):
                    break
                if k == " ":
                    print(f"  {DIM}(Space không dùng ở đây – Enter để lưu, r để ghi lại){RST}")
            if k == "r":
                print(); continue
            if k == "s":
                i = min(i + 1, len(pool) - 1); print(); continue
            fname = f"{s.id}.wav"
            save_wav(session_dir(args.session) / fname, audio)
            rows[s.id] = {
                "id": s.id, "group": s.group, "file": fname,
                "take": int(prev["take"]) + 1 if prev else 1, "recorded_at": now(),
                "device": dev.name, "hostapi": dev.hostapi, "native_sr": take.native_sr, "capture": CAPTURE_VERSION,
                **{k2: st[k2] for k2 in ("duration_s", "peak_dbfs", "rms_dbfs", "speech_dbfs", "noise_floor_dbfs",
                                         "snr_db", "clip_pct", "lead_silence_s", "trail_silence_s")},
                "overflows": take.overflows,
                "status": "bad" if k == "b" else ("warn" if warns else "ok"),
                "note": "; ".join(warns),
            }
            save_manifest(args.session, rows)  # lưu sau mỗi câu
            print(f"  {GRN}✓ đã lưu{RST}\n")
            if i + 1 >= len(pool):
                print(f"{GRN}Đã đến câu cuối của danh sách.{RST}")
                break
            i += 1
    print(f"Phiên {args.session}: đã ghi {len(rows)} câu. Kiểm tra: python -m bench.dataset check --session {args.session}")


if __name__ == "__main__":
    main()
