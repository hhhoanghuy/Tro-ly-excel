"""Rút trường từ kết quả OCR theo quy tắc cấu hình được. Không dùng mô hình, không đoán.

Chỉ phụ thuộc vea.ocr (kiểu dữ liệu); KHÔNG import vea.excel, vea.ui, vea.speech, vea.ai (có test kiến trúc).
"""
from .consensus import combine
from .engine import Extraction, FieldValue, RuleSet, extract, load_rules

__all__ = ["Extraction", "FieldValue", "RuleSet", "combine", "extract", "load_rules"]
