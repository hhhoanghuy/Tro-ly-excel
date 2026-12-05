"""Thử nghiệm "nói xong là chữ hiện ngay": GIỮ Space để nói, THẢ ra → hiện văn bản và độ trễ.

  python -m bench.live_stt                        # PhoWhisper-small int8 trên GPU (mặc định)
  python -m bench.live_stt --model tiny --device cpu
  python -m bench.live_stt --lexicon              # gợi ý từ vựng từ data/lexicon/
  python -m bench.live_stt --save-dir recordings/_live   # lưu WAV từng lần nói

Độ trễ = từ lúc thả phím đến lúc có chữ (đã gồm đóng stream, cắt tiếng phím, đổi 16 kHz, nhận diện).
Phím: GIỮ [Space] nói · [q] thoát.
"""
from __future__ import annotations

import argparse
import ctypes
import msvcrt
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from . import audio_devices as ad
from .config import MODELS_DIR, TARGET_SR, setup_console
from .lexicon import hotwords as lexicon_hotwords, load as load_lexicon
from .recorder import Recorder, analyze, save_wav
from .stt_bench import gpu_used_mb, load_model, transcribe

VK_SPACE = 0x20
MIN_HOLD_S = 0.4
_user32 = ctypes.windll.user32


def space_held() -> bool:
    return bool(_user32.GetAsyncKeyState(VK_SPACE) & 0x8000)


def flush_keys() -> None:
    while msvcrt.kbhit():
        msvcrt.getwch()


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser(description="Thử STT trực tiếp")
    p.add_argument("--model", default="small", help="tiny | small | medium (PhoWhisper CT2 int8) hoặc đường dẫn")
    p.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    p.add_argument("--beam", type=int, default=1)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--lexicon", action="store_true")
    p.add_argument("--save-dir", type=Path)
    p.add_argument("--mic"); p.add_argument("--hostapi")
    args = p.parse_args()

    path = args.model if Path(args.model).exists() else str(MODELS_DIR / f"phowhisper-{args.model}-ct2-int8")
    hw = " ".join(lexicon_hotwords(load_lexicon())) if args.lexicon else None
    dev = ad.resolve(args.mic, args.hostapi)

    print(f"Nạp model {Path(path).name} trên {args.device}...", end=" ", flush=True)
    t = time.perf_counter()
    try:
        model = load_model(path, "int8", args.threads, args.device)
        transcribe(model, np.zeros(16000, dtype=np.float32), args.beam, hotwords=hw)   # khởi động
    except Exception as e:  # noqa: BLE001 – thường là hết VRAM / thiếu thư viện CUDA
        print(f"\nKhông nạp được trên {args.device}: {e}")
        if args.device == "cuda":
            print("→ chuyển sang CPU với model tiny (dự phòng).")
            path = str(MODELS_DIR / "phowhisper-tiny-ct2-int8")
            model = load_model(path, "int8", args.threads, "cpu")
            transcribe(model, np.zeros(16000, dtype=np.float32), args.beam, hotwords=hw)
        else:
            raise
    print(f"xong sau {time.perf_counter() - t:.1f}s" + (f" · VRAM đang dùng {gpu_used_mb()} MB" if args.device == "cuda" else ""))
    print(f"Micro: {dev.label}\nGIỮ [Space] để nói, thả ra khi xong. [q] thoát.\n")

    n = 0
    with Recorder(dev) as rec:
        while True:
            print(f"{DIM}[{n+1}] giữ Space để nói...{RST}" if False else f"[{n+1}] giữ Space để nói...", end="\r", flush=True)
            while not space_held():
                if msvcrt.kbhit() and msvcrt.getwch().lower() == "q":
                    print(" " * 40); return
                time.sleep(0.01)
            rec.begin()
            t_press = time.perf_counter()
            print("● đang ghi...            ", end="\r", flush=True)
            while space_held():
                time.sleep(0.01)
            t_release = time.perf_counter()
            take = rec.end(trim_clicks=True)
            flush_keys()
            held = t_release - t_press
            if held < MIN_HOLD_S:
                print(f"Quá ngắn ({held:.1f}s) – giữ Space suốt lúc nói.      "); continue
            audio = take.to_target()
            t_asr = time.perf_counter()
            text = transcribe(model, audio, args.beam, hotwords=hw)
            t_done = time.perf_counter()
            n += 1
            st = analyze(audio, TARGET_SR)
            print(f"[{n}] {text or '(không nhận được gì)'}")
            print(f"     nói {held:.1f}s · từ lúc thả → có chữ: {t_done - t_release:.2f}s "
                  f"(nhận diện {t_done - t_asr:.2f}s) · tiếng {st['speech_dbfs']} dBFS\n")
            if args.save_dir:
                save_wav(args.save_dir / f"{datetime.now():%Y%m%d_%H%M%S}.wav", audio)


if __name__ == "__main__":
    main()
