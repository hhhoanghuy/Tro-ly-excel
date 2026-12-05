"""Kiểm thử tích hợp với Excel thật. Dùng MỘT PHIÊN BẢN EXCEL RIÊNG (ẩn, dữ liệu giả); không đụng file/Excel của người dùng.
Bỏ qua nếu máy không có Excel."""
import datetime as dt
import shutil
from pathlib import Path

import pytest

win32com = pytest.importorskip("win32com.client")
pywintypes = pytest.importorskip("pywintypes")

from vea.excel import (Ambiguous, ExcelController, ExcelWorker, NeedsConfirmation, NotFound, UndoConflict, UndoJournal, WriteBlocked)

DATA_DIR = Path(__file__).resolve().parent.parent / "testdata" / "excel"
HEADERS = ["Mã NV", "Họ tên", "Phòng ban", "Chức vụ", "Ngày sinh", "Số điện thoại", "Lương", "Thực lĩnh"]
STAFF = [  # (tên, phòng, chức vụ, ngày sinh|None, sđt) – DỮ LIỆU GIẢ LẬP
    ("Nguyễn Văn An", "Kế toán", "Chuyên viên", dt.datetime(1985, 3, 12), "0912345001"),
    ("Nguyễn Văn Ân", "Kế toán", "Kế toán trưởng", None, "0912345002"),
    ("Trần Thị Thu Trang", "Văn phòng", "Văn thư", dt.datetime(1990, 7, 30), "0912345003"),
    ("Lê Minh Dũng", "Tổ chức hành chính", "Trưởng phòng", dt.datetime(1979, 1, 5), "0912345004"),
    ("Phạm Thị Giang", "Kế toán", "Chuyên viên", None, "0912345005"),
    ("Hoàng Quốc Vinh", "Pháp chế", "Phó trưởng phòng", dt.datetime(1988, 11, 2), "0912345006"),
    ("Đặng Thị Xuân", "Văn phòng", "Chuyên viên", dt.datetime(1992, 5, 21), "0912345007"),
    ("Tạ Quang Huy", "Công nghệ thông tin", "Chuyên viên", dt.datetime(1995, 9, 9), "0912345008"),
]


@pytest.fixture(scope="module")
def excel():
    try:
        app = win32com.DispatchEx("Excel.Application")     # tiến trình Excel mới, tách biệt với Excel của người dùng
    except pywintypes.com_error:
        pytest.skip("Máy không có Excel")
    app.Visible = False
    app.DisplayAlerts = False
    if DATA_DIR.exists():
        shutil.rmtree(DATA_DIR)
    DATA_DIR.mkdir(parents=True)
    yield app
    try:
        for i in range(app.Workbooks.Count, 0, -1):
            app.Workbooks(i).Close(SaveChanges=False)
    finally:
        app.Quit()
        shutil.rmtree(DATA_DIR, ignore_errors=True)


def build_main_workbook(app):
    wb = app.Workbooks.Add()
    ws = wb.Worksheets(1)
    ws.Name = "Nhân viên"
    ws.Range("A1:H1").Value = tuple(HEADERS)
    ws.Range("F2:F100").NumberFormat = "@"               # sđt giữ số 0 đầu
    for i, (name, dept, pos, dob, phone) in enumerate(STAFF):
        r = i + 2
        ws.Cells(r, 1).Value = f"NV{i + 1:03d}"
        ws.Cells(r, 2).Value = name
        ws.Cells(r, 3).Value = dept
        ws.Cells(r, 4).Value = pos
        if dob:
            # KHÔNG ghi datetime qua .Value: pywin32 đổi giờ địa phương (UTC+7) sang UTC nên 12/03 thành 11/03 17:00.
            ws.Cells(r, 5).Value2 = (dob - dt.datetime(1899, 12, 30)).days
        ws.Cells(r, 6).Value = phone
        ws.Cells(r, 7).Value = 10_000_000 + i * 1_000_000
        ws.Cells(r, 8).Formula = f"=G{r}*1.1"
    ws.Range("E2:E100").NumberFormat = "dd/mm/yyyy"
    ws.Rows(8).Hidden = True                              # dòng Hoàng Quốc Vinh bị ẩn
    gop = wb.Worksheets.Add(After=ws)                    # ô gộp để ở sheet riêng, không làm nở vùng dữ liệu của bảng
    gop.Name = "Gộp"
    gop.Range("A1:B1").Merge()
    gop.Range("A1").Value = "Tiêu đề gộp"
    ws.Activate()
    path = DATA_DIR / "nhanvien_test.xlsx"
    wb.SaveAs(str(path))
    return wb


