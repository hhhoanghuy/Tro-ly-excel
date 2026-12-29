"""Mẫu mục lục cấu hình được: cột, kiểu, cách điền; học từ Excel mẫu; dựng dòng mới; soát lỗi.

Độc lập với Excel, giao diện, giọng nói, AI (chỉ dùng vea.rules.text cho chuẩn hóa chữ).
"""
from .entry import Cell, Issue, RowDraft, build_row, check_rows, next_serial
from .learn import find_header, learn_schema
from .schema import Column, Schema

__all__ = ["Cell", "Column", "Issue", "RowDraft", "Schema", "build_row", "check_rows", "find_header", "learn_schema", "next_serial"]
