"""Đọc mục lục .xlsx để học mẫu (CHỈ ĐỌC, không ghi, không mở Excel)."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from .learn import clean_header, find_header, learn_schema
from .schema import Schema


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (dt.datetime, dt.date)):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).replace("\r", "").strip()


def read_grid(path: str | Path, sheet: int = 0) -> list[list[str]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[sheet]
        return [[_text(c) for c in row] for row in ws.iter_rows(values_only=True)]
    finally:
        wb.close()


def learn_from_xlsx(path: str | Path, library: list[dict], name: str | None = None) -> tuple[Schema, list[str], dict]:
    """(mẫu đề xuất, ghi chú, thống kê). Ném ValueError nếu không tìm thấy dòng tiêu đề."""
    grid = read_grid(path)
    head = find_header(grid)
    if head is None:
        raise ValueError("Không tìm thấy dòng tiêu đề (cần ≥ 3 ô chữ trong 20 dòng đầu).")
    headers = [clean_header(c) for c in grid[head]]
    # chỉ giữ từ cột đầu đến cột cuối có tiêu đề, giữ nguyên vị trí cột
    schema, notes = learn_schema(headers, grid[head + 1:], library, name or Path(path).stem)
    return schema, notes, {"header_row": head + 1, "columns": len([h for h in headers if h]), "data_rows": len(grid) - head - 1}
