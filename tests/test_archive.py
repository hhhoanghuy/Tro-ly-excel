"""Kho hồ sơ: quét thư mục nhiều cấp (dữ liệu giả cùng mẫu), tìm, hộp, mở đúng dòng. File gốc không bị đổi."""
import hashlib

import openpyxl
import pytest

from test_assistant import FakeTts
from vea.archive import ArchiveIndex
from vea.speech.assistant import Assistant
from vea.speech.commands import parse

HEAD = ["STT", "Số, ký hiệu văn bản", "Ngày tháng văn bản", "Tác giả \nvăn bản", "Trích yếu nội dung văn bản ", "Số lượng bản", "Hộp số", "Ghi chú"]


def dossier(path, number, project, docs):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([f"HỒ SƠ SỐ: {number}\nDự án: {project}"])
    ws.append(HEAD)
    ws.append(["A. Các văn bản pháp lý chung"])
    for i, (code, date, author, summary) in enumerate(docs, 1):
        ws.append([f"{i:02d}", code, date, author, summary, "01", "", "Bản gốc"])
    ws.append([f"{len(docs) + 1:02d}"])                  # dòng chỉ điền sẵn STT: không tính là văn bản
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    root = tmp_path_factory.mktemp("kho")
    docs_a = [("225/QĐ-UBND", "22/08/2024", "UBND thị trấn", "Quyết định\nVề việc phê duyệt dự toán chiếu sáng"),
              ("15/TTr-QLDA", "05/09/2024", "Ban QLDA", "Tờ trình đề nghị phê duyệt kế hoạch lựa chọn nhà thầu")]
    docs_b = [("90/QĐ-UBND", "22/05/2025", "UBND huyện", "Quyết định phê duyệt quyết toán nhà văn hoá"),
              ("225/BC-TCKH", "01/01/2025", "Phòng TC-KH", "Báo cáo thẩm định")]
    dossier(root / "2024" / "Vân Hà" / "Hồ sơ số 38 Chiếu sáng.xlsx", 38, "Cải tạo hệ thống chiếu sáng thôn Vân Điềm", docs_a)
    dossier(root / "2025" / "Hồ sơ số 42 Nhà văn hoá.xlsx", 42, "Chỉnh trang nhà văn hoá khu chợ Kim", docs_b)
    dossier(root / "sao lưu" / "Hồ sơ số 38 Chiếu sáng.xlsx", 38, "Cải tạo hệ thống chiếu sáng thôn Vân Điềm", docs_a)
    dossier(root / "node_modules" / "rác.xlsx", 1, "Không được quét", docs_a)
    (root / "~$tạm.xlsx").write_bytes(b"khoa")
    (root / "hỏng.xlsx").write_bytes(b"khong phai excel")
    cat = openpyxl.Workbook()
    ws = cat.active
    ws.append(["Hồ sơ số tạm ", "Số chính thức", "TIÊU ĐỀ HỒ SƠ (TÊN DỰ ÁN)", "BẢNG CHỮ VIẾT TẮT", "HỘP SỐ", "Hồ sơ từ", "Hồ sơ đến"])
    for box in (48, 49):
        ws.append(["09", "18", "XÂY DỰNG NHÀ VĂN HÓA KHU CHỢ KIM", "VH", box, 1, 40])
    ws.append(["10", "19", "CHIẾU SÁNG THÔN VÂN ĐIỀM", "CS", 50, 1, 9])
    cat.save(root / "danh mục.xlsx")
    before = {p: hashlib.sha1(p.read_bytes()).hexdigest() for p in root.rglob("*.xlsx")}
    index = ArchiveIndex(tmp_path_factory.mktemp("db") / "index.db")
    report = index.scan(root)
    return index, root, report, before


def test_scan_counts_skips_junk_and_never_modifies_files(archive):
    index, root, report, before = archive
    assert report.dossiers == 3 and report.documents == 6 and report.catalogs == 1
    assert [p for p in report.failed if "hỏng" in p] and len(report.failed) == 1
    assert {p: hashlib.sha1(p.read_bytes()).hexdigest() for p in root.rglob("*.xlsx")} == before


def test_search_by_number_words_and_no_diacritics(archive):
    index, *_ = archive
    hits = index.search_documents("quyết định 225")
    assert hits[0].so_kh == "225/QĐ-UBND" and hits[0].dossier == "38" and hits[0].row == 4 and hits[0].copies == 2   # gộp bản sao lưu
    assert index.search_documents("tim to trinh ke hoach lua chon nha thau")[0].so_kh == "15/TTr-QLDA"
    assert index.search_documents("quyết toán nhà văn hoá")[0].so_kh == "90/QĐ-UBND"
    assert index.search_documents("hoàn toàn không có") == [] and index.search_documents("tìm văn bản") == []


