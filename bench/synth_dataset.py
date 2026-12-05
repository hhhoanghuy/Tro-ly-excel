"""Tạo bản ghi TỔNG HỢP của bộ 120 câu bằng giọng TTS, để thử toàn bộ quy trình STT khi chưa có giọng thật.

CẢNH BÁO: đây là giọng máy, sạch, đọc chuẩn – KHÔNG đại diện cho giọng người dùng thật. Kết quả STT trên phiên tổng hợp
sẽ lạc quan hơn thực tế; chỉ dùng để thử pipeline/so sánh tương đối, KHÔNG dùng để chốt model.

  # bước 1 – tạo WAV (venv TTS)
  .\\.venv_tts\\Scripts\\python.exe -m bench.synth_dataset synth --session synth_quoctuan --voice "Quốc Tuấn"
  # bước 2 – tạo manifest (venv chính)
  .\\.venv\\Scripts\\python.exe -m bench.synth_dataset manifest --session synth_quoctuan --voice "Quốc Tuấn"
  # bước 3 – đo STT như bình thường
  .\\.venv\\Scripts\\python.exe -m bench.stt_bench --session synth_quoctuan --model D:\\TTS-STT\\models\\phowhisper-small-ct2-int8 --device cuda --beam 5 --name SYN_small_gpu
"""
from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

from .config import RECORDINGS_DIR, TESTSET_CSV, setup_console
from .textnorm import canonical_tones


def read_sentences(path=TESTSET_CSV):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            spoken = canonical_tones(r["spoken"].strip())
            yield r["id"].strip(), r["group"].strip(), spoken or canonical_tones(r["text"].strip())


def cmd_synth(args) -> None:
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly
    from vieneu import Vieneu

    out = RECORDINGS_DIR / args.session
    out.mkdir(parents=True, exist_ok=True)
    tts = Vieneu(mode="v3turbo", device="cpu", backend="onnx", precision="fp32", threads=args.threads)
    sr = tts.sample_rate
    items = [x for x in read_sentences(args.sentences) if args.group in (None, x[1])]
    t0 = time.perf_counter()
    for n, (sid, group, text) in enumerate(items, 1):
        f = out / f"{sid}.wav"
        if f.exists() and not args.force:
            continue
        chunks = [np.asarray(c, dtype=np.float32).reshape(-1) for c in tts.infer_stream(text, voice=args.voice)]
        wav = np.concatenate(chunks)
        # 0,5 s lặng đầu/cuối như bản ghi thật (có pre-roll); chuyển 48 kHz → 16 kHz
        pad = np.zeros(int(0.5 * sr), dtype=np.float32)
        wav = np.concatenate([pad, wav, pad])
        a16 = resample_poly(wav, 1, sr // 16000).astype(np.float32)
        sf.write(str(f), np.clip(a16, -1, 1), 16000, subtype="PCM_16")
        print(f"[{n}/{len(items)}] {sid} {len(a16)/16000:.1f}s  (đã {time.perf_counter()-t0:.0f}s)", flush=True)
    print("Xong bước synth.")


def cmd_manifest(args) -> None:
    import soundfile as sf

    from .dataset import load_sentences, save_manifest, session_dir, now
    from .recorder import analyze

    rows = {}
    for s in load_sentences(args.sentences):
        f = session_dir(args.session) / f"{s.id}.wav"
        if not f.exists():
            continue
        a, sr = sf.read(str(f), dtype="float32")
        st = analyze(a, sr)
        rows[s.id] = {"id": s.id, "group": s.group, "file": f.name, "take": 1, "recorded_at": now(),
                      "device": f"SYNTHETIC TTS {args.voice}", "hostapi": "n/a", "native_sr": 16000,
                      "capture": "synthetic", **{k: st[k] for k in ("duration_s", "peak_dbfs", "rms_dbfs", "speech_dbfs",
                      "noise_floor_dbfs", "snr_db", "clip_pct", "lead_silence_s", "trail_silence_s")},
                      "overflows": 0, "status": "ok", "note": "giọng tổng hợp, không phải người thật"}
    save_manifest(args.session, rows)
    print(f"Manifest: {len(rows)} câu → {session_dir(args.session) / 'manifest.csv'}")


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("synth"); s.add_argument("--session", required=True); s.add_argument("--voice", default="Quốc Tuấn")
    s.add_argument("--threads", type=int, default=4); s.add_argument("--group"); s.add_argument("--force", action="store_true")
    s.add_argument("--sentences", type=Path, default=TESTSET_CSV)
    s.set_defaults(f=cmd_synth)
    m = sub.add_parser("manifest"); m.add_argument("--session", required=True); m.add_argument("--voice", default="Quốc Tuấn")
    m.add_argument("--sentences", type=Path, default=TESTSET_CSV)
    m.set_defaults(f=cmd_manifest)
    args = p.parse_args()
    args.f(args)


if __name__ == "__main__":
    main()
