"""Xuất báo cáo và mục lục tổng hợp ra file .xlsx MỚI. Không bao giờ ghi đè, không đụng file gốc.

Mọi chuỗi được ghi dưới dạng CHỮ: dữ liệu hồ sơ bắt đầu bằng "=" không được biến thành công thức.
"""
from __future__ import annotations

import datetime as dt
from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font

from .checks import CheckResult, check_archive, load_dossiers, parse_date

MAX_CELL = 32_767                 # giới hạn ký tự một ô của Excel


def _sheet(wb: Workbook, title: str, headers: list[str], widths: list[int], rows) -> None:
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
    for i, row in enumerate(rows, 2):
        for j, value in enumerate(row, 1):
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub("", value)[:MAX_CELL]
            cell = ws.cell(i, j, value)
            if isinstance(value, str):
                cell.data_type = "s"
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for i, width in enumerate(widths):
        ws.column_dimensions[ws.cell(1, i + 1).column_letter].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def _save(wb: Workbook, folder: Path, stem: str) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    for n in range(1, 1000):
        path = folder / f"{stem}_{stamp}{'' if n == 1 else f'_{n}'}.xlsx"
        try:
            with path.open("xb") as f:        # "x": file đã có thì không mở, nên không thể ghi đè
                wb.save(f)
            return path
        except FileExistsError:
            continue
    raise FileExistsError(f"Quá nhiều file báo cáo trùng tên trong {folder}")


def _new_workbook() -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def export_report(result: CheckResult, folder: Path) -> Path:
    wb = _new_workbook()
    _sheet(wb, "Lỗi cần xem", ["Số hồ sơ", "Tên hồ sơ", "Dòng", "Loại", "Chi tiết", "File"], [10, 40, 8, 28, 70, 60],
           [(i.dossier, i.title, i.row or "", i.kind, i.detail, i.path) for i in result.issues])
    per_file = Counter(i.path for i in result.issues)
    _sheet(wb, "Thống kê hồ sơ", ["Số hồ sơ", "Tên hồ sơ", "Số văn bản", "Số bản file", "Từ năm", "Đến năm", "Số chỗ cần xem", "File"],
           [10, 50, 12, 12, 9, 9, 15, 60],
           [(d.dossier, d.title, d.documents, d.copies, d.first_year or "", d.last_year or "", per_file[d.path], d.path)
            for d in result.dossiers])
    years: Counter = Counter()
    for d in result.dossiers:
        for r in d.rows:
            ok, year = parse_date(r["ngay"])
            years[year if ok else "Không rõ"] += 1
    _sheet(wb, "Theo năm", ["Năm", "Số văn bản"], [12, 12], sorted(years.items(), key=lambda x: str(x[0])))
    _sheet(wb, "Tổng hợp lỗi", ["Loại", "Số lượng"], [32, 12], result.counts().most_common())
    return _save(wb, folder, "bao_cao_kiem_tra")


def export_catalogue(index, folder: Path) -> tuple[Path, int]:
    """Mọi văn bản trong kho (đã gộp bản sao) ra một file. Trả về (đường dẫn, số văn bản)."""
    rows = [(d.dossier, d.title, r["stt"], r["so_kh"], r["ngay"], r["tac_gia"], r["trich_yeu"], r["so_luong"], r["hop"],
             r["ghi_chu"], d.path, r["row"]) for d in load_dossiers(index) for r in d.rows]
    wb = _new_workbook()
    _sheet(wb, "Mục lục tổng hợp", ["Số hồ sơ", "Tên hồ sơ", "STT", "Số, ký hiệu", "Ngày tháng", "Tác giả", "Trích yếu",
                                    "Số lượng bản", "Hộp số", "Ghi chú", "File", "Dòng"],
           [10, 40, 7, 20, 13, 24, 70, 13, 9, 14, 60, 7], rows)
    return _save(wb, folder, "muc_luc_tong_hop"), len(rows)


__all__ = ["export_report", "export_catalogue", "check_archive"]
