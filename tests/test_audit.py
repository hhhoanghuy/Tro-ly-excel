"""Rà soát phản biện: tình huống thật có thể làm hỏng/ghi sai dữ liệu. Mỗi bài tái hiện một lỗi nghi ngờ."""
import threading
import time

import pytest

from test_archive import dossier
from test_assistant import FakeTts, build_excel, cell
from vea.archive import ArchiveIndex
from vea.excel import ExcelWorker, UndoJournal
from vea.files import FileOpError, FileOps
from vea.speech.assistant import Assistant
from vea.speech.audio import KeyPoller, VK
from vea.speech.commands import parse, parse_confirmation
from vea.text.column_fit import fit
from vea.text.itn import Itn

itn = Itn()


# ---------------------------------------------------------------- chuyển số: không được làm hỏng chữ thường
@pytest.mark.parametrize("text", [
    "chị Linh nộp hồ sơ", "đất xen kẹt nhỏ lẻ", "mua vật tư một lần", "thuê một tư vấn giám sát", "kế hoạch đầu tư năm nay",
    "nguyên vật tư năm loại", "ban quản lý dự án đầu tư", "anh Tư là người đại diện", "quyền tư pháp", "lẻ loi một mình",
    "ông Nguyễn Văn Linh", "bán lẻ hàng hóa"])
def test_ordinary_words_that_are_also_digit_variants_are_kept(text):
    assert itn(text).text == text, itn(text).spans


@pytest.mark.parametrize("spoken,written", [
    ("dự án đầu tư năm hai nghìn không trăm hai mươi", "dự án đầu tư năm 2020"),
    ("hai mươi tư người", "24 người"), ("ba mươi lăm hồ sơ", "35 hồ sơ"), ("hai nhăm ngày", "25 ngày"),
    ("một trăm linh năm đồng", "105 đồng"), ("hai mươi mốt tuổi", "21 tuổi"), ("một trăm lẻ tám bộ", "108 bộ"),
    ("số không chín một hai ba bốn năm sáu bảy tám", "số 0912345678")])
def test_real_numbers_still_convert(spoken, written):
    assert itn(spoken).text == written


# ---------------------------------------------------------------- xác nhận: chỉ đúng từ có dấu mới là đồng ý
@pytest.mark.parametrize("word", ["u", "cỏ", "cổ", "cố", "co", "cơ", "ờ", "ừm", "vàng", "được không", "chắc"])
def test_noise_and_lookalikes_never_confirm(word):
    assert parse_confirmation(word) is not True, word


@pytest.mark.parametrize("word,expected", [
    ("đồng ý", True), ("đồng ý.", True), ("có", True), ("vâng", True), ("đúng", True), ("đúng rồi", True), ("được", True),
    ("xác nhận", True), ("làm đi", True), ("không", False), ("hủy", False), ("thôi", False), ("đừng", False), ("không đồng ý", False)])
def test_confirmation_words(word, expected):
    assert parse_confirmation(word) is expected


# ---------------------------------------------------------------- câu hỏi xác nhận và dữ liệu thay đổi giữa chừng
@pytest.fixture(scope="module")
def worker(tmp_path_factory):
    w = ExcelWorker(journal=UndoJournal(tmp_path_factory.mktemp("au") / "j.jsonl"), app_factory=build_excel)
    w.submit(lambda c: c.state()).result(timeout=90)
    yield w
    try:
        w.submit(lambda c: c.app.Quit()).result(timeout=30)
    finally:
        w.close()


@pytest.fixture
def bot(worker):
    def reset(c):
        ws = c.app.ActiveSheet
        ws.Range("D2").Value = "Chuyên viên"
        ws.Range("D20").ClearContents()
        c.goto("D2")
        c.journal.entries.clear()
    worker.submit(reset).result(timeout=30)
    a = Assistant(None, FakeTts(), worker)
    yield a
    a.close()


def put(worker, addr, value):
    worker.submit(lambda c: setattr(c.app.ActiveSheet.Range(addr), "Value2", value)).result(timeout=30)


def test_overwrite_confirmation_is_void_if_cell_changed_meanwhile(bot, worker):
    bot.handle_text("giám đốc", "dictation")
    bot.handle_text("ghi", "command")
    put(worker, "D2", "người khác vừa nhập")
    r = bot.handle_text("đồng ý", "command")
    assert cell(worker, "D2") == "người khác vừa nhập" and r.kind == "error" and "đã thay đổi" in r.speak


