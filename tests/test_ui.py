"""Giao diện trên Excel riêng (ẩn, dữ liệu giả); STT/TTS giả. Cửa sổ không hiện lên màn hình."""
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from test_assistant import FakeTts, build_excel, cell
from vea.excel import ExcelWorker, UndoJournal
from vea.settings import Settings, load, save
from vea.speech.assistant import Assistant
from vea.ui.window import Bridge, MainWindow

app = QApplication.instance() or QApplication([])


def pump(cond=lambda: False, timeout=8.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture(scope="module")
def worker(tmp_path_factory):
    w = ExcelWorker(journal=UndoJournal(tmp_path_factory.mktemp("ui") / "j.jsonl"), app_factory=build_excel)
    w.submit(lambda c: c.state()).result(timeout=90)
    yield w
    try:
        w.submit(lambda c: c.app.Quit()).result(timeout=30)
    finally:
        w.close()


@pytest.fixture
def ui(worker):
    worker.submit(lambda c: (c.app.ActiveSheet.Range("D12:D30").ClearContents(), c.goto("D12"))).result(timeout=30)
    bridge = Bridge()
    bot = Assistant(None, FakeTts(), worker, ui=bridge)
    win = MainWindow(bot, bridge, Settings())
    win.setAttribute(Qt.WA_DontShowOnScreen)
    win.show()
    win.set_ready("Sẵn sàng")
    yield win, bot
    win.timer.stop(); win.close(); bot.close()


def test_status_shows_workbook_and_cell(ui):
    win, _ = ui
    assert pump(lambda: "ô D12" in win.excel_label.text()), win.excel_label.text()


def test_dictation_fills_editable_draft_and_button_writes_it(ui, worker):
    win, bot = ui
    assert not win.btn_write.isEnabled()
    bot._pool.submit(lambda: bot.handle_text("xin chào các bạn", "dictation"))
    assert pump(lambda: win.draft.toPlainText() == "Xin chào các bạn"), win.draft.toPlainText()
    assert cell(worker, "D12") is None                                    # chưa ghi khi chưa bấm
    win.btn_write.click()
    assert pump(lambda: win.draft.toPlainText() == "" and cell(worker, "D12") == "Xin chào các bạn")


def test_user_edit_is_written_exactly_without_auto_changes(ui, worker):
    win, bot = ui
    bot._pool.submit(lambda: bot.handle_text("giám đốc", "dictation"))
    assert pump(lambda: win.draft.toPlainText() == "Giám đốc")
    win.draft.setPlainText("ủy ban nhân dân (giữ chữ thường)")
    win.btn_write.click()
    assert pump(lambda: cell(worker, "D12") == "ủy ban nhân dân (giữ chữ thường)"), cell(worker, "D12")


def test_overwrite_shows_confirm_bar_and_cancel_keeps_data(ui, worker):
    win, bot = ui
    worker.submit(lambda c: c.goto("D2")).result(timeout=30)
    bot._pool.submit(lambda: bot.handle_text("thử", "dictation"))
    assert pump(lambda: win.draft.toPlainText() == "Thử")
    win.btn_write.click()
    assert pump(lambda: win.confirm.isVisible()) and "Ghi đè" in win.confirm_text.text()
    win.run_command("hủy")
    assert pump(lambda: not win.confirm.isVisible()) and cell(worker, "D2") == "Chuyên viên"
    assert win.draft.toPlainText() == "Thử"                               # bản nháp còn để thử ô khác


def test_search_results_are_listed_and_clickable(ui, worker):
    win, bot = ui
    bot._pool.submit(lambda: bot.handle_text("tìm trần thị thu trang", "command"))
    assert pump(lambda: any("dòng 4:" in win.log.item(i).text() for i in range(win.log.count())))
    item = next(win.log.item(i) for i in range(win.log.count()) if "dòng 4:" in win.log.item(i).text())
    worker.submit(lambda c: c.goto("A1")).result(timeout=30)
    win._goto_item(item)
    assert worker.submit(lambda c: c.state().active_cell).result(timeout=30) == "B4"


def test_settings_roundtrip_ignores_bad_values(tmp_path):
    p = tmp_path / "s.json"
    save(Settings(voice="Mai Anh", speak=False), p)
    assert load(p).voice == "Mai Anh" and load(p).speak is False
    p.write_text('{"voice": 5, "unknown": 1}', encoding="utf-8")
    assert load(p).voice == "Quốc Tuấn"
    assert load(tmp_path / "missing.json") == Settings()


def test_closing_the_app_keeps_settings_changed_elsewhere(tmp_path):
    from vea.settings import save_position
    p = tmp_path / "s.json"
    save(Settings(archive_root="D:/kho"), p)          # đổi trong lúc ứng dụng đang chạy với cài đặt cũ
    save_position(100, -5, p)
    s = load(p)
    assert s.archive_root == "D:/kho" and (s.x, s.y) == (100, 0)


def test_rules_dialog_edits_abbreviations_and_toggles(tmp_path):
    from vea.settings import rules_of
    from vea.text.column_fit import fit, load_abbreviations
    from vea.ui.rules_dialog import RulesDialog, read_group
    p = tmp_path / "viet_tat_trong_cau.csv"
    p.write_text('"term","aliases","abbreviation","notes"\n"Ủy ban nhân dân","","UBND","giữ ghi chú"\n', encoding="utf-8-sig")
    d = RulesDialog(Settings(), folder=tmp_path)
    d.editors[0].add_row({"term": "Hội đồng nhân dân", "abbreviation": "HĐND"})
    d.checks["rule_capitalize_first"].setChecked(False)
    d.accept()
    assert [r["abbreviation"] for r in read_group(p)] == ["UBND", "HĐND"] and read_group(p)[0]["notes"] == "giữ ghi chú"
    assert d.result_settings().rule_capitalize_first is False
    assert fit("hội đồng nhân dân xã", [], [], load_abbreviations(p), rules_of(d.result_settings()))[0] == "HĐND xã"


def test_decree30_document_types_make_reference_numbers():
    from vea.text.itn import Itn
    itn = Itn()
    assert itn("số mười hai nghị quyết ủy ban nhân dân").text == "số 12/NQ-UBND"
    assert itn("số ba chỉ thị ủy ban nhân dân").text == "số 3/CT-UBND"


def test_settings_dialog_has_ai_fields_off_by_default(monkeypatch):
    import vea.ai.keys as keys
    from vea.ui.window import SettingsDialog
    saved = []
    monkeypatch.setattr(keys, "has_key", lambda *a: False)
    monkeypatch.setattr(keys, "save_key", lambda k, *a: saved.append(k))
    d = SettingsDialog(Settings(), [], ["Quốc Tuấn"])
    assert not d.ai.isChecked() and d.ai_model.currentData() == "claude-opus-5-5"
    d.ai.setChecked(True); d.ai_key.setText("sk-ant-x"); d.accept()
    assert d.result_settings().ai_enabled and saved == ["sk-ant-x"] and "sk-ant" not in str(d.result_settings())


def test_files_dialog_previews_then_renames_and_undoes(tmp_path):
    from test_archive import dossier
    from vea.archive import ArchiveIndex
    from vea.files import FileOps
    from vea.ui.files_dialog import FilesDialog
    root = tmp_path / "kho"
    dossier(root / "ten sai.xlsx", 9, "Cầu mới", [("1/QĐ", "01/01/2024", "X", "Y")])
    index = ArchiveIndex(tmp_path / "i.db"); index.scan(root)
    d = FilesDialog(FileOps(root, tmp_path / "j.jsonl"), index)
    d.preview_names()
    assert d.table.rowCount() == 1 and (root / "ten sai.xlsx").exists()
    d.ask = lambda text: False
    d.apply_names()
    assert (root / "ten sai.xlsx").exists()                               # không đồng ý thì không làm
    d.ask = lambda text: True
    d.apply_names()
    assert (root / "Hồ sơ số 09 Dự án Cầu mới.xlsx").exists()
    d.undo()
    assert (root / "ten sai.xlsx").exists()
    d.number.setText("abc"); d.project.setText("x"); d.create()
    assert "phải là số" in d.status.text()
