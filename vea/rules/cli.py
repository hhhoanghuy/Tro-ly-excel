"""python -m vea.rules.cli anh.png [--known muc_luc.xlsx] [--rules quy_tac.json] [--out thu_muc]

In các trường rút được; có --out thì ghi JSON và ảnh có hộp [1], [2]… đúng thứ tự trường.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from ..ocr import ENGINES, OcrUnavailable, annotate, create_engine, load_image
from ..ocr.image import _font
from ..ocr.types import OcrLine, OcrResult
from .engine import MISSING, Extraction, extract, load_rules
from .handwriting import crop_of, flag_handwriting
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
    boxed = annotate(image, result, [str(n) for n, _ in labelled])
    flagged = [(n, f.label, f.quad, f.value, "CHỮ VIẾT TAY, máy đọc") for n, f in labelled if f.handwriting]
    head = [f for f in extraction.fields.values() if f.id in ("so_ky_hieu", "ngay")]
    if extraction.header_band and any(f.status == MISSING for f in head) and not all(f.handwriting for f in head):
        names = " và ".join(f.label.split(",")[0].split(" văn bản")[0].lower() for f in head if f.status == MISSING)
        flagged.append((0, f"Đầu trang (nơi ghi {names})", extraction.header_band, "", "máy không đọc ra, nhìn ảnh để nhập"))
    return _with_crops(boxed, image, flagged) if flagged else boxed


def _with_crops(boxed: Image.Image, image: Image.Image, flagged) -> Image.Image:
    """Dải ảnh cắt của các vùng có vẻ viết tay, ngay dưới ảnh có hộp, để người dùng đối chiếu bằng mắt với giá trị máy đọc."""
    font = _font(max(16, boxed.width // 55))
    rows = []
    for n, label, quad, value, note in flagged:
        crop = crop_of(image, quad)
        scale = min(3.0, (boxed.width - 20) / max(crop.width, 1), 140 / max(crop.height, 1))
        crop = crop.resize((max(1, round(crop.width * scale)), max(1, round(crop.height * scale))), Image.LANCZOS)
        rows.append((f"{f'[{n}] ' if n else ''}{label} – {note}{f': “{value}” (không tin)' if value else ''}", crop))
    gap = round(font.size * 1.4)
    height = sum(crop.height + gap + 12 for _, crop in rows) + 10
    sheet = Image.new("RGB", (boxed.width, boxed.height + height), "white")
    sheet.paste(boxed.convert("RGB"), (0, 0))
    draw, y = ImageDraw.Draw(sheet), boxed.height + 8
    for text, crop in rows:
        draw.text((10, y), text, font=font, fill=(160, 0, 0))
        y += gap
        sheet.paste(crop.convert("RGB"), (10, y))
        y += crop.height + 12
    return sheet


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
        flag_handwriting(image, extraction, rules)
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
