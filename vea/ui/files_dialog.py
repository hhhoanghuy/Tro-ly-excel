"""Cửa sổ "Thao tác file": tạo hồ sơ, chuẩn hóa tên, chuyển/sao chép. Luôn xem trước; hoàn tác được."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ..files import FileOp, FileOpError, FileOps


def _button(text, slot) -> QPushButton:
    b = QPushButton(text)
    b.setAutoDefault(False)
    b.clicked.connect(lambda _=False: slot())
    return b


class FilesDialog(QDialog):
    def __init__(self, ops: FileOps, index, changed=None, opener=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Thao tác file trong kho")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.resize(820, 480)
        self.ops, self.index, self.changed, self.opener = ops, index, changed, opener
        self.plan: list[FileOp] = []
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        new = QWidget(); form = QFormLayout(new)
        self.number, self.project, self.folder = QLineEdit(), QLineEdit(), QLineEdit(str(ops.root / "Hồ sơ mới"))
        row = QHBoxLayout(); row.addWidget(self.folder, 1); row.addWidget(_button("Chọn…", lambda: self._pick_folder(self.folder)))
        form.addRow("Số hồ sơ", self.number); form.addRow("Tên dự án", self.project); form.addRow("Thư mục", row)
        form.addRow(_button("Tạo hồ sơ", self.create))
        tabs.addTab(new, "Tạo hồ sơ mới")

        names = QWidget(); nl = QVBoxLayout(names)
        self.names_folder = QLineEdit(str(ops.root))
        row = QHBoxLayout(); row.addWidget(self.names_folder, 1); row.addWidget(_button("Chọn…", lambda: self._pick_folder(self.names_folder)))
        row.addWidget(_button("Xem trước", self.preview_names))
        nl.addLayout(row)
        nl.addWidget(QLabel("Tên chuẩn: “Hồ sơ số NN Dự án <tên>.xlsx”, lấy số và tên từ nội dung file."))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Tên hiện tại", "Tên mới"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        nl.addWidget(self.table, 1)
        self.apply_names_button = _button("Đổi tên các dòng đã đánh dấu", self.apply_names)
        self.apply_names_button.setEnabled(False)
        nl.addWidget(self.apply_names_button)
        tabs.addTab(names, "Chuẩn hóa tên file")

        move = QWidget(); ml = QVBoxLayout(move)
        self.files_label = QLabel("Chưa chọn file nào."); self.files_label.setWordWrap(True)
        self.selected: list[str] = []
        self.dest = QLineEdit()
        self.copy = QCheckBox("Sao chép (giữ file ở chỗ cũ)")
        ml.addWidget(_button("Chọn file…", self.pick_files)); ml.addWidget(self.files_label)
        row = QHBoxLayout(); row.addWidget(QLabel("Thư mục đích")); row.addWidget(self.dest, 1)
        row.addWidget(_button("Chọn…", lambda: self._pick_folder(self.dest)))
        ml.addLayout(row); ml.addWidget(self.copy); ml.addWidget(_button("Thực hiện", self.transfer)); ml.addStretch(1)
        tabs.addTab(move, "Chuyển / sao chép")

        bottom = QHBoxLayout()
        self.status = QLabel("Không ghi đè, không xóa hẳn."); self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1); bottom.addWidget(_button("Hoàn tác lượt gần nhất", self.undo))
        lay.addLayout(bottom)

    # ---- tiện ích
    def _pick_folder(self, edit: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục", edit.text() or str(self.ops.root))
        if folder:
            edit.setText(str(Path(folder)))

    def ask(self, text: str) -> bool:
        return QMessageBox.question(self, "Xác nhận", text) == QMessageBox.Yes

    def _run(self, fn, done_text: str) -> bool:
        try:
            result = fn()
        except (FileOpError, OSError) as e:
            self.status.setText(getattr(e, "message", str(e)))
            return False
        self.status.setText(done_text.format(result))
        if self.changed:
            self.changed()                      # cập nhật chỉ mục kho
        return True

    # ---- các thao tác
    def create(self) -> None:
        number, project = self.number.text().strip(), self.project.text().strip()
        try:
            op = self.ops.plan_new_dossier(number, project, Path(self.folder.text()))
        except FileOpError as e:
            self.status.setText(e.message)
            return
        if self.ask(f"Tạo file mới?\n{op.dst}") and self._run(lambda: self.ops.apply([op], {"number": number, "project": project}),
                                                                "Đã tạo hồ sơ."):
            if self.opener:
                self.opener(op.dst)

    def preview_names(self) -> None:
        try:
            self.plan = self.ops.plan_standard_names(self.index, Path(self.names_folder.text()))
        except FileOpError as e:
            self.status.setText(e.message)
            return
        self.table.setRowCount(len(self.plan))
        for r, op in enumerate(self.plan):
            old = QTableWidgetItem(Path(op.src).name)
            old.setCheckState(Qt.Checked)
            old.setToolTip(op.src)
            self.table.setItem(r, 0, old)
            self.table.setItem(r, 1, QTableWidgetItem(Path(op.dst).name))
        self.apply_names_button.setEnabled(bool(self.plan))
        self.status.setText(f"{len(self.plan)} file có tên khác chuẩn." if self.plan else "Không có file nào cần đổi tên.")

    def apply_names(self) -> None:
        chosen = [op for r, op in enumerate(self.plan) if self.table.item(r, 0).checkState() == Qt.Checked]
        if chosen and self.ask(f"Đổi tên {len(chosen)} file?") and self._run(lambda: self.ops.apply(chosen), "Đã đổi tên {} file."):
            self.table.setRowCount(0)
            self.plan = []
            self.apply_names_button.setEnabled(False)

    def pick_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Chọn file", str(self.ops.root))
        if files:
            self.selected = files
            self.files_label.setText(f"{len(files)} file: " + ", ".join(Path(f).name for f in files[:5]) + ("…" if len(files) > 5 else ""))

    def transfer(self) -> None:
        if not self.selected or not self.dest.text():
            self.status.setText("Hãy chọn file và thư mục đích.")
            return
        verb = "Sao chép" if self.copy.isChecked() else "Chuyển"
        try:
            plan = self.ops.plan_transfer(self.selected, self.dest.text(), self.copy.isChecked())
        except FileOpError as e:
            self.status.setText(e.message)
            return
        if self.ask(f"{verb} {len(plan)} file tới {self.dest.text()}?") and self._run(lambda: self.ops.apply(plan), "Xong {} file."):
            self.selected = []
            self.files_label.setText("Chưa chọn file nào.")

    def undo(self) -> None:
        batch = self.ops.last_batch()
        if batch is None:
            self.status.setText("Không có thao tác file nào để hoàn tác.")
        elif self.ask(f"Hoàn tác thao tác gần nhất ({len(batch['ops'])} file)?"):
            self._run(self.ops.undo, "Đã hoàn tác {} file.")
