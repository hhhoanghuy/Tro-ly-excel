"""Thao tác bằng giọng (ghi, sửa, xóa, tiến, lùi, đổi dòng, duyệt kết quả), có trả lời bằng giọng, và màn hình quy chuẩn."""
import pytest

from test_assistant import FakeTts, build_excel, cell
from vea.excel import ExcelWorker, UndoJournal
from vea.speech.assistant import Assistant
from vea.speech.commands import parse


@pytest.mark.parametrize("text,name,params", [
    ("ghi", "WRITE_PENDING", {}), ("ghi lại", "WRITE_PENDING", {}), ("ghi vào", "WRITE_PENDING", {}),
    ("ghi là bản gốc", "WRITE_TEXT", {"value": "bản gốc"}), ("sửa thành bản gốc", "EDIT", {"value": "bản gốc"}),
    ("sửa ô này thành photo", "EDIT", {"value": "photo"}), ("sửa", "EDIT_HINT", {}),
    ("xóa", "CLEAR_CELL", {}), ("xóa ô", "CLEAR_CELL", {}), ("xóa ô này", "CLEAR_CELL", {}), ("xóa nội dung", "CLEAR_CELL", {}),
    ("tiến", "MOVE", {"direction": "right", "count": 1}), ("lùi", "MOVE", {"direction": "left", "count": 1}),
    ("tiến hai ô", "MOVE", {"direction": "right", "count": 2}),
    ("đến dòng bốn mươi", "GOTO_ROW", {"row": 40}), ("sang dòng năm", "GOTO_ROW", {"row": 5}), ("dòng 12", "GOTO_ROW", {"row": 12}),
    ("dòng trống", "GOTO_EMPTY_ROW", {}), ("xuống dòng mới", "GOTO_EMPTY_ROW", {}),
    ("kết quả tiếp theo", "NEXT_RESULT", {}), ("kết quả trước", "PREV_RESULT", {}), ("trợ giúp", "HELP", {}),
    ("xóa bộ lọc", "CLEAR_FILTER", {}), ("xuống dòng", "MOVE", {"direction": "down", "count": 1}),
])
def test_new_voice_commands(text, name, params):
    it = parse(text)
    assert it.name == name, it
    for k, v in params.items():
        assert it.params[k] == v, it


@pytest.mark.parametrize("text", ["xóa dòng này", "xóa toàn bộ dữ liệu", "xóa sheet", "ghi chú họp lúc ba giờ chiều"])
def test_destructive_or_ordinary_phrases_still_ignored(text):
    assert parse(text).name == "UNKNOWN"


@pytest.fixture(scope="module")
def worker(tmp_path_factory):
    w = ExcelWorker(journal=UndoJournal(tmp_path_factory.mktemp("vo") / "j.jsonl"), app_factory=build_excel)
    w.submit(lambda c: c.state()).result(timeout=90)
    yield w
    try:
        w.submit(lambda c: c.app.Quit()).result(timeout=30)
    finally:
        w.close()


@pytest.fixture
def bot(worker):
    worker.submit(lambda c: (c.app.ActiveSheet.Range("D12:D30").ClearContents(), c.goto("D12"), c.journal.entries.clear())).result(timeout=30)
    tts = FakeTts()
    a = Assistant(None, tts, worker)
    a.said = tts.said
    yield a
    a.close()


def active(worker):
    return worker.submit(lambda c: c.state().active_cell).result(timeout=30)


def say(bot, text):
    before = len(bot.said)
    r = bot.handle_text(text, "command")
    assert len(bot.said) - before == (1 if r.speak else 0), (text, bot.said[before:])     # trả lời đúng MỘT lần
    return r


def test_every_operation_answers_by_voice(bot):
    for text in ("ghi là thử", "tiến", "lùi", "xuống dòng", "lên dòng", "đến dòng hai", "dòng trống", "đọc ô đang chọn",
                 "đọc dòng hiện tại", "tìm nguyễn văn an", "kết quả tiếp theo", "kết quả trước", "hoàn tác", "trợ giúp",
                 "bỏ lọc", "sửa", "xóa", "hôm nay trời đẹp"):
        r = say(bot, text)
        assert r.speak, text


def test_dictation_is_acknowledged_by_voice(bot):
    bot.handle_text("bản gốc", "dictation")
    assert bot.said[-1] == "Đã nhận."


def test_edit_asks_then_replaces_and_undo_restores(bot, worker):
    say(bot, "đến dòng hai")                          # D2 = "Chuyên viên"
    r = say(bot, "sửa thành giám đốc")
    assert r.kind == "confirm" and cell(worker, "D2") == "Chuyên viên"
    say(bot, "đồng ý")
    assert cell(worker, "D2") == "Giám đốc"
    say(bot, "hoàn tác")
    assert cell(worker, "D2") == "Chuyên viên"


def test_confirmation_writes_the_cell_that_was_asked_about_even_if_user_moved(bot, worker):
    say(bot, "đến dòng hai")
    say(bot, "sửa thành giám đốc")
    worker.submit(lambda c: c.goto("D3")).result(timeout=30)          # người dùng bấm sang ô khác trước khi trả lời
    say(bot, "đồng ý")
    assert cell(worker, "D2") == "Giám đốc" and cell(worker, "D3") == "Kế toán trưởng"
    say(bot, "hoàn tác")


def test_delete_always_asks_and_can_be_undone(bot, worker):
    say(bot, "đến dòng hai")
    r = say(bot, "xóa ô")
    assert r.kind == "confirm" and "Chuyên viên" in r.speak and cell(worker, "D2") == "Chuyên viên"
    say(bot, "hủy")
    assert cell(worker, "D2") == "Chuyên viên"
    say(bot, "xóa ô")
    assert "Đã xóa ô D2" in say(bot, "đồng ý").speak and cell(worker, "D2") is None
    say(bot, "hoàn tác")
    assert cell(worker, "D2") == "Chuyên viên"


def test_row_change_and_empty_row(bot, worker):
    say(bot, "đến dòng bốn")
    assert active(worker) == "D4"
    say(bot, "tiến")
    assert active(worker) == "E4"
    say(bot, "lùi")
    say(bot, "dòng trống")
    assert active(worker) == "D7"                      # dữ liệu mẫu có 5 dòng (2–6)


def test_next_and_previous_result(bot, worker):
    say(bot, "tìm kế toán")
    assert "2 trên" in say(bot, "kết quả tiếp theo").speak
    assert "1 trên" in say(bot, "kết quả trước").speak
    assert "đầu tiên" in say(bot, "kết quả trước").speak
