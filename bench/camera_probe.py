"""Dò camera trên Windows (thử nghiệm giai đoạn 1, dùng với ứng dụng biến iPhone thành webcam).

python -m bench.camera_probe [--max 6] [--width 1920 --height 1080] [--ocr]

In chỉ số, độ phân giải thực nhận được, số khung/giây. KHÔNG lưu khung hình ra đĩa.
--ocr: đọc thử một khung bằng Tesseract và in chữ ra màn hình.
"""
from __future__ import annotations

import argparse
import sys
import time

import cv2
from PIL import Image


def probe(index: int, backend: int, width: int, height: int):
    capture = cv2.VideoCapture(index, backend)
    try:
        if not capture.isOpened():
            return None
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        for _ in range(5):                      # vài khung đầu thường đen hoặc chưa lấy nét
            capture.read()
        started, count, frame = time.perf_counter(), 0, None
        while count < 30 and time.perf_counter() - started < 3:
            ok, got = capture.read()
            if ok:
                frame, count = got, count + 1
        if frame is None:
            return None
        return frame, count / (time.perf_counter() - started)
    finally:
        capture.release()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--max", type=int, default=6)
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--height", type=int, default=1080)
    p.add_argument("--ocr", action="store_true")
    a = p.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
    found = 0
    for index in range(a.max):
        for name, backend in (("DirectShow", cv2.CAP_DSHOW), ("MediaFoundation", cv2.CAP_MSMF)):
            got = probe(index, backend, a.width, a.height)
            if got is None:
                continue
            frame, fps = got
            found += 1
            sharpness = cv2.Laplacian(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
            print(f"camera {index} ({name}): {frame.shape[1]}x{frame.shape[0]}, {fps:.1f} khung/giây, "
                  f"độ nét {sharpness:.0f}, độ sáng {frame.mean():.0f}")
            if a.ocr:
                from vea.ocr import create_engine
                result = create_engine("tesseract").read(Image.fromarray(frame[:, :, ::-1]))
                print(f"  OCR {result.seconds:.2f}s:")
                for line in result.lines:
                    print(f"    {line.confidence:.2f} {line.text}")
    if not found:
        print("Không thấy camera nào. Với iPhone: mở ứng dụng webcam trên điện thoại và trên máy tính trước.")


if __name__ == "__main__":
    main()
