"""Dựng một dòng mục lục mới từ kết quả quét + dòng trước + mặc định, và soát lỗi cả bảng. Hàm thuần, không đụng Excel/giao diện.

Nguyên tắc: không đoán. Ô nào không có nguồn đáng tin thì để TRỐNG cho người dùng nhập. Ô lấy từ quét luôn kèm cờ “cần xem”
nếu bản quét chưa đủ tin; ô lấy theo “như dòng trên”/“mặc định” được đánh dấu nguồn để người dùng biết máy đã tự điền.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from ..rules.text import key
from .schema import Column, Schema


@dataclass
class Cell:
    value: str = ""
    source: str = "empty"       # scan | previous | default | serial | empty
    review: bool = False        # quét chưa đủ tin: người dùng nên soát
    note: str = ""


@dataclass
class RowDraft:
    cells: dict[str, Cell] = field(default_factory=dict)

    def values(self) -> dict[str, str]:
        return {k: c.value for k, c in self.cells.items()}


def _digits(value: str) -> int | None:
    m = re.fullmatch(r"\D*(\d+)\D*", value.strip())
    return int(m.group(1)) if m else None


def next_serial(column: Column, previous: dict[str, str] | None) -> str:
    n = _digits(previous.get(column.id, "")) if previous else None
    return str((n or 0) + 1)


def _format(column: Column, value: str) -> str:
    value = value.strip()
    if column.type == "int" and column.pad and re.fullmatch(r"\d+", value):
        return value.zfill(column.pad)
    return value


def build_row(schema: Schema, scanned: dict[str, object] | None, previous: dict[str, str] | None) -> RowDraft:
    """scanned: {mã trường: đối tượng có .value, .status, .reasons}; previous: {mã cột: giá trị} của dòng ngay trên (hoặc None)."""
    scanned = scanned or {}
    draft = RowDraft()
    for col in schema.columns:
        cell = Cell()
        if col.type == "serial":
            cell = Cell(next_serial(col, previous), "serial")
        else:
            for how in col.fill:
                if how == "scan" and col.field_id in scanned:
                    sv = scanned[col.field_id]
                    value = getattr(sv, "value", "") or ""
                    if value.strip():
                        review = getattr(sv, "status", "review") != "ok"
                        cell = Cell(_format(col, value), "scan", review, "; ".join(getattr(sv, "reasons", []) or []))
                        break
                elif how == "previous" and previous and previous.get(col.id, "").strip():
                    cell = Cell(previous[col.id], "previous")
                    break
                elif how == "default" and col.default.strip():
                    cell = Cell(_format(col, col.default), "default")
                    break
        draft.cells[col.id] = cell
    return draft


# ------------------------------------------------------------------ soát lỗi cuối buổi
@dataclass
class Issue:
    row: int                    # chỉ số dòng trong danh sách đưa vào (0 = dòng đầu)
    column: str
    kind: str                   # serial | date | int | choice | duplicate
    message: str


def _valid_date(value: str, years: tuple[int, int]) -> bool:
    m = re.fullmatch(r"\s*(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{4})\s*", value)
    if not m:
        return False
    d, mo, y = (int(x) for x in m.groups())
    try:
        dt.date(y, mo, d)
    except ValueError:
        return False
    return years[0] <= y <= years[1]


def check_rows(schema: Schema, rows: list[dict[str, str]], years: tuple[int, int] = (1950, 2100),
               row_numbers: list[int] | None = None) -> list[Issue]:
    """Chỉ báo, không sửa. Bỏ qua ô trống (ô trống không phải lỗi ở đây). row_numbers: số dòng thật trong Excel (để câu báo đúng dòng)."""
    issues: list[Issue] = []
    seen: dict[tuple[str, str], int] = {}
    last_serial: dict[str, int] = {}
    for r, row in enumerate(rows):
        for col in schema.columns:
            v = (row.get(col.id) or "").strip()
            if not v:
                continue
            if col.type == "serial":
                n = _digits(v)
                before = last_serial.get(col.id)
                if n is None or (before is not None and n != before + 1):
                    issues.append(Issue(r, col.id, "serial", f"Số thứ tự “{v}” không nối tiếp “{before}”" if before is not None else f"“{v}” không phải số thứ tự"))
                if n is not None:
                    last_serial[col.id] = n
            elif col.type == "date" and not _valid_date(v, years):
                issues.append(Issue(r, col.id, "date", f"Ngày “{v}” không hợp lệ (cần dd/mm/yyyy, năm {years[0]}–{years[1]})"))
            elif col.type == "int" and not re.fullmatch(r"\d+", v):
                issues.append(Issue(r, col.id, "int", f"“{v}” không phải số"))
            elif col.type == "choice" and col.choices and v.casefold() not in {c.casefold() for c in col.choices}:
                near = [c for c in col.choices if key(c) == key(v)] or [c for c in col.choices if key(c).split()[:1] == key(v).split()[:1]]   # sai dấu cũng là lỗi
                issues.append(Issue(r, col.id, "choice", f"“{v}” không có trong danh sách" + (f" (gần giống: {near[0]})" if near else "")))
            if col.field_id == "so_ky_hieu":
                k = (col.id, key(v))
                if k in seen:
                    issues.append(Issue(r, col.id, "duplicate", f"Số ký hiệu “{v}” đã nhập ở dòng {(row_numbers or range(1, len(rows) + 1))[seen[k]]}"))
                else:
                    seen[k] = r
    return issues
