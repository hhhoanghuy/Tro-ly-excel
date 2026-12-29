"""Cửa sổ nổi của trợ lý. Mọi việc chậm (STT, TTS, Excel) chạy ngoài luồng giao diện."""
from __future__ import annotations

import threading
from dataclasses import replace

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from ..settings import Settings
from .archive_dialog import ArchiveDialog
from .rules_dialog import RulesDialog
from .scan_dialog import ScanDialog
from ..speech.audio import PttEvent

KEY_NAMES = {"rctrl": "Ctrl phải", "rshift": "Shift phải", "lctrl": "Ctrl trái", "lshift": "Shift trái",
             "scrolllock": "Scroll Lock", "pause": "Pause"}

STYLE = """
QWidget { font-family: 'Segoe UI'; font-size: 10pt; }
QPushButton { padding: 7px 10px; border: 1px solid #b9c0c9; border-radius: 6px; background: #f6f7f9; color: #1d2430; }
QPushButton:hover { background: #eceff3; }
QPushButton:disabled { color: #9aa2ad; }
QPushButton#talk { padding: 14px 8px; font-weight: 600; }
QPushButton#talk:pressed { background: #d64545; color: white; border-color: #d64545; }
QPlainTextEdit, QListWidget { border: 1px solid #c9ced6; border-radius: 6px; }
QFrame#confirm { background: #fff4d6; border: 1px solid #e0b445; border-radius: 6px; }
QFrame#confirm QLabel { color: #4a3800; background: transparent; border: none; }
QLabel#state { font-weight: 600; }
QLabel#muted { color: #6b7380; font-size: 9pt; }
"""


class Bridge(QObject):
    """Chuyển sự kiện từ các luồng nền về luồng giao diện."""
    event = Signal(str, dict)

    def __call__(self, kind: str, **data) -> None:
        self.event.emit(kind, data)


