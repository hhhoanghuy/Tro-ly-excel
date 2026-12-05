"""Chỉnh văn bản theo cột (lỗi gặp khi thử trên hồ sơ thật) + các trường hợp KHÔNG được đổi."""
import pytest

from vea.text.column_fit import fit, proper_phrases
from vea.text.itn import Itn

NOTE = ["Bản gốc"] * 6 + ["Photo", "Photo", "Bản gốc, Photo", "Khuyết"]
QTY = ["01", "01", "02", "01", "03", "02"]
DOCNO = ["12177/QĐ-UBND", "223/QĐ-UBND", "940/BC-TCKH", "116/BC-UBND", "110/TTr-QLDA", "15/2024/HĐ-TVTK"]
AUTHOR = ["UBND Huyện Đông Anh", "UBND thị trấn Đông Anh", "UBND xã Thư Lâm\nPhòng Kinh tế", "UBND Huyện Đông Anh\nPhòng TC-KH",
          "Cty TNHH tư vấn và xây dựng Bắc Sông Hồng"]


def f(text, column, cells=None):
    return fit(text, column, cells if cells is not None else AUTHOR, {"ủy ban nhân dân": "UBND"})[0]


@pytest.mark.parametrize("heard,column,want", [
    ("bọn gốc.", NOTE, "Bản gốc"), ("bàn gốc", NOTE, "Bản gốc"), ("phô tô", NOTE, "Photo"), ("photo", NOTE, "Photo"),
    ("ốc hai", QTY, "02"), ("01", QTY, "01"), ("một", QTY, "01"), ("hai", QTY, "02"), ("mười hai", QTY, "12"),
    ("số 125/QĐ-UBND", DOCNO, "125/QĐ-UBND"),
    ("ủy ban nhân dân xã thư lâm", AUTHOR, "UBND xã Thư Lâm"),
    ("uỷ ban nhân dân huyện đồng anh", AUTHOR, "UBND Huyện Đông Anh"),
    ("phòng kinh tế xã thư lâm", AUTHOR, "Phòng Kinh tế xã Thư Lâm"),
])
def test_fixes_seen_on_the_real_file(heard, column, want):
    assert f(heard, column) == want


@pytest.mark.parametrize("heard,column", [
    ("Bị mất một trang, chờ bổ sung sau", NOTE),     # ghi chú dài: không ép về giá trị sẵn có
    ("Thất lạc", NOTE),                              # giá trị mới, không giống giá trị nào
    ("Ba bộ hồ sơ", QTY),
    ("Số hóa tài liệu", DOCNO),
])
def test_new_content_is_kept(heard, column):
    assert f(heard, column, []) == heard


def test_unknown_number_word_is_not_guessed():
    assert f("mốc hai", QTY, []) == "Mốc hai"         # không phải cách nghe nhầm "không" đã biết → giữ nguyên để người dùng thấy


def test_capitalises_first_letter_and_reports_changes():
    text, notes = fit("quyết định về việc phê duyệt", ["x"] * 3, [], {})
    assert text == "Quyết định về việc phê duyệt" and notes == []
    assert fit("bọn gốc", NOTE, [], {})[1]


def test_proper_phrases_come_from_the_table():
    p = proper_phrases(AUTHOR)
    assert "Thư Lâm" in p and "Huyện Đông Anh" in p and "Bắc Sông Hồng" in p


def test_dropped_nam_in_date_is_recovered():
    itn = Itn()
    assert itn("mùng năm tháng năm hai nghìn không trăm hai mươi sáu").text == "05/05/2026"
    assert itn("mùng năm tháng năm năm hai nghìn không trăm hai mươi sáu").text == "05/05/2026"