@pytest.fixture
def ctl(excel, tmp_path):
    for i in range(excel.Workbooks.Count, 0, -1):
        excel.Workbooks(i).Close(SaveChanges=False)
    main = build_main_workbook(excel)
    other = excel.Workbooks.Add()
    other.Worksheets(1).Name = "Tổng hợp"
    other.Worksheets(1).Range("A1:B2").Value = (("Chỉ tiêu", "Giá trị"), ("Tổng quỹ lương", 123))
    other.SaveAs(str(DATA_DIR / "bao_cao_test.xlsx"))
    main.Activate()
    main.Worksheets("Nhân viên").Activate()
    main.Worksheets("Nhân viên").Range("A1").Select()
    return ExcelController(excel, UndoJournal(tmp_path / "journal.jsonl"))


# ---------------------------------------------------------------- trạng thái / nhiều workbook
def test_state_and_multiple_workbooks(ctl):
    st = ctl.state()
    assert st.ready and st.active_workbook == "nhanvien_test.xlsx" and st.active_sheet == "Nhân viên"
    assert st.active_cell == "A1"
    assert {w.name for w in st.workbooks} == {"nhanvien_test.xlsx", "bao_cao_test.xlsx"}
    assert [w for w in st.workbooks if w.active][0].name == "nhanvien_test.xlsx"


def test_read_other_workbook_without_switching(ctl):
    c = ctl.read_cell("B2", workbook="bao cao test", sheet="tổng hợp")
    assert c.value == 123 and c.workbook == "bao_cao_test.xlsx"
    assert ctl.state().active_workbook == "nhanvien_test.xlsx"      # không bị chuyển sang file khác
    with pytest.raises(NotFound):
        ctl.read_cell("A1", workbook="không có file này")


def test_ambiguous_workbook_name(ctl):
    with pytest.raises(Ambiguous):
        ctl.read_cell("A1", workbook="test")                       # khớp cả hai file


# ---------------------------------------------------------------- bảng, tìm kiếm
def test_table_headers_hidden_and_dates(ctl):
    t = ctl.table()
    assert t.headers == HEADERS and t.first_row == 2 and t.header_row == 1 and len(t.rows) == len(STAFF)
    assert t.hidden_rows == {8}
    assert t.text(0, 4) == "12/03/1985"
    assert t.text(0, 5) == "0912345001"                           # số 0 đầu còn nguyên
    assert t.text(0, 7) == "11000000"                             # kết quả công thức


def test_find_with_tones_and_without(ctl):
    _, m = ctl.find("nguyen van an")
    assert m[0].address == "B2" and m[0].score >= 95
    _, m = ctl.find("Nguyễn Văn Ân")
    assert m[0].address == "B3"
    _, m = ctl.find("kế toán", column="phòng ban")
    assert {x.excel_row for x in m} == {2, 3, 6}


def test_find_empty_birthdate(ctl):
    t, c, rows = ctl.find_empty("ngày sinh")
    assert [t.text(r, 1) for r in rows] == ["Nguyễn Văn Ân", "Phạm Thị Giang"]


def test_read_row_selected_and_explicit(ctl):
    row = ctl.read_row(5)
    assert row["Họ tên"] == "Lê Minh Dũng" and row["Phòng ban"] == "Tổ chức hành chính"
    ctl.goto("C4")
    assert ctl.read_row()["Họ tên"] == "Trần Thị Thu Trang"          # dòng của ô đang chọn
    with pytest.raises(NotFound):
        ctl.read_row(500)


