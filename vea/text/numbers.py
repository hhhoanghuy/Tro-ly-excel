"""Số đọc bằng chữ tiếng Việt → số; tên chữ cái đọc ("en vê", "bê") → chữ cái.

Tất cả hàm nhận từ đã chuẩn hóa: chữ thường, dấu thanh kiểu mới (xem textutil.canonical_tones).
"""
from __future__ import annotations

UNITS = {"không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5, "nhăm": 5,
         "sáu": 6, "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9}
SCALES = {"nghìn": 1_000, "ngàn": 1_000, "triệu": 1_000_000, "tỷ": 1_000_000_000, "tỉ": 1_000_000_000}
FILLERS = {"linh", "lẻ"}
STRUCT = {"mười", "mươi", "trăm"}
HALF = "rưỡi"
STRUCTURAL = STRUCT | set(SCALES) | FILLERS | {HALF}
NUMBER_WORDS = set(UNITS) | STRUCTURAL


def is_number_word(w: str) -> bool:
    return w in NUMBER_WORDS


def has_structure(words: list[str]) -> bool:
    """Có từ chỉ cấu trúc số (mươi/mười/trăm/nghìn/triệu/tỷ/linh/lẻ/rưỡi): đọc như số đếm, không phải dãy chữ số."""
    return any(w in STRUCTURAL for w in words)


def digit_string(words: list[str]) -> str | None:
    """['không','chín','một'] → '091'. None nếu có từ không phải chữ số."""
    if not words or any(w not in UNITS for w in words):
        return None
    return "".join(str(UNITS[w]) for w in words)


def parse_cardinal(words: list[str]) -> int | None:
    """'một trăm hai mươi lăm' → 125; 'hai nghìn không trăm hai mươi sáu' → 2026. None nếu không hợp lệ."""
    if not words:
        return None
    total = g = 0
    tmp: int | None = None
    last_scale = None
    prev = unit_after = ""
    for k, w in enumerate(words):
        if w in UNITS:
            if tmp is not None:
                # "hai lăm triệu", "ba mốt nghìn": hàng chục nói tắt (bỏ "mươi"); hai chữ số khác liền nhau thì không phải số đếm
                if prev in UNITS and tmp >= 2 and (w in ("lăm", "nhăm", "mốt", "tư")
                                                   or (w == "năm" and k + 1 < len(words) and words[k + 1] in SCALES)):
                    tmp = tmp * 10 + UNITS[w]
                    prev = w
                    continue
                return None
            tmp = UNITS[w]
            unit_after = prev
        elif w == "mười":
            if tmp is not None:
                return None
            g += 10
        elif w == "mươi":
            if tmp is None or tmp == 0:
                return None
            g += tmp * 10
            tmp = None
        elif w == "trăm":
            if tmp is None:
                return None
            g += tmp * 100
            tmp = None
        elif w in FILLERS:
            if tmp is not None:
                return None
        elif w in SCALES:
            val = g + (tmp or 0)
            if val == 0:
                return None
            total += val * SCALES[w]
            g, tmp, last_scale = 0, None, SCALES[w]
        elif w == HALF:
            if prev == "trăm" and g:
                g += 50
            elif last_scale and g == 0 and tmp is None:
                total += last_scale // 2
            else:
                return None
        else:
            return None
        prev = w
    if tmp is not None and words[-1] in UNITS and len(words) >= 2:
        # nói tắt hàng sau: "một trăm hai" = 120, "hai nghìn tư" = 2.400, "một triệu hai" = 1.200.000
        if unit_after == "trăm" and tmp < 10:
            return total + g + tmp * 10
        if unit_after in SCALES and tmp < 10:
            return total + g + tmp * SCALES[unit_after] // 10
    return total + g + (tmp or 0)


# ---- tên chữ cái ----
_SINGLE = {"bê": "B", "xê": "C", "đê": "D", "dê": "D", "ép": "F", "giê": "G", "gờ": "G", "hát": "H", "ca": "K", "lờ": "L",
           "en": "N", "pê": "P", "quy": "Q", "cu": "Q", "ét": "S", "tê": "T", "vê": "V", "ích": "X", "dét": "Z",
           "a": "A", "e": "E", "i": "I", "o": "O", "u": "U", "ý": "Y", "di": "J",
           # cách STT hay viết khác (quan sát trên đầu ra thật): hắt/hát, ka/ca, vi/vê
           "hắt": "H", "ka": "K", "vi": "V",
           # STT đôi khi trả chữ cái Latin đơn lẻ ("ô d hai"); luôn là loại mơ hồ nên chỉ nhận khi đứng sau "ô" + số, hoặc đủ 2 chữ + số
           **{ch: ch.upper() for ch in "bcdfghklmnpqrstvwxyz"}}
_MULTI = {("vê", "kép"): "W", ("i", "dài"): "Y", ("e", "lờ"): "L", ("em", "mờ"): "M", ("e", "rờ"): "R", ("e", "mờ"): "M"}
# Tên chữ cái trùng từ thông dụng: chỉ tính là chữ cái khi đứng cạnh chữ cái/chữ số khác
AMBIGUOUS_LETTERS = {"dê", "a", "e", "i", "o", "u", "ca", "di", "en", "ý", "cu", "quy", "vi", "ka", *"bcdfghklmnpqrstvwxyz"}


def letter_at(words: list[str], i: int) -> tuple[str, int] | None:
    """Tên chữ cái ở vị trí i → (chữ cái, số từ đã dùng)."""
    if i + 1 < len(words) and (words[i], words[i + 1]) in _MULTI:
        return _MULTI[(words[i], words[i + 1])], 2
    if words[i] in _SINGLE:
        return _SINGLE[words[i]], 1
    return None
