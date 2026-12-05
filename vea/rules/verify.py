"""Đọc LẠI riêng dòng chứa số ký hiệu / ngày (cắt, phóng to) và chỉ tin khi hai lần đọc khớp nhau.

Hai lần đọc khác nhau → để trống, đưa cả hai cho người dùng chọn. Đọc lại không ra → giữ giá trị nhưng “cần xem”.
Hai lần đọc dùng cùng một bộ OCR nên vẫn có thể cùng sai: khớp nhau KHÔNG phải là bảo đảm đúng.
"""
from __future__ import annotations

from typing import Callable

from PIL import Image

from ..ocr.types import OcrLine, OcrResult, bounds, rect_quad
from .engine import MISSING, REVIEW, Extraction, FieldValue, Layout, RuleSet, _RUN

SCALE = 2.0


def _crop(image: Image.Image, value: FieldValue) -> Image.Image:
    left, top, right, bottom = bounds(value.quad)
    pad = 0.35 * (bottom - top)
    part = image.convert("L").crop((max(0, int(left - 2 * pad)), max(0, int(top - pad)),
                                     min(image.width, int(right + 2 * pad)), min(image.height, int(bottom + pad))))
    return part.resize((max(1, round(part.width * SCALE)), max(1, round(part.height * SCALE))), Image.LANCZOS)


def _parse(spec: dict, rule: dict, text: str, ruleset: RuleSet) -> str:
    quad = rect_quad(0, 0, 1, 1)
    layout = Layout(OcrResult([], 1, 1, "lại"))
    layout.zones = {rule.get("zone", "all"): [OcrLine(text, quad, 1.0)]}
    found = _RUN[rule["method"]](spec, rule, layout, ruleset)
    return found.value if found else ""


def verify(image: Image.Image, extraction: Extraction, ruleset: RuleSet, read_line: Callable[[Image.Image], str]) -> Extraction:
    """`image` PHẢI là đúng khung đã đọc ra `extraction`. Sửa tại chỗ và trả lại nó."""
    for spec in ruleset.data["fields"]:
        if not spec.get("verify"):
            continue
        value = extraction.fields[spec["id"]]
        if value.status == MISSING or value.quad is None:
            continue
        text = read_line(_crop(image, value))
        again = next((v for v in (_parse(spec, rule, text, ruleset) for rule in spec["rules"]) if v), "")
        if not again:
            value.status = REVIEW
            value.reasons.append("đọc lại lần hai không ra")
        elif again.casefold() != value.value.casefold():
            value.alternatives = sorted({value.value, again, *value.alternatives})
            value.value, value.status = "", MISSING
            value.reasons = ["hai lần đọc khác nhau, không tự chọn"]
    return extraction
