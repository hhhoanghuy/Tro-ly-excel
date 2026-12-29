"""Nhận biết vùng có vẻ là CHỮ VIẾT TAY để luôn đánh “cần xem” và cho người dùng nhìn ảnh cắt.

Không đọc chữ tay: bộ đọc hiện tại (Tesseract tiếng Việt) đọc đúng 0% trên 70 từ viết tay thật (đo 2026-12-29).
Việc ở đây chỉ là cảnh báo bổ sung: bỏ sót chữ tay là có thể xảy ra (xem BENCHMARK), nên đây KHÔNG phải căn cứ để tin một giá trị.

Đặc trưng ảnh (hình dạng nét, độ lệch đường cơ sở, độ đều chiều cao ký tự…) → hồi quy logistic nhỏ,
trọng số trong `data/ocr_rules/chu_tay.json` (do `bench.hand_fit` ghi). Chỉ cần numpy + OpenCV; không import excel/ui/speech/ai.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from ..ocr.types import bounds

MODEL_PATH = Path(__file__).resolve().parents[2] / "data" / "ocr_rules" / "chu_tay.json"
HEIGHT = 48
PAD = 4
FEATURES = ("sw_cv", "ent", "base_jit", "comp_density", "ink", "h_cv", "top_jit", "sw_p90_p10", "wiggle")
REASON = "có vẻ là chữ viết tay: đối chiếu với ảnh cắt, không tin giá trị đọc được"


def features(gray: Image.Image) -> dict[str, float] | None:
    """Đặc trưng của một mẩu ảnh một dòng; None nếu quá nhỏ, trống hoặc đen kịt."""
    g = np.asarray(gray.convert("L"))
    h, w = g.shape
    if h < 12 or w < 12:
        return None
    g = cv2.resize(g, (max(8, round(w * HEIGHT / h)), HEIGHT), interpolation=cv2.INTER_AREA)
    _, bw = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = float((bw > 0).mean())
    if ink < 0.02 or ink > 0.6:
        return None
    dt = cv2.distanceTransform(bw, cv2.DIST_L2, 3)
    ridge = (dt >= cv2.dilate(dt, np.ones((3, 3), np.uint8))) & (dt > 1.0)
    sw = dt[ridge] * 2
    nan = float("nan")
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
    mag, ang = np.hypot(gx, gy), np.arctan2(gy, gx) % np.pi
    strong = mag > mag.max() * 0.2
    hist, _ = np.histogram(ang[strong], bins=18, range=(0, np.pi), weights=mag[strong])
    p = hist / max(hist.sum(), 1e-9)
    n, _, stats, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    comps = [s for s in stats[1:] if s[4] >= 12]
    tall = [s for s in comps if s[3] > 8]
    bottoms = np.array([s[1] + s[3] for s in tall], float)
    tops = np.array([s[1] for s in tall], float)
    heights = np.array([s[3] for s in tall], float)
    contours, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    wiggle = [len(c) / max(cv2.arcLength(cv2.approxPolyDP(c, 1.5, True), True), 1) for c in contours if len(c) > 20]
    return {
        "sw_cv": float(sw.std() / sw.mean()) if len(sw) > 10 else nan,
        "ent": float(-(p[p > 0] * np.log(p[p > 0])).sum() / np.log(18)),
        "base_jit": float(bottoms.std() / HEIGHT) if len(bottoms) >= 3 else nan,
        "comp_density": len(comps) / (g.shape[1] / HEIGHT),
        "ink": ink,
        "h_cv": float(heights.std() / heights.mean()) if len(heights) >= 3 else nan,
        "top_jit": float(tops.std() / HEIGHT) if len(tops) >= 3 else nan,
        "sw_p90_p10": float(np.percentile(sw, 90) / max(np.percentile(sw, 10), 1e-3)) if len(sw) > 10 else nan,
        "wiggle": float(np.mean(wiggle)) if wiggle else nan,
    }


def vector(feats: dict[str, float]) -> np.ndarray:
    return np.array([feats[k] for k in FEATURES], float)


class Detector:
    def __init__(self, model: dict):
        if tuple(model["features"]) != FEATURES:
            raise ValueError("Mô hình chữ tay không khớp danh sách đặc trưng hiện tại: chạy lại bench.hand_fit")
        self.mu, self.sd = np.array(model["mu"]), np.array(model["sd"])
        self.w, self.b = np.array(model["w"]), float(model["b"])
        self.threshold = float(model["threshold"])

    def score(self, gray: Image.Image) -> float | None:
        feats = features(gray)
        if feats is None:
            return None
        x = vector(feats)
        if np.isnan(x).any():
            return None
        return float(((x - self.mu) / self.sd) @ self.w + self.b)

    def is_handwriting(self, gray: Image.Image) -> bool:
        s = self.score(gray)
        return s is not None and s > self.threshold


_cache: dict[str, Detector] = {}


def load_detector(path: str | Path | None = None) -> Detector | None:
    """None nếu chưa có file mô hình (không chặn việc rút trường)."""
    path = Path(path or MODEL_PATH)
    if not path.exists():
        return None
    if str(path) not in _cache:
        _cache[str(path)] = Detector(json.loads(path.read_text(encoding="utf-8")))
    return _cache[str(path)]


def crop_of(image: Image.Image, quad) -> Image.Image:
    left, top, right, bottom = map(int, bounds(quad))
    return image.crop((max(0, left - PAD), max(0, top - PAD), min(image.width, right + PAD), min(image.height, bottom + PAD)))


def flag_handwriting(image: Image.Image, extraction, ruleset, detector: Detector | None = None):
    """Đánh dấu tại chỗ các trường có vẻ viết tay: không bao giờ “đủ tin”. `image` PHẢI là đúng khung đã đọc ra `extraction`.

    Chỉ xét trường có `detect_handwriting` trong file quy tắc: đo 2026-12-29 trên chữ in, bộ này nhầm 68% ở tên cơ quan (chữ hoa đậm, hai dòng)."""
    from .engine import MISSING, OK, REVIEW     # tránh vòng import (engine không cần mô-đun này)
    detector = detector or load_detector()
    if detector is None:
        return extraction
    watched = {f["id"] for f in ruleset.data["fields"] if f.get("detect_handwriting")}
    for value in extraction.fields.values():
        if value.id not in watched or value.status == MISSING or value.quad is None:
            continue
        if detector.is_handwriting(crop_of(image, value.quad)):
            value.handwriting = True
            if value.status == OK:
                value.status = REVIEW
            if REASON not in value.reasons:
                value.reasons.append(REASON)
    return extraction
