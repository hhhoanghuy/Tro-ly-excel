"""Cửa sổ "Kho hồ sơ": chọn thư mục, cập nhật chỉ mục, tìm, bấm đúp để mở đúng dòng trong Excel."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..archive import ArchiveIndex, Hit

COLUMNS = ["Hồ sơ", "STT", "Số, ký hiệu", "Ngày", "Trích yếu", "Hộp", "File"]


class ArchiveDialog(QDialog):
    progress = Signal(str)
    report_done = Signal(str, str)
    scanned = Signal(str)

    def __init__(self, index: ArchiveIndex, root: str = "", on_root=None, on_open=None, parent=None, actions=None):
        super().__init__(parent)
        self.setWindowTitle("Kho hồ sơ")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.resize(900, 520)
        self.index, self.root, self.on_root, self.on_open = index, root, on_root, on_open
        self.hits: list[Hit] = []
        self._scanning = False
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.root_label = QLabel(); self.root_label.setWordWrap(True)
        choose = QPushButton("Chọn thư mục"); choose.clicked.connect(self.choose_folder)
        self.update_button = QPushButton("Cập nhật chỉ mục"); self.update_button.clicked.connect(self.rescan)
        top.addWidget(self.root_label, 1); top.addWidget(choose); top.addWidget(self.update_button)
        lay.addLayout(top)
        self.status = QLabel(); self.status.setObjectName("muted"); self.status.setWordWrap(True)
        lay.addWidget(self.status)
        bar = QHBoxLayout()
        self.query = QLineEdit(); self.query.setPlaceholderText("Ví dụ: quyết định 225, kế hoạch lựa chọn nhà thầu chiếu sáng Vân Hà")
        self.query.returnPressed.connect(self.search)
        go = QPushButton("Tìm"); go.setAutoDefault(False); go.clicked.connect(self.search)
        choose.setAutoDefault(False); self.update_button.setAutoDefault(False)
        bar.addWidget(self.query, 1); bar.addWidget(go)
        lay.addLayout(bar)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self.open_row)
        lay.addWidget(self.table, 1)
        self.actions = actions or {}
        extra = QHBoxLayout()
        for label, key in (("Kiểm tra lỗi và thống kê", "check"), ("Mục lục tổng hợp", "catalogue"), ("Thao tác file…", "files")):
            if key in self.actions:
                b = QPushButton(label); b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, k=key: self.run_action(k))
                extra.addWidget(b)
        extra.addStretch(1)
        lay.addLayout(extra)
        self.report_done.connect(self._report_ready)
        lay.addWidget(QLabel("Bấm đúp một dòng để mở file trong Excel đúng dòng đó. Kho chỉ được đọc, không bị sửa."))
        self.progress.connect(self.status.setText)
        self.scanned.connect(self._scan_done)
        self._show_root()

    def _show_root(self) -> None:
        self.root_label.setText(f"Thư mục kho: {self.root}" if self.root else "Chưa chọn thư mục kho.")
        s = self.index.stats()
        self.status.setText(f"Đã lập chỉ mục: {s['dossiers']} hồ sơ, {s['documents']} văn bản, {s['catalogs']} file danh mục.")

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục kho hồ sơ", self.root or str(Path.home()))
        if folder:
            self.root = str(Path(folder))
            if self.on_root:
                self.on_root(self.root)
            self._show_root()
            self.rescan()

    def rescan(self) -> None:
        if self._scanning or not self.root:
            return
        self._scanning = True
        self.update_button.setEnabled(False)
        self.status.setText("Đang quét thư mục…")

        def work() -> None:
            try:
                r = self.index.scan(Path(self.root), lambda a, b: self.progress.emit(f"Đang đọc {a}/{b} file…"))
                text = (f"Xong: {r.dossiers} hồ sơ, {r.documents} văn bản; đọc mới {r.updated} file, bỏ {r.removed}."
                        + (f" Không đọc được {len(r.failed)} file." if r.failed else ""))
            except Exception as e:  # noqa: BLE001
                text = f"Lỗi khi quét: {e}"
            self.scanned.emit(text)

        threading.Thread(target=work, daemon=True).start()

    def _scan_done(self, text: str) -> None:
        self._scanning = False
        self.update_button.setEnabled(True)
        self.status.setText(text)

    def search(self) -> None:
        q = self.query.text().strip()
        if q:
            hits = self.index.search_documents(q, limit=200)
            self.show_hits(hits)
            self.status.setText(f"{len(hits)} văn bản khớp “{q}” (đã gộp các bản trùng).")

    def run_action(self, key: str) -> None:
        if key == "files":
            self.actions[key]()
            return
        self.status.setText("Đang lập báo cáo…")

        def work() -> None:
            try:
                text, path = self.actions[key]()
            except Exception as e:  # noqa: BLE001
                text, path = f"Lỗi: {e}", ""
            self.report_done.emit(text, path)

        threading.Thread(target=work, daemon=True).start()

    def _report_ready(self, text: str, path: str) -> None:
        self.status.setText(f"{text}  {path}".strip())
        if path:
            self.actions.get("open", lambda p: None)(path)

    def show_hits(self, hits: list[Hit]) -> None:
        self.hits = hits
        self.table.setRowCount(len(hits))
        for r, h in enumerate(hits):
            name = Path(h.path).name + (f"  (+{h.copies - 1} bản)" if h.copies > 1 else "")
            for c, value in enumerate([h.dossier, h.stt, h.so_kh, h.ngay, h.trich_yeu, h.hop, name]):
                item = QTableWidgetItem(value)
                item.setToolTip(f"{h.title}\n{h.path}" if c in (0, 6) else value)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(6, min(self.table.columnWidth(6), 220))

    def open_row(self, row: int, _column: int = 0) -> None:
        if self.on_open and 0 <= row < len(self.hits):
            self.on_open(self.hits[row])
