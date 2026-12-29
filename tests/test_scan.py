"""Quét → dòng mục lục: hồ sơ, quét từ OCR giả, ghi vào Excel RIÊNG (ẩn, dữ liệu giả). Không đụng Excel của người dùng."""
import datetime as dt
import json
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from test_rules import line, page
from vea.catalog import Column, Schema
from vea.ocr.types import OcrResult
from vea.scan import Profile, default_profile
from vea.scan.pipeline import Scanner

win32com = pytest.importorskip("win32com.client")
pywintypes = pytest.importorskip("pywintypes")

from vea.excel import ExcelController, NotFound, UndoJournal, WriteBlocked  # noqa: E402
from vea.scan.writer import append_row  # noqa: E402

HEAD = ["STT", "Số, ký hiệu văn bản", "Ngày tháng văn bản", "Tác giả văn bản", "Trích yếu nội dung văn bản", "Số lượng bản", "Hộp số", "Ghi chú"]


class FakeEngine:
    """Thay Tesseract: trả đúng OcrResult dựng sẵn (không có read_line nên bỏ qua bước đọc lại)."""

    def __init__(self, results):
        self.results = list(results)

    def read(self, image):
        return self.results.pop(0)


def scan_of(profile, results=None, n=3):
    results = results or [page(frame_id=str(i)) for i in range(n)]
    return Scanner(profile, FakeEngine(results)).scan([Image.new("RGB", (1200, 1600), "white")] * len(results))


@pytest.fixture(scope="module")
def excel():
    try:
        app = win32com.DispatchEx("Excel.Application")
    except pywintypes.com_error:
        pytest.skip("Máy không có Excel")
    app.Visible = False
    app.DisplayAlerts = False
    yield app
    try:
        for i in range(app.Workbooks.Count, 0, -1):
            app.Workbooks(i).Close(SaveChanges=False)
    finally:
        app.Quit()


def make_book(app, rows=2, text_dates=False):
    wb = app.Workbooks.Add()
    ws = wb.Worksheets(1)
    ws.Range("A1").Value = "MỤC LỤC HỒ SƠ (DỮ LIỆU GIẢ)"
    ws.Range("A3:H3").Value = tuple(HEAD)
    if text_dates:
        ws.Range("C4:C100").NumberFormat = "@"
    ws.Range("F4:G100").NumberFormat = "@"
    for i in range(rows):
        r = 4 + i
        ws.Cells(r, 1).Value = i + 1
        ws.Cells(r, 2).Value = f"{10 + i}/QĐ-UBND"
        if text_dates:
            ws.Cells(r, 3).Value = "01/02/2022"
        else:
            ws.Cells(r, 3).Value2 = (dt.date(2022, 2, 1) - dt.date(1899, 12, 30)).days
            ws.Cells(r, 3).NumberFormat = "dd/mm/yyyy"
        ws.Cells(r, 4).Value = "Sở Tài nguyên và Môi trường"
        ws.Cells(r, 5).Value = f"Quyết định\nVề việc số {i}"
        ws.Cells(r, 6).Value = "02"
        ws.Cells(r, 8).Value = "Bản photo"
    return wb, ws


def controller(app, tmp_path):
    return ExcelController(app, UndoJournal(tmp_path / "j.jsonl"))


# ---- hồ sơ
def test_default_profile_is_valid_and_roundtrips(tmp_path):
    p = default_profile()
    assert p.validate() == [] and p.field_ids() == ["so_ky_hieu", "ngay", "tac_gia", "trich_yeu"]
    path = p.save(tmp_path / "p.json")
    assert Profile.load(path).to_dict() == p.to_dict()


def test_profile_reports_problems_instead_of_failing_silently():
    schema = Schema("x", [Column("a", "A", field_id="khong_co", fill=["scan"]), Column("b", "B", fill=["scan"])])
    problems = Profile("x", schema).validate()
    assert any("khong_co" in m for m in problems) and any("chưa chọn trường" in m for m in problems)
    with pytest.raises(ValueError):
        Scanner(Profile("x", schema), FakeEngine([]))


def test_columns_chosen_by_the_user_decide_which_fields_are_read():
    p = default_profile()
    p.schema.columns = [c for c in p.schema.columns if c.id in ("stt", "so_ky_hieu", "trich_yeu")]
    p.custom_fields = [{"id": "dia_chi", "label": "Địa chỉ", "kind": "label", "labels": ["Địa chỉ"]}]
    p.schema.columns.append(Column("dia_chi", "Địa chỉ", field_id="dia_chi", fill=["scan", "voice"]))
    scan = scan_of(p, [page(after=("Địa chỉ: 12 Lê Lợi",), frame_id=str(i)) for i in range(3)])
    assert list(scan.fields) == ["so_ky_hieu", "trich_yeu", "dia_chi"]
    assert scan.fields["dia_chi"].value == "12 Lê Lợi" and scan.fields["so_ky_hieu"].value == "2192/TB-UBND"


