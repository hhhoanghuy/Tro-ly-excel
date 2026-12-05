"""Lấy giá trị đã có từ một file mục lục .xlsx (CHỈ ĐỌC) để viết đúng tên cơ quan."""
from __future__ import annotations

from pathlib import Path

from .engine import RuleSet
from .text import key


def known_from_xlsx(path: str | Path, ruleset: RuleSet, field_ids: tuple[str, ...] = ("tac_gia", "trich_yeu")) -> dict[str, list[str]]:
    """Tìm cột theo tên tiêu đề (= "label" của trường) trong 15 dòng đầu."""
    from openpyxl import load_workbook

    wanted = {key(f["label"]): f["id"] for f in ruleset.data["fields"] if f["id"] in field_ids}
    out: dict[str, set[str]] = {}
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            columns: dict[int, str] = {}
            for n, row in enumerate(ws.iter_rows(values_only=True), 1):
                if not columns:
                    columns = {i: wanted[key(str(v))] for i, v in enumerate(row) if v and key(str(v)) in wanted}
                    if not columns and n >= 15:
                        break
                    continue
                for i, field_id in columns.items():
                    if i < len(row) and row[i]:
                        out.setdefault(field_id, set()).add(str(row[i]).replace("\r", "").strip())
    finally:
        wb.close()
    return {k: sorted(v) for k, v in out.items()}
