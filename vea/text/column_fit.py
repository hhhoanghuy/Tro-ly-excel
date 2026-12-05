"""Chỉnh văn bản đọc chính tả cho khớp CỘT sẽ ghi, dựa trên dữ liệu đã có trong bảng (không dùng mô hình).

- Cột chỉ có vài giá trị ("Bản gốc", "Photo"): câu ngắn nghe gần đúng ("bọn gốc", "phô tô") → lấy giá trị sẵn có.
- Cột số 2 chữ số ("01", "02"): "một"/"không hai" → "01"/"02".
- Cột số, ký hiệu văn bản: bỏ chữ "số" đứng đầu nếu cột không ghi chữ đó.
- Viết tắt trong câu theo data/lexicon/viet_tat_trong_cau.csv (ủy ban nhân dân → UBND).
- Địa danh/tên riêng viết hoa theo cách đã viết trong bảng ("đồng anh" → "Đông Anh"); viết hoa chữ đầu.
Mọi thay đổi được liệt kê trong `notes` để người dùng thấy và kiểm.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz

from ..excel.textutil import canonical_tones, normalize
from .numbers import UNITS, has_structure, parse_cardinal

ABBREV_FILE = Path(__file__).resolve().parents[2] / "data" / "lexicon" / "viet_tat_trong_cau.csv"
CLOSED_MAX_DISTINCT, CLOSED_MIN_VALUES, SHORT_WORDS = 8, 5, 4
CLOSED_MIN_SCORE, CLOSED_MARGIN = 70.0, 8.0
_ZERO_MISHEARD = {"không", "ốc", "ông", "hông", "khôn"}        # các cách STT đã nghe chữ "không" trong câu rất ngắn
_DOCNO = re.compile(r"^\d+(/\d{4})?[/-][A-ZĐa-z]")


@dataclass
class Rules:
    """Quy chuẩn viết, người dùng bật/tắt trong ứng dụng."""
    capitalize_first: bool = True      # viết hoa chữ đầu
    abbreviate: bool = True            # viết tắt trong câu (UBND…)
    proper_names: bool = True          # địa danh, tên riêng viết hoa theo bảng
    column_values: bool = True         # cột ít giá trị: lấy giá trị sẵn có
    two_digit: bool = True             # cột số: 01, 02
    strip_so: bool = True              # cột số, ký hiệu: bỏ chữ "số"


def load_abbreviations(path: Path = ABBREV_FILE) -> dict[str, str]:
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("term") and r.get("abbreviation"):
                for form in [r["term"], *(r.get("aliases") or "").split("|")]:
                    if form.strip():
                        out[canonical_tones(form.strip()).lower()] = r["abbreviation"].strip()
    return out


def proper_phrases(cells: list[str]) -> list[str]:
    """Chuỗi ≥2 từ viết hoa chữ đầu liên tiếp đã có trong bảng (Thư Lâm, Đông Anh…)."""
    found: set[str] = set()
    for text in cells:
        for line in re.split(r"[\n,.;:()\-–]", str(text)):
            run: list[str] = []
            for w in line.split() + [""]:
                if len(w) > 1 and w[0].isupper() and w[1:].islower():
                    run.append(w)
                    continue
                if len(run) >= 2:
                    found.add(" ".join(run))
                run = []
    return sorted(found, key=lambda p: -len(p))


def _key(s: str) -> str:
    return normalize(s, tones=False).replace(" ", "")


def _closed_value(text: str, values: list[str]) -> str | None:
    distinct: dict[str, str] = {}
    for v in values:
        distinct.setdefault(_key(v), v)
    if len(values) < CLOSED_MIN_VALUES or len(distinct) > CLOSED_MAX_DISTINCT or any(len(v) > 20 for v in distinct.values()):
        return None
    if len(text.split()) > SHORT_WORDS:
        return None
    ranked = sorted(((fuzz.ratio(_key(text), k), v) for k, v in distinct.items()), reverse=True)
    if ranked and ranked[0][0] >= CLOSED_MIN_SCORE and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= CLOSED_MARGIN):
        return ranked[0][1]
    return None


def _two_digit(text: str, values: list[str]) -> str | None:
    if len(values) < CLOSED_MIN_VALUES or sum(bool(re.fullmatch(r"\d{2}", v)) for v in values) < 0.8 * len(values):
        return None
    words = canonical_tones(text).lower().split()
    if len(words) == 1 and words[0].isdigit():
        return words[0].zfill(2)
    if not words or len(words) > 3:
        return None
    if len(words) == 2 and words[0] in _ZERO_MISHEARD and words[1] in UNITS:
        return f"0{UNITS[words[1]]}"
    if all(w in UNITS or w in ("mười", "mươi") for w in words):
        n = parse_cardinal(words) if has_structure(words) or len(words) == 1 else None
        if n is not None and 0 <= n < 100:
            return f"{n:02d}"
    return None


def fit(text: str, column_values: list[str], table_cells: list[str], abbreviations: dict[str, str] | None = None,
        rules: Rules | None = None) -> tuple[str, list[str]]:
    """→ (văn bản để ghi, ghi chú các thay đổi)."""
    rules = rules or Rules()
    original = text.strip().rstrip(".").strip()
    values = [v.strip() for v in column_values if v and v.strip()]
    if not original or "@" in original:
        return original, []

    number = _two_digit(original, values) if rules.two_digit else None
    if number is not None:
        return number, ([f"cột số: “{original}” → {number}"] if number != original else [])
    closed = _closed_value(original, values) if rules.column_values else None
    if closed is not None:
        return closed, ([f"theo giá trị sẵn có trong cột: “{original}” → {closed}"] if closed != original else [])

    t, notes = canonical_tones(original), []
    docs = [v for v in values if _DOCNO.match(v)]
    if rules.strip_so and len(docs) >= CLOSED_MIN_VALUES and not any(v.lower().startswith("số ") for v in values):
        stripped = re.sub(r"^số\s+(?=\d)", "", t, flags=re.IGNORECASE)
        if stripped != t:
            t, notes = stripped, notes + ["bỏ chữ “số” theo cách ghi của cột"]

    table = (load_abbreviations() if abbreviations is None else abbreviations) if rules.abbreviate else {}
    for spoken, short in table.items():
        new = re.sub(rf"(?<!\w){re.escape(spoken)}(?!\w)", short, t, flags=re.IGNORECASE)
        if new != t:
            t, notes = new, notes + [f"viết tắt {short}"]

    words = t.split()
    short = len(words) <= 10                      # trích yếu dài là câu văn: không tự viết hoa theo bảng
    for phrase in (proper_phrases(table_cells) if rules.proper_names and short else []):
        n = len(phrase.split())
        target = normalize(phrase, tones=False)
        for i in range(len(words) - n + 1):
            if any(w.endswith((",", ";", ":", ".")) for w in words[i:i + n - 1]):
                continue
            window = " ".join(words[i:i + n])
            if window != phrase and normalize(window, tones=False) == target:
                tail = re.search(r"[,;:]*$", window).group()
                words[i:i + n] = (phrase + tail).split()
                notes.append(f"theo cách viết trong bảng: “{window}” → {phrase}")
    t = " ".join(words)

    if rules.capitalize_first and t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t, notes
