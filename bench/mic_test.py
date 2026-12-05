"""Kiểm tra micro.

  python -m bench.mic_test list                      # liệt kê thiết bị ghi âm
  python -m bench.mic_test select "Microphone Array" --hostapi WASAPI
  python -m bench.mic_test test --seconds 5 [--save] # ghi thử, đo chất lượng
  python -m bench.mic_test stability --repeat 20 --long 60
  python -m bench.mic_test meter --seconds 15        # đồng hồ mức âm trực tiếp
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime

import numpy as np
import psutil

from . import audio_devices as ad
from .config import RECORDINGS_DIR, TARGET_SR, setup_console
from .recorder import Recorder, analyze, play, quality_warnings, save_wav


def cmd_list(args) -> None:
    sel = ad.load_selected()
    print(f"{'idx':>4} {'host API':<20} {'kênh':>4} {'Hz':>6}  tên")
    for d in ad.list_input_devices():
        if args.physical and (d.is_virtual or d.is_bluetooth):
            continue
        tags = []
        if d.is_default:
            tags.append("mặc định")
        if sel and d.name == sel.name and d.hostapi == sel.hostapi:
            tags.append("ĐANG CHỌN")
        tags += d.warnings
        print(f"{d.index:>4} {d.hostapi:<20} {d.channels:>4} {d.default_sr:>6}  {d.name}" + (f"  <- {'; '.join(tags)}" if tags else ""))


def cmd_select(args) -> None:
    dev = ad.find_device(args.device, args.hostapi)
    ad.save_selected(dev)
    print(f"Đã chọn: {dev.label}")
    for w in dev.warnings:
        print(f"  CẢNH BÁO: {w}")


def cmd_test(args) -> None:
    dev = ad.resolve(args.device, args.hostapi)
    print(f"Thiết bị: {dev.label}")
    for w in dev.warnings:
        print(f"  CẢNH BÁO: {w}")
    with Recorder(dev) as rec:
        print(f"Mở stream {rec.sr} Hz, {rec.channels} kênh. Ghi {args.seconds}s" + (" – hãy nói..." if args.speech else "..."))
        time.sleep(0.5)
        take = rec.record_seconds(args.seconds)
    audio = take.to_target()
    st = analyze(audio, TARGET_SR)
    st.update(overflows=take.overflows, native_sr=take.native_sr, channels_opened=take.channels_opened,
              channel_rms_db=[round(x, 1) for x in take.channel_rms_db])
    print(json.dumps(st, ensure_ascii=False, indent=2))
    for w in quality_warnings(st, expect_speech=args.speech):
        print(f"  CẢNH BÁO: {w}")
    if args.save:
        path = RECORDINGS_DIR / "_mic_test" / f"{datetime.now():%Y%m%d_%H%M%S}.wav"
        save_wav(path, audio)
        print(f"Đã lưu: {path}")
    if args.play:
        play(audio, TARGET_SR)


def cmd_stability(args) -> None:
    """Mở/đóng stream nhiều lần + ghi liên tục dài; không lưu âm thanh."""
    dev = ad.resolve(args.device, args.hostapi)
    proc = psutil.Process()
    print(f"Thiết bị: {dev.label}")
    fails, opens = 0, []
    for i in range(args.repeat):
        t0 = time.perf_counter()
        try:
            with Recorder(dev) as rec:
                opens.append(time.perf_counter() - t0)
                take = rec.record_seconds(args.short)
            exp = args.short * take.native_sr
            got = len(take.audio)
            if take.overflows or got < 0.9 * exp:
                fails += 1
                print(f"  lần {i+1}: overflow={take.overflows} mẫu={got}/{int(exp)}")
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"  lần {i+1}: LỖI {e}")
    if opens:
        print(f"Mở/đóng {args.repeat} lần: lỗi {fails}; thời gian mở stream TB {np.mean(opens)*1000:.0f} ms, max {np.max(opens)*1000:.0f} ms")
    if args.long:
        rss0 = proc.memory_info().rss
        with Recorder(dev) as rec:
            rec.begin()
            t0 = time.perf_counter()
            time.sleep(args.long)
            take = rec.end()
            wall = time.perf_counter() - t0
        got_s = len(take.audio) / take.native_sr
        st = analyze(take.to_target(), TARGET_SR)
        print(f"Ghi liên tục {args.long}s: nhận {got_s:.2f}s âm thanh (thời gian thực {wall:.2f}s), "
              f"overflow={take.overflows}, nền ồn {st['noise_floor_dbfs']} dBFS, peak {st['peak_dbfs']} dBFS, "
              f"RAM +{(proc.memory_info().rss - rss0)/2**20:.1f} MB")


def cmd_meter(args) -> None:
    dev = ad.resolve(args.device, args.hostapi)
    print(f"Thiết bị: {dev.label}. Nói thử; Ctrl+C để dừng.")
    with Recorder(dev) as rec:
        rec.begin()
        t_end = time.time() + args.seconds
        last = 0
        try:
            while time.time() < t_end:
                time.sleep(0.1)
                with rec._lock:
                    blocks = rec._blocks[last:]
                    last = len(rec._blocks)
                if not blocks:
                    continue
                x = np.concatenate(blocks).mean(axis=1)
                db = 20 * np.log10(max(float(np.sqrt(np.mean(x ** 2))), 1e-6))
                pk = 20 * np.log10(max(float(np.max(np.abs(x))), 1e-6))
                bar = "#" * int(max(0, db + 60))
                print(f"\r{db:6.1f} dBFS peak {pk:6.1f} |{bar:<60}|", end="", flush=True)
        except KeyboardInterrupt:
            pass
        rec.end()
    print()


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser(description="Kiểm tra micro")
    sub = p.add_subparsers(dest="cmd", required=True)

    def dev_args(sp):
        sp.add_argument("--device", help="index hoặc một phần tên thiết bị (mặc định: thiết bị đã chọn)")
        sp.add_argument("--hostapi", help="WASAPI | MME | DirectSound | WDM-KS")

    s = sub.add_parser("list"); s.add_argument("--physical", action="store_true", help="ẩn thiết bị ảo/Bluetooth"); s.set_defaults(f=cmd_list)
    s = sub.add_parser("select"); s.add_argument("device"); s.add_argument("--hostapi"); s.set_defaults(f=cmd_select)
    s = sub.add_parser("test"); dev_args(s); s.add_argument("--seconds", type=float, default=5)
    s.add_argument("--save", action="store_true"); s.add_argument("--play", action="store_true")
    s.add_argument("--speech", action="store_true", help="kiểm tra như có tiếng nói (bật cảnh báo âm lượng/SNR)"); s.set_defaults(f=cmd_test)
    s = sub.add_parser("stability"); dev_args(s); s.add_argument("--repeat", type=int, default=20)
    s.add_argument("--short", type=float, default=1.0); s.add_argument("--long", type=float, default=60); s.set_defaults(f=cmd_stability)
    s = sub.add_parser("meter"); dev_args(s); s.add_argument("--seconds", type=float, default=15); s.set_defaults(f=cmd_meter)
    args = p.parse_args()
    args.f(args)


if __name__ == "__main__":
    main()