class SettingsDialog(QDialog):
    def __init__(self, s: Settings, mics: list[str], voices: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cài đặt")
        self.s = s
        form = QFormLayout(self)
        self.mic = QComboBox(); self.mic.addItem("Tự chọn micro của máy", "")
        for m in mics:
            self.mic.addItem(m, m)
        self.voice = QComboBox()
        for v in (voices or [s.voice]):
            self.voice.addItem(v, v)
        self.dkey, self.ckey = QComboBox(), QComboBox()
        for box in (self.dkey, self.ckey):
            for k, n in KEY_NAMES.items():
                box.addItem(n, k)
        for box, val in ((self.mic, s.mic), (self.voice, s.voice), (self.dkey, s.dictation_key), (self.ckey, s.command_key)):
            box.setCurrentIndex(max(0, box.findData(val)))
        self.speak = QCheckBox("Đọc câu trả lời bằng giọng nói"); self.speak.setChecked(s.speak)
        self.gpu = QCheckBox("Nhận diện bằng card đồ họa (nhanh và chính xác hơn)"); self.gpu.setChecked(s.use_gpu)
        self.auto = QCheckBox("Đọc xong ghi luôn vào ô (không xem trước)"); self.auto.setChecked(s.auto_write)
        form.addRow("Micro", self.mic)
        from ..ai.agent import MODELS
        from ..ai.keys import has_key
        self.ai = QCheckBox("Bật trợ lý AI (Claude, có phí)"); self.ai.setChecked(s.ai_enabled)
        self.ai_model = QComboBox()
        for model, label in MODELS.items():
            self.ai_model.addItem(label, model)
        self.ai_model.setCurrentIndex(max(0, self.ai_model.findData(s.ai_model)))
        self.ai_key = QLineEdit(); self.ai_key.setEchoMode(QLineEdit.Password)
        self.ai_key.setPlaceholderText("Đã lưu key – để trống nếu không đổi" if has_key() else "Dán API key (sk-ant-…)")
        self.ai_forget = QCheckBox("Xóa API key đã lưu")
        warn = QLabel("Khi bật, câu hỏi và dữ liệu hồ sơ tra được sẽ gửi tới Anthropic. Chỉ bật nếu cơ quan cho phép.")
        warn.setWordWrap(True); warn.setObjectName("muted")
        form.addRow(self.ai); form.addRow("Mô hình AI", self.ai_model); form.addRow("API key", self.ai_key)
        form.addRow(self.ai_forget); form.addRow(warn)
        form.addRow("Giọng đọc", self.voice)
        form.addRow("Phím đọc chính tả", self.dkey)
        form.addRow("Phím ra lệnh", self.ckey)
        for w in (self.speak, self.gpu, self.auto):
            form.addRow(w)
        note = QLabel("Micro và card đồ họa có hiệu lực sau khi mở lại ứng dụng."); note.setObjectName("muted")
        form.addRow(note)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Lưu"); bb.button(QDialogButtonBox.Cancel).setText("Hủy")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        form.addRow(bb)

    def accept(self) -> None:
        if self.dkey.currentData() == self.ckey.currentData():
            self.ckey.setStyleSheet("border: 1px solid #d64545;")     # hai phím phải khác nhau
            return
        from ..ai.keys import delete_key, save_key
        if self.ai_forget.isChecked():
            delete_key()
        elif self.ai_key.text().strip():
            save_key(self.ai_key.text())
        super().accept()

    def result_settings(self) -> Settings:
        return replace(self.s, mic=self.mic.currentData(), voice=self.voice.currentData(), speak=self.speak.isChecked(),
                       dictation_key=self.dkey.currentData(), command_key=self.ckey.currentData(),
                       use_gpu=self.gpu.isChecked(), auto_write=self.auto.isChecked(),
                       ai_enabled=self.ai.isChecked(), ai_model=self.ai_model.currentData())


class MainWindow(QWidget):
    excel_state = Signal(str, str)        # (dòng trạng thái, ô đang chọn)
    draft_preview = Signal(str, str)      # (nội dung sẽ ghi, ghi chú)

    def __init__(self, assistant, bridge: Bridge, settings: Settings, on_settings=None, mics=None, voices=None):
        super().__init__()
        self.bot, self.settings, self.on_settings = assistant, settings, on_settings
        self.mics, self.voices = mics or (lambda: []), voices or (lambda: [])
        self.setWindowTitle("Trợ lý Excel")
        self.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint)
        self.setStyleSheet(STYLE)
        self.resize(430, 600)
        self._user_edited = False
        self._cell = ""
        self._state_future = None
        self.ready = False

        self._archive: ArchiveDialog | None = None
        self._scan: ScanDialog | None = None
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.excel_label = QLabel("Excel: đang kết nối…"); self.excel_label.setWordWrap(True)
        self.btn_settings = QPushButton("Cài đặt"); self.btn_settings.clicked.connect(self.open_settings)
        self.btn_rules = QPushButton("Quy chuẩn"); self.btn_rules.clicked.connect(self.open_rules)
        self.btn_reconnect = QPushButton("Nối lại"); self.btn_reconnect.clicked.connect(self.reconnect)
        top.addWidget(self.excel_label, 1); top.addWidget(self.btn_reconnect); top.addWidget(self.btn_rules); top.addWidget(self.btn_settings)
        root.addLayout(top)

        self.btn_archive = QPushButton("Kho hồ sơ: tìm trong toàn bộ thư mục"); self.btn_archive.clicked.connect(self.show_archive)
        self.btn_archive.setEnabled(assistant.archive is not None)
        root.addWidget(self.btn_archive)
        self.btn_scan = QPushButton("Quét văn bản bằng camera → thêm dòng vào mục lục"); self.btn_scan.clicked.connect(self.open_scan)
        root.addWidget(self.btn_scan)
        self.state = QLabel("Đang nạp mô hình giọng nói…"); self.state.setObjectName("state"); self.state.setWordWrap(True)
        root.addWidget(self.state)

        talk = QHBoxLayout()
        self.btn_dict, self.btn_cmd = QPushButton(), QPushButton()
        for b, mode in ((self.btn_dict, "dictation"), (self.btn_cmd, "command")):
            b.setObjectName("talk"); b.setEnabled(False)
            b.setFocusPolicy(Qt.NoFocus)
            b.pressed.connect(lambda m=mode: self._ptt("press", m))
            b.released.connect(lambda m=mode: self._ptt("release", m))
            talk.addWidget(b)
        root.addLayout(talk)
        self._label_buttons()

        root.addWidget(QLabel("Bản nháp (sửa được trước khi ghi)"))
        self.draft = QPlainTextEdit(); self.draft.setFixedHeight(84)
        self.draft.textChanged.connect(self._edited)
        root.addWidget(self.draft)
        self.draft_note = QLabel(""); self.draft_note.setObjectName("muted"); self.draft_note.setWordWrap(True)
        root.addWidget(self.draft_note)
        row = QHBoxLayout()
        self.btn_write = QPushButton("Ghi vào ô đang chọn"); self.btn_write.clicked.connect(self.write)
        self.btn_undo = QPushButton("Hoàn tác"); self.btn_undo.clicked.connect(lambda: self.run_command("hoàn tác"))
        self.btn_stop = QPushButton("Dừng đọc"); self.btn_stop.clicked.connect(lambda: self.run_command("dừng đọc"))
        self.btn_write.setEnabled(False)
        row.addWidget(self.btn_write, 1); row.addWidget(self.btn_undo); row.addWidget(self.btn_stop)
        root.addLayout(row)

        nav = QHBoxLayout()
        for label, command in (("◀ Lùi", "lùi"), ("Tiến ▶", "tiến"), ("▲ Lên", "lên dòng"), ("▼ Xuống", "xuống dòng"),
                               ("Xóa ô", "xóa ô"), ("Đọc dòng", "đọc dòng hiện tại")):
            b = QPushButton(label); b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, c=command: self.run_command(c))
            nav.addWidget(b)
        root.addLayout(nav)
        find = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Gõ nội dung cần tìm rồi Enter")
        self.search.returnPressed.connect(self.do_search)
        go = QPushButton("Tìm"); go.clicked.connect(self.do_search)
        find.addWidget(self.search, 1); find.addWidget(go)
        root.addLayout(find)
        keys = QLabel("Giữ phím ra lệnh rồi nói: ghi · ghi là … · sửa thành … · xóa ô · hoàn tác · tiến · lùi · lên dòng · xuống dòng · "
                      "đến dòng 40 · dòng trống · tìm … · kết quả tiếp theo · đọc dòng · đọc ô · dừng đọc · chuyển số thứ tự 17 xuống 18 · tìm trong kho … · … ở hộp nào · mở kết quả 2 · kiểm tra hồ sơ số 38 · xuất báo cáo · tạo hồ sơ số 700 dự án … · hoàn tác file · hỏi … (AI) · trợ giúp")
        keys.setWordWrap(True); keys.setObjectName("muted")
        root.addWidget(keys)

        self.confirm = QFrame(); self.confirm.setObjectName("confirm")
        cl = QVBoxLayout(self.confirm)
        self.confirm_text = QLabel(""); self.confirm_text.setWordWrap(True)
        cb = QHBoxLayout()
        yes, no = QPushButton("Đồng ý"), QPushButton("Hủy")
        yes.clicked.connect(lambda: self.run_command("đồng ý")); no.clicked.connect(lambda: self.run_command("hủy"))
        cb.addStretch(1); cb.addWidget(yes); cb.addWidget(no)
        cl.addWidget(self.confirm_text); cl.addLayout(cb)
        self.confirm.hide()
        root.addWidget(self.confirm)

        root.addWidget(QLabel("Trả lời và kết quả (bấm đúp kết quả để đi tới ô)"))
        self.log = QListWidget(); self.log.setWordWrap(True)
        self.log.itemDoubleClicked.connect(self._goto_item)
        root.addWidget(self.log, 1)

        bridge.event.connect(self.on_event)
        self.excel_state.connect(self._show_excel)
        self.draft_preview.connect(self._show_preview)
        self.timer = QTimer(self); self.timer.timeout.connect(self.poll_excel); self.timer.start(1500)

    # ---- việc chạy nền
    def _bg(self, fn):
        return self.bot._pool.submit(fn)

    def run_command(self, text: str) -> None:
        self._bg(lambda: self.bot.handle_text(text, "command"))

    def write(self) -> None:
        self.run_command("ghi vào ô đang chọn")

    def _ptt(self, kind: str, mode: str) -> None:
        event = PttEvent(kind, mode, 1.0)
        if kind == "press":                      # chạy ngay để lần thả không bao giờ đến trước lần nhấn
            self.bot.on_ptt(event)
        else:                                    # kết thúc ghi mất ~0,2 s: không chặn giao diện
            threading.Thread(target=self.bot.on_ptt, args=(event,), daemon=True).start()

    def set_ready(self, text: str) -> None:
        self.ready = True
        self.btn_dict.setEnabled(True); self.btn_cmd.setEnabled(True)
        self.state.setText(text)

    def _label_buttons(self) -> None:
        self.btn_dict.setText(f"Đọc chính tả\ngiữ {KEY_NAMES.get(self.settings.dictation_key, '')}")
        self.btn_cmd.setText(f"Ra lệnh\ngiữ {KEY_NAMES.get(self.settings.command_key, '')}")

    # ---- trạng thái Excel
    def poll_excel(self) -> None:
        if self._state_future and not self._state_future.done():
            return
        self._state_future = self.bot.excel.submit(lambda c: c.state())
        self._state_future.add_done_callback(self._state_done)

    def _state_done(self, fut) -> None:
        try:
            st = fut.result()
            if not st.active_workbook:
                self.excel_state.emit("Excel: chưa mở file nào", "")
            else:
                self.excel_state.emit(f"{st.active_workbook}\n{st.active_sheet} · ô {st.active_cell}",
                                      f"{st.active_workbook}!{st.active_sheet}!{st.active_cell}")
        except Exception as e:  # noqa: BLE001
            self.bot.excel.reset()                     # Excel bị đóng/mở lại → lần sau gắn lại
            self.excel_state.emit(f"Excel: {getattr(e, 'message', 'mất kết nối')}", "")

    def _show_excel(self, text: str, cell: str) -> None:
        self.excel_label.setText(text)
        if cell != self._cell:
            self._cell = cell
            if cell and self.bot.pending and not self._user_edited:
                self.refresh_preview()                 # đổi ô → nội dung sẽ ghi có thể khác theo cột

    def reconnect(self) -> None:
        self.bot.excel.reset()
        self.excel_label.setText("Excel: đang kết nối…")
        self.poll_excel()

    # ---- bản nháp
    def refresh_preview(self) -> None:
        def work():
            text, notes = self.bot.preview()
            self.draft_preview.emit(text, "; ".join(notes))
        self._bg(work)

    def _show_preview(self, text: str, notes: str) -> None:
        if self._user_edited:
            return
        self.draft.blockSignals(True)
        self.draft.setPlainText(text)
        self.draft.blockSignals(False)
        self.draft_note.setText(f"Đã chỉnh: {notes}" if notes else "")
        self.btn_write.setEnabled(bool(text))

    def _edited(self) -> None:
        self._user_edited = True
        text = self.draft.toPlainText()
        self.bot.set_draft(text)
        self.btn_write.setEnabled(bool(text.strip()))
        self.draft_note.setText("Bạn đã sửa: sẽ ghi đúng như trong khung.")

    def _clear_draft(self) -> None:
        self.draft.blockSignals(True); self.draft.clear(); self.draft.blockSignals(False)
        self._user_edited = False
        self.draft_note.setText("")
        self.btn_write.setEnabled(False)

    # ---- sự kiện từ trợ lý
    def add_log(self, text: str, address: str = "") -> None:
        item = QListWidgetItem(text)
        item.setData(Qt.UserRole, address)
        self.log.addItem(item)
        while self.log.count() > 200:
            self.log.takeItem(0)
        self.log.scrollToBottom()

    def _goto_item(self, item) -> None:
        address = item.data(Qt.UserRole)
        if address:
            self.bot.excel.submit(lambda c: c.goto(address))

    def on_event(self, kind: str, d: dict) -> None:
        if kind == "status":
            label = {"recording": "● Đang ghi âm…", "transcribing": "Đang nhận diện…", "idle": "Sẵn sàng"}.get(d.get("state"), "")
            self.state.setText(d.get("note") or label)
        elif kind == "recognized":
            mode = "Chính tả" if d["mode"] == "dictation" else "Lệnh"
            self.add_log(f"Bạn ({mode}, {d['seconds']:.1f}s): {d['text']}")
        elif kind == "dictation":
            self._user_edited = False
            self.refresh_preview()
        elif kind == "reply":
            asking = self.bot.awaiting is not None
            self.confirm.setVisible(asking)
            if asking:
                self.confirm_text.setText(d["display"])
            self.add_log(f"Trợ lý: {d['display']}")
            result = self.bot.results
            if d.get("intent") in ("FIND", "FIND_EMPTY") and result:
                t = result["table"]
                for m in result["matches"][:20]:
                    row = " · ".join(v for v in t.row_text(m.row_index)[:4] if v)
                    self.add_log(f"   dòng {m.excel_row}: {row}", m.address)
            if d.get("intent") in ("WRITE_PENDING", "WRITE_TEXT", "EDIT", "") and self.bot.pending is None:
                self._clear_draft()
        elif kind == "archive":
            dialog = self.archive_window()
            dialog.query.setText(d["query"])
            dialog.show_hits(d["hits"])
            self.show_archive()
        elif kind == "error":
            self.add_log(f"Lỗi: {d['message']}")

    # ---- kho hồ sơ
    def archive_window(self) -> ArchiveDialog:
        if self._archive is None:
            self._archive = ArchiveDialog(self.bot.archive, self.settings.archive_root, on_root=self._set_archive_root,
                                          on_open=self._open_hit, parent=self, actions=self._archive_actions())
        return self._archive

    def _archive_actions(self) -> dict:
        def catalogue():
            from ..reports import export_catalogue
            path, total = export_catalogue(self.bot.archive, self.bot.reports_dir)
            return f"Đã lập mục lục tổng hợp {total} văn bản.", str(path)
        return {"check": lambda: self.bot.check_summary(None), "catalogue": catalogue, "open": lambda p: self.bot.open_file(p),
                "files": self.show_files}

    def show_files(self) -> None:
        from .files_dialog import FilesDialog
        ops = self.bot.file_ops() if self.bot.file_ops else None
        if ops is None:
            self.archive_window().status.setText("Hãy chọn thư mục kho trước.")
            return
        FilesDialog(ops, self.bot.archive, changed=self.archive_window().rescan, opener=self.bot.open_file, parent=self).exec()

    def show_archive(self) -> None:
        d = self.archive_window()
        d.show(); d.raise_(); d.activateWindow()

    def _set_archive_root(self, root: str) -> None:
        self.settings = replace(self.settings, archive_root=root)
        if self.on_settings:
            self.on_settings(self.settings)

    def _open_hit(self, hit) -> None:
        def work():
            try:
                self.bot.open_hit(hit)
            except Exception as e:  # noqa: BLE001
                self.bot.ui("error", message=getattr(e, "message", str(e)))
        self._bg(work)

    def do_search(self) -> None:
        q = self.search.text().strip()
        if q:
            self.run_command(f"tìm {q}")

    def closeEvent(self, e) -> None:  # noqa: N802
        if self._scan is not None:
            self._scan.close()               # tắt phím tắt Lưu tạm cùng cửa sổ chính
        super().closeEvent(e)

    # ---- quét văn bản bằng camera
    def open_scan(self) -> None:
        if self._scan is None:
            self._scan = ScanDialog(self.bot, self.settings, on_settings=self._scan_settings, parent=None)
        self._scan.show(); self._scan.raise_(); self._scan.activateWindow()

    def _scan_settings(self, settings: Settings) -> None:
        self.settings = settings
        if self.on_settings:
            self.on_settings(settings)

    # ---- quy chuẩn viết và từ viết tắt
    def open_rules(self) -> None:
        dlg = RulesDialog(self.settings, parent=self)
        if dlg.exec():
            self.apply_rules(dlg.result_settings())

    def apply_rules(self, settings: Settings) -> None:
        from ..speech.commands import reload_lexicon
        from ..text.itn import Itn
        self.settings = settings
        self.bot.itn = Itn()                   # nạp lại từ điển vừa sửa
        reload_lexicon()
        if self.on_settings:
            self.on_settings(settings)
        if self.bot.pending and not self._user_edited:
            self.bot.pending.itn = self.bot.itn(self.bot.pending.raw)
            self.refresh_preview()
        self.add_log("Đã cập nhật quy chuẩn viết và từ viết tắt.")

    # ---- cài đặt
    def open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self.mics(), self.voices(), self)
        if dlg.exec():
            self.settings = dlg.result_settings()
            self._label_buttons()
            if self.on_settings:
                self.on_settings(self.settings)