def test_one_misheard_word_still_finds(archive):
    index, *_ = archive
    assert index.search_documents("kế hoạch lựa chọn nhà thâu")[0].so_kh == "15/TTr-QLDA"


def test_box_lookup_comes_from_catalog(archive):
    index, *_ = archive
    [b] = index.find_boxes("hồ sơ nhà văn hóa khu chợ Kim")
    assert b.number == "18" and b.boxes == ["48", "49"] and b.source == "danh mục.xlsx"


def test_rescan_only_reads_changes_and_drops_deleted(archive):
    index, root, *_ = archive
    again = index.scan(root)
    assert again.updated == 0 and again.removed == 0
    (root / "sao lưu" / "Hồ sơ số 38 Chiếu sáng.xlsx").unlink()
    after = index.scan(root)
    assert after.removed == 1 and after.dossiers == 2 and index.search_documents("quyết định 225")[0].copies == 1


@pytest.mark.parametrize("text,name,query", [
    ("tìm trong kho chiếu sáng vân điềm", "SEARCH_ARCHIVE", "chiếu sáng vân điềm"),
    ("tìm quyết định 225", "SEARCH_ARCHIVE", "quyết định 225"),
    ("tìm hồ sơ nhà văn hoá", "SEARCH_ARCHIVE", "hồ sơ nhà văn hóa"),
    ("hồ sơ nhà văn hoá khu chợ kim ở hộp nào", "FIND_BOX", "hồ sơ nhà văn hóa khu chợ kim"),
    ("tìm nguyễn văn an", "FIND", "nguyễn văn an"),                      # vẫn là tìm trong sheet đang mở
])
def test_voice_commands(text, name, query):
    from vea.excel.textutil import normalize
    it = parse(text)
    assert it.name == name and normalize(it.params["query"]) == normalize(query), it


def test_open_result_commands():
    assert parse("mở kết quả 2").params == {"number": 2} and parse("mở hồ sơ").params == {"number": None}
    assert parse("mở kết quả số hai").params == {"number": 2}
    assert parse("đóng excel").name == "UNKNOWN"


def test_assistant_answers_by_voice_browses_and_opens(archive):
    index, root, *_ = archive
    opened, events, tts = [], [], FakeTts()
    a = Assistant(None, tts, None, ui=lambda k, **d: events.append((k, d)), archive=index)
    a.open_hit = opened.append
    r = a.handle_text("tìm quyết định phê duyệt", "command")
    assert r.speak.startswith("Tìm thấy 2 văn bản. Đầu tiên:") and tts.said[-1].startswith("Tìm thấy") and events[0][0] == "archive"
    assert a.handle_text("kết quả tiếp theo", "command").speak.startswith("Kết quả 2:")
    r = a.handle_text("mở kết quả 1", "command")
    assert "Đã mở hồ sơ số" in r.speak and opened[0].so_kh.endswith("QĐ-UBND")
    assert "hộp 50" in a.handle_text("hồ sơ chiếu sáng thôn vân điềm ở hộp nào", "command").speak
    a.close()


def test_open_workbook_selects_the_row(archive):
    win32com = pytest.importorskip("win32com.client")
    from vea.excel import ExcelController
    index, root, *_ = archive
    hit = index.search_documents("quyết toán nhà văn hoá")[0]
    app = win32com.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    try:
        c = ExcelController(app)
        c.open_workbook(hit.path, hit.row)
        assert app.ActiveCell.Row == hit.row and app.ActiveSheet.Cells(hit.row, 2).Value == hit.so_kh
        c.open_workbook(hit.path, hit.row)                           # đang mở rồi: không mở thêm
        assert app.Workbooks.Count == 1
    finally:
        for i in range(app.Workbooks.Count, 0, -1):
            app.Workbooks(i).Close(False)
        app.Quit()


def test_saying_ho_so_returns_dossiers_not_documents(archive):
    index, *_ = archive
    [h] = index.search_dossiers("hồ sơ nhà văn hoá khu chợ kim")
    assert h.dossier == "42" and "(2 văn bản)" in h.trich_yeu
    tts = FakeTts()
    a = Assistant(None, tts, None, archive=index)
    r = a.handle_text("tìm hồ sơ chiếu sáng thôn vân điềm", "command")
    assert r.speak.startswith("Tìm thấy 1 hồ sơ.") and "hồ sơ số 38" in r.speak
    a.close()
