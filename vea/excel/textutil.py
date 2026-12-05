"""Tiện ích văn bản/địa chỉ thuần Python (không cần Excel)."""
from __future__ import annotations

import datetime as _dt
import re
import unicodedata

_PUNCT = re.compile(r"[^\w\s@%]", re.UNICODE)

# Vần oa/oe/uy không có phụ âm cuối: kiểu cũ đặt dấu ở nguyên âm sau (hoà, thuỷ), kiểu mới ở nguyên âm trước (hòa, thủy).
# Chuẩn hóa về kiểu mới để "Hoà Bình" (trong Excel) khớp "hòa bình" (STT).
_TONE_SHIFT = {
    "oà": "òa", "oá": "óa", "oả": "ỏa", "oã": "õa", "oạ": "ọa",
    "oè": "òe", "oé": "óe", "oẻ": "ỏe", "oẽ": "õe", "oẹ": "ọe",
    "uỳ": "ùy", "uý": "úy", "uỷ": "ủy", "uỹ": "ũy", "uỵ": "ụy",
}
_TONE_RE = re.compile("(?<!q)(" + "|".join(_TONE_SHIFT) + r")(?![a-zà-ỹđ])", re.IGNORECASE)


def _shift(m: re.Match) -> str:
    s = m.group(1)
    out = _TONE_SHIFT[s.lower()]
    return out.upper() if s.isupper() else (out[0].upper() + out[1:] if s[0].isupper() else out)


def canonical_tones(s: str) -> str:
    return _TONE_RE.sub(_shift, unicodedata.normalize("NFC", s))


def strip_tones(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if not unicodedata.combining(c))


def normalize(s: str, tones: bool = True) -> str:
    """Chữ thường, NFC, bỏ dấu câu, gộp khoảng trắng. tones=False: bỏ cả dấu thanh."""
    t = canonical_tones(str(s)).lower().replace("_", " ")     # tên file: bao_cao_thang → "bao cao thang"
    t = _PUNCT.sub(" ", t)
    t = " ".join(t.split())
    return strip_tones(t) if not tones else t


def to_text(v) -> str:
    """Giá trị ô Excel → chuỗi hiển thị ổn định."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
    if isinstance(v, _dt.datetime):
        return v.strftime("%d/%m/%Y") if (v.hour, v.minute, v.second) == (0, 0, 0) else v.strftime("%d/%m/%Y %H:%M")
    if isinstance(v, _dt.date):
        return v.strftime("%d/%m/%Y")
    return str(v).strip()


def col_letters(n: int) -> str:
    """1 → A, 27 → AA."""
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def col_number(letters: str) -> int:
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n


_ADDR = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d{1,7})$")


def parse_cell(addr: str) -> tuple[int, int]:
    """'B12' → (row=12, col=2). Chấp nhận $B$12."""
    m = _ADDR.match(addr.strip())
    if not m:
        raise ValueError(f"Địa chỉ ô không hợp lệ: {addr!r}")
    return int(m.group(2)), col_number(m.group(1))


def cell_address(row: int, col: int) -> str:
    return f"{col_letters(col)}{row}"


_LOOKS_NUMERIC = re.compile(r"^[\s+\-]?[\d.,]+\s*%?$")
_LOOKS_DATE = re.compile(r"^\d{1,4}\s*[/\-.]\s*\d{1,2}(\s*[/\-.]\s*\d{1,4})?$")
_LOOKS_TIME = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")


def excel_would_reinterpret(text: str) -> bool:
    """Nếu gõ chuỗi này vào ô định dạng General, Excel có biến nó thành số/ngày/giờ/công thức không?

    Đây là lý do phải ghi kiểu 'text' bằng định dạng '@': số điện thoại 0912…, mã số thuế, '05/03/1978'
    (Excel locale en-US hiểu thành ngày 3 tháng 5), '1-2', '=SUM(1)'.
    """
    t = text.strip()
    if not t:
        return False
    if t[0] in "=+-@":
        return True
    return bool(_LOOKS_NUMERIC.match(t) or _LOOKS_DATE.match(t) or _LOOKS_TIME.match(t) or t.upper() in ("TRUE", "FALSE"))
