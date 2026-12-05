"""Hồ sơ GPMB: ô danh mục nhiều dòng của một hộ. Dữ liệu giả, viết theo đúng các kiểu viết gặp trong hồ sơ thật."""
import pytest

from vea.speech.commands import parse
from vea.text import gpmb

CELL = ("- Diện tích thu hồi (m²): 432\n- Vị trí xứ đồng: Cửa Đình\n"
        "- Thông báo thu hồi đất (633/TB-UBND): 3 bản\n"
        "- Quyết định thu hồi đất: 5735/QĐ-UBND - 4 bản\n"
        "- Quyết định phê duyệt phương án bồi thường, hỗ trợ khi nhà nước thu hồi đất (/QĐ-UBND):\n"
        "- Công văn phúc đáp nội dung công văn 281/UBND-ĐCXD: 3 bản\n"
        "- Công văn:K172\n"
        "- Biên bản bàn giao mặt bằng: 9 bản\n"
        "- Biên bản họp gia đình: 0\n"
        "- Phương án chi tiết bồi thường (Kèm theo BB): 10/06/2024 3 bản\n"
        "- căn cước công dân: 3 bản")


def test_parse_keeps_own_number_not_referenced_ones():
    ls = gpmb.parse(CELL)
    by = {l.label: l for l in ls}
    assert by["Thông báo thu hồi đất"].number == "633/TB-UBND" and by["Thông báo thu hồi đất"].count == "3"
    assert by["Quyết định thu hồi đất"].number == "5735/QĐ-UBND"
    assert by["Công văn phúc đáp nội dung công văn 281/UBND-ĐCXD"].number == ""        # văn bản được nhắc tới, không phải số của mục
    assert by["Phương án chi tiết bồi thường (Kèm theo BB)"].number == ""               # ngày không phải số hiệu
    s = gpmb.summary(CELL)
    assert s["area"] == "432" and s["place"] == "Cửa Đình"
    assert "Quyết định phê duyệt phương án bồi thường, hỗ trợ khi nhà nước thu hồi đất" in s["empty"]


@pytest.mark.parametrize("spoken,label", [
    ("quyết định thu hồi", "Quyết định thu hồi đất"), ("thông báo thu hồi", "Thông báo thu hồi đất"),
    ("quyết định phê duyệt", "Quyết định phê duyệt phương án bồi thường, hỗ trợ khi nhà nước thu hồi đất"),
    ("bàn giao", "Biên bản bàn giao mặt bằng"), ("căn cước", "căn cước công dân"), ("họp gia đình", "Biên bản họp gia đình"),
])
def test_find_line(spoken, label):
    ls = gpmb.parse(CELL)
    i, alts = gpmb.find_line(ls, spoken)
    assert i is not None and ls[i].label == label, (spoken, alts)


def test_find_line_does_not_guess_between_two_items():
    ls = gpmb.parse(CELL)
    i, _ = gpmb.find_line(ls, "công văn")           # trùng hẳn nhãn "Công văn" → chọn được
    assert ls[i].label == "Công văn"
    i, alts = gpmb.find_line(ls, "biên bản")         # "Biên bản bàn giao…" và "Biên bản họp…": hỏi lại, không đoán
    assert i is None and len(alts) == 2


