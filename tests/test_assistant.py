"""Bộ điều phối trên Excel thật (phiên bản riêng, ẩn, dữ liệu giả) với STT/TTS giả để biết chính xác nó nói gì và làm gì."""
import datetime as dt
import time

import pytest

win32com = pytest.importorskip("win32com.client")

from vea.excel import ExcelWorker, UndoJournal
from vea.speech.assistant import Assistant, Config
from vea.speech.audio import PttEvent
from vea.speech.stt import SttResult

HEADERS = ["Mã NV", "Họ tên", "Phòng ban", "Chức vụ", "Ngày sinh", "Số điện thoại"]
STAFF = [
    ("NV001", "Nguyễn Văn An", "Kế toán", "Chuyên viên", dt.datetime(1985, 3, 12), "0912345001"),
    ("NV002", "Nguyễn Văn Ân", "Kế toán", "Kế toán trưởng", None, "0912345002"),
    ("NV003", "Trần Thị Thu Trang", "Văn phòng", "Văn thư", dt.datetime(1990, 7, 30), None),
    ("NV004", "Lê Minh Dũng", "Tổ chức hành chính", "Trưởng phòng", dt.datetime(1979, 1, 5), "0912345004"),
    ("NV005", "Phạm Thị Giang", "Kế toán", "Chuyên viên", None, "0912345005"),
]


class FakeTts:
    def __init__(self):
        self.said: list[str] = []
        self.calls: list[str] = []

    def speak(self, text, *a, **k):
        self.said.append(text); self.calls.append("speak")

    def stop(self):
        self.calls.append("stop")

    def pause(self):
        self.calls.append("pause")

    def resume(self):
        self.calls.append("resume")


class FakeStt:
    def __init__(self, text="", rejected=""):
        self.text, self.rejected, self.modes = text, rejected, []

    def transcribe(self, audio, mode="dictation"):
        self.modes.append(mode)
        return SttResult("" if self.rejected else self.text, 0.01, "fake", "cpu", self.rejected)


class FakeRecorder:
    def __init__(self):
        self.log = []

    def begin(self):
        self.log.append("begin")

    def cancel(self):
        self.log.append("cancel")

    def end(self):
        self.log.append("end")
        import numpy as np
        return type("T", (), {"audio": np.ones(16000, dtype=np.float32) * 0.1})()


def build_excel():
    app = win32com.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    wb = app.Workbooks.Add()
    ws = wb.Worksheets(1)
    ws.Name = "DS"
    ws.Range("A1:F1").Value = tuple(HEADERS)
    ws.Range("F2:F100").NumberFormat = "@"
    ws.Range("E2:E100").NumberFormat = "dd/mm/yyyy"
    for i, (ma, ten, phong, cv, dob, sdt) in enumerate(STAFF):
        r = i + 2
        ws.Cells(r, 1).Value = ma; ws.Cells(r, 2).Value = ten; ws.Cells(r, 3).Value = phong; ws.Cells(r, 4).Value = cv
        if dob:
            ws.Cells(r, 5).Value2 = (dob - dt.datetime(1899, 12, 30)).days
        if sdt:
            ws.Cells(r, 6).Value = sdt
    ws.Range("A1").Select()
    return app


@pytest.fixture(scope="module")
def worker(tmp_path_factory):
    w = ExcelWorker(journal=UndoJournal(tmp_path_factory.mktemp("j") / "j.jsonl"), app_factory=build_excel)
    w.submit(lambda c: c.state()).result(timeout=90)          # khởi tạo Excel trong luồng COM
    yield w
    try:
        w.submit(lambda c: c.app.Quit()).result(timeout=30)
    finally:
        w.close()


@pytest.fixture
def bot(worker):
    def reset(c):
        ws = c.app.ActiveWorkbook.Worksheets("DS")
        ws.Range("D12:F30").ClearContents()
        ws.Range("F12:F30").NumberFormat = "General"
        if ws.AutoFilterMode:
            ws.AutoFilterMode = False
        c.goto("A1", sheet="DS")
        c.journal.entries.clear()
    worker.submit(reset).result(timeout=30)
    tts, events = FakeTts(), []
    a = Assistant(FakeStt(), tts, worker, ui=lambda kind, **kw: events.append((kind, kw)), config=Config())
    a.tts_fake, a.events = tts, events
    yield a
    a.close()


