"""Dạy bằng ví dụ: người dùng kéo khung quanh vùng chứa thông tin trên MỘT ảnh mẫu → máy lưu vùng đó thành trường tự thêm.

Vùng lưu theo tỉ lệ so với khung chứa toàn bộ chữ của trang (không theo khung camera), nên dùng được cho biểu mẫu có bố cục cố định
dù camera đặt lệch một chút. Không ghi ảnh ra file. Không dùng cho văn bản có bố cục thay đổi từng trang.
"""
from __future__ import annotations

from ..ocr.types import rect_quad
from ..rules.engine import Layout, _region, custom_spec, region_rect


def teach_region(image, user_rect: tuple[float, float, float, float], engine) -> tuple[list[float] | None, str, str]:
    """user_rect: (trái, trên, phải, dưới) theo tỉ lệ 0–1 của ảnh. Trả (vùng đã chuẩn hóa | None, chữ đọc được trong vùng, lý do nếu lỗi)."""
    l, t, r, b = user_rect
    if not (0 <= l < r <= 1 and 0 <= t < b <= 1) or (r - l) < 0.01 or (b - t) < 0.005:
        return None, "", "Khung quá nhỏ hoặc nằm ngoài ảnh."
    result = engine.read(image)
    if not result.lines:
        return None, "", "Không đọc được chữ nào trên ảnh mẫu (ảnh tối, mờ hoặc camera trống)."
    layout = Layout(result)
    quad = rect_quad(l * result.width, t * result.height, r * result.width, b * result.height)
    rect = region_rect(layout, quad)
    if rect is None:
        return None, "", "Không xác định được khung chữ của trang."
    spec = custom_spec({"id": "thu", "label": "thử", "kind": "region", "rect": _clamp(rect)})
    found = _region(spec, spec["rules"][0], layout, None)
    text = found.value if found else ""
    if not text:
        return None, "", "Trong khung không có chữ nào. Kéo lại khung cho trùm lên chữ cần lấy."
    return _clamp(rect), text, ""


def _clamp(rect: list[float]) -> list[float]:
    l, t, r, b = (min(1.0, max(0.0, v)) for v in rect)
    return [l, t, max(r, l + 0.001), max(b, t + 0.001)]
