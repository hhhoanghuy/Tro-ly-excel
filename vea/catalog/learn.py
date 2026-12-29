"""Học mẫu mục lục từ một bảng đã có (hàng tiêu đề + các dòng dữ liệu). Hàm thuần: không đọc Excel ở đây (xem xlsxio.py).

Kết quả chỉ là ĐỀ XUẤT để người dùng xem và sửa trước khi dùng.
"""
from __future__ import annotations

import re
from collections import Counter

from ..rules.text import key, style_from_known
from .schema import Column, Schema, slug

_SERIAL_HEADERS = {"stt", "tt", "so thu tu", "so tt"}
_DATE = re.compile(r"^\s*(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{4})\s*$")


def clean_header(text: object) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def find_header(grid: list[list[str]], limit: int = 20) -> int | None:
    """Chỉ số dòng tiêu đề trong `limit` dòng đầu: ≥ 3 ô có chữ, ≥ 80% không phải số; ưu tiên dòng có “STT”."""
    candidates = []
    for i, row in enumerate(grid[:limit]):
        cells = [clean_header(c) for c in row if clean_header(c)]
        if len(cells) >= 3 and sum(not re.fullmatch(r"[\d.,/ -]+", c) for c in cells) >= 0.8 * len(cells):
            candidates.append(i)
    for i in candidates:
        if any(key(clean_header(c)) in _SERIAL_HEADERS for c in grid[i]):
            return i
    return candidates[0] if candidates else None


def _is_section(row: list[str]) -> bool:
    """Dòng tiêu đề mục (chỉ một hai ô có chữ, không số lượng/ghi chú): không tính vào thống kê."""
    return sum(bool(c.strip()) for c in row) <= 2 and not (row[-1].strip() if row else "")


def _is_date(value: str) -> bool:
    m = _DATE.match(value)
    return bool(m) and 1 <= int(m.group(1)) <= 31 and 1 <= int(m.group(2)) <= 12


def learn_schema(headers: list[str], rows: list[list[str]], library: list[dict], name: str = "Mẫu học từ mục lục") -> tuple[Schema, list[str]]:
    """headers: tiêu đề từng cột (ô trống = cột bỏ qua). library: thư viện trường [{id,label,aliases}].

    Trả về (mẫu, ghi chú để hiện cho người dùng)."""
    notes: list[str] = []
    data = [r for r in rows if any(c.strip() for c in r) and not _is_section([*r, *[""] * len(headers)][:len(headers)])]
    lib = {f["id"]: [key(n) for n in (f["label"], *f.get("aliases", [])) if key(n)] for f in library}
    columns: list[Column] = []
    used: set[str] = set()
    authors: list[str] = []
    for i, raw in enumerate(headers):
        label = clean_header(raw)
        if not label:
            continue
        values = [r[i].strip() if i < len(r) else "" for r in data]
        filled = [v for v in values if v]
        k = key(label)
        field_id = next((fid for fid, names in lib.items() if fid not in used and (k in names or any(f" {n} " in f" {k} " for n in names))), "")
        col_id = field_id or slug(label)
        if field_id == "tac_gia":
            authors = filled
        while col_id in used:
            col_id += "_"
        used.add(field_id or col_id)
        # kiểu dữ liệu
        ints = [v for v in filled if re.fullmatch(r"\d{1,6}", v)]
        seq = 0
        prev = None
        for v in filled:
            if re.fullmatch(r"\d+", v):
                seq += prev is not None and int(v) == prev + 1
                prev = int(v)
        if k in _SERIAL_HEADERS or (len(filled) >= 5 and seq >= 0.9 * (len(filled) - 1) and len(ints) == len(filled)):
            ctype = "serial"
        elif filled and sum(_is_date(v) for v in filled) >= 0.6 * len(filled):
            ctype = "date"
        elif filled and len(ints) >= 0.9 * len(filled):
            ctype = "int"
        else:
            ctype = "text"
        counts = Counter(filled)
        top, top_n = counts.most_common(1)[0] if counts else ("", 0)
        choices: list[str] = []
        # danh sách đóng chỉ cho cột KHÔNG quét từ văn bản: tên cơ quan, số ký hiệu mới luôn hợp lệ
        if ctype == "text" and not field_id and len(filled) >= 10 and 2 <= len(counts) <= 12 and sum(n for _, n in counts.most_common(12)) >= 0.95 * len(filled):
            ctype, choices = "choice", [v for v, _ in counts.most_common()]
        pad = max((len(v) for v in ints if v.startswith("0") and len(v) >= 2), default=0) if ctype == "int" else 0
        # cách điền
        same = sum(1 for a, b in zip(values, values[1:]) if b and a == b)
        pairs = sum(1 for a, b in zip(values, values[1:]) if a or b)
        same_prev = same / pairs if pairs else 0.0
        default = top if not field_id and filled and top_n >= 0.5 * len(filled) and ctype in ("int", "choice", "text") and len(top) <= 40 else ""
        fill: list[str]
        if ctype == "serial":
            fill = ["manual"]
        else:
            fill = []
            if field_id:
                fill.append("scan")
            if same_prev >= 0.6 and ctype != "date":
                fill.append("previous")
            if default:
                fill.append("default")
            fill.append("voice")
        columns.append(Column(id=col_id, label=label, aliases=[], type=ctype, field_id=field_id, fill=fill,
                              default=default, choices=choices, pad=pad))
        if not field_id and ctype not in ("serial",) and not default and same_prev < 0.6:
            notes.append(f"Cột “{label}”: không nhận ra là trường lấy từ văn bản, sẽ để trống cho bạn nhập (giọng nói hoặc gõ).")
    return Schema(name, columns, style_from_known(authors)), notes