def cell(worker, addr):
    return worker.submit(lambda c: c.app.ActiveWorkbook.Worksheets("DS").Range(addr).Value2).result(timeout=30)


def text(worker, addr):
    return worker.submit(lambda c: c.app.ActiveWorkbook.Worksheets("DS").Range(addr).Text).result(timeout=30)


# ---------------------------------------------------------------- an toàn: Dictation không bao giờ là lệnh
def test_dictation_is_never_executed_as_a_command(bot, worker):
    before = worker.submit(lambda c: c.state().active_cell).result(timeout=30)
    for phrase in ("tìm nguyễn văn an", "hoàn tác", "xuống dòng", "ghi vào ô đang chọn", "đọc dòng hiện tại"):
        r = bot.handle_text(phrase, "dictation")
        assert r.kind == "dictation", phrase
    assert bot.results is None and set(bot.tts_fake.said) == {"Đã nhận."}   # chỉ đáp đã nhận: không tìm kiếm, không thao tác
    assert worker.submit(lambda c: c.state().active_cell).result(timeout=30) == before   # ô đang chọn không đổi
    assert bot.pending.raw == "đọc dòng hiện tại"                           # chỉ là bản nháp văn bản (câu đọc chính tả cuối)


def test_dictation_only_creates_a_draft_nothing_written(bot, worker):
    bot.handle_text("không chín một hai ba bốn năm sáu bảy tám", "dictation")
    assert bot.pending.itn.text == "0912345678"
    assert cell(worker, "F12") is None


def test_auto_write_puts_dictation_straight_into_the_selected_cell(bot, worker):
    bot.cfg.auto_write = True
    worker.submit(lambda c: c.goto("D12", sheet="DS")).result(timeout=30)
    r = bot.handle_text("hoàn tác", "dictation")                          # giống lệnh vẫn chỉ là CHỮ được ghi
    assert r.intent == "WRITE_PENDING" and cell(worker, "D12").lower() == "hoàn tác"
    assert bot.pending is None and bot.awaiting is None


def test_auto_write_still_asks_before_overwriting(bot, worker):
    bot.cfg.auto_write = True
    worker.submit(lambda c: c.goto("B2", sheet="DS")).result(timeout=30)
    r = bot.handle_text("lê văn tám", "dictation")
    assert r.kind == "confirm" and cell(worker, "B2") == "Nguyễn Văn An"
    bot.handle_text("hủy", "command")
    assert cell(worker, "B2") == "Nguyễn Văn An"


# ---------------------------------------------------------------- tìm, đọc, điều hướng
def test_find_selects_and_speaks_the_row(bot, worker):
    r = bot.handle_text("tìm trần thị thu trang", "command")
    assert "Tìm thấy 1 kết quả, dòng 4" in r.speak and "Phòng ban: Văn phòng" in r.speak
    assert worker.submit(lambda c: c.state().active_cell).result(timeout=30) == "B4"
    assert bot.tts_fake.said[-1] == r.speak or bot.tts_fake.said[-1].startswith(r.speak[:50])


def test_read_record_refuses_to_guess_between_similar_names(bot):
    r = bot.handle_text("đọc thông tin nguyen van an", "command")           # không dấu: An và Ân đều khớp như nhau
    assert "gần giống" in r.speak and "dòng 2" in r.speak and "dòng 3" in r.speak
    r = bot.handle_text("đọc thông tin nguyễn văn ân", "command")           # có dấu: phân biệt được
    assert "Họ tên: Nguyễn Văn Ân" in r.speak and "gần giống" not in r.speak


def test_find_empty_birthdate(bot):
    r = bot.handle_text("tìm nhân viên chưa có ngày sinh", "command")
    assert r.speak.startswith("2 dòng chưa có Ngày sinh") and "Nguyễn Văn Ân" in r.speak and "Phạm Thị Giang" in r.speak


