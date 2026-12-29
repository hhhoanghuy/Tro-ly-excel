"""Lấy vài khung hình từ camera (Iriun trên iPhone qua wifi, hoặc webcam). Khung hình chỉ nằm trong bộ nhớ: không ghi file."""
from __future__ import annotations

import time

import cv2
from PIL import Image


class CameraError(RuntimeError):
    pass


def _grab(capture, seconds: float, frames: int) -> list[tuple[float, object]]:
    """Khung nét nhất của mỗi phần thời gian → [(độ nét, khung BGR)], nét nhất trước."""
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
    return sorted((b for b in best if b is not None), key=lambda b: -b[0])


def capture_frames(index: int = 0, seconds: float = 1.5, frames: int = 3) -> list[Image.Image]:
    """Mở camera, lấy `frames` khung rồi nhả camera ngay (không giữ camera khi không quét)."""
    capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not capture.isOpened():
        capture.release()
        raise CameraError(f"Không mở được camera {index}. Mở Iriun trên iPhone và máy tính (cùng wifi) rồi thử lại.")
    try:
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
        got = _grab(capture, seconds, frames)
    finally:
        capture.release()
    if not got:
        raise CameraError("Camera không trả về khung hình nào.")
    return [Image.fromarray(f[:, :, ::-1].copy()) for _, f in got]


def brightness(images: list[Image.Image]) -> float:
    """Độ sáng trung bình (0–255) của khung sáng nhất."""
    return max(float(__import__("numpy").asarray(im.convert("L").resize((160, 90)), dtype=float).mean()) for im in images)


def ensure_lit(images: list[Image.Image], minimum: float = 20.0) -> None:
    """Camera ảo (Iriun chưa nối iPhone) phát khung đen/trống: báo rõ thay vì đem đi đọc chữ."""
    b = brightness(images)
    if b < minimum:
        raise CameraError(f"Camera trả về khung gần như đen (độ sáng {b:.0f}/255): iPhone chưa nối với Iriun, hoặc chọn nhầm camera, "
                          "hoặc ống kính đang bị che. Bấm “Thử camera” để xem camera nào có hình.")