# ---------------------------------------------------------------- điều hướng
def test_goto_and_move(ctl):
    assert ctl.goto("C5").address == "C5"
    c, clamped = ctl.move("down")
    assert c.address == "C6" and not clamped
    c, _ = ctl.move("right", 2)
    assert c.address == "E6"
    c, _ = ctl.move("left")
    assert c.address == "D6"
    c, _ = ctl.move("up", 3)
    assert c.address == "D3"
    ctl.goto("A1")
    c, clamped = ctl.move("up")
    assert c.address == "A1" and clamped                            # chặn ở mép, báo rõ
    c, clamped = ctl.move("left")
    assert c.address == "A1" and clamped


def test_move_from_merged_cell_uses_edge(ctl):
    ctl.goto("A1", sheet="Gộp")                                       # A1:B1 gộp
    c, _ = ctl.move("right")
    assert c.address == "C1"
    ctl.goto("A1", sheet="Gộp")
    c, _ = ctl.move("down")
    assert c.address == "A2"


def test_goto_other_workbook_switches_active(ctl):
    ctl.goto("A1", workbook="bao_cao_test", sheet="Tổng hợp")
    assert ctl.state().active_workbook == "bao_cao_test.xlsx"


# ---------------------------------------------------------------- ghi + hoàn tác
def test_write_text_keeps_leading_zero_and_undo_restores(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ws.Range("F10").NumberFormat = "General"
    res = ctl.write_cell("0912345678", "F10")
    assert ws.Range("F10").Value2 == "0912345678" and isinstance(ws.Range("F10").Value2, str)
    assert ws.Range("F10").NumberFormat == "@" and res.format_changed
    ctl.undo()
    assert ws.Range("F10").Value2 is None and ws.Range("F10").NumberFormat == "General"


def test_write_date_like_text_is_not_converted(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ws.Range("D12").NumberFormat = "General"
    ctl.write_cell("05/03/1978", "D12")                                # en-US sẽ hiểu là ngày 3 tháng 5 nếu để Excel tự đoán
    assert ws.Range("D12").Value2 == "05/03/1978"


def test_write_real_date_and_number(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ctl.write_cell(dt.date(1978, 3, 5), "E3", kind="date", confirm_overwrite=True)    # E3 đã có / hoặc trống – cho phép ghi đè
    assert ws.Range("E3").Text == "05/03/1978"
    assert ws.Range("E3").Value2 == (dt.datetime(1978, 3, 5) - dt.datetime(1899, 12, 30)).days
    ctl.write_cell(3250000, "G12", kind="number")
    assert ws.Range("G12").Value2 == 3250000
    with pytest.raises(ValueError):
        ctl.write_cell("3.250.000", "G13", kind="number")             # chuỗi không được ngầm hiểu là số


def test_formula_injection_is_neutralised(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ctl.write_cell("=HYPERLINK(\"http://x\",\"a\")", "D13")
    assert not ws.Range("D13").HasFormula and ws.Range("D13").Value2.startswith("=HYPERLINK")


def test_overwrite_needs_confirmation_and_is_undoable(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    with pytest.raises(NeedsConfirmation) as ei:
        ctl.write_cell("Giám đốc", "D2")
    assert ei.value.reason == "overwrite" and ei.value.current == "Chuyên viên"
    assert ws.Range("D2").Value2 == "Chuyên viên"                      # chưa bị đổi
    ctl.write_cell("Giám đốc", "D2", confirm_overwrite=True)
    assert ws.Range("D2").Value2 == "Giám đốc"
    r = ctl.undo()
    assert ws.Range("D2").Value2 == "Chuyên viên" and r.restored_text == "Chuyên viên"


def test_formula_cell_needs_its_own_confirmation_and_undo_restores_formula(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    with pytest.raises(NeedsConfirmation) as ei:
        ctl.write_cell(1, "H2", kind="number", confirm_overwrite=True)  # xác nhận ghi đè KHÔNG đủ cho công thức
    assert ei.value.reason == "formula"
    ctl.write_cell(1, "H2", kind="number", confirm_formula=True)
    assert not ws.Range("H2").HasFormula
    ctl.undo()
    assert ws.Range("H2").Formula == "=G2*1.1" and ws.Range("H2").Value2 == pytest.approx(11_000_000)


def test_undo_conflict_when_user_edited_afterwards(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ctl.write_cell("tạm", "D14")
    ws.Range("D14").Value2 = "người dùng sửa tiếp"
    with pytest.raises(UndoConflict):
        ctl.undo()
    assert ws.Range("D14").Value2 == "người dùng sửa tiếp"            # không mất dữ liệu mới
    ctl.undo(force=True)
    assert ws.Range("D14").Value2 is None


def test_undo_stack_order_and_empty(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ctl.write_cell("một", "D15")
    ctl.write_cell("hai", "D16")
    assert ctl.undo().address == "D16" and ctl.undo().address == "D15"
    assert ws.Range("D15").Value2 is None and ws.Range("D16").Value2 is None
    with pytest.raises(NotFound):
        ctl.undo()


def test_write_to_active_cell_when_no_address(ctl, excel):
    ctl.goto("D17")
    r = ctl.write_cell("ghi vào ô đang chọn")
    assert r.address == "D17"
    ctl.undo()


def test_write_multi_cell_range_rejected(ctl):
    with pytest.raises(WriteBlocked):
        ctl.write_cell("x", "D18:E19")


def test_write_into_merged_cell_goes_to_top_left(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Gộp")
    ctl.write_cell("mới", "B1", sheet="Gộp", confirm_overwrite=True)    # B1 nằm trong vùng gộp A1:B1
    assert ws.Range("A1").Value2 == "mới"
    ctl.undo()
    assert ws.Range("A1").Value2 == "Tiêu đề gộp"


def test_protected_sheet_and_readonly_workbook(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ws.Range("D20").Locked = False
    ws.Protect()
    try:
        with pytest.raises(WriteBlocked):
            ctl.write_cell("x", "D21")                                # ô khóa
        ctl.write_cell("được", "D20")                                  # ô mở khóa vẫn ghi được
        assert ws.Range("D20").Value2 == "được"
        ctl.undo()
    finally:
        ws.Unprotect()
    path = DATA_DIR / "ro_copy.xlsx"
    excel.ActiveWorkbook.SaveCopyAs(str(path))
    ro = excel.Workbooks.Open(str(path), False, True)                  # (UpdateLinks=False, ReadOnly=True); tham số tên bị COM động bỏ qua
    assert ro.ReadOnly
    try:
        with pytest.raises(WriteBlocked):
            ctl.write_cell("x", "A1", workbook="ro_copy")
    finally:
        ro.Close(SaveChanges=False)


def test_failed_write_leaves_cell_untouched(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    before = (ws.Range("D2").Value2, ws.Range("D2").NumberFormat)
    with pytest.raises(NeedsConfirmation):
        ctl.write_cell("x", "D2")
    assert (ws.Range("D2").Value2, ws.Range("D2").NumberFormat) == before


def test_data_validation_is_respected(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    r = ws.Range("C30")
    r.Validation.Delete()
    r.Validation.Add(3, 1, 1, "Kế toán,Văn phòng")          # danh sách
    try:
        with pytest.raises(WriteBlocked) as e:
            ctl.write_cell("Phòng ma", "C30")
        assert "Kế toán" in e.value.message and r.Value2 is None
        ctl.write_cell("Văn phòng", "C30")
        assert r.Value2 == "Văn phòng"
        ctl.undo()
    finally:
        r.Validation.Delete()
    ctl.write_cell("không có quy tắc", "C31")                 # ô không có quy tắc: ghi bình thường
    assert ws.Range("C31").Value2 == "không có quy tắc"
    ctl.undo()


def test_journal_survives_restart(ctl, excel, tmp_path):
    ctl.write_cell("lưu nhật ký", "D22")
    j2 = UndoJournal(tmp_path / "journal.jsonl")                       # mô phỏng khởi động lại ứng dụng
    assert j2.last_undoable().address == "D22"
    ctl2 = ExcelController(excel, j2)
    ctl2.undo()
    assert excel.ActiveWorkbook.Worksheets("Nhân viên").Range("D22").Value2 is None


def test_never_saves_workbooks(ctl, excel):
    wb = excel.ActiveWorkbook
    ctl.write_cell("không được tự lưu", "D23")
    assert wb.Saved is False                                           # còn thay đổi chưa lưu = ứng dụng không gọi Save
    ctl.undo()


def test_narrow_column_date_is_not_read_as_hashes(ctl, excel):
    """Range.Text trả '########' khi cột hẹp; trợ lý phải đọc được ngày thật."""
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ws.Columns("E").ColumnWidth = 3
    assert ws.Range("E2").Text.startswith("#")                       # xác nhận Excel thật sự trả ####
    c = ctl.read_cell("E2")
    assert c.text == "12/03/1985", c.text
    ws.Range("D25").NumberFormat = "General"
    r = ctl.write_cell(dt.date(1990, 1, 2), "E25", kind="date")
    assert r.new_text == "02/01/1990", r.new_text
    ctl.undo()
    ws.Columns("E").ColumnWidth = 12


def test_date_and_number_into_text_formatted_cell_stay_readable(ctl, excel):
    """Gặp trên hồ sơ thật: mọi cột định dạng Text; ghi ngày không được hiện thành số serial."""
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ws.Range("D30:D31").NumberFormat = "@"
    ctl.write_cell(dt.date(2026, 3, 15), "D30", kind="date")
    assert ws.Range("D30").Value2 == "15/03/2026"
    ctl.write_cell(25, "D31", kind="number")
    assert ws.Range("D31").Value2 == "25"
    ctl.undo(); ctl.undo()
    assert ws.Range("D30").Value2 is None and ws.Range("D31").Value2 is None


# ---------------------------------------------------------------- lọc
def test_filter_and_clear(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    r = ctl.apply_filter("phòng ban", "kế toán")
    assert r.matched_rows == 3 and r.created_autofilter and ws.FilterMode
    t = ctl.table()
    shown = [t.text(i, 1) for i in range(len(t.rows)) if t.excel_row(i) not in t.hidden_rows]
    assert shown == ["Nguyễn Văn An", "Nguyễn Văn Ân", "Phạm Thị Giang"]
    assert ctl.clear_filter() is True
    assert not ws.AutoFilterMode and not ws.FilterMode
    with pytest.raises(NotFound):
        ctl.apply_filter("phòng ban", "phòng không tồn tại")


def test_clear_filter_keeps_users_own_autofilter(ctl, excel):
    ws = excel.ActiveWorkbook.Worksheets("Nhân viên")
    ws.Range("A1:H9").AutoFilter(1)                                    # bộ lọc do người dùng tự bật
    ctl.apply_filter("phòng ban", "văn phòng")
    assert ws.FilterMode
    ctl.clear_filter()
    assert ws.AutoFilterMode and not ws.FilterMode                     # giữ mũi tên của người dùng


# ---------------------------------------------------------------- luồng COM riêng
def test_worker_thread_runs_commands_and_propagates_errors():
    created = {}

    def factory():
        app = win32com.DispatchEx("Excel.Application")
        app.Visible = False
        app.DisplayAlerts = False
        wb = app.Workbooks.Add()
        wb.Worksheets(1).Range("A1:B2").Value = (("Tên", "Phòng"), ("Nguyễn Văn An", "Kế toán"))
        created["app"] = app
        return app

    w = ExcelWorker(app_factory=factory)
    try:
        t, m = w.submit(lambda c: c.find("nguyen van an")).result(timeout=60)
        assert m[0].address == "A2"
        with pytest.raises(NotFound):
            w.submit(lambda c: c.read_cell("A1", workbook="không có")).result(timeout=30)
        assert w.submit(lambda c: c.state().active_cell).result(timeout=30)
    finally:
        w.submit(lambda c: c.app.Quit()).result(timeout=30)
        w.close()