def test_edits_change_one_line_and_keep_each_writing_style():
    ls = gpmb.parse(CELL)
    idx = {l.label: k for k, l in enumerate(ls)}
    tb = ls[idx["Thông báo thu hồi đất"]]
    assert gpmb.with_number(tb, "629") == "- Thông báo thu hồi đất (629/TB-UBND): 3 bản"
    qd = ls[idx["Quyết định thu hồi đất"]]
    assert gpmb.with_number(qd, "5800") == "- Quyết định thu hồi đất: 5800/QĐ-UBND - 4 bản"
    pd = ls[idx["Quyết định phê duyệt phương án bồi thường, hỗ trợ khi nhà nước thu hồi đất"]]
    assert gpmb.with_number(pd, "5773").endswith("(5773/QĐ-UBND):")
    cv = ls[idx["Công văn phúc đáp nội dung công văn 281/UBND-ĐCXD"]]
    assert "281/UBND-ĐCXD" in gpmb.with_number(cv, "12")                 # số được nhắc tới không bị thay
    hop = ls[idx["Biên bản họp gia đình"]]
    assert gpmb.with_count(hop, 2) == "- Biên bản họp gia đình: 2 bản"
    with pytest.raises(ValueError):
        gpmb.with_number(ls[idx["Biên bản bàn giao mặt bằng"]], "5")      # không phải văn bản có số hiệu
    new = gpmb.replace_line(CELL, idx["Thông báo thu hồi đất"], gpmb.with_number(tb, "629"))
    assert new.split("\n")[2] == "- Thông báo thu hồi đất (629/TB-UBND): 3 bản"
    assert [l for k, l in enumerate(new.split("\n")) if k != 2] == [l for k, l in enumerate(CELL.split("\n")) if k != 2]


def test_blank_template_keeps_items_and_counts_drops_household_values():
    t = gpmb.blank_template(CELL).split("\n")
    assert t[0] == "- Diện tích thu hồi (m²):" and t[1] == "- Vị trí xứ đồng:"
    assert t[2] == "- Thông báo thu hồi đất (/TB-UBND): 3 bản"
    assert t[3] == "- Quyết định thu hồi đất: 4 bản"
    assert t[6] == "- Công văn:" and t[8] == "- Biên bản họp gia đình:"        # ký tự lạc, "0" của hộ trước bị bỏ
    assert t[9] == "- Phương án chi tiết bồi thường (Kèm theo BB): 3 bản"   # ngày của hộ trước bị bỏ
    assert len(t) == len(CELL.split("\n"))
    assert not any(c.isdigit() for c in gpmb.blank_template(CELL).replace("3 bản", "").replace("4 bản", "").replace("9 bản", "").replace("m²", ""))


@pytest.mark.parametrize("text,name,params", [
    ("thêm hộ Nguyễn Văn Thử", "GPMB_ADD", {"name": "Nguyễn Văn Thử"}),
    ("diện tích bốn trăm ba mươi hai", "GPMB_SET", {"field": "area", "value": "432"}),
    ("xứ đồng cửa đình", "GPMB_SET", {"field": "place", "value": "Cửa Đình"}),
    ("thông báo thu hồi số sáu trăm hai mươi chín", "GPMB_SET", {"field": "number", "item": "thông báo thu hồi", "value": "629"}),
    ("quyết định thu hồi số năm nghìn bảy trăm ba mươi lăm", "GPMB_SET", {"field": "number", "item": "quyết định thu hồi", "value": "5735"}),
    ("bàn giao mặt bằng chín bản", "GPMB_SET", {"field": "count", "item": "bàn giao mặt bằng", "value": "9"}),
    ("bỏ mục công văn", "GPMB_REMOVE", {"item": "công văn"}),
    ("đọc hộ này", "GPMB_READ", {}), ("hộ này còn thiếu gì", "GPMB_MISSING", {}),
])
def test_parse_gpmb_commands(text, name, params):
    it = parse(text)
    assert it.name == name and it.params == params, it
    assert it.state_changing == (name in ("GPMB_ADD", "GPMB_SET", "GPMB_REMOVE"))


@pytest.mark.parametrize("text", [
    "Quyết định thu hồi đất số 5735 của Ủy ban nhân dân huyện Đông Anh về việc thu hồi đất nông nghiệp để thực hiện dự án",
    "tìm quyết định số 5", "đến dòng tư", "sau bản", "đọc dòng này", "tìm hộ Nguyễn Văn An", "thêm hộ 12",
])
def test_long_or_other_sentences_are_not_gpmb_commands(text):
    assert not parse(text).name.startswith("GPMB")


# ------------------------------------------------------------------ trên Excel thật (phiên bản riêng, dữ liệu giả)
win32com = pytest.importorskip("win32com.client")

from test_assistant import FakeTts  # noqa: E402
from vea.excel import ExcelWorker, UndoJournal  # noqa: E402
from vea.speech.assistant import Assistant  # noqa: E402

