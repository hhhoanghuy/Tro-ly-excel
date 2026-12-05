"""Dựng bộ đo từ văn bản công khai (data/testset/ocr_web.json). Chạy bằng .venv_ocr (cần pypdfium2).

python -m bench.ocr_web

PDF đặt ở testdata/ocr/web/pdf/<khóa>.pdf (tải tay theo "url"; thiếu file nào thì bỏ qua file đó).
Kết quả: testdata/ocr/web/eval/<khóa>_<biến thể>.png + .json cho bench.ocr_bench.
Biến thể ngoài "clean" là GIẢ LẬP ảnh chụp từ trang số hóa, không phải ảnh camera thật.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import pypdfium2 as pdfium

from .ocr_synth import _distort

VARIANTS = ["clean", "perspective", "blur", "dim", "small"]
WEB = Path("testdata/ocr/web")


def main() -> None:
    docs = json.loads(Path("data/testset/ocr_web.json").read_text(encoding="utf-8"))["docs"]
    out = WEB / "eval"
    out.mkdir(parents=True, exist_ok=True)
    made = 0
    for key, doc in docs.items():
        source = WEB / "pdf" / f"{key}.pdf"
        if not source.exists():
            print(f"thiếu {source}, bỏ qua")
            continue
        page = pdfium.PdfDocument(source)[0]
        picture = page.render(scale=1080 / min(page.get_size())).to_pil().convert("L")
        for variant in VARIANTS:
            image, _ = _distort(picture, variant, random.Random(f"{key}-{variant}"))
            image.save(out / f"{key}_{variant}.png")
            truth = {"variant": variant, "fields": {n: {"value": v} for n, v in doc["fields"].items()}}
            (out / f"{key}_{variant}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
            made += 1
    print(f"{made} ảnh → {out}")


if __name__ == "__main__":
    main()
