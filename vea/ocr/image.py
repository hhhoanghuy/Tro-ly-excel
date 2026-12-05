"""Nạp ảnh và vẽ hộp đánh số để kiểm bằng mắt."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .types import OcrResult, bounds


def load_image(path: str | Path) -> Image.Image:
    """Ảnh RGB đã xoay theo EXIF (ảnh điện thoại thường nằm ngang trong file, đứng khi xem)."""
    with Image.open(path) as im:
        return ImageOps.exif_transpose(im).convert("RGB")


def _font(size: int):
    for name in ("C:/Windows/Fonts/arial.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def annotate(image: Image.Image, result: OcrResult, labels: list[str] | None = None) -> Image.Image:
    """Bản sao của ảnh có hộp [1], [2]… theo thứ tự dòng. Ảnh gốc không đổi."""
    if image.size != (result.width, result.height):
        raise ValueError("Kết quả OCR không thuộc ảnh này (khác kích thước)")
    out = image.convert("RGB")
    out = out.copy() if out is image else out
    draw = ImageDraw.Draw(out)
    width = max(2, image.width // 600)
    font = _font(max(14, image.width // 60))
    for n, line in enumerate(result.lines, 1):
        draw.line([*line.quad, line.quad[0]], fill=(220, 30, 30), width=width)
        left, top, *_ = bounds(line.quad)
        label = f"[{labels[n - 1] if labels else n}]"
        box = draw.textbbox((0, 0), label, font=font)
        w, h = box[2] - box[0], box[3] - box[1]
        x, y = max(0, left - w - 4 * width), max(0, top)
        draw.rectangle([x, y, x + w + 2 * width, y + h + 3 * width], fill=(220, 30, 30))
        draw.text((x + width, y + width - box[1]), label, font=font, fill="white")
    return out
