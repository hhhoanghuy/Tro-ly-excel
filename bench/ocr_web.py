"""Dựng bộ đo từ văn bản công khai. Chạy bằng .venv_ocr (cần pypdfium2).

python -m bench.ocr_web [--set web|held|moi|thi]

Đáp án: data/testset/ocr_web.json (web), ocr_web_held.json (held), ocr_web_moi.json (moi), ocr_web_thi.json (thi: bộ chấm).
PDF đặt ở testdata/ocr/<bộ>/pdf/<khóa>.pdf (tải tay theo "url"; thiếu file nào thì bỏ qua file đó).
Kết quả: testdata/ocr/<bộ>/eval/<khóa>_<biến thể>.png + .json cho bench.ocr_bench và bench.rules_eval.
Biến thể ngoài "clean" là GIẢ LẬP ảnh chụp từ trang số hóa, không phải ảnh camera thật.
Trang được dựng KÈM ô biểu mẫu: văn bản ký số thường điền số/ngày ở đó, bỏ sót thì ảnh bị trống.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import pypdfium2 as pdfium

from .ocr_synth import _distort

VARIANTS = ["clean", "perspective", "blur", "dim", "small"]
SETS = {"web": "ocr_web.json", "held": "ocr_web_held.json", "moi": "ocr_web_moi.json", "thi": "ocr_web_thi.json"}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--set", choices=SETS, default="web")
    a = p.parse_args()
    docs = json.loads((Path("data/testset") / SETS[a.set]).read_text(encoding="utf-8"))["docs"]
    folder = Path("testdata/ocr") / a.set
    out = folder / "eval"
    out.mkdir(parents=True, exist_ok=True)
    made = 0
    for key, doc in docs.items():
        source = folder / "pdf" / f"{key}.pdf"
        if not source.exists():
            print(f"thiếu {source}, bỏ qua")
            continue
        pdf = pdfium.PdfDocument(source)
        pdf.init_forms()                                  # phải gọi trước khi lấy trang
        page = pdf[0]
        picture = page.render(scale=1080 / min(page.get_size()), may_draw_forms=True).to_pil().convert("L")
        for variant in VARIANTS:
            image, _ = _distort(picture, variant, random.Random(f"{key}-{variant}"))
            image.save(out / f"{key}_{variant}.png")
            truth = {"variant": variant, "fields": {n: {"value": v} for n, v in doc["fields"].items()}}
            (out / f"{key}_{variant}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
            made += 1
    print(f"{made} ảnh → {out}")


if __name__ == "__main__":
    main()
