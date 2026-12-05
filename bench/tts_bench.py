"""Đo TTS VieNeu-TTS v3 Turbo (CPU, ONNX): thời gian đến âm thanh đầu tiên, RTF, RAM; xuất WAV để nghe.

Chạy bằng venv TTS riêng:
  D:\\TTS-STT\\.venv_tts\\Scripts\\python.exe -m bench.tts_bench --voices "Minh Quân,Mai Anh"
  ... --list-voices            # chỉ liệt kê giọng
  ... --threads 4 --precision fp32

Câu đọc là câu trả lời mẫu của trợ lý (dữ liệu giả lập); số/ngày viết bằng chữ như người đọc.
WAV lưu tại results/tts/<giọng>/ để người dùng nghe và chấm điểm 1–5 (tự nhiên, rõ ràng, phát âm tên/số).
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import time
import unicodedata

import numpy as np
import psutil
import soundfile as sf

from .config import ROOT, setup_console

OUT_DIR = ROOT / "results" / "tts"

SENTENCES = [
    ("TT01", "Tìm thấy một kết quả. Nguyễn Văn An, phòng Kế toán, sinh ngày mười hai tháng ba năm một nghìn chín trăm tám mươi lăm."),
    ("TT02", "Dòng hiện tại. Mã nhân viên en vê không một hai năm, họ tên Trần Thị Thu Trang, chức vụ chuyên viên."),
    ("TT03", "Không tìm thấy nhân viên nào chưa có ngày sinh."),
    ("TT04", "Có ba mươi lăm nhân viên thuộc phòng Tổ chức hành chính. Tôi sẽ đọc danh sách."),
    ("TT05", "Số tiền tạm ứng là ba triệu hai trăm năm mươi nghìn đồng."),
    ("TT06", "Công văn số một trăm hai mươi lăm, ủy ban nhân dân, văn phòng, ban hành ngày mười lăm tháng mười hai năm hai nghìn không trăm hai mươi sáu."),
    ("TT07", "Đã hoàn tác thao tác vừa rồi."),
    ("TT08", "Số điện thoại liên hệ là không chín một hai, ba bốn năm, sáu bảy tám."),
]


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).replace("đ", "d").replace("Đ", "D")
    return re.sub(r"[^A-Za-z0-9]+", "_", "".join(c for c in s if not unicodedata.combining(c))).strip("_")


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser(description="Đo TTS VieNeu v3 Turbo")
    p.add_argument("--voices", default="", help="tên giọng, cách nhau bằng dấu phẩy (mặc định: giọng mặc định)")
    p.add_argument("--list-voices", action="store_true")
    p.add_argument("--precision", default="fp32", choices=["fp32", "int8"])
    p.add_argument("--threads", type=int, default=0, help="luồng CPU (0 = tự động)")
    p.add_argument("--name", default="T1_vieneu_v3turbo_cpu_fp32")
    args = p.parse_args()

    from vieneu import Vieneu

    proc = psutil.Process()
    rss0 = proc.memory_info().rss
    t0 = time.perf_counter()
    tts = Vieneu(mode="v3turbo", device="cpu", backend="onnx", precision=args.precision, threads=args.threads)
    load_s = time.perf_counter() - t0
    rss1 = proc.memory_info().rss
    sr = tts.sample_rate
    voices = tts.list_preset_voices()
    if args.list_voices:
        for v in voices:
            print(v)
        return

    wanted = [v.strip() for v in args.voices.split(",") if v.strip()] or [None]
    t = time.perf_counter(); list(tts.infer_stream("Xin chào.")); warm_s = time.perf_counter() - t   # khởi động
    print(f"Nạp model {load_s:.1f}s · RAM +{(rss1 - rss0) / 2**20:.0f} MB · khởi động {warm_s:.1f}s · {sr} Hz · {len(voices)} giọng")

    peak = rss1
    summary = {"name": args.name, "precision": args.precision, "threads": args.threads, "load_s": round(load_s, 2),
               "ram_model_delta_mb": round((rss1 - rss0) / 2**20), "sample_rate": sr, "voices": {}}
    for voice in wanted:
        label = voice or "(mặc định)"
        d = OUT_DIR / (slug(voice) if voice else "default")
        d.mkdir(parents=True, exist_ok=True)
        rows = []
        for sid, text in SENTENCES:
            chunks, ttfa = [], None
            t = time.perf_counter()
            for ch in tts.infer_stream(text, voice=voice):
                if ttfa is None:
                    ttfa = time.perf_counter() - t
                chunks.append(np.asarray(ch, dtype=np.float32).reshape(-1))
            total = time.perf_counter() - t
            wav = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
            dur = len(wav) / sr
            peak = max(peak, proc.memory_info().rss)
            sf.write(str(d / f"{sid}.wav"), wav, sr, subtype="PCM_16")
            rows.append({"id": sid, "ttfa_s": round(ttfa or total, 3), "total_s": round(total, 3), "audio_s": round(dur, 2),
                         "rtf": round(total / dur, 3), "peak_dbfs": round(20 * np.log10(max(float(np.max(np.abs(wav))), 1e-6)), 1)})
            print(f"{label:<14} {sid}  đầu tiên {rows[-1]['ttfa_s']:5.2f}s · tổng {total:5.2f}s · âm thanh {dur:5.2f}s · RTF {rows[-1]['rtf']:.2f}")
        summary["voices"][label] = {
            "ttfa_avg_s": round(statistics.mean(r["ttfa_s"] for r in rows), 3), "ttfa_max_s": max(r["ttfa_s"] for r in rows),
            "rtf_avg": round(statistics.mean(r["rtf"] for r in rows), 3), "rows": rows}
    summary["ram_peak_mb"] = round(peak / 2**20)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{args.name}.summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + json.dumps({k: v for k, v in summary.items() if k != "voices"} |
                            {n: {k: v[k] for k in ("ttfa_avg_s", "ttfa_max_s", "rtf_avg")} for n, v in summary["voices"].items()},
                            ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
