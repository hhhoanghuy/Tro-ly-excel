"""Kiểm thử phần thuần Python của lớp Excel (không cần Excel)."""
import datetime as dt

import pytest
import pywintypes

from vea.excel import (Ambiguous, ExcelBusy, NotFound, Table, UndoJournal)
from vea.excel.controller import retrying
from vea.excel.textutil import (cell_address, col_letters, col_number, excel_would_reinterpret, normalize, parse_cell, to_text)


def make_table():
    headers = ["Mã NV", "Họ tên", "Phòng ban", "Ngày sinh", "Số điện thoại"]
    rows = [
        ["NV001", "Nguyễn Văn An", "Kế toán", dt.datetime(1985, 3, 12), "0912345678"],
        ["NV002", "Nguyễn Văn Ân", "Kế toán", None, "0912345679"],
        ["NV003", "Nguyễn Văn Ấn", "Tổ chức hành chính", dt.datetime(1990, 1, 5), None],
        ["NV004", "Trần Thị Thu Trang", "Văn phòng", None, "0987000111"],
        [None, None, None, None, None],
        ["NV006", "Phạm Thị Giang", "Kế toán", dt.datetime(1979, 7, 30), "0900000001"],
    ]
    t = Table("DS", headers, rows, first_row=2, first_col=1, header_row=1)
    t.hidden_rows = {7}
    return t


def test_normalize_and_text():
    assert normalize("  Uỷ  ban,  nhân-dân! ") == "ủy ban nhân dân"
    assert normalize("Hoà Bình") == normalize("Hòa Bình") == "hòa bình"
    assert normalize("Thuỷ") == normalize("Thủy") == "thủy"
    assert normalize("quỳnh") == "quỳnh" and normalize("Quý") == "quý"      # qu + y: không đổi
    assert normalize("khoẻ") == "khỏe" and normalize("hoàng") == "hoàng"     # vần có phụ âm cuối: không đổi
    assert normalize("Nguyễn Văn Ân", tones=False) == "nguyen van an"
    assert normalize("Đặng") != normalize("Dặng") and normalize("Đặng", tones=False) == "dang"
    assert to_text(12.0) == "12" and to_text(1.5) == "1.5" and to_text(None) == "" and to_text(True) == "TRUE"
    assert to_text(dt.datetime(1985, 3, 12)) == "12/03/1985"
    assert to_text(dt.datetime(2026, 1, 2, 8, 30)) == "02/01/2026 08:30"


def test_addresses():
    assert col_letters(1) == "A" and col_letters(26) == "Z" and col_letters(27) == "AA" and col_letters(703) == "AAA"
    assert col_number("AA") == 27 and col_number("xfd") == 16384
    assert parse_cell("$B$12") == (12, 2) and parse_cell("aa3") == (3, 27)
    assert cell_address(12, 2) == "B12"
    with pytest.raises(ValueError):
        parse_cell("12B")


@pytest.mark.parametrize("text,expected", [
    ("0912345678", True), ("05/03/1978", True), ("1-2", True), ("=SUM(1)", True), ("+84912", True), ("12:30", True),
    ("true", True), ("0101234567", True), ("125.000.000", True), ("97,5%", True),
    ("Nguyễn Văn An", False), ("NV0125", False), ("Phòng Kế toán", False), ("", False), ("12 Hàng Bông", False)])
def test_excel_would_reinterpret(text, expected):
    assert excel_would_reinterpret(text) is expected


def test_find_column_tolerant():
    t = make_table()
    assert t.find_column("ngày sinh") == 3
    assert t.find_column("Ngay sinh") == 3          # không dấu
    assert t.find_column("phòng ban") == 2
    assert t.find_column("điện thoại") == 4         # chứa từ
    assert t.find_column("so dien thoai") == 4
    with pytest.raises(NotFound):
        t.find_column("địa chỉ")
    # STT nghe sai nhẹ vẫn ra đúng cột (ngưỡng 75), nhưng từ không liên quan thì không
    assert t.find_column("nghề sinh") == 3 and t.find_column("phòng bang") == 2
    for unrelated in ("lương cơ bản", "xin chào", "quê quán", "hợp đồng"):
        with pytest.raises(NotFound):
            t.find_column(unrelated)


def test_find_column_ambiguous():
    t = Table("S", ["Tên", "Tên đệm", "Tên gọi"], [], 2, 1, 1)
    with pytest.raises(Ambiguous):
        t.find_column("tên gọi đệm", threshold=60)


