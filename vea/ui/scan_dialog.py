"""Cửa sổ “Quét văn bản”: bấm Lưu tạm (hoặc phím tắt) → camera chụp vài khung trong bộ nhớ → đọc chữ → điền thành MỘT dòng mới
vào mục lục đang mở. Không lưu ảnh. Chỉ ghi vào ô trống của dòng mới, gộp một lần hoàn tác; không bao giờ Lưu hay Đóng file."""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSpinBox,
                               QVBoxLayout)

from ..scan import Profile, default_profile, list_profiles
from ..scan.profile import label_of
from ..settings import Settings
from .profile_dialog import ProfileDialog

log = logging.getLogger(__name__)
KEYS = {"pause": "Pause", "scrolllock": "Scroll Lock", "f13": "F13", "f14": "F14", "f15": "F15", "f16": "F16"}


class _Signals(QObject):
    status = Signal(str)
    done = Signal(object)          # AppendResult
    failed = Signal(str)
    hotkey = Signal()
    checked = Signal(object)       # list[str]
    idle = Signal()


class ScanDialog(QDialog):
    def __init__(self, bot, settings: Settings, on_settings=None, parent=None):
        super().__init__(parent)
        self.bot, self.settings, self.on_settings = bot, settings, on_settings
        self.setWindowTitle("Quét văn bản vào mục lục")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.resize(430, 560)
        self.profile = self._load_profile()
        self._scanner = None
        self._busy = False
        self._key = None
        self.sig = _Signals()
        self.sig.status.connect(self._set_status)
        self.sig.done.connect(self._on_done)
        self.sig.failed.connect(self._on_failed)
        self.sig.checked.connect(self._on_checked)
        self.sig.idle.connect(lambda: self._busy_set(False))
        self.sig.hotkey.connect(self.scan_now)

        root = QVBoxLayout(self)
        head = QHBoxLayout()
        self.profile_label = QLabel(); self.profile_label.setWordWrap(True)
        self.btn_config = QPushButton("Cấu hình…"); self.btn_config.clicked.connect(self.configure)
        head.addWidget(self.profile_label, 1); head.addWidget(self.btn_config)
        root.addLayout(head)
        self.fields_label = QLabel(); self.fields_label.setObjectName("muted"); self.fields_label.setWordWrap(True)
        root.addWidget(self.fields_label)

        self.btn_scan = QPushButton(); self.btn_scan.setObjectName("talk"); self.btn_scan.clicked.connect(self.scan_now)
        root.addWidget(self.btn_scan)
        self.status = QLabel("Sẵn sàng. Đặt văn bản trước camera rồi bấm Lưu tạm."); self.status.setObjectName("state"); self.status.setWordWrap(True)
        root.addWidget(self.status)

        row = QHBoxLayout()
        self.btn_undo = QPushButton("Hoàn tác dòng vừa thêm"); self.btn_undo.clicked.connect(self.undo_last); self.btn_undo.setEnabled(False)
        self.btn_check = QPushButton("Soát lỗi cả bảng"); self.btn_check.clicked.connect(self.check_sheet)
        self.btn_cam = QPushButton("Thử camera"); self.btn_cam.clicked.connect(self.test_camera)
        row.addWidget(self.btn_undo, 1); row.addWidget(self.btn_check); row.addWidget(self.btn_cam)
        root.addLayout(row)

        root.addWidget(QLabel("Kết quả (⚠ = máy chưa chắc, hãy soát ô đó trong Excel)"))
        self.result = QListWidget(); self.result.setWordWrap(True)
        root.addWidget(self.result, 1)
        self.note = QLabel("Ảnh không được lưu. Mỗi lần quét thêm một dòng mới dưới dữ liệu; sai thì sửa trong Excel hoặc bấm Hoàn tác. "
                           "Ứng dụng không bao giờ lưu file Excel thay bạn.")
        self.note.setObjectName("muted"); self.note.setWordWrap(True)
        root.addWidget(self.note)
        self._refresh_header()

    # ---- hồ sơ
    def _load_profile(self) -> Profile:
        path = self.settings.scan_profile
        if path:
            try:
                return Profile.load(path)
            except (OSError, ValueError, KeyError) as e:
                log.warning("không nạp được hồ sơ %s: %s", path, e)
        return default_profile()

    def _refresh_header(self) -> None:
        p = self.profile
        problems = p.validate()
        self.profile_label.setText(f"Hồ sơ: {p.name}")
        labels = {c.field_id: c.label for c in p.schema.columns if c.field_id}
        names = [labels.get(f, f) for f in p.field_ids()]
        text = "Sẽ đọc: " + (", ".join(names) if names else "(chưa chọn trường nào)")
        if problems:
            text += "\n⚠ " + "; ".join(problems)
        self.fields_label.setText(text)
        key = KEYS.get(self.settings.scan_key, self.settings.scan_key)
        self.btn_scan.setText(f"Lưu tạm  ({key})")
        self.btn_scan.setEnabled(not problems and not self._busy)
        self._scanner = None

    def configure(self) -> None:
        dlg = ProfileDialog(self.profile, self.settings, self)
        if dlg.exec():
            self.profile = dlg.profile
            path = dlg.saved_path
            self.settings = dlg.settings
            self.settings.scan_profile = str(path)
            if self.on_settings:
                self.on_settings(self.settings)
            self._stop_key(); self._start_key()
            self._refresh_header()

    # ---- phím tắt: chỉ hoạt động khi cửa sổ này đang mở
    def _start_key(self) -> None:
        from ..scan.hotkey import EdgeKey
        try:
            self._key = EdgeKey(self.settings.scan_key, self.sig.hotkey.emit)
            self._key.start()
        except ValueError as e:
            self._set_status(str(e))

    def _stop_key(self) -> None:
        if self._key:
            self._key.stop()
            self._key = None

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._start_key()

    def closeEvent(self, e) -> None:  # noqa: N802
        self._stop_key()
        super().closeEvent(e)

    # ---- quét
    def _set_status(self, text: str) -> None:
        self.status.setText(text)

    def _busy_set(self, busy: bool) -> None:
        self._busy = busy
        self.btn_scan.setEnabled(not busy and not self.profile.validate())
        for b in (self.btn_check, self.btn_cam, self.btn_config):
            b.setEnabled(not busy)

    def scan_now(self) -> None:
        if self._busy or self.profile.validate():
            return
        self._busy_set(True)
        self.result.clear()
        self._set_status("Đang chụp và đọc… (khoảng 3–5 giây)")
        threading.Thread(target=self._work, args=(self.profile,), name="scan-work", daemon=True).start()

    def _work(self, profile: Profile) -> None:
        from ..scan.camera import CameraError, capture_frames, ensure_lit
        from ..scan.pipeline import Scanner
        from ..scan.writer import append_row
        from ..excel.errors import ExcelError
        try:
            o = profile.options
            frames = capture_frames(int(o["camera"]), float(o["seconds"]), int(o["frames"]))
            ensure_lit(frames)
            self.sig.status.emit(f"Đã chụp {len(frames)} khung, đang đọc chữ…")
            if self._scanner is None:
                self._scanner = Scanner(profile)
            scan = self._scanner.scan(frames)
            del frames                                              # không giữ, không ghi ảnh
            done = self.bot.excel.submit(lambda c: append_row(c, profile, scan)).result(timeout=60)
            self.sig.done.emit(done)
        except (CameraError, ExcelError, ValueError) as e:
            self.sig.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001
            log.exception("quét văn bản")
            self.sig.failed.emit(f"Lỗi không lường trước: {e}")

    def _on_done(self, r) -> None:
        self._busy_set(False)
        self.btn_undo.setEnabled(True)
        review = set(r.review)
        for label, value in r.written.items():
            how = {"scan": "đọc từ văn bản", "previous": "như dòng trên", "default": "mặc định", "serial": "số thứ tự tiếp"}.get(r.sources.get(label, ""), "")
            mark = "⚠ " if label in review else ""
            it = QListWidgetItem(f"{mark}{label}: {value}   ({how})")
            if mark:
                it.setForeground(Qt.darkRed)
            self.result.addItem(it)
        for label in r.empty:
            it = QListWidgetItem(f"{label}: (để trống — bạn nhập)"); it.setForeground(Qt.gray); self.result.addItem(it)
        for label in r.missing_columns:
            it = QListWidgetItem(f"{label}: bảng không có cột này nên bỏ qua"); it.setForeground(Qt.gray); self.result.addItem(it)
        self.fields_label.setText(f"Đã thêm dòng {r.row} ({r.sheet}). {len(r.review)} ô cần soát.")
        self._set_status(f"Đã điền dòng {r.row}. Soát các ô có ⚠ rồi đặt văn bản kế tiếp.")

    def _on_failed(self, msg: str) -> None:
        self._busy_set(False)
        self._set_status("Chưa thêm dòng nào. " + msg)

    def undo_last(self) -> None:
        def go():
            try:
                res = self.bot.excel.submit(lambda c: c.undo()).result(timeout=60)
                self.sig.status.emit(f"Đã hoàn tác {res.count} ô ({res.address}).")
            except Exception as e:  # noqa: BLE001
                self.sig.failed.emit(str(e))
        self.btn_undo.setEnabled(False)
        threading.Thread(target=go, daemon=True).start()

    def check_sheet(self) -> None:
        from ..scan.writer import check_sheet
        self._busy_set(True)
        self._set_status("Đang soát bảng (chỉ đọc)…")

        def go():
            try:
                issues = self.bot.excel.submit(lambda c: check_sheet(c, self.profile)).result(timeout=60)
                self.sig.checked.emit(issues)
            except Exception as e:  # noqa: BLE001
                self.sig.failed.emit(str(e))
        threading.Thread(target=go, daemon=True).start()

    def _on_checked(self, issues: list) -> None:
        self._busy_set(False)
        self.result.clear()
        for m in issues[:200]:
            self.result.addItem(m)
        self._set_status("Bảng không có lỗi nào máy nhận ra." if not issues else
                         f"Có {len(issues)} chỗ nên xem lại" + (" (hiện 200 đầu)" if len(issues) > 200 else "") + ". Máy chỉ báo, không sửa.")

    def test_camera(self) -> None:
        self._busy_set(True)
        self._set_status("Đang thử camera 0–3…")

        def go():
            from ..scan.camera import CameraError, brightness, capture_frames
            lines = []
            for i in range(4):
                try:
                    im = capture_frames(i, 0.6, 1)
                    b = brightness(im)
                    lines.append(f"Camera {i}: {im[0].width}×{im[0].height}, độ sáng {b:.0f}/255 — " + ("CÓ HÌNH" if b >= 20 else "đen/trống"))
                except CameraError:
                    lines.append(f"Camera {i}: không mở được")
            cur = int(self.profile.options["camera"])
            self.sig.status.emit(" · ".join(lines) + f".  Đang dùng camera {cur}; đổi trong Cấu hình nếu cần. (Ảnh không được lưu.)")
            self.sig.idle.emit()
        threading.Thread(target=go, daemon=True).start()
