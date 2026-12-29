"""Huấn luyện bộ nhận biết chữ viết tay (hồi quy logistic nhỏ) và ghi data/ocr_rules/chu_tay.json.

python -m bench.hand_fit --hand testdata/ocr/tay/hat [--printed testdata/ocr/web/eval ...] [--threshold 0.0] [--write]

- Mẫu tay: ảnh từng từ viết tay (cục bộ, không đưa vào repo; giấy phép bộ dữ liệu chưa rõ).
- Mẫu in: các từ cắt từ ảnh `*_clean.png` đọc bằng Tesseract (độ tin cậy ≥ 0,7, ≥ 3 ký tự).
- Báo cáo kiểm tra chéo 5 phần (không dùng mẫu huấn luyện để chấm) và AUC. Không ghi file nếu thiếu --write.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.optimize import minimize

from vea.ocr import create_engine
from vea.rules.handwriting import FEATURES, MODEL_PATH, PAD, crop_of, features, vector


def auc(pos: np.ndarray, neg: np.ndarray) -> float:
    return float(np.mean([(x > y) + 0.5 * (x == y) for x in pos for y in neg]))


def fit(z: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Có trọng số để lớp hiếm (chữ tay) không bị lấn át; phạt L2 nhẹ."""
    w = np.where(y == 1, (y == 0).sum() / max((y == 1).sum(), 1), 1.0)

    def loss(p):
        s = z @ p[:-1] + p[-1]
        return np.mean(w * (np.logaddexp(0, s) - y * s)) + 0.01 * (p[:-1] ** 2).sum()

    return minimize(loss, np.zeros(z.shape[1] + 1)).x


def printed_samples(folders: list[Path], limit: int) -> list[np.ndarray]:
    engine = create_engine("tesseract", tessdata="")
    out = []
    for folder in folders:
        for path in sorted(folder.glob("*_clean.png"))[:limit]:
            image = Image.open(path).convert("RGB")
            for line in engine.read(image).lines:
                for word in line.words:
                    if len(word.text) >= 3 and word.confidence >= 0.7:
                        f = features(crop_of(image, word.quad))
                        if f:
                            out.append(vector(f))
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--hand", type=Path, required=True)
    p.add_argument("--printed", type=Path, nargs="+", default=[Path("testdata/ocr/web/eval"), Path("testdata/ocr/moi/eval")])
    p.add_argument("--per-folder", type=int, default=30)
    p.add_argument("--threshold", type=float, default=0.0)
    p.add_argument("--write", action="store_true")
    a = p.parse_args()
    hand = [vector(f) for path in sorted(a.hand.glob("*.png")) if (f := features(Image.open(path)))]
    printed = printed_samples(a.printed, a.per_folder)
    x = np.vstack([*hand, *printed])
    y = np.r_[np.ones(len(hand)), np.zeros(len(printed))]
    keep = ~np.isnan(x).any(axis=1)
    x, y = x[keep], y[keep]
    print(f"mẫu: tay {int(y.sum())}, in {int((1 - y).sum())} (đã bỏ mẫu thiếu đặc trưng)")
    mu, sd = x.mean(axis=0), x.std(axis=0) + 1e-9
    z = (x - mu) / sd
    rng = np.random.default_rng(1)
    order = rng.permutation(len(y))
    scores = np.zeros(len(y))
    for fold in np.array_split(order, 5):
        train = np.setdiff1d(order, fold)
        q = fit(z[train], y[train])
        scores[fold] = z[fold] @ q[:-1] + q[-1]
    print(f"AUC kiểm tra chéo: {auc(scores[y == 1], scores[y == 0]):.3f}")
    for thr in (-1.0, 0.0, 1.0, 2.0):
        print(f"  ngưỡng {thr:+.1f}: bắt chữ tay {np.mean(scores[y == 1] > thr):.0%}, chữ in bị nhầm {np.mean(scores[y == 0] > thr):.1%}")
    q = fit(z, y)
    model = {"features": list(FEATURES), "mu": mu.tolist(), "sd": sd.tolist(), "w": q[:-1].tolist(), "b": float(q[-1]),
             "threshold": a.threshold,
             "note": f"Huấn luyện {int(y.sum())} từ viết tay + {int((1 - y).sum())} từ in; chỉ là cảnh báo bổ sung (xem docs/BENCHMARK.md)."}
    if a.write:
        MODEL_PATH.write_text(json.dumps(model, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"đã ghi {MODEL_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