def test_clear_confirmation_is_void_if_cell_changed_meanwhile(bot, worker):
    bot.handle_text("xóa ô", "command")
    put(worker, "D2", "nội dung mới")
    r = bot.handle_text("đồng ý", "command")
    assert cell(worker, "D2") == "nội dung mới" and r.kind == "error"


def test_old_confirmation_expires(bot, worker):
    bot.handle_text("xóa ô", "command")
    bot.awaiting.created -= bot.cfg.confirm_timeout_s + 1
    r = bot.handle_text("đồng ý", "command")
    assert cell(worker, "D2") == "Chuyên viên" and bot.awaiting is None and "hết hạn" in r.speak


def test_voice_undo_of_a_previous_session_asks_first(bot, worker):
    bot.handle_text("thử", "dictation")
    worker.submit(lambda c: c.goto("D20")).result(timeout=30)
    bot.handle_text("ghi", "command")
    bot.started = time.time() + 5                       # như thể ứng dụng vừa mở lại sau thao tác đó
    r = bot.handle_text("hoàn tác", "command")
    assert r.kind == "confirm" and "D20" in r.speak and cell(worker, "D20") == "Thử"
    bot.handle_text("đồng ý", "command")
    assert cell(worker, "D20") is None


def test_unexpected_errors_are_spoken_not_swallowed(bot):
    def boom(it):
        raise TimeoutError("Excel không trả lời")
    bot._do_read_cell = boom
    r = bot.handle_text("đọc ô đang chọn", "command")
    assert r.kind == "error" and bot.tts.said[-1] == r.speak


# ---------------------------------------------------------------- kho hồ sơ
def test_changing_archive_folder_drops_the_old_folder(tmp_path):
    dossier(tmp_path / "cu" / "a.xlsx", 1, "Cũ", [("1/QĐ", "01/01/2024", "X", "văn bản cũ")])
    dossier(tmp_path / "moi" / "b.xlsx", 2, "Mới", [("2/QĐ", "01/01/2024", "X", "văn bản mới")])
    index = ArchiveIndex(tmp_path / "i.db")
    index.scan(tmp_path / "cu")
    index.scan(tmp_path / "moi")
    assert index.search_documents("văn bản cũ") == [] and index.stats()["dossiers"] == 1


def test_two_scans_at_once_do_not_collide(tmp_path):
    for i in range(25):
        dossier(tmp_path / "kho" / f"{i}.xlsx", i + 1, f"Dự án {i}", [("1/QĐ", "01/01/2024", "X", "Y")])
    index = ArchiveIndex(tmp_path / "i.db")
    errors = []

    def run():
        try:
            index.scan(tmp_path / "kho")
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    threads = [threading.Thread(target=run) for _ in range(3)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert not errors and index.stats()["dossiers"] == 25 and index.stats()["documents"] == 25


# ---------------------------------------------------------------- thao tác file
def test_partial_undo_failure_leaves_a_consistent_journal(tmp_path, monkeypatch):
    root = tmp_path / "kho"
    (root / "b").mkdir(parents=True)
    for n in ("1.xlsx", "2.xlsx"):
        (root / n).write_bytes(b"x")
    ops = FileOps(root, tmp_path / "j.jsonl")
    ops.apply(ops.plan_transfer([root / "1.xlsx", root / "2.xlsx"], root / "b"))
    import os
    real = os.rename
    calls = {"n": 0}

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] == 2:
            raise PermissionError("đang mở")
        real(a, b)

    monkeypatch.setattr("vea.files.ops.os.rename", flaky)
    with pytest.raises(FileOpError):
        ops.undo()
    # hoặc trả lại hết, hoặc giữ nguyên hết – không được nửa này nửa kia
    assert sorted(p.name for p in (root / "b").iterdir()) == ["1.xlsx", "2.xlsx"]
    monkeypatch.setattr("vea.files.ops.os.rename", real)
    assert ops.undo() == 2 and (root / "1.xlsx").exists() and (root / "2.xlsx").exists()


# ---------------------------------------------------------------- phím giữ-để-nói
def test_stuck_key_is_cut_off():
    events, state, now = [], {VK["rctrl"], 0x11}, [0.0]
    p = KeyPoller(events.append, state_fn=lambda vk: vk in state, clock=lambda: now[0])
    for _ in range(int(p.max_hold_s / 0.5) + 10):
        p.tick()
        now[0] += 0.5
    kinds = [e.kind for e in events]
    assert kinds == ["press", "release"], kinds            # cắt một lần, không ghi âm vô tận, không bắt đầu lại khi phím còn kẹt