def test_search_exact_tone_and_fuzzy():
    t = make_table()
    m = t.search("Nguyễn Văn An")
    assert m[0].excel_row == 2 and m[0].score == 100 and m[0].address == "B2"
    # cùng khác dấu: An / Ân / Ấn phải phân biệt được khi người dùng nói đủ dấu
    assert [x.address for x in t.search("Nguyễn Văn Ân")][0] == "B3"
    assert [x.address for x in t.search("Nguyễn Văn Ấn")][0] == "B4"
    # nghe sai nhẹ vẫn ra đúng người
    assert t.search("phạm thị giàng")[0].address == "B7"
    # không tồn tại
    assert t.search("Hoàng Quốc Vinh") == []
    # giới hạn theo cột
    assert all(x.col_index == 2 for x in t.search("kế toán", columns=[2]))
    assert len(t.search("kế toán", columns=[2])) == 3


def test_search_words_in_longer_cell_and_hidden():
    t = make_table()
    assert t.search("Thu Trang")[0].address == "B5"      # chứa đủ các từ
    visible = t.search("Phạm Thị Giang", include_hidden=False)
    assert visible == []                                  # dòng 7 đang ẩn
    assert t.search("Phạm Thị Giang", include_hidden=True)


def test_find_empty_skips_blank_rows():
    t = make_table()
    assert t.find_empty(3) == [1, 3]                      # NV002, NV004 – dòng trống hẳn (index 4) bị bỏ qua
    assert [t.excel_row(r) for r in t.find_empty(4)] == [4]


def test_rows_where_and_record():
    t = make_table()
    assert t.rows_where(2, "ke toan") == [0, 1, 5]
    rec = t.record(0)
    assert rec["Họ tên"] == "Nguyễn Văn An" and rec["Ngày sinh"] == "12/03/1985"


def test_journal_roundtrip_and_corruption(tmp_path):
    p = tmp_path / "j.jsonl"
    j = UndoJournal(p)
    e1 = j.add(workbook="a.xlsx", sheet="S", address="B2", old_formula="", old_number_format="General", old_prefix="",
               new_formula="x", kind="text")
    e2 = j.add(workbook="a.xlsx", sheet="S", address="B3", old_formula="old", old_number_format="@", old_prefix="'",
               new_formula="y", kind="text")
    assert j.last_undoable().id == e2.id
    j.mark_undone(e2)
    assert j.last_undoable().id == e1.id
    with p.open("a", encoding="utf-8") as f:
        f.write('{"id": 99, "workb')                       # ghi dở do sự cố
    j2 = UndoJournal(p)
    assert [e.id for e in j2.entries] == [1, 2]
    assert j2.entries[1].undone and not j2.entries[0].undone
    assert j2.add(workbook="a", sheet="S", address="A1", old_formula="", old_number_format="General", old_prefix="",
                  new_formula="z", kind="text").id == 3


def test_retrying_reports_busy_instead_of_silently_failing(monkeypatch):
    monkeypatch.setattr("vea.excel.controller.time.sleep", lambda s: None)
    calls = {"n": 0}

    @retrying
    def always_busy():
        calls["n"] += 1
        raise pywintypes.com_error(-2147418111, "Call was rejected by callee.", None, None)

    with pytest.raises(ExcelBusy):
        always_busy()
    assert calls["n"] == 8

    n = {"i": 0}

    @retrying
    def recovers():
        n["i"] += 1
        if n["i"] < 3:
            raise pywintypes.com_error(-2147417846, "busy", None, None)
        return "ok"

    assert recovers() == "ok"

    # Excel bị hộp thoại chặn: COM động ném AttributeError thay vì com_error → vẫn phải là "Excel đang bận"
    @retrying
    def blocked_dialog():
        raise AttributeError("Excel.Application.Workbooks")

    with pytest.raises(ExcelBusy):
        blocked_dialog()

    @retrying
    def blocked_unknown():
        raise AttributeError("<unknown>.Application")

    with pytest.raises(ExcelBusy):
        blocked_unknown()

    @retrying
    def genuine_bug():
        raise AttributeError("'NoneType' object has no attribute 'foo'")      # lỗi lập trình thật: KHÔNG được nuốt thành "bận"

    with pytest.raises(AttributeError):
        genuine_bug()

    @retrying
    def other_error():
        raise pywintypes.com_error(-2147352567, "lỗi khác", None, None)

    with pytest.raises(pywintypes.com_error):
        other_error()
