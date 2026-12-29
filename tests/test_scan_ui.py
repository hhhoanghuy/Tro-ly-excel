"""Cửa sổ Quét văn bản + hộp cấu hình + phím tắt. Excel RIÊNG (ẩn, dữ liệu giả); camera và OCR giả; cửa sổ không hiện lên màn hình."""
import time
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog
from PIL import Image

import vea.scan.camera as camera_mod
from vea.excel import ExcelWorker, UndoJournal
import vea.scan.profile as profile_mod
from test_rules import page
from test_scan import FakeEngine, make_book
from vea.scan import Profile, default_profile
from vea.scan.hotkey import EdgeKey
from vea.settings import Settings
from vea.ui import scan_dialog as sd
from vea.ui.profile_dialog import ProfileDialog

app = QApplication.instance() or QApplication([])


def pump(cond=lambda: False, timeout=10.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def local_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(profile_mod, "LOCAL_DIR", tmp_path / "profiles")
    monkeypatch.setattr("vea.ui.profile_dialog.LOCAL_DIR", tmp_path / "profiles")
    return tmp_path / "profiles"


# ---- phím tắt
def test_hotkey_fires_once_per_press_not_while_held():
    t, down, hits = [0.0], [False], []
    key = EdgeKey("pause", lambda: hits.append(1), cooldown_s=0.5, state_fn=lambda vk: down[0], clock=lambda: t[0])
    for step in (False, True, True, True, False):
        down[0] = step; t[0] += 0.1; key.tick()
    assert hits == [1]
    down[0] = True; t[0] += 0.1; key.tick()                      # nhấn lại quá nhanh (trong thời gian chờ) → bỏ qua
    assert hits == [1]
    down[0] = False; t[0] += 1; key.tick(); down[0] = True; t[0] += 0.1; key.tick()
    assert hits == [1, 1]


def test_hotkey_rejects_unknown_key():
    with pytest.raises(ValueError):
        EdgeKey("khong_co", lambda: None)


# ---- hộp cấu hình
def test_profile_dialog_edits_are_saved_as_a_working_profile(local_dir):
    dlg = ProfileDialog(default_profile(), Settings())
    dlg.name.setText("Hồ sơ thử")
    t = dlg.table
    assert t.rowCount() == 8
    t.cellWidget(3, 2).setCurrentIndex(0)                         # cột Tác giả: thôi không đọc từ văn bản
    t.item(1, 0).setText("Số hiệu")                               # đổi tên cột
    dlg.key.setCurrentIndex(dlg.key.findData("scrolllock"))
    dlg._save()
    assert dlg.result() == QDialog.DialogCode.Accepted and dlg.saved_path.exists()
    p = Profile.load(dlg.saved_path)
    assert p.name == "Hồ sơ thử" and p.validate() == []
    assert p.field_ids() == ["so_ky_hieu", "ngay", "trich_yeu"] and p.schema.column("so_ky_hieu").label == "Số hiệu"
    assert dlg.settings.scan_key == "scrolllock"


def test_profile_dialog_refuses_a_profile_that_reads_nothing(local_dir):
    dlg = ProfileDialog(default_profile(), Settings())
    for r in range(dlg.table.rowCount()):
        dlg.table.cellWidget(r, 2).setCurrentIndex(0)
    dlg._save()
    assert dlg.result() != QDialog.DialogCode.Accepted and "Chưa chọn cột nào" in dlg.problems.text()
    assert not local_dir.exists() or not list(local_dir.glob("*.json"))


def test_custom_field_becomes_a_column_that_is_scanned(local_dir):
    from vea.ui.profile_dialog import CustomFieldDialog
    dlg = ProfileDialog(default_profile(), Settings())
    c = CustomFieldDialog(); c.label.setText("Người ký"); c.text.setText("Người ký; Ký tên"); c._ok()
    dlg.profile.custom_fields.append(c.result_field)
    dlg._load_profile(Profile.from_dict({**dlg.profile.to_dict()}))
    dlg.table.setRowCount(0)
    cols = default_profile().schema.columns
    for col in cols:
        dlg._add_row(col)
    from vea.catalog import Column
    dlg._add_row(Column("tu_nguoi_ky", "Người ký", field_id="tu_nguoi_ky", fill=["scan", "voice"]))
    dlg._save()
    p = Profile.load(dlg.saved_path)
    assert "tu_nguoi_ky" in p.field_ids() and p.validate() == []
    assert p.custom_fields[0]["labels"] == ["Người ký", "Ký tên"]


def test_bad_regex_is_rejected_in_custom_field_dialog():
    from vea.ui.profile_dialog import CustomFieldDialog
    c = CustomFieldDialog(); c.label.setText("X"); c.kind.setCurrentIndex(1); c.text.setText("([")
    import PySide6.QtWidgets as W
    W.QMessageBox.warning = staticmethod(lambda *a, **k: None)
    c._ok()
    assert c.result_field is None


# ---- toàn luồng: bấm Lưu tạm → dòng mới trong Excel (ExcelWorker thật, Excel riêng ẩn, dữ liệu giả)
def _build():
    import win32com.client as w
    app = w.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    make_book(app)
    return app


@pytest.fixture
def dialog(tmp_path, monkeypatch, local_dir):
    pytest.importorskip("win32com.client")
    worker = ExcelWorker(journal=UndoJournal(tmp_path / "j.jsonl"), app_factory=_build)
    worker.submit(lambda c: c.state()).result(timeout=90)
    monkeypatch.setattr(camera_mod, "capture_frames", lambda *a, **k: [Image.new("RGB", (1200, 1600), "white")] * 3)
    import vea.scan.pipeline as pl
    real = pl.Scanner
    monkeypatch.setattr(pl, "Scanner", lambda profile, engine=None: real(profile, FakeEngine([page(frame_id=str(i)) for i in range(3)])))
    d = sd.ScanDialog(NS(excel=worker), Settings())
    d.setAttribute(Qt.WA_DontShowOnScreen)
    d.show()

    def cell(r, c):
        return worker.submit(lambda ctl: ctl.app.ActiveSheet.Cells(r, c).Value2).result(timeout=30)

    yield d, cell, worker
    d.close()
    try:
        worker.submit(lambda c: c.app.Quit()).result(timeout=30)
    finally:
        worker.close()


def test_pressing_save_temp_adds_one_row_and_undo_removes_it(dialog):
    d, cell, _ = dialog
    assert d.btn_scan.isEnabled() and "Pause" in d.btn_scan.text()
    d.btn_scan.click()
    assert pump(lambda: d.btn_undo.isEnabled()), d.status.text()
    assert cell(6, 2) == "2192/TB-UBND" and cell(6, 1) == 3
    texts = [d.result.item(i).text() for i in range(d.result.count())]
    assert any(t.startswith("⚠ Ngày tháng văn bản") for t in texts) and any("Hộp số" in t for t in texts)
    assert d.btn_scan.isEnabled()                                   # sẵn sàng quét văn bản kế tiếp
    d.btn_undo.click()
    assert pump(lambda: cell(6, 2) is None), d.status.text()


def test_failures_are_explained_and_write_nothing(dialog, monkeypatch):
    d, cell, _ = dialog

    def boom(*a, **k):
        raise camera_mod.CameraError("Không mở được camera 0. Mở Iriun…")
    monkeypatch.setattr(camera_mod, "capture_frames", boom)
    d.btn_scan.click()
    assert pump(lambda: "Chưa thêm dòng nào" in d.status.text()) and "Iriun" in d.status.text()
    assert cell(6, 1) is None and d.btn_scan.isEnabled()


def test_check_sheet_button_lists_real_row_numbers(dialog):
    d, cell, worker = dialog
    worker.submit(lambda c: setattr(c.app.ActiveSheet.Cells(5, 1), "Value2", 9)).result(timeout=30)      # STT nhảy cóc ở dòng Excel 5
    d.btn_check.click()
    assert pump(lambda: "chỗ nên xem lại" in d.status.text() or "không có lỗi" in d.status.text()), d.status.text()
    assert any("Dòng 5" in d.result.item(i).text() for i in range(d.result.count()))


def test_black_frames_from_a_virtual_camera_are_refused_with_a_clear_reason(dialog, monkeypatch):
    d, cell, _ = dialog
    monkeypatch.setattr(camera_mod, "capture_frames", lambda *a, **k: [Image.new("RGB", (1920, 1080), (4, 4, 4))] * 3)
    d.btn_scan.click()
    assert pump(lambda: "gần như đen" in d.status.text()), d.status.text()
    assert cell(6, 1) is None


def test_region_field_is_taught_by_dragging_a_box_on_a_sample(monkeypatch):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtTest import QTest
    from test_rules import line
    from vea.ocr.types import OcrResult
    from vea.ui.profile_dialog import CustomFieldDialog
    import vea.ocr as ocr_pkg
    form = OcrResult([line("PHIẾU TRẢ GIÁ", 600, 100), line("Họ tên:", 200, 300), line("Nguyễn Văn An", 500, 300), line("Cuối phiếu", 400, 900)], 1200, 1600, "gia")
    monkeypatch.setattr(ocr_pkg, "create_engine", lambda name: FakeEngine([form]))
    c = CustomFieldDialog()
    c.kind.setCurrentIndex(c.kind.findData("region"))
    c.label.setText("Họ tên người trả giá")
    c.set_sample(Image.new("RGB", (1200, 1600), "white"))
    w, h = c.picker.width(), c.picker.height()
    QTest.mousePress(c.picker, Qt.LeftButton, Qt.NoModifier, QPoint(int(w * 0.30), int(h * 0.17)))
    QTest.mouseMove(c.picker, QPoint(int(w * 0.62), int(h * 0.21)))
    QTest.mouseRelease(c.picker, Qt.LeftButton, Qt.NoModifier, QPoint(int(w * 0.62), int(h * 0.21)))
    assert "Nguyễn Văn An" in c.preview.text(), c.preview.text()
    c._ok()
    assert c.result_field["kind"] == "region" and c.result_field["id"] == "tu_ho_ten_nguoi_tra_gia" and len(c.result_field["rect"]) == 4


def test_scan_only_launcher_imports_and_exposes_main():
    import vea.ui.scan_only as m
    assert callable(m.main)