HEAD = ("STT", "Số, ký hiệu văn bản", "Ngày tháng văn bản", "Tác giả \nvăn bản", "Trích yếu nội dung văn bản", "Số lượng bản")
ROWS = [("HỒ SƠ SỐ: 01 GPMB", "", "", "", "", ""), HEAD, ("I. Pháp lý chung", "", "", "", "", ""),
        ("01", "6664/QĐ-UBND", "05/12/2016", "UBND Thành phố", "Quyết định giao đất", "01"),
        ("II. Hồ sơ từng hộ", "", "", "", "", ""),
        ("02", "", "", "Hộ Thử Một", CELL, ""),
        ("", "", "", "", "", "")]


def build():
    app = win32com.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    app.Workbooks.Add()
    return app


def reset(c):
    ws = c.app.ActiveSheet
    ws.Cells.Clear()
    ws.Range("A1:A20").NumberFormat = "@"                 # STT dạng chữ "01" như hồ sơ thật; cột khác để General
    for r, row in enumerate(ROWS, 1):
        for k, v in enumerate(row, 1):
            if v:
                ws.Cells(r, k).Value2 = v
    ws.Range("E6").Select()
    c.journal.entries.clear()


@pytest.fixture(scope="module")
def worker(tmp_path_factory):
    w = ExcelWorker(journal=UndoJournal(tmp_path_factory.mktemp("gp") / "j.jsonl"), app_factory=build)
    w.submit(lambda c: c.state()).result(timeout=90)
    yield w
    try:
        w.submit(lambda c: c.app.Quit()).result(timeout=30)
    finally:
        w.close()


@pytest.fixture
def bot(worker):
    worker.submit(reset).result(timeout=30)
    tts = FakeTts()
    a = Assistant(None, tts, worker)
    yield a
    a.close()


def cell(worker, a):
    return worker.submit(lambda c: c.app.ActiveSheet.Range(a).Value2).result(timeout=30) or ""


def test_fill_empty_item_directly_then_undo(bot, worker):
    r = bot.handle_text("quyết định phê duyệt số năm nghìn bảy trăm bảy mươi ba", "command")
    assert r.kind == "command", r
    new = cell(worker, "E6")
    assert "(5773/QĐ-UBND):" in new and new.replace("5773", "") == CELL
    fmt = worker.submit(lambda c: c.app.ActiveSheet.Range("E6").NumberFormat).result(timeout=30)
    assert fmt == "General"                                # không đổi định dạng ô của người dùng
    r = bot.handle_text("hoàn tác", "command")
    assert cell(worker, "E6") == CELL and "hoàn tác" in r.speak.lower()


def test_existing_value_asks_first(bot, worker):
    r = bot.handle_text("thông báo thu hồi số 629", "command")
    assert r.kind == "confirm" and "633/TB-UBND" in r.speak and cell(worker, "E6") == CELL
    bot.handle_text("đồng ý", "command")
    assert "(629/TB-UBND): 3 bản" in cell(worker, "E6")
    r = bot.handle_text("diện tích 500", "command")
    assert r.kind == "confirm"
    bot.handle_text("hủy", "command")
    assert "(m²): 432" in cell(worker, "E6")


def test_count_place_remove_and_read(bot, worker):
    bot.handle_text("họp gia đình hai bản", "command")          # "0" = chưa điền: ghi luôn
    assert "- Biên bản họp gia đình: 2 bản" in cell(worker, "E6")
    r = bot.handle_text("đọc hộ này", "command")
    assert "Hộ Thử Một" in r.speak and "432" in r.speak and "Cửa Đình" in r.speak
    r = bot.handle_text("đọc dòng này", "command")              # dòng GPMB: đọc tóm tắt, không đọc nguyên ô
    assert "Hộ Thử Một" in r.speak and "Diện tích thu hồi (m²)" not in r.speak
    r = bot.handle_text("hộ này còn thiếu gì", "command")
    assert "Quyết định phê duyệt" in r.speak
    r = bot.handle_text("bỏ mục căn cước", "command")
    assert r.kind == "confirm" and "căn cước" in cell(worker, "E6")
    bot.handle_text("đồng ý", "command")
    assert "căn cước" not in cell(worker, "E6")