# ---------------------------------------------------------------- chỉnh theo cột
def test_proper_name_rule_does_not_rewrite_long_sentences_or_cross_punctuation():
    cells = ["UBND Huyện Đông Anh", "xã Liên Hà"]
    long = "Quyết định về việc giao kế hoạch vốn cho các dự án trên địa bàn huyện Đông Anh năm nay"
    assert fit(long, [], cells, {})[0] == long
    assert fit("khu Liên, Hà Nội", [], cells, {})[0] == "Khu Liên, Hà Nội"
    assert fit("ủy ban nhân dân huyện đồng anh", [], cells, {"ủy ban nhân dân": "UBND"})[0] == "UBND Huyện Đông Anh"


# ---------------------------------------------------------------- vòng 2: soát lại chính các bản vá
@pytest.mark.parametrize("word,expected", [("vâng ạ", True), ("đồng ý ạ.", True), ("không ạ", False)])
def test_polite_confirmation(word, expected):
    assert parse_confirmation(word) is expected


def test_voice_undo_on_another_sheet_asks_first(bot, worker):
    bot.handle_text("thử", "dictation")
    worker.submit(lambda c: c.goto("D20")).result(timeout=30)
    bot.handle_text("ghi", "command")
    worker.submit(lambda c: c.app.ActiveWorkbook.Worksheets.Add().Name).result(timeout=30)
    try:
        r = bot.handle_text("hoàn tác", "command")
        assert r.kind == "confirm" and "D20" in r.speak
    finally:
        def drop(c):
            c.app.DisplayAlerts = False
            c.app.ActiveSheet.Delete()
        worker.submit(drop).result(timeout=30)


def test_failed_rescan_does_not_report_a_done_operation_as_failed(tmp_path):
    class Broken:
        def scan(self, root):
            raise OSError("ổ mạng mất")

    a = Assistant(None, FakeTts(), None, archive=Broken())
    a.file_ops = lambda: FileOps(tmp_path, tmp_path / "j.jsonl")
    a._rescan()                                           # không được ném lỗi ra ngoài


def test_failed_rollback_still_leaves_something_to_undo(tmp_path, monkeypatch):
    root = tmp_path / "kho"
    (root / "b").mkdir(parents=True)
    for n in ("1.xlsx", "2.xlsx"):
        (root / n).write_bytes(b"x")
    ops = FileOps(root, tmp_path / "j.jsonl")
    plan = ops.plan_transfer([root / "1.xlsx", root / "2.xlsx"], root / "b")
    import os
    real = os.rename
    calls = {"n": 0}

    def flaky(a, b):                                      # file 1 chuyển được; file 2 lỗi; trả file 1 về cũng lỗi
        calls["n"] += 1
        if calls["n"] >= 2:
            raise PermissionError("đang mở")
        real(a, b)

    monkeypatch.setattr("vea.files.ops.os.rename", flaky)
    with pytest.raises(FileOpError):
        ops.apply(plan)
    monkeypatch.setattr("vea.files.ops.os.rename", real)
    assert (root / "b" / "1.xlsx").exists() and ops.undo() == 1 and (root / "1.xlsx").exists()


def test_unreadable_changed_file_keeps_its_old_index_entry(tmp_path):
    f = tmp_path / "kho" / "a.xlsx"
    dossier(f, 1, "Dự án A", [("1/QĐ", "01/01/2024", "X", "văn bản giữ lại")])
    index = ArchiveIndex(tmp_path / "i.db")
    index.scan(tmp_path / "kho")
    f.write_bytes(b"dang ghi do")
    report = index.scan(tmp_path / "kho")
    assert report.failed and len(index.search_documents("giữ lại")) == 1


@pytest.mark.parametrize("said,name,params", [
    ("đến dòng tư", "GOTO_ROW", {"row": 4}),
    ("chuyển số thứ tự 5 xuống tư", "MOVE_ITEM", {"source": 5, "target": 4}),
    ("chuyển số thứ tự tư xuống 5", "MOVE_ITEM", {"source": 4, "target": 5})])
def test_commands_with_tu_meaning_four(said, name, params):
    p = parse(said)
    assert p.name == name and params.items() <= p.params.items(), (p.name, p.params)


@pytest.mark.parametrize("said,name,params", [
    ("đi tới ô d tư", "GOTO_CELL", {"address": "D4"}), ("đi tới ô dê hai", "GOTO_CELL", {"address": "D2"}),
    ("đi tới ô dê mười hai", "GOTO_CELL", {"address": "D12"}), ("đi tới ô d 4", "GOTO_CELL", {"address": "D4"}),
    ("mở kết quả hai", "OPEN_RESULT", {"number": 2}), ("mở kết quả tư", "OPEN_RESULT", {"number": 4}),
    ("mở kết quả năm", "OPEN_RESULT", {"number": 5})])
