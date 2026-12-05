"""Đổi số thứ tự bằng giọng: chuyển cả văn bản, STT giữ nguyên, dòng tiêu đề mục đứng yên, hỏi trước, hoàn tác cả lần."""
import pytest

win32com = pytest.importorskip("win32com.client")

from test_assistant import FakeTts
from vea.excel import ExcelWorker, UndoJournal
from vea.speech.assistant import Assistant
from vea.speech.commands import parse

DATA = [("STT", "Số, ký hiệu", "Trích yếu"), ("15", "A/15", "Mười lăm"), ("16", "A/16", "Mười sáu"), ("B. Hồ sơ thanh toán", "", ""),
        ("17", "15/2024/TT", "Biên bản thương thảo"), ("18", "225/QĐ-UBND", "Quyết định chỉ định thầu"), ("19", "", "Khuyết số"),
        ("20", "A/20", "Hai mươi")]


def build():
    app = win32com.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    ws = app.Workbooks.Add().Worksheets(1)
    ws.Range("A1:C100").NumberFormat = "@"          # như hồ sơ thật: mọi ô định dạng Text
    ws.Range("A1:C8").Value = tuple(DATA)
    return app


@pytest.fixture(scope="module")
def worker(tmp_path_factory):
    w = ExcelWorker(journal=UndoJournal(tmp_path_factory.mktemp("mv") / "j.jsonl"), app_factory=build)
    w.submit(lambda c: c.state()).result(timeout=90)
    yield w
    try:
        w.submit(lambda c: c.app.Quit()).result(timeout=30)
    finally:
        w.close()


@pytest.fixture
def bot(worker):
    def reset(c):
        c.app.ActiveSheet.Range("A1:C8").Value = tuple(DATA)
        c.journal.entries.clear()
    worker.submit(reset).result(timeout=30)
    tts = FakeTts()
    a = Assistant(None, tts, worker)
    a.said = tts.said
    yield a
    a.close()


def grid(worker):
    v = worker.submit(lambda c: c.app.ActiveSheet.Range("A1:C8").Value).result(timeout=30)
    return [tuple(x or "" for x in row) for row in v]


@pytest.mark.parametrize("text,source,target", [
    ("chuyển số thứ tự mười bảy xuống mười tám", 17, 18), ("chuyển số thứ tự 17 xuống 18", 17, 18),
    ("đổi số thứ tự hai mươi lên mười bảy", 20, 17), ("chuyển số mười bảy xuống số mười tám", 17, 18),
    ("chuyển số thứ tự năm xuống sáu", 5, 6),
])
def test_parse_move_item(text, source, target):
    it = parse(text)
    assert it.name == "MOVE_ITEM" and it.params == {"source": source, "target": target} and it.state_changing, it


def test_asks_first_then_swaps_content_keeps_numbers_and_answers(bot, worker):
    before = grid(worker)
    r = bot.handle_text("chuyển số thứ tự 17 xuống 18", "command")
    assert r.kind == "confirm" and "Biên bản thương thảo" in r.speak and grid(worker) == before
    r = bot.handle_text("đồng ý", "command")
    assert r.speak == "Hoàn tất đổi số thứ tự." and bot.said[-1] == r.speak
    g = grid(worker)
    assert g[4] == ("17", "225/QĐ-UBND", "Quyết định chỉ định thầu") and g[5] == ("18", "15/2024/TT", "Biên bản thương thảo")
    assert g[:4] == before[:4] and g[6:] == before[6:]
    r = bot.handle_text("hoàn tác", "command")
    assert r.speak == "Đã hoàn tác đổi số thứ tự." and grid(worker) == before      # một lần "hoàn tác" trả lại tất cả


def test_long_move_shifts_items_and_leaves_section_row(bot, worker):
    before = grid(worker)
    r = bot.handle_text("chuyển số thứ tự 15 xuống 18", "command")
    assert "mục khác" in r.speak and "4 dòng" in r.speak
    bot.handle_text("đồng ý", "command")
    g = grid(worker)
    assert [x[1] for x in g] == ["Số, ký hiệu", "A/16", "15/2024/TT", "", "225/QĐ-UBND", "A/15", "", "A/20"]
    assert [x[0] for x in g] == [x[0] for x in before] and g[3] == before[3]


def test_cancel_changes_nothing(bot, worker):
    before = grid(worker)
    bot.handle_text("chuyển số thứ tự 20 lên 17", "command")
    bot.handle_text("hủy", "command")
    assert grid(worker) == before


def test_missing_number_and_formula_are_refused_without_changes(bot, worker):
    before = grid(worker)
    r = bot.handle_text("chuyển số thứ tự 17 xuống 99", "command")
    assert r.kind == "error" and "99" in r.speak and grid(worker) == before
    worker.submit(lambda c: (setattr(c.app.ActiveSheet.Range("C6"), "NumberFormat", "General"),
                             setattr(c.app.ActiveSheet.Range("C6"), "Formula", "=1+1"))).result(timeout=30)
    r = bot.handle_text("chuyển số thứ tự 17 xuống 18", "command")
    assert r.kind == "error" and "công thức" in r.speak and grid(worker)[4] == before[4]
    worker.submit(lambda c: setattr(c.app.ActiveSheet.Range("C6"), "NumberFormat", "@")).result(timeout=30)


def test_undo_refuses_when_user_edited_one_of_the_cells(bot, worker):
    bot.handle_text("chuyển số thứ tự 17 xuống 18", "command")
    bot.handle_text("đồng ý", "command")
    worker.submit(lambda c: setattr(c.app.ActiveSheet.Range("C6"), "Value2", "người dùng sửa")).result(timeout=30)
    r = bot.handle_text("hoàn tác", "command")
    assert r.kind == "error" and grid(worker)[5][2] == "người dùng sửa" and grid(worker)[4][1] == "225/QĐ-UBND"   # không đổi gì