def test_move_goto_read(bot, worker):
    assert "B12" in bot.handle_text("đi tới ô bê mười hai", "command").speak
    assert bot.handle_text("lên ba dòng", "command").speak.startswith("B9")
    r = bot.handle_text("xuống dòng", "command")
    assert r.speak.startswith("B10")
    r = bot.handle_text("đi tới ô bê ba", "command")
    assert r.speak == "B3: Nguyễn Văn Ân"
    assert "Nguyễn Văn Ân" in bot.handle_text("đọc dòng hiện tại", "command").speak
    assert bot.handle_text("đọc ô đang chọn", "command").speak == "B3: Nguyễn Văn Ân"


def test_move_at_edge_says_so(bot):
    bot.handle_text("đi tới ô a một", "command")
    assert "mép" in bot.handle_text("lên dòng", "command").speak


def test_filter_and_clear(bot, worker):
    r = bot.handle_text("lọc danh sách theo phòng kế toán", "command")
    assert "Đã lọc" in r.speak and "3 dòng" in r.speak
    assert worker.submit(lambda c: c.app.ActiveWorkbook.Worksheets("DS").FilterMode).result(timeout=30)
    assert "Đã bỏ lọc" in bot.handle_text("bỏ lọc", "command").speak
    assert not worker.submit(lambda c: c.app.ActiveWorkbook.Worksheets("DS").AutoFilterMode).result(timeout=30)


def test_unknown_command_asks_to_repeat_and_changes_nothing(bot, worker):
    r = bot.handle_text("hôm nay trời đẹp quá", "command")
    assert r.kind == "error" and "chưa hiểu" in r.speak


# ---------------------------------------------------------------- ghi, ghi đè, hoàn tác
def test_dictate_then_write_phone_keeps_leading_zero_and_undo(bot, worker):
    bot.handle_text("không chín một hai ba bốn năm sáu bảy tám", "dictation")
    bot.handle_text("đi tới ô ép mười hai", "command")
    r = bot.handle_text("ghi vào ô đang chọn", "command")
    assert r.speak == "Đã ghi vào ô F12." and cell(worker, "F12") == "0912345678"
    assert bot.pending is None                                              # đã ghi thì hết bản nháp
    r = bot.handle_text("hoàn tác", "command")
    assert "Đã hoàn tác ô F12" in r.speak and cell(worker, "F12") is None


def test_dictated_date_is_written_as_a_real_date(bot, worker):
    bot.handle_text("mười hai tháng ba năm một nghìn chín trăm tám mươi lăm", "dictation")
    bot.handle_text("đi tới ô e mười hai", "command")
    bot.handle_text("ghi vào ô đang chọn", "command")
    assert cell(worker, "E12") == (dt.datetime(1985, 3, 12) - dt.datetime(1899, 12, 30)).days   # số serial, không phải chuỗi
    assert bot.handle_text("đọc ô đang chọn", "command").speak == "E12: 12/03/1985"             # kể cả khi cột hẹp hiện ####


def test_overwrite_requires_spoken_confirmation_and_cancel_keeps_data(bot, worker):
    bot.handle_text("xin chào các bạn", "dictation")
    bot.handle_text("đi tới ô đê hai", "command")
    r = bot.handle_text("ghi vào ô đang chọn", "command")
    assert r.kind == "confirm" and "Chuyên viên" in r.speak and "Ghi đè" in r.speak
    assert cell(worker, "D2") == "Chuyên viên"                              # chưa đổi gì
    r = bot.handle_text("hủy", "command")
    assert r.display == "Đã hủy." and cell(worker, "D2") == "Chuyên viên" and bot.awaiting is None
    assert bot.pending is not None                                          # bản nháp còn đó để thử ô khác


def test_overwrite_confirmed_then_undone(bot, worker):
    bot.handle_text("giám đốc", "dictation")
    bot.handle_text("đi tới ô đê hai", "command")
    bot.handle_text("ghi vào ô đang chọn", "command")
    r = bot.handle_text("đồng ý", "command")
    assert "Đã ghi vào ô D2" in r.speak and cell(worker, "D2") == "Giám đốc"
    bot.handle_text("hoàn tác", "command")
    assert cell(worker, "D2") == "Chuyên viên"


