"""Kiểm tra lỗi và xuất bảng biểu trên kho giả."""
import datetime as dt
import hashlib

import openpyxl
import pytest

from test_assistant import FakeTts
from test_archive import dossier
from vea.archive import ArchiveIndex
from vea.reports import check_archive, export_catalogue, export_report
from vea.reports.checks import BAD_DATE, DUP_STT, GAP_STT, NO_DATE, NO_SUMMARY, parse_date
from vea.speech.assistant import Assistant
from vea.speech.commands import parse


@pytest.mark.parametrize("text,ok,year", [
    ("22/08/2024", True, 2024), ("5/9/2024", True, 2024), ("02/2023", True, 2023), ("2025", True, 2025),
    ("31/02/2024", False, None), ("13/2024", False, None), ("22/08/24", False, None), ("2205/2025", False, None),
    ("01/01/2099", False, None), ("abc", False, None)])
def test_parse_date(text, ok, year):
    assert parse_date(text, dt.date(2026, 12, 2)) == (ok, year)


@pytest.fixture(scope="module")
def kho(tmp_path_factory):
    root = tmp_path_factory.mktemp("kho_bc")
    bad = [("1/QĐ", "31/02/2024", "A", "Sẽ đổi thành chuỗi bắt đầu bằng dấu bằng"), ("2/QĐ", "", "A", "Thiếu ngày"), ("3/QĐ", "01/01/2024", "A", ""),
           ("Khuyết", "", "", "")]
    dossier(root / "Hồ sơ số 7 X.xlsx", 7, "Dự án lỗi", bad)
    dossier(root / "bản sao" / "Hồ sơ số 7 X.xlsx", 7, "Dự án lỗi", bad)
    wb = openpyxl.load_workbook(root / "Hồ sơ số 7 X.xlsx")
    ws = wb.active
    ws["E4"].value = "=HYPERLINK(1)"
    ws["E4"].data_type = "s"                              # văn bản bắt đầu bằng "=", không phải công thức
    ws.append(["09", "9/QĐ", "02/01/2025", "A", "Nhảy số"]); ws.append(["09", "10/QĐ", "03/01/2025", "A", "Trùng số"])
    wb.save(root / "Hồ sơ số 7 X.xlsx")
    dossier(root / "Hồ sơ số 8 Y.xlsx", 8, "Dự án sạch", [("5/QĐ", "01/03/2023", "B", "Đủ thông tin")])
    index = ArchiveIndex(tmp_path_factory.mktemp("db_bc") / "i.db")
    index.scan(root)
    return index, root


def test_checks_find_each_problem_once_across_copies(kho):
    index, _ = kho
    r = check_archive(index)
    c = r.counts()
    assert len(r.dossiers) == 2 and c[BAD_DATE] == 1 and c[NO_DATE] == 1 and c[NO_SUMMARY] == 1 and c[DUP_STT] == 1 and c[GAP_STT] == 1
    d7 = next(d for d in r.dossiers if d.dossier == "7")
    assert d7.copies == 2 and d7.documents == 5 and (d7.first_year, d7.last_year) == (2024, 2025)
    assert check_archive(index, "08").issues == []


def test_exports_are_new_files_formula_safe_and_sources_untouched(kho, tmp_path):
    index, root = kho
    before = {p: hashlib.sha1(p.read_bytes()).hexdigest() for p in root.rglob("*.xlsx")}
    report = export_report(check_archive(index), tmp_path)
    again = export_report(check_archive(index), tmp_path)
    assert report != again                                                # không bao giờ ghi đè báo cáo cũ
    wb = openpyxl.load_workbook(report)
    assert wb.sheetnames == ["Lỗi cần xem", "Thống kê hồ sơ", "Theo năm", "Tổng hợp lỗi"]
    path, total = export_catalogue(index, tmp_path)
    ws = openpyxl.load_workbook(path).active
    assert total == 6 and ws.max_row == 7
    cell = next(c for row in ws.iter_rows() for c in row if str(c.value).startswith("=HYPERLINK"))
    assert cell.data_type == "s"
    assert {p: hashlib.sha1(p.read_bytes()).hexdigest() for p in root.rglob("*.xlsx")} == before


def test_voice_check_and_catalogue(kho, tmp_path):
    assert parse("kiểm tra hồ sơ số bảy").params == {"number": "7"} and parse("kiểm tra kho").name == "CHECK"
    assert parse("xuất báo cáo").name == "CHECK" and parse("xuất mục lục tổng hợp").name == "CATALOGUE"
    opened, tts = [], FakeTts()
    a = Assistant(None, tts, None, archive=kho[0])
    a.reports_dir, a.open_file = tmp_path, opened.append
    r = a.handle_text("kiểm tra hồ sơ số bảy", "command")
    assert r.speak.startswith("Hồ sơ số 7 có 5 chỗ cần xem") and opened and tts.said[-1] == r.speak
    assert "không phát hiện lỗi" in a.handle_text("kiểm tra hồ sơ số 8", "command").speak and len(opened) == 1
    assert "6 văn bản" in a.handle_text("xuất mục lục tổng hợp", "command").speak
    a.close()