# ---- ghi vào Excel
def test_scan_appends_one_row_below_the_data_following_the_table_style(excel, tmp_path):
    wb, ws = make_book(excel)
    ctl = controller(excel, tmp_path)
    p = default_profile()
    result = append_row(ctl, p, scan_of(p))
    assert result.row == 6
    row = {HEAD[c - 1]: ws.Cells(6, c).Value2 for c in range(1, 9)}
    assert row["STT"] == 3 and row["Số, ký hiệu văn bản"] == "2192/TB-UBND"
    assert ws.Cells(6, 3).Value2 == (dt.date(2024, 12, 5) - dt.date(1899, 12, 30)).days              # ngày thật, cùng kiểu với các ô trên
    assert str(ws.Cells(6, 3).NumberFormat).lower().startswith("dd")
    assert "Thông báo" in row["Trích yếu nội dung văn bản"] and row["Số lượng bản"] == "02" and row["Ghi chú"] == "Bản photo"   # như dòng trên
    assert "Ngày tháng văn bản" in result.review and result.sources["STT"] == "serial" and result.sources["Ghi chú"] == "previous"
    assert result.empty == ["Hộp số"] and not result.missing_columns
    assert ws.Cells(4, 2).Value2 == "10/QĐ-UBND" and ws.Cells(5, 2).Value2 == "11/QĐ-UBND"          # dòng cũ nguyên vẹn
    assert ws.Cells(7, 1).Value2 is None                                                                # không ghi thừa
    wb.Close(SaveChanges=False)


def test_text_formatted_date_column_gets_text_date(excel, tmp_path):
    wb, ws = make_book(excel, text_dates=True)
    p = default_profile()
    append_row(controller(excel, tmp_path), p, scan_of(p))
    assert ws.Cells(6, 3).Value2 == "05/12/2024"
    wb.Close(SaveChanges=False)


def test_one_undo_removes_the_whole_row_and_never_saves(excel, tmp_path):
    wb, ws = make_book(excel)
    ctl = controller(excel, tmp_path)
    p = default_profile()
    append_row(ctl, p, scan_of(p))
    assert ws.Cells(6, 2).Value2 and ws.Cells(6, 8).Value2
    ctl.undo()
    assert all(ws.Cells(6, c).Value2 is None for c in range(1, 9))
    assert wb.Saved is False or wb.Path == ""                                    # sổ mới chưa lưu: ứng dụng không bao giờ lưu
    wb.Close(SaveChanges=False)


def test_never_overwrites_cells_that_already_hold_data(excel, tmp_path):
    wb, ws = make_book(excel)
    ws.Cells(6, 5).Value = "dữ liệu người dùng vừa gõ"                            # ô lọt ngay dưới dữ liệu nhưng cách một khoảng? không: kề dưới
    ctl = controller(excel, tmp_path)
    p = default_profile()
    result = append_row(ctl, p, scan_of(p))                                     # dòng 6 giờ là dòng dữ liệu → ghi xuống dòng 7
    assert result.row == 7 and ws.Cells(6, 5).Value2 == "dữ liệu người dùng vừa gõ"
    wb.Close(SaveChanges=False)


def test_nothing_is_written_when_the_scan_read_nothing(excel, tmp_path):
    wb, ws = make_book(excel)
    p = default_profile()
    empty = [OcrResult([line("abc", 100, 100)], 1200, 1600, "gia", frame_id=str(i)) for i in range(3)]
    with pytest.raises(NotFound):
        append_row(controller(excel, tmp_path), p, scan_of(p, empty))
    assert ws.Cells(6, 1).Value2 is None
    wb.Close(SaveChanges=False)


def test_sheet_without_matching_headers_is_refused_with_a_clear_message(excel, tmp_path):
    wb = excel.Workbooks.Add()
    ws = wb.Worksheets(1)
    ws.Range("A1:C1").Value = ("Họ tên", "Lương", "Phòng")
    ws.Range("A2:C2").Value = ("An", 1, "X")
    p = default_profile()
    with pytest.raises(NotFound, match="không có dòng tiêu đề khớp"):
        append_row(controller(excel, tmp_path), p, scan_of(p))
    wb.Close(SaveChanges=False)


def test_empty_catalogue_starts_from_one_and_uses_defaults(excel, tmp_path):
    wb, ws = make_book(excel, rows=0)
    p = default_profile()
    result = append_row(controller(excel, tmp_path), p, scan_of(p))
    assert result.row == 4 and ws.Cells(4, 1).Value2 == 1
    assert ws.Cells(4, 6).Value2 == "01" and ws.Cells(4, 8).Value2 == "Bản gốc"
    wb.Close(SaveChanges=False)


def test_blocked_write_leaves_the_sheet_untouched(excel, tmp_path):
    wb, ws = make_book(excel)
    ws.Protect()                                                                  # sheet bị khóa: ghi phải bị từ chối, không ghi nửa chừng
    p = default_profile()
    with pytest.raises(WriteBlocked):
        append_row(controller(excel, tmp_path), p, scan_of(p))
    ws.Unprotect()
    assert ws.Cells(6, 1).Value2 is None
    wb.Close(SaveChanges=False)