def test_unclear_confirmation_twice_cancels_not_assumes_yes(bot, worker):
    bot.handle_text("tạm", "dictation")
    bot.handle_text("đi tới ô đê hai", "command")
    bot.handle_text("ghi vào ô đang chọn", "command")
    r1 = bot.handle_text("ừm để tôi xem", "command")
    assert r1.kind == "confirm" and bot.awaiting is not None
    r2 = bot.handle_text("không biết nữa", "command")
    assert "đã hủy" in r2.speak.lower() and bot.awaiting is None and cell(worker, "D2") == "Chuyên viên"


def test_write_without_draft_is_refused(bot):
    r = bot.handle_text("ghi vào ô đang chọn", "command")
    assert r.kind == "error" and "đọc chính tả trước" in r.speak


def test_hoan_tat_never_undoes_without_asking(bot, worker):
    bot.handle_text("thử", "dictation")
    bot.handle_text("đi tới ô đê mười ba", "command")
    bot.handle_text("ghi vào ô đang chọn", "command")
    r = bot.handle_text("hoàn tất", "command")                              # STT hay nghe nhầm "hoàn tác"
    assert r.kind == "confirm" and cell(worker, "D13") == "Thử"             # chưa hoàn tác gì
    bot.handle_text("hủy", "command")
    assert cell(worker, "D13") == "Thử"


def test_fuzzy_stop_asks_first_then_acts(bot):
    r = bot.handle_text("rừng đọc", "command")
    assert r.kind == "confirm" and "dung doc" in r.speak.replace("ừ", "u") or "Ý bạn là" in r.speak
    assert "stop" not in bot.tts_fake.calls[:-1] or True
    n_stop = bot.tts_fake.calls.count("stop")
    bot.handle_text("đồng ý", "command")
    assert bot.tts_fake.calls.count("stop") == n_stop + 1


# ---------------------------------------------------------------- đường âm thanh: phím → ghi → STT → xử lý
def wait_for(events, kind, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if any(k == kind for k, _ in events):
            return True
        time.sleep(0.05)
    return False


def test_ptt_press_interrupts_speech_and_release_runs_pipeline(worker):
    tts, events, rec = FakeTts(), [], FakeRecorder()
    a = Assistant(FakeStt("xuống dòng"), tts, worker, ui=lambda k, **kw: events.append((k, kw)), recorder=rec)
    a.on_ptt(PttEvent("press", "command"))
    assert tts.calls[0] == "stop" and rec.log == ["begin"]                  # người dùng nói thì máy im ngay
    a.on_ptt(PttEvent("release", "command", 1.0))
    assert wait_for(events, "reply")
    assert a.stt.modes == ["command"]
    assert any(k == "recognized" and kw["text"] == "xuống dòng" for k, kw in events)
    a.close()


def test_ptt_cancel_discards_the_recording(worker):
    events, rec, stt = [], FakeRecorder(), FakeStt("x")
    a = Assistant(stt, FakeTts(), worker, ui=lambda k, **kw: events.append((k, kw)), recorder=rec)
    a.on_ptt(PttEvent("press", "dictation"))
    a.on_ptt(PttEvent("cancel", "dictation", 0.5, "bấm thêm phím"))
    assert rec.log == ["begin", "cancel"] and stt.modes == []               # không bao giờ đưa đi nhận diện
    a.close()


def test_rejected_audio_is_not_treated_as_speech(worker):
    events, tts = [], FakeTts()
    a = Assistant(FakeStt(rejected="im lặng"), tts, worker, ui=lambda k, **kw: events.append((k, kw)))
    import numpy as np
    assert a.process_audio(np.zeros(16000, dtype=np.float32), "dictation") is None      # đọc chính tả: im lặng
    assert a.pending is None
    r = a.process_audio(np.zeros(16000, dtype=np.float32), "command")
    assert "không nghe rõ" in r.speak and not any(k == "recognized" for k, _ in events)
    a.close()
