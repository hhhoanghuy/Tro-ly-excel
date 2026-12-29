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


_GENERIC = set("ban nhân dân huyện xã phường quận thị trấn thành phố tỉnh công ty đấu giá hợp danh cổ phần trách nhiệm hữu hạn "
               "trung tâm phát triển quỹ đất quản lý dự án đầu tư xây dựng sở phòng văn tài nguyên môi trường và của ủy uỷ".split())


def sentence_case(text: str, keep: set[str]) -> str:
    """Kiểu “Ủy ban nhân dân huyện Đông Anh”: từ chung viết thường, tên riêng viết hoa. Chỉ là phỏng đoán."""
    words = []
    for i, word in enumerate(text.split()):
        low = word.lower()
        if word in keep:
            words.append(word)
        elif i == 0:
            words.append(low[:1].upper() + low[1:])
        elif low in _GENERIC:
            words.append(low)
        else:
            words.append(low[:1].upper() + low[1:])
    return " ".join(words)


def expand(text: str, table: dict[str, str]) -> str:
    """Viết tắt → viết đủ (UBND → ủy ban nhân dân), để so khớp không phụ thuộc cách viết."""
    for long, short in table.items():
        text = re.sub(rf"(?<!\w){re.escape(short)}(?!\w)", long, text)
    return text.replace("uỷ", "ủy").replace("Uỷ", "Ủy").replace("UỶ", "ỦY")


def style_from_known(values: list[str]) -> dict:
    """Cách viết tên cơ quan trong bảng của người dùng: {"abbreviate": bool, "case": "title"|"sentence"}."""
    if not values:
        return {}
    full = sum(bool(re.search(r"ủy ban nhân dân|uỷ ban nhân dân", v, re.I)) for v in values)
    short = sum(bool(re.search(r"\bUBND\b", v)) for v in values)
    lower = sum(bool(re.search(r"\b(huyện|thành phố|tỉnh|xã|phường|quận)\b", v)) for v in values)
    upper = sum(bool(re.search(r"\b(Huyện|Thành phố|Tỉnh|Xã|Phường|Quận)\b", v)) for v in values)
    style: dict = {}
    if full or short:
        style["abbreviate"] = short >= full
    if lower or upper:
        style["case"] = "sentence" if lower > upper else "title"
    return style


def known_types(values: list[str], minimum: int = 2) -> list[str]:
    """Dòng đầu của trích yếu (loại tài liệu) xuất hiện ít nhất `minimum` lần trong bảng, ngắn gọn."""
    from collections import Counter
    firsts = Counter(squash(v.split("\n")[0]).strip(" .:") for v in values if v.strip())
    return [t for t, n in firsts.items() if n >= minimum and 1 <= len(t.split()) <= 8]
