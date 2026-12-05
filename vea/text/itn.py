"""ITN – chuyển LỜI NÓI sang CHỮ VIẾT (D-013) bằng luật, không dùng mô hình.

"mười lăm tháng mười hai năm hai nghìn không trăm hai mươi sáu" → "15/12/2026"
"ba triệu hai trăm năm mươi nghìn đồng" → "3.250.000 đồng"      "en vê không một hai năm" → "NV0125"
"công văn số một trăm hai mươi lăm ủy ban nhân dân văn phòng" → "công văn số 125/UBND-VP" (dùng từ điển văn thư)

Nguyên tắc: chỉ đổi khi chắc; từ mơ hồ ("một", "không", "năm", "a") giữ nguyên nếu không có ngữ cảnh. Mọi chỗ đã đổi
được trả về trong `spans` để giao diện tô sáng và cho người dùng hoàn lại về nguyên văn trước khi ghi vào Excel.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..excel.textutil import canonical_tones, strip_tones
from .lexicon import Lexicon
from .numbers import (UNITS, digit_string, has_structure, is_number_word, letter_at, parse_cardinal, AMBIGUOUS_LETTERS)

_TOK = re.compile(r"^([\"'(\[]*)(.*?)([.,;:!?)\]\"']*)$")
TRIG_PREV = {"số", "tầng", "ngày", "tháng", "lớp", "ô", "dòng", "cột", "mã", "điều", "khoản", "mục", "lần", "đợt", "nhà", "ngõ", "ngách"}
TRIG_NEXT = {"giờ", "phút", "giây", "đồng", "vnd", "vnđ", "đ", "tuổi", "kg", "km", "cm", "mét", "%", "tháng", "ngày", "tầng", "bộ"}
KEEP_AFTER = {"thứ", "quý"}                  # "thứ hai", "quý ba": giữ nguyên chữ
STOP_FOR_EMAIL = {"là", "email", "mail", "tại", "gửi", "đến", "về", "địa", "chỉ", "qua"}
TLDS = {"com", "net", "org", "vn", "edu", "gov", "info"}


@dataclass
class Tok:
    lead: str
    core: str
    tail: str
    key: str                                  # dạng so khớp: chữ thường, dấu thanh chuẩn

    @classmethod
    def parse(cls, raw: str) -> "Tok":
        m = _TOK.match(raw)
        lead, core, tail = (m.group(1), m.group(2), m.group(3)) if m else ("", raw, "")
        return cls(lead, core, tail, canonical_tones(core).lower())

    def text(self) -> str:
        return f"{self.lead}{self.core}{self.tail}"


@dataclass
class Span:
    original: str
    written: str
    kind: str                                 # date | number | money | percent | digits | phone | code | email | docno | time


@dataclass
class ItnResult:
    text: str
    spans: list[Span] = field(default_factory=list)

    @property
    def whole_value(self) -> Span | None:
        """Nếu cả câu chỉ là MỘT giá trị (ví dụ chỉ đọc một ngày/một số điện thoại) thì trả về giá trị đó."""
        if len(self.spans) == 1 and self.spans[0].written == self.text.strip(" .,;:!?"):
            return self.spans[0]
        return None


def group_thousands(n: int) -> str:
    return f"{n:,}".replace(",", ".")


class Itn:
    def __init__(self, lexicon: Lexicon | None = None, extra_trig_next: set[str] | None = None,
                 cell_ref_after: set[str] | None = None, extra_trig_prev: set[str] | None = None):
        """extra_trig_next: từ đứng SAU khiến số đơn lẻ được đổi ("ba dòng" → "3 dòng"); dùng cho chế độ lệnh.
        cell_ref_after: từ đứng TRƯỚC cho phép chữ cái mơ hồ + số thành địa chỉ ô ("ô a năm" → "A5")."""
        self.lex = lexicon if lexicon is not None else Lexicon.load()
        self._max_phrase = 6
        self.trig_next = TRIG_NEXT | (extra_trig_next or set())
        self.trig_prev = TRIG_PREV | (extra_trig_prev or set())
        self.cell_ref_after = cell_ref_after or set()

    # ------------------------------------------------------------------ API
    def __call__(self, text: str) -> ItnResult:
        raw = [Tok.parse(t) for t in text.split()]
        toks: list[Tok] = []
        for t in raw:                         # gộp "phần trăm" → "%"
            if t.key == "trăm" and toks and toks[-1].key == "phần" and not toks[-1].tail:
                toks[-1] = Tok(toks[-1].lead, "%", t.tail, "%")
            else:
                toks.append(t)
        out: list[str] = []
        out_keys: list[str] = []
        spans: list[Span] = []
        i = 0
        while i < len(toks):
            for rule in (self._email, self._docno, self._code, self._date, self._number):
                r = rule(toks, i, out, out_keys)
                if r:
                    text_out, n_used, kind, pop = r
                    for _ in range(pop):
                        out.pop(); out_keys.pop()
                    first, last = toks[i], toks[i + n_used - 1]
                    original = " ".join(t.core for t in toks[i:i + n_used])
                    written = f"{first.lead}{text_out}{last.tail}"
                    out.append(written); out_keys.append(canonical_tones(text_out).lower())
                    spans.append(Span(original, text_out, kind))
                    i += n_used
                    break
            else:
                out.append(toks[i].text()); out_keys.append(toks[i].key)
                i += 1
        return ItnResult(" ".join(out), spans)

    # ------------------------------------------------------------------ tiện ích
    @staticmethod
    def _numeric(toks: list[Tok], j: int) -> bool:
        """Từ này có thật là số ở vị trí này không? "tư, linh, lẻ, lăm, nhăm, mốt" cũng là từ thường (đầu tư, chị Linh, nhỏ lẻ)."""
        k = toks[j].key
        if not is_number_word(k):
            return False
        prev = toks[j - 1].key if j > 0 and not toks[j - 1].tail.startswith(".") else ""
        nxt = toks[j + 1].key if j + 1 < len(toks) else ""
        if k in ("linh", "lẻ"):                          # "một trăm linh năm"
            return prev == "trăm" and nxt in UNITS
        big = prev in ("trăm", "nghìn", "ngàn", "triệu", "tỷ", "tỉ")
        if k in ("lăm", "nhăm", "mốt"):                  # "hai mươi lăm", "hai nhăm", "hai trăm mốt" (không phải "một mốt")
            return (prev in UNITS and UNITS[prev] >= 2) or prev in ("mươi", "mười") or (k == "mốt" and big)
        if k == "tư":
            if nxt in ("vấn", "pháp", "liệu", "nhân", "cách", "tưởng", "duy", "thế"):
                return False
            if nxt in ("", "xuống", "lên"):            # vị trí trong lệnh: "đến dòng tư", "xuống tư", "ô D tư"
                if prev in ("dòng", "ô", "quả", "tự", "xuống", "lên") or (j > 1 and toks[j - 2].key == "ô"):
                    return True
            return big or prev in UNITS or prev in ("mươi", "mười", "mùng", "mồng", "tháng", "số", "linh", "lẻ")
        return True

    @staticmethod
    def _is_year_word(toks: list[Tok], i: int, j: int) -> bool:
        """"năm" ở vị trí j là đơn vị thời gian ("ba năm", "hai mươi năm") chứ không phải chữ số 5 (5 sau hàng chục đọc "lăm")."""
        if j == i or toks[j].key != "năm" or toks[j - 1].tail:
            return False
        before = toks[i - 1].key if i > 0 else ""
        if before in ("số", "dòng", "ngày", "mùng", "mồng", "năm", "xuống", "lên", "tự", "quả"):   # vị trí trong lệnh
            return False
        if before and letter_at([before], 0) and (before not in AMBIGUOUS_LETTERS or (i > 1 and toks[i - 2].key == "ô")):
            return False                                  # địa chỉ ô: "ô bê hai năm" = B25
        words = [t.key for t in toks[i:j]]
        if "nghìn" in words or "ngàn" in words:           # năm 2025 đọc "... hai mươi năm"
            return False
        nxt = toks[j + 1].key if j + 1 < len(toks) else ""
        if nxt in ("mươi", "trăm", "nghìn", "ngàn", "triệu", "tỷ", "tỉ", "%", "phẩy", "đồng", "giờ"):
            return False
        if words[-1] in ("mười", "mươi", "trăm"):
            return True
        if len(words) != 1 or words[0] not in ("một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"):
            return False
        # còn từ hai chữ số nữa phía sau: đang đọc dãy số ("hai năm sáu bảy")
        return not (j + 2 < len(toks) and is_number_word(toks[j + 1].key) and is_number_word(toks[j + 2].key))

    @staticmethod
    def _numspan(toks: list[Tok], i: int, allow_comma_digits: bool = True) -> int:
        """Số token liên tiếp là từ chỉ số bắt đầu từ i (cho phép dấu phẩy giữa các chữ số: 'không chín một hai, ba bốn')."""
        if 0 < i < len(toks) and toks[i].key == "năm" and not any(t.key in ("nghìn", "ngàn") for t in toks[i + 1:i + 4]):
            k = i                                          # "ba năm một lần": chữ "năm" này cũng không mở đầu một số mới
            while k > 0 and not toks[k - 1].tail and is_number_word(toks[k - 1].key):
                k -= 1
            if k < i and Itn._is_year_word(toks, k, i):
                return 0
        j = i
        while j < len(toks) and Itn._numeric(toks, j) and not Itn._is_year_word(toks, i, j):
            if toks[j].tail == "," and allow_comma_digits:
                if j + 1 < len(toks) and toks[j].key in UNITS and toks[j + 1].key in UNITS:
                    j += 1
                    continue
                return j + 1 - i
            if toks[j].tail:
                return j + 1 - i
            j += 1
        return j - i

    @staticmethod
    def _keys(toks: list[Tok], i: int, n: int) -> list[str]:
        return [t.key for t in toks[i:i + n]]

    def _value_text(self, words: list[str], year: bool = False) -> tuple[str, int | None, str] | None:
        """Từ chỉ số → (chữ viết, giá trị nếu là số đếm, kiểu: 'number'|'digits')."""
        if has_structure(words):
            lead_zero = ""
            if words[0] == "không" and len(words) > 1:
                lead_zero, words = "0", words[1:]
            v = parse_cardinal(words)
            if v is None:
                return None
            s = str(v) if (year or lead_zero or v < 1000) else group_thousands(v)
            return lead_zero + s, v, "number"
        d = digit_string(words)
        return (d, int(d), "digits") if d else None

    # ------------------------------------------------------------------ số điện thoại, số đếm, tiền, %
    def _number(self, toks, i, out, out_keys):
        n = self._numspan(toks, i)
        if n == 0:
            return None
        words = self._keys(toks, i, n)
        prev = out_keys[-1] if out_keys else ""
        used = n
        if prev in KEEP_AFTER and "thứ" not in self.trig_prev:
            return None
        # "năm" đứng đầu: từ "năm" (year) hay chữ số 5?
        year_prefix = False
        if words[0] == "năm" and n > 1:
            rest = self._value_text(words[1:], year=True)
            if rest and rest[1] is not None and (rest[1] >= 1000 or (rest[2] == "digits" and len(words) == 5)):
                return f"năm {rest[0]}", used, "number", 0      # giữ chữ "năm", đổi phần còn lại
        # thập phân: "<số> phẩy <chữ số>"
        dec = None
        if i + n < len(toks) and toks[i + n].key == "phẩy":
            m = self._numspan(toks, i + n + 1)
            frac = digit_string(self._keys(toks, i + n + 1, m)) if m else None
            if frac:
                dec = frac
                used = n + 1 + m
        val = self._value_text(words)
        if val is None:
            return None
        text, num, kind = val
        if dec is not None:
            text, kind = f"{text},{dec}", "number"
        nxt = toks[i + used].key if i + used < len(toks) else ""
        # từ đơn lẻ mơ hồ: chỉ đổi khi có ngữ cảnh số
        single = n == 1 and dec is None
        if single and words[0] in ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín", "mười", "tư", "lăm", "mốt"):
            if not (prev in self.trig_prev or nxt in self.trig_next):
                return None
        if words == ["không"] and dec is None:
            return None
        if nxt == "%":
            return f"{text}%", used + 1, "percent", 0
        if nxt in ("đồng", "vnd", "vnđ", "đ") and num is not None and kind == "number":
            return text, used, "money", 0
        if kind == "digits":
            return text, used, ("phone" if len(text) >= 9 and text.startswith("0") else "digits"), 0
        return text, used, "number", 0

    # ------------------------------------------------------------------ ngày tháng
    def _date(self, toks, i, out, out_keys):
        k = toks[i].key
        j = i
        if k in ("mùng", "mồng"):
            j += 1
            pad = True
        elif k == "ngày":
            return self._date_after_ngay(toks, i)
        else:
            pad = False
        if j >= len(toks):
            return None
        return self._date_core(toks, i, j, "", pad)

    def _date_after_ngay(self, toks, i):
        j = i + 1
        pad = False
        if j < len(toks) and toks[j].key in ("mùng", "mồng"):
            j += 1
            pad = True
        r = self._date_core(toks, i, j, "ngày ", pad)
        return r

    def _date_core(self, toks, start, j, prefix, pad):
        n = self._numspan(toks, j)
        if n == 0:
            return None
        day = self._small(toks, j, n, 1, 31)
        if day is None:
            return None
        k = j + n
        if k < len(toks) and toks[k].key == "tháng":
            # STT hay rớt một chữ "năm": "tháng năm hai nghìn…" khi đã có ngày chỉ có nghĩa là tháng 5, rồi tới năm
            if k + 2 < len(toks) and toks[k + 1].key == "năm" and toks[k + 2].key != "năm":
                ny = self._numspan(toks, k + 2)
                words = self._keys(toks, k + 2, ny)
                y = parse_cardinal(words) if "nghìn" in words or "ngàn" in words else None
                if y and 1000 <= y <= 2999:
                    return f"{prefix}{day:02d}/05/{y}", k + 2 + ny - start, "date", 0
            mn = self._month(toks, k + 1)
            if mn:
                month, used_m = mn
                e = k + 1 + used_m
                if e < len(toks) and toks[e].key == "năm":
                    ny = self._numspan(toks, e + 1)
                    y = self._value_text(self._keys(toks, e + 1, ny), year=True) if ny else None
                    if y and y[1] is not None and 1000 <= y[1] <= 2999:
                        return f"{prefix}{day:02d}/{month:02d}/{y[1]}", e + 1 + ny - start, "date", 0
                return f"{prefix}{day} tháng {month}", e - start, "date", 0
        if prefix:
            return f"{prefix}{day:02d}" if pad else f"{prefix}{day}", j + n - start, "number", 0
        return None

    def _small(self, toks, i, n, lo, hi):
        words = self._keys(toks, i, n)
        v = parse_cardinal(words) if has_structure(words) else (int(digit_string(words)) if digit_string(words) else None)
        return v if v is not None and lo <= v <= hi else None

    def _month(self, toks, i):
        """Tháng 1–12 bắt đầu từ i; chọn cách tách dài nhất mà phần còn lại không làm sai nghĩa."""
        avail = self._numspan(toks, i)
        for n in (min(avail, 3), 2, 1):
            if n < 1 or n > avail:
                continue
            v = self._small(toks, i, n, 1, 12)
            if v is None:
                continue
            nxt = toks[i + n].key if i + n < len(toks) else ""
            if n == avail or nxt == "năm" or not is_number_word(nxt):
                return v, n
        return None

    # ------------------------------------------------------------------ mã: chữ cái + chữ số
    def _code(self, toks, i, out, out_keys):
        keys = [t.key for t in toks]
        letters, j = [], i
        while j < len(keys):
            lt = letter_at(keys, j)
            if not lt:
                break
            letters.append((lt[0], keys[j]))
            j += lt[1]
            if toks[j - 1].tail:              # dấu phẩy sau chữ cái cuối: hết nhóm chữ cái
                break
        if not letters:
            return None
        # số theo sau: các nhóm chữ số ngăn bởi dấu phẩy
        groups, k = [], j
        while k < len(keys):
            n = self._numspan(toks, k, allow_comma_digits=False)
            if n == 0:
                break
            val = self._value_text(keys[k:k + n])
            if not val or (val[2] == "number" and False):
                break
            groups.append(val[0].replace(".", ""))
            k += n
            if not toks[k - 1].tail.startswith(","):
                break
        only_ambiguous = all(key in AMBIGUOUS_LETTERS for _, key in letters)
        prev = out_keys[-1] if out_keys else ""
        if len(letters) >= 2 and not (only_ambiguous and not groups):
            pass
        elif len(letters) == 1 and groups and (letters[0][1] not in AMBIGUOUS_LETTERS or prev in self.cell_ref_after):
            pass
        else:
            return None
        if letters[0][1] in ("a",) and k < len(keys) and keys[j:j + 1] == ["còng"]:
            return None                      # "a còng" = @, để luật email xử lý
        text = "".join(l for l, _ in letters) + ("-".join(groups) if len(groups) > 1 else (groups[0] if groups else ""))
        if len(groups) > 1:
            text = "".join(l for l, _ in letters) + "-" + "-".join(groups)
        return text, k - i, "code", 0

    # ------------------------------------------------------------------ số hiệu văn bản: "số 125, ủy ban nhân dân, văn phòng" → 125/UBND-VP
    def _docno(self, toks, i, out, out_keys):
        if toks[i].key != "số":
            return None
        n = self._numspan(toks, i + 1, allow_comma_digits=False)
        if n == 0:
            return None
        val = self._value_text(self._keys(toks, i + 1, n))
        if not val:
            return None
        num = val[0].replace(".", "")
        j = i + 1 + n
        abbrs: list[str] = []
        year = None
        while j < len(toks):
            if toks[j].key == "năm":
                ny = self._numspan(toks, j + 1)
                y = self._value_text(self._keys(toks, j + 1, ny), year=True) if ny else None
                if y and y[1] and 1000 <= y[1] <= 2999 and year is None:
                    year, j = str(y[1]), j + 1 + ny
                    continue
                break
            hit = None
            for m in range(min(self._max_phrase, len(toks) - j), 0, -1):
                phrase = " ".join(t.core for t in toks[j:j + m])
                ab = self.lex.abbreviation(phrase)
                if ab:
                    hit = (ab, m)
                    break
            if not hit:
                break
            abbrs.append(hit[0])
            j += hit[1]
        if not abbrs:
            return None
        # "số 06 dự án đường liên thôn" không phải ký hiệu: một chữ viết tắt rồi câu còn tiếp thì giữ nguyên
        if len(abbrs) == 1 and year is None and j < len(toks) and not toks[j - 1].tail:
            return None
        parts = [num] + ([year] if year else []) + ["-".join(abbrs)]
        return "số " + "/".join(parts), j - i, "docno", 0

    # ------------------------------------------------------------------ email: "văn thư a còng cơ quan chấm vê en"
    def _email(self, toks, i, out, out_keys):
        if not (toks[i].key == "a" and i + 1 < len(toks) and toks[i + 1].key == "còng"):
            return None
        back = 0
        while back < 3 and back < len(out) and out_keys[-1 - back] not in STOP_FOR_EMAIL and not out[-1 - back].endswith((",", ".")):
            back += 1
        if back == 0:
            return None
        local = "".join(strip_tones(k) for k in out_keys[-back:])
        j = i + 2
        domain: list[str] = []
        cur = ""
        keys = [t.key for t in toks]
        while j < len(toks):
            k = keys[j]
            if k == "chấm":
                domain.append(cur); cur = ""
            else:
                lt = letter_at(keys, j) if k not in TLDS and len(k) <= 3 and k not in ("cơ",) else None
                if lt and domain:             # sau dấu chấm đầu tiên: "vê en" → "vn"
                    cur += lt[0].lower(); j += lt[1] - 1
                else:
                    cur += strip_tones(k)
            if toks[j].tail and toks[j].tail[0] in ".,;" :
                j += 1
                break
            j += 1
        domain.append(cur)
        domain = [d for d in domain if d]
        if len(domain) < 2:
            return None
        return f"{local}@{'.'.join(domain)}", j - i, "email", back
