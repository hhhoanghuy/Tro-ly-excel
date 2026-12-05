"""python -m vea.rules.cli anh.png [--known muc_luc.xlsx] [--rules quy_tac.json] [--out thu_muc]

In các trường rút được; có --out thì ghi JSON và ảnh có hộp [1], [2]… đúng thứ tự trường.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..ocr import ENGINES, OcrUnavailable, annotate, create_engine, load_image
from ..ocr.types import OcrLine, OcrResult
from .engine import MISSING, Extraction, extract, load_rules
from .known import known_from_xlsx
from .verify import verify

MARKS = {"ok": "ĐỦ TIN", "review": "CẦN XEM", "missing": "TRỐNG"}


def describe(extraction: Extraction) -> str:
    out = []
    for n, f in enumerate(extraction.fields.values(), 1):
        out.append(f"[{n}] {f.label}: {MARKS[f.status]}")
        for line in f.value.split("\n") if f.value else []:
            out.append(f"      {line}")
        if f.alternatives:
            out.append("      phương án khác: " + " | ".join(a.replace("\n", " / ") for a in f.alternatives))
        if f.reasons and f.status != "ok":
            out.append("      lý do: " + "; ".join(f.reasons))
    return "\n".join(out + [f"Ghi chú: {n}" for n in extraction.notes])


def boxes_image(image, extraction: Extraction):
    labelled = [(n, f) for n, f in enumerate(extraction.fields.values(), 1) if f.status != MISSING and f.quad]
    result = OcrResult([OcrLine(f.value, f.quad, f.confidence) for _, f in labelled], image.width, image.height, "rules")
    return annotate(image, result, [str(n) for n, _ in labelled])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m vea.rules.cli", description="Rút trường từ một ảnh văn bản")
    p.add_argument("image", type=Path)
    p.add_argument("--engine", choices=sorted(ENGINES), default="tesseract")
    p.add_argument("--rules", type=Path)
    p.add_argument("--known", type=Path, help="mục lục .xlsx (chỉ đọc) để viết đúng tên cơ quan")
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        rules = load_rules(a.rules)
        known = known_from_xlsx(a.known, rules) if a.known else None
        image = load_image(a.image)
        engine = create_engine(a.engine)
        extraction = extract(engine.read(image), rules, known)
        if hasattr(engine, "read_line"):                    # đọc lại số/ngày; bộ đọc khác Tesseract chưa có
            verify(image, extraction, rules, engine.read_line)
    except (OSError, ValueError, OcrUnavailable) as e:
        print(f"Lỗi: {e}", file=sys.stderr)
        return 2
    print(describe(extraction))
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        picture = a.out / f"{a.image.stem}.truong.png"
        if picture.resolve() == a.image.resolve():
            print("Lỗi: tên ảnh ra trùng ảnh gốc, không ghi", file=sys.stderr)
            return 2
        (a.out / f"{a.image.stem}.truong.json").write_text(json.dumps(extraction.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        boxes_image(image, extraction).save(picture)
        print(f"Đã ghi {picture}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