def test_not_a_gpmb_row_is_refused(bot, worker):
    worker.submit(lambda c: c.app.ActiveSheet.Range("E4").Select()).result(timeout=30)
    r = bot.handle_text("diện tích 432", "command")
    assert r.kind == "error" and "không phải một hộ GPMB" in r.display and cell(worker, "E4") == "Quyết định giao đất"


def test_add_household_asks_writes_group_and_undoes_once(bot, worker):
    r = bot.handle_text("thêm hộ Nguyễn Văn Thử", "command")
    assert r.kind == "confirm" and "dòng 7" in r.speak and "số thứ tự 03" in r.speak and cell(worker, "D7") == ""
    r = bot.handle_text("đồng ý", "command")
    assert r.kind == "command", r
    assert cell(worker, "A7") == "03" and cell(worker, "D7") == "Nguyễn Văn Thử"
    assert cell(worker, "E7") == gpmb.blank_template(CELL)
    assert cell(worker, "E6") == CELL                         # hộ cũ không đổi
    bot.handle_text("diện tích 120", "command")                # hộ mới: mục trống, ghi luôn
    assert cell(worker, "E7").startswith("- Diện tích thu hồi (m²): 120\n")
    bot.handle_text("hoàn tác", "command")
    assert cell(worker, "E7") == gpmb.blank_template(CELL)
    bot.handle_text("hoàn tác", "command")                     # một lần trả lại cả dòng
    assert (cell(worker, "A7"), cell(worker, "D7"), cell(worker, "E7")) == ("", "", "")


def test_add_household_refuses_non_empty_row(bot, worker):
    worker.submit(lambda c: c.app.ActiveSheet.Range("A7").__setattr__("Value2", "ghi chú")).result(timeout=30)
    r = bot.handle_text("thêm hộ Nguyễn Văn Thử", "command")
    assert r.kind == "error" and "đã có dữ liệu" in r.display


def test_ambiguous_items_are_asked_back_by_their_differing_part():
    text = CELL + ("\n- Dự thảo phương án chi tiết bồi thường (kèm theo BB thẩm định): 5 bản"
                   "\n- Dự thảo phương án chi tiết bồi thường (kèm theo TB): 5 bản")
    ls = gpmb.parse(text)
    i, alts = gpmb.find_line(ls, "dự thảo")
    assert i is None and gpmb.distinct_parts(alts) == ["BB thẩm định", "TB"]
    i, _ = gpmb.find_line(ls, "dự thảo kèm theo biên bản thẩm định")       # "BB" trong nhãn ~ "biên bản" khi nói
    assert ls[i].label.endswith("(kèm theo BB thẩm định)")
    i, _ = gpmb.find_line(ls, "dự thảo kèm theo thông báo")
    assert ls[i].label.endswith("(kèm theo TB)")


def test_report_lists_missing_items_instead_of_missing_dates(tmp_path):
    from test_archive import dossier
    from vea.archive import ArchiveIndex
    from vea.reports.checks import GPMB_MISSING, NO_DATE, check_archive
    dossier(tmp_path / "kho" / "Hồ sơ số 01 GPMB.xlsx", 1, "GPMB thử", [("", "", "Hộ Thử Một", CELL), ("6664/QĐ-UBND", "", "UBND", "Quyết định")])
    idx = ArchiveIndex(tmp_path / "i.db")
    idx.scan(tmp_path / "kho")
    res = check_archive(idx)
    kinds = [(i.kind, i.detail) for i in res.issues]
    gp = [d for k, d in kinds if k == GPMB_MISSING]
    assert len(gp) == 1 and gp[0].startswith("Hộ Thử Một:") and "Quyết định phê duyệt" in gp[0]
    assert [d for k, d in kinds if k == NO_DATE] == ["6664/QĐ-UBND"]           # dòng hộ GPMB không bị báo thiếu ngày
