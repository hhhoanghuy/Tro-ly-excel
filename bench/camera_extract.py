"""Thử rút trường trực tiếp từ camera.

python -m bench.camera_extract [--camera 0] [--known "mục lục.xlsx"] [--boxes] [--once]

Enter = chụp và đọc, q = thoát. Mỗi lần lấy 3 khung trong khoảng 1,5 giây rồi đối chiếu.
Khung hình chỉ nằm trong bộ nhớ. Riêng --boxes ghi ĐÈ một file results/camera/lan_cuoi.png (ảnh có hộp) và mở nó.
Không ghi gì vào Excel.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
from PIL import Image

from vea.ocr import create_engine
from vea.rules import combine, extract, load_rules
from vea.rules.cli import boxes_image, describe
from vea.rules.known import known_from_xlsx
from vea.rules.handwriting import flag_handwriting
from vea.rules.verify import verify


def grab(capture, seconds: float = 1.5, frames: int = 3) -> list[tuple[float, object]]:
    """Khung nét nhất của mỗi phần thời gian → [(độ nét, khung)]."""
    for _ in range(4):
        capture.read()                              # bỏ khung cũ còn trong bộ đệm
    best: list = [None] * frames
    started = time.perf_counter()
    while (elapsed := time.perf_counter() - started) < seconds:
        ok, frame = capture.read()
        if not ok:
            continue
        slot = min(frames - 1, int(elapsed / seconds * frames))
        sharp = cv2.Laplacian(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
        if best[slot] is None or sharp > best[slot][0]:
            best[slot] = (sharp, frame)
    return [b for b in best if b is not None]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--known", type=Path, help="mục lục .xlsx (chỉ đọc) để viết đúng tên cơ quan")
    p.add_argument("--boxes", action="store_true")
    p.add_argument("--once", action="store_true")
    a = p.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
    rules = load_rules()
    known = known_from_xlsx(a.known, rules) if a.known else None
    engine = create_engine("tesseract")
    capture = cv2.VideoCapture(a.camera, cv2.CAP_DSHOW)
    if not capture.isOpened():
        raise SystemExit(f"Không mở được camera {a.camera}. Mở Iriun trên iPhone và máy tính trước.")
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    try:
        while True:
            if not a.once and input("\nĐặt văn bản rồi nhấn Enter (q = thoát): ").strip().lower() == "q":
                break
            started = time.perf_counter()
            got = grab(capture)
            if not got:
                print("Không nhận được khung hình.")
            else:
                got.sort(key=lambda x: -x[0])
                images = [Image.fromarray(f[:, :, ::-1].copy()) for _, f in got]
                with ThreadPoolExecutor(len(images)) as pool:
                    read = lambda i: flag_handwriting(i, verify(i, extract(engine.read(i), rules, known), rules, engine.read_line), rules)
                    reads = list(pool.map(read, images))
                print(f"--- {len(images)} khung {images[0].width}x{images[0].height}, độ nét "
                      + ", ".join(f"{s:.0f}" for s, _ in got) + f", {time.perf_counter() - started:.1f} giây")
                print(describe(combine(reads, rules)))
                if a.boxes:                             # hộp vẽ trên ĐÚNG khung đã đọc ra chúng (khung nét nhất)
                    out = Path("results/camera/lan_cuoi.png")
                    out.parent.mkdir(parents=True, exist_ok=True)
                    try:                                # trình xem ảnh có thể đang giữ file cũ
                        boxes_image(images[0], reads[0]).save(out)
                        os.startfile(out.resolve())
                    except OSError as e:
                        print(f"Không lưu được ảnh khung (đóng cửa sổ xem ảnh cũ rồi thử lại): {e}")
            if a.once:
                break
    finally:
        capture.release()


if __name__ == "__main__":
    main()
