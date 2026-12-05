"""python -m vea.ocr.cli anh.jpg [--engine tesseract|hybrid|rapid] [--out thu_muc]

In từng dòng kèm số hộp; có --out thì ghi <tên>.<engine>.json và <tên>.<engine>.png (ảnh có hộp).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .engines import ENGINES, OcrUnavailable, create_engine
from .image import annotate, load_image
from .types import bounds


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m vea.ocr.cli", description="Đọc chữ trên một ảnh")
    p.add_argument("image", type=Path)
    p.add_argument("--engine", choices=sorted(ENGINES), default="tesseract")
    p.add_argument("--out", type=Path, help="thư mục ghi JSON và ảnh có hộp")
    a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        image = load_image(a.image)
        result = create_engine(a.engine).read(image)
    except (OSError, OcrUnavailable) as e:
        print(f"Lỗi: {e}", file=sys.stderr)
        return 2
    print(f"{result.engine}: {len(result.lines)} dòng, {result.seconds:.2f}s, ảnh {result.width}x{result.height}")
    for n, line in enumerate(result.lines, 1):
        left, top, right, bottom = (round(v) for v in bounds(line.quad))
        print(f"[{n}] {line.confidence:.2f} ({left},{top})-({right},{bottom}) {line.text}")
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        stem = f"{a.image.stem}.{result.engine}"
        (a.out / f"{stem}.json").write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        picture = a.out / f"{stem}.png"
        if picture.resolve() == a.image.resolve():
            print("Lỗi: tên ảnh ra trùng ảnh gốc, không ghi", file=sys.stderr)
            return 2
        annotate(image, result).save(picture)
        print(f"Đã ghi {a.out / stem}.json và .png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
