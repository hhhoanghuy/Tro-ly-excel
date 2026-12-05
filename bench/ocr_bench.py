"""So sánh bộ đọc trên cùng một thư mục ảnh có đáp án.

python -m bench.ocr_bench --engine tesseract --images testdata/ocr/synth [--out results/ocr]

Mỗi ảnh <tên>.png|jpg kèm <tên>.json (xem bench/ocr_synth.py). Số đo:
  dung_truong      giá trị trường xuất hiện NGUYÊN VĂN trong chữ đọc được (chuẩn hóa NFC, khoảng trắng)
  dung_khong_dau   như trên nhưng bỏ dấu (để tách lỗi dấu khỏi lỗi chữ)
  cer              sai ký tự của đoạn giống giá trị nhất
  phu_hop          phần diện tích hộp đáp án nằm trong các hộp đọc được
Chưa có đo “chấp nhận sai/từ chối” vì chưa có bộ quy tắc trích trường (giai đoạn 2).
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

from vea.ocr import create_engine, load_image
from vea.ocr.types import bounds


def norm(text: str) -> str:
    # dấu nháy cong và gạch dài coi như dạng thẳng (U+201C, U+201D, U+2018, U+2019, U+2013, U+2014)
    text = unicodedata.normalize("NFC", text).translate({0x201C: '"', 0x201D: '"', 0x2018: "'", 0x2019: "'", 0x2013: "-", 0x2014: "-"})
    return " ".join(text.split())


def no_tones(text: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return plain.replace("đ", "d").replace("Đ", "D")


def best_cer(value: str, text: str) -> float:
    if value in text:
        return 0.0
    if len(text) <= len(value):
        return min(1.0, Levenshtein.distance(value, text) / len(value))
    align = fuzz.partial_ratio_alignment(value, text)
    start = align.dest_start
    # cửa sổ quanh chỗ giống nhất: thử nhiều độ dài vì OCR có thể thêm hoặc rơi ký tự
    best = min(Levenshtein.distance(value, text[s:s + n])
               for s in range(max(0, start - 3), start + 4)
               for n in range(max(1, len(value) - 4), len(value) + 5))
    return min(1.0, best / len(value))


def coverage(truth: list[int], boxes: list[tuple[float, float, float, float]]) -> float:
    left, top, right, bottom = truth
    area = max(1, (right - left) * (bottom - top))
    covered = sum(max(0, min(right, b[2]) - max(left, b[0])) * max(0, min(bottom, b[3]) - max(top, b[1])) for b in boxes)
    return min(1.0, covered / area)


def score(truth: dict, result) -> list[dict]:
    text = norm(" ".join(l.text for l in result.lines))
    boxes = [bounds(l.quad) for l in result.lines]
    rows = []
    for name, field in truth["fields"].items():
        value = norm(field["value"])
        # trường nhiều dòng ở cột trái (tên cơ quan): thứ tự đọc có thể xen cột phải → xét cả chữ nằm trong vùng đáp án
        box = field.get("box")                       # đáp án lấy từ văn bản số không có hộp
        left, top, right, bottom = box or (0, 0, -100, -100)
        inside = norm(" ".join(l.text for l in result.lines
                               if left - 20 <= (bounds(l.quad)[0] + bounds(l.quad)[2]) / 2 <= right + 20
                               and top - 10 <= (bounds(l.quad)[1] + bounds(l.quad)[3]) / 2 <= bottom + 10))
        # không có hộp đáp án: ghép riêng chữ của cột trái và cột phải (theo tâm dòng) để hai cột không xen nhau
        columns = [norm(" ".join(l.text for l in result.lines if side((bounds(l.quad)[0] + bounds(l.quad)[2]) / 2 / result.width)))
                   for side in (lambda c: c < 0.42, lambda c: c > 0.58)]
        sources = [s for s in (text, inside, *columns) if s]
        rows.append({"field": name,
                     "exact": any(value in s for s in sources),
                     "no_tones": any(no_tones(value).lower() in no_tones(s).lower() for s in sources),
                     "cer": min((best_cer(value, s) for s in sources), default=1.0),
                     "coverage": coverage(box, boxes) if box else None})
    return rows


def run(engine_name: str, folder: Path, **options) -> dict:
    images = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg") and p.with_suffix(".json").exists())
    if not images:
        raise SystemExit(f"Không có ảnh kèm đáp án trong {folder}")
    started = time.perf_counter()
    engine = create_engine(engine_name, **options)
    first = engine.read(load_image(images[0]))
    cold = time.perf_counter() - started
    rows, seconds = [], []
    for i, path in enumerate(images):
        truth = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        result = first if i == 0 else engine.read(load_image(path))
        seconds.append(result.seconds)
        rows += [{"image": path.name, "variant": truth.get("variant", "real"), **r} for r in score(truth, result)]

    def summary(items):
        return {"n": len(items),
                "dung_truong": round(100 * sum(r["exact"] for r in items) / len(items), 1),
                "dung_khong_dau": round(100 * sum(r["no_tones"] for r in items) / len(items), 1),
                "cer": round(100 * statistics.mean(r["cer"] for r in items), 2),
                "phu_hop": round(100 * statistics.mean(covered), 1) if (covered := [r["coverage"] for r in items if r["coverage"] is not None]) else None}

    groups: dict[str, dict[str, list]] = {"field": defaultdict(list), "variant": defaultdict(list)}
    for r in rows:
        for key, bucket in groups.items():
            bucket[r[key]].append(r)
    ordered = sorted(seconds)
    return {"engine": engine_name, "images": len(images), "total": summary(rows),
            "by_field": {k: summary(v) for k, v in groups["field"].items()},
            "by_variant": {k: summary(v) for k, v in groups["variant"].items()},
            "cold_s": round(cold, 2), "p50_s": round(statistics.median(ordered), 2),
            "p95_s": round(ordered[int(0.95 * (len(ordered) - 1))], 2), "rows": rows}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--engine", required=True)
    p.add_argument("--images", type=Path, default=Path("testdata/ocr/synth"))
    p.add_argument("--out", type=Path, default=Path("results/ocr"))
    p.add_argument("--thresholding", type=int, help="chỉ cho tesseract: 0 Otsu, 2 Sauvola")
    a = p.parse_args()
    options = {} if a.thresholding is None else {"thresholding": a.thresholding}
    suffix = "" if a.thresholding is None else f"_t{a.thresholding}"
    report = run(a.engine, a.images, **options)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.engine}{suffix}_{a.images.name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, ensure_ascii=True))


if __name__ == "__main__":
    main()
