"""Ghi một dòng mục lục mới vào Excel đang mở, qua ExcelController (an toàn):
chỉ vào các ô TRỐNG của dòng ngay dưới dữ liệu, cả dòng là MỘT thao tác hoàn tác được, không Save/Close.
Chạy trên luồng Excel (ExcelWorker.submit)."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

from ..catalog import RowDraft, build_row
from ..excel.errors import NotFound, WriteBlocked
from .pipeline import ScanResult
from .profile import Profile


@dataclass
class AppendResult:
    row: int                                            # số dòng Excel vừa ghi
    written: dict[str, str] = field(default_factory=dict)       # nhãn cột → giá trị đã ghi
    sources: dict[str, str] = field(default_factory=dict)       # nhãn cột → scan/previous/default/serial
    review: list[str] = field(default_factory=list)             # nhãn các cột nên soát
    empty: list[str] = field(default_factory=list)              # cột để trống cho bạn nhập
    missing_columns: list[str] = field(default_factory=list)    # cột của hồ sơ không thấy trong sheet
    addresses: dict[str, str] = field(default_factory=dict)
    workbook: str = ""
    sheet: str = ""


def _kind_and_value(column, value: str, sample: Any) -> tuple[str, Any]:
    """Ghi theo kiểu của các ô đã có trong cột: ngày thật / số thật / chữ."""
    is_date_cell = isinstance(sample, (dt.datetime, dt.date))
    is_num_cell = isinstance(sample, (int, float)) and not isinstance(sample, bool)
    if column.type == "date":
        m = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*", value)
        if m and (is_date_cell or sample is None):
            try:
                return "date", dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            except ValueError:
                pass
        return "text", value
    if column.type in ("serial", "int") and re.fullmatch(r"\d+", value) and not (column.pad and not is_num_cell):
        if is_num_cell or (sample is None and column.type == "serial"):
            return "number", int(value)
    return "text", value


def append_row(ctl, profile: Profile, scan: ScanResult | None, *, workbook: str | None = None, sheet: str | None = None,
               require_scan: bool = True) -> AppendResult:
    """Ghi dòng mới. Ném NotFound/WriteBlocked với câu tiếng Việt nếu không ghi được (không ghi gì cả)."""
    schema = profile.schema
    t = ctl.table(workbook, sheet)
    matched = schema.match_headers(t.headers)
    if len(matched) < 2:
        raise NotFound("Sheet đang chọn không có dòng tiêu đề khớp với hồ sơ “" + profile.name + "”. Các tiêu đề thấy được: "
                       + ", ".join(h for h in t.headers if h and not h.startswith("Cột ")))
    labels = {c.id: c.label for c in schema.columns}
    # dòng dữ liệu cuối cùng thật sự (bỏ qua dòng tiêu đề mục chỉ có một hai ô)
    last = None
    for r in range(len(t.rows) - 1, -1, -1):
        if sum(1 for i in matched.values() if t.text(r, i).strip()) >= 3:
            last = r
            break
    previous = {cid: t.text(last, i) for cid, i in matched.items()} if last is not None else None
    scanned = scan.fields if scan else {}
    draft: RowDraft = build_row(schema, scanned, previous)
    if require_scan and not any(c.source == "scan" for c in draft.cells.values()):
        raise NotFound("Không đọc được thông tin nào trên văn bản, nên chưa thêm dòng. Chỉnh văn bản trước camera rồi quét lại.")
    target = len(t.rows)                                    # chỉ số ảo ngay dưới dữ liệu
    items: list[tuple[str, Any, str]] = []
    result = AppendResult(row=t.excel_row(target))
    for col in schema.columns:
        cell = draft.cells[col.id]
        if col.id not in matched:
            result.missing_columns.append(col.label)
            continue
        if not cell.value:
            result.empty.append(col.label)
            continue
        sample = t.rows[last][matched[col.id]] if last is not None and matched[col.id] < len(t.rows[last]) else None
        kind, value = _kind_and_value(col, cell.value, sample)
        addr = t.address(target, matched[col.id])
        items.append((addr, value, kind))
        result.written[col.label] = cell.value
        result.sources[col.label] = cell.source
        result.addresses[col.label] = addr
        if cell.review:
            result.review.append(col.label)
    if not items:
        raise NotFound("Không có ô nào để ghi.")
    done = ctl.write_cells(items, workbook=workbook, sheet=sheet, note="Quét văn bản")       # từ chối nếu có ô đã có dữ liệu
    result.workbook, result.sheet = done[0].entry.workbook, done[0].entry.sheet
    return result


def check_sheet(ctl, profile: Profile, *, workbook: str | None = None, sheet: str | None = None) -> list[str]:
    """Soát lỗi cả bảng (chỉ đọc): STT nhảy cóc, ngày sai, số lượng không phải số, ghi chú ngoài danh sách, số ký hiệu trùng."""
    from ..catalog import check_rows

    t = ctl.table(workbook, sheet)
    matched = profile.schema.match_headers(t.headers)
    if len(matched) < 2:
        raise NotFound("Sheet đang chọn không có dòng tiêu đề khớp với hồ sơ “" + profile.name + "”.")
    ids = [c.id for c in profile.schema.columns if c.id in matched]
    rows, excel_rows = [], []
    for r in range(len(t.rows)):
        values = {cid: t.text(r, matched[cid]) for cid in ids}
        if sum(bool(v.strip()) for v in values.values()) >= 3:                  # bỏ dòng tiêu đề mục
            rows.append(values)
            excel_rows.append(t.excel_row(r))
    label = {c.id: c.label for c in profile.schema.columns}
    return [f"Dòng {excel_rows[i.row]}, cột “{label[i.column]}”: {i.message}" for i in check_rows(profile.schema, rows, row_numbers=excel_rows)]


__all__ = ["AppendResult", "append_row", "check_sheet", "WriteBlocked", "NotFound"]
