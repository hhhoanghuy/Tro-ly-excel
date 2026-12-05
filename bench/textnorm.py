"""Chuẩn hóa văn bản tiếng Việt để so sánh (WER/CER, thực thể).

Chỉ chuẩn hóa những khác biệt không phải lỗi nhận diện:
- Unicode NFC (dựng sẵn) – tránh lệch giữa tổ hợp và dựng sẵn.
- Vị trí dấu thanh kiểu cũ/mới: hoà→hòa, thuỷ→thủy, uỷ→ủy (chuẩn đích: kiểu cũ, phổ biến trong văn bản hành chính).
- Chữ thường, bỏ dấu câu, gộp khoảng trắng.
GIỮ NGUYÊN dấu thanh và chữ y/i (Sỹ ≠ Sĩ là lỗi tên riêng).
Chuẩn hóa số/ngày (mười lăm ↔ 15) KHÔNG làm ở đây – sẽ thiết kế ở B1 khi có đầu ra STT thực tế.
"""
from __future__ import annotations

import re
import unicodedata

_TONE_SHIFT = {
    # vần oa, oe, uy không có phụ âm cuối: dấu đặt ở nguyên âm đầu
    "oà": "òa", "oá": "óa", "oả": "ỏa", "oã": "õa", "oạ": "ọa",
    "oè": "òe", "oé": "óe", "oẻ": "ỏe", "oẽ": "õe", "oẹ": "ọe",
    "uỳ": "ùy", "uý": "úy", "uỷ": "ủy", "uỹ": "ũy", "uỵ": "ụy",
}
_TONE_RE = re.compile("(?<!q)(" + "|".join(_TONE_SHIFT) + r")(?![a-zà-ỹđ])", re.IGNORECASE)
_PUNCT_RE = re.compile(r"[^\w\s@%]", re.UNICODE)


def _shift(m: re.Match) -> str:
    s = m.group(1)
    out = _TONE_SHIFT[s.lower()]
    return out.upper() if s.isupper() else (out[0].upper() + out[1:] if s[0].isupper() else out)


def canonical_tones(text: str) -> str:
    return _TONE_RE.sub(_shift, unicodedata.normalize("NFC", text))


def normalize(text: str) -> str:
    t = canonical_tones(text).lower()
    t = _PUNCT_RE.sub(" ", t)
    return " ".join(t.split())


def compact(text: str) -> str:
    """Dạng so khớp thực thể: bỏ khoảng trắng và dấu câu (0912 345 678 == 0912345678; 30/6 == 30/6)."""
    t = canonical_tones(text).lower()
    return re.sub(r"[\s\.\-–/,:]", "", t)