def test_spoken_cell_and_result_numbers(said, name, params):
    p = parse(said)
    assert p.name == name and params.items() <= p.params.items(), (p.name, p.params)


@pytest.mark.parametrize("text", ["đàn dê hai con", "nuôi dê hai năm", "mở kết quả sau"])
def test_goat_stays_a_goat(text):
    assert itn(text).text == text and parse(text).name not in ("GOTO_CELL", "OPEN_RESULT")


@pytest.mark.parametrize("text", ["chuyển xuống tư gia", "dòng tư bản", "nộp lên tư dinh", "số thứ tự tư liệu"])
def test_position_words_do_not_turn_compounds_into_four(text):
    assert itn(text).text == text


# "năm" là đơn vị thời gian, không phải chữ số 5
@pytest.mark.parametrize("spoken,written", [
    ("thời hạn hai năm", "thời hạn hai năm"), ("trong ba năm", "trong ba năm"), ("giai đoạn năm năm", "giai đoạn năm năm"),
    ("hợp đồng ba năm một lần", "hợp đồng ba năm một lần"), ("nuôi dê hai năm", "nuôi dê hai năm"),
    ("thời gian mười năm", "thời gian mười năm"), ("ba năm sáu tháng", "ba năm 6 tháng"), ("kế hoạch hai mươi năm", "kế hoạch 20 năm"), ("hơn một trăm năm", "hơn 100 năm")])
def test_year_is_not_the_digit_five(spoken, written):
    assert itn(spoken).text == written


@pytest.mark.parametrize("spoken,written", [
    ("ô bê hai năm", "ô B25"), ("mười năm triệu đồng", "15.000.000 đồng"), ("mười năm phần trăm", "15%"),
    ("năm hai nghìn không trăm hai mươi năm", "năm 2025"), ("ngày mười năm tháng ba", "ngày 15 tháng 3"),
    ("gọi số không chín một hai năm sáu bảy tám chín", "gọi số 091256789")])
def test_five_stays_five_where_it_is_a_digit(spoken, written):
    assert itn(spoken).text == written


# ---------------------------------------------------------------- vòng 3: lỗi đã biết sau rà soát
@pytest.mark.parametrize("spoken,written", [
    ("một trăm tư", "140"), ("giá một triệu hai", "giá 1.200.000"), ("hai nghìn tư đồng", "2.400 đồng"),
    ("hai trăm mốt", "210"), ("một trăm hai", "120"), ("một trăm linh tư", "104"), ("năm trăm lẻ tư", "504"),
    ("hai năm triệu", "25.000.000"), ("hai lăm triệu đồng", "25.000.000 đồng"), ("ba mốt nghìn", "31.000"),
    ("một trăm hai mươi", "120"), ("có một nghìn không trăm linh năm hồ sơ", "có 1.005 hồ sơ")])
def test_abbreviated_numbers(spoken, written):
    assert itn(spoken).text == written


@pytest.mark.parametrize("text", ["một mốt thời trang", "theo mốt mới", "trăm tư lự"])
def test_mot_and_tu_as_ordinary_words(text):
    assert itn(text).text == text


def test_move_down_to_fifteen():
    p = parse("chuyển số thứ tự mười bảy xuống mười năm")
    assert p.name == "MOVE_ITEM" and p.params["target"] == 15



def test_fuzzy_question_is_spoken_with_tones():
    assert parse("hoàn tất").canonical == "hoàn tác"
    p = parse("đọc dòng hiện tạ")
    assert p.fuzzy and p.canonical == "đọc dòng hiện tại"


def test_report_flags_the_same_document_entered_twice(tmp_path):
    from vea.reports import check_archive
    from vea.reports.checks import DUP_DOC
    dossier(tmp_path / "kho" / "a.xlsx", 5, "Dự án A", [("90/QĐ-UBND", "22/05/2025", "X", "Quyết định"),
                                                       ("90/QĐ-UBND", "22/05/2025", "X", "Quyết định"),
                                                       ("90/QĐ-UBND", "01/06/2025", "X", "Quyết định khác")])
    index = ArchiveIndex(tmp_path / "i.db")
    index.scan(tmp_path / "kho")
    dup = [i for i in check_archive(index, "5").issues if i.kind == DUP_DOC]
    assert len(dup) == 1 and "dòng" in dup[0].detail
