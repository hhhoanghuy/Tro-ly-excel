"""So khớp và viết lại chữ cho bộ quy tắc."""
from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz


def squash(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def key(text: str) -> str:
    """Khóa so khớp: chữ thường, bỏ dấu, chỉ giữ chữ và số."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c)).replace("đ", "d")
    return " ".join(re.findall(r"[a-z0-9]+", plain))


def starts_like(text: str, phrase: str, threshold: float = 85.0) -> bool:
    """Dòng bắt đầu bằng cụm từ, chịu được sai dấu và một hai chữ OCR sai."""
    k, p = key(text), key(phrase)
    if not p or not k:
        return False
    head = k[:len(p)]
    if len(p) <= 4:
        return head == p and (len(k) == len(p) or k[len(p)] == " ")
    return fuzz.ratio(head, p) >= threshold


def contains_like(text: str, phrase: str, threshold: float = 85.0) -> bool:
    k, p = key(text), key(phrase)
    return bool(p) and len(k) >= 0.8 * len(p) and fuzz.partial_ratio(p, k) >= threshold


def abbreviate(text: str, table: dict[str, str]) -> str:
    for long, short in table.items():
        text = re.sub(rf"(?<!\w){re.escape(long)}(?!\w)", short, text, flags=re.IGNORECASE)
    return text


_LOWER_WORDS = {"và", "của", "về", "cho", "tại", "các"}


def name_case(text: str, keep: set[str]) -> str:
    """CHỮ IN HOA → Viết Hoa Từng Chữ, giữ nguyên từ viết tắt trong `keep`. Chỉ là phỏng đoán: nơi gọi phải đánh dấu cần xem."""
    words = []
    for i, word in enumerate(text.split()):
        if word in keep:
            words.append(word)
        elif i and word.lower() in _LOWER_WORDS:
            words.append(word.lower())
        else:
            words.append(word.lower()[:1].upper() + word.lower()[1:])
    return " ".join(words)
