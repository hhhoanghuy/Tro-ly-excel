"""Quét văn bản bằng camera và điền thành một dòng mục lục. Lớp ghép: dùng vea.catalog, vea.rules, vea.ocr, vea.excel.

Camera, OCR, quy tắc, mẫu mục lục vẫn độc lập với Excel/giao diện; chỉ `writer` biết Excel.
"""
from .profile import Profile, default_profile, from_catalog, list_profiles

__all__ = ["Profile", "default_profile", "from_catalog", "list_profiles"]
