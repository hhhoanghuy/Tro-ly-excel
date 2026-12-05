"""Màn hình "Quy chuẩn": bật/tắt quy tắc viết và quản lý từ viết tắt (các file CSV trong data/lexicon/)."""
from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView,
                               QLabel, QMessageBox, QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from ..settings import Settings
from ..text.lexicon import DEFAULT_DIR

RULES = [
    ("rule_capitalize_first", "Viết hoa chữ đầu", "quyết định về việc… → Quyết định về việc…"),
    ("rule_abbreviate", "Viết tắt ngay trong câu", "ủy ban nhân dân xã → UBND xã (danh sách ở thẻ Từ viết tắt)"),
    ("rule_proper_names", "Viết hoa địa danh, tên riêng theo bảng đang mở", "thư lâm → Thư Lâm"),
    ("rule_column_values", "Cột chỉ có vài giá trị: lấy giá trị sẵn có", "bọn gốc → Bản gốc · phô tô → Photo"),
    ("rule_two_digit", "Cột số lượng viết 2 chữ số", "một → 01"),
    ("rule_strip_so", "Cột số, ký hiệu: bỏ chữ “số” đứng đầu", "số 125/QĐ-UBND → 125/QĐ-UBND"),
]
GROUPS = {
    "viet_tat_trong_cau": ("Viết tắt trong câu", "Cụm từ ở đây được thay bằng chữ viết tắt ngay trong nội dung ghi vào ô."),
    "doc_types": ("Loại văn bản", "Dùng ghép số, ký hiệu: “số 125 quyết định ủy ban nhân dân” → 125/QĐ-UBND. "
                                  "Theo Phụ lục III Nghị định 30/2020 (chép từ trang tổng hợp, nên đối chiếu lại)."),
    "agencies": ("Cơ quan", "Dùng ghép số, ký hiệu."),
    "departments": ("Phòng, ban", "Dùng ghép số, ký hiệu."),
    "positions": ("Chức vụ", "Dùng ghép số, ký hiệu."),
    "custom": ("Riêng của đơn vị", "Chữ viết tắt riêng của cơ quan bạn (ví dụ ban quản lý dự án → QLDA), dùng khi ghép số, ký hiệu."),
}
FIELDS = ["term", "aliases", "abbreviation", "notes"]


def read_group(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [{k: (row.get(k) or "") for k in FIELDS} for row in csv.DictReader(f)]


def write_group(path: Path, rows: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, quoting=csv.QUOTE_ALL)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)               # ghi nguyên tử: không hỏng file nếu bị ngắt giữa chừng


class GroupEditor(QWidget):
    def __init__(self, path: Path, hint: str):
        super().__init__()
        self.path = path
        self.original = [r for r in read_group(path) if r["term"] or r["abbreviation"]]
        lay = QVBoxLayout(self)
        note = QLabel(hint); note.setWordWrap(True)
        lay.addWidget(note)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Cụm từ đầy đủ", "Viết tắt", "Cách nói khác (ngăn bằng |)"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        for row in self.original:
            self.add_row(row)
        lay.addWidget(self.table, 1)
        bar = QHBoxLayout()
        add, delete = QPushButton("Thêm dòng"), QPushButton("Xóa dòng đã chọn")
        add.clicked.connect(self.add_blank)
        delete.clicked.connect(self.delete_selected)
        bar.addWidget(add); bar.addWidget(delete); bar.addStretch(1)
        lay.addLayout(bar)

    def add_row(self, row: dict) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, key in enumerate(("term", "abbreviation", "aliases")):
            item = QTableWidgetItem(row.get(key, ""))
            if c == 0:
                item.setData(Qt.UserRole, row.get("notes", ""))          # giữ ghi chú nguồn của dòng
            self.table.setItem(r, c, item)

    def add_blank(self) -> None:
        self.add_row({})
        last = self.table.rowCount() - 1
        self.table.setCurrentCell(last, 0)
        self.table.scrollToBottom()
        self.table.editItem(self.table.item(last, 0))

    def delete_selected(self) -> None:
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)

    def rows(self) -> list[dict]:
        def text(r, c):
            item = self.table.item(r, c)
            return item.text().strip() if item else ""

        out = []
        for r in range(self.table.rowCount()):
            if text(r, 0) or text(r, 1):
                notes = self.table.item(r, 0).data(Qt.UserRole) if self.table.item(r, 0) else ""
                out.append({"term": text(r, 0), "abbreviation": text(r, 1), "aliases": text(r, 2), "notes": notes or ""})
        return out

    def problems(self) -> list[str]:
        out, seen = [], set()
        for row in self.rows():
            if not row["term"]:
                out.append(f"Chữ viết tắt “{row['abbreviation']}” chưa có cụm từ đầy đủ.")
            elif row["term"].lower() in seen:
                out.append(f"“{row['term']}” bị lặp.")
            seen.add(row["term"].lower())
        return out

    def changed(self) -> bool:
        key = lambda rows: [(r["term"], r["abbreviation"], r["aliases"]) for r in rows]
        return key(self.rows()) != key(self.original)


class RulesDialog(QDialog):
    def __init__(self, settings: Settings, folder: Path = DEFAULT_DIR, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Quy chuẩn viết và từ viết tắt")
        self.resize(640, 500)
        self.settings = settings
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        page = QWidget(); pl = QVBoxLayout(page)
        self.checks: dict[str, QCheckBox] = {}
        for key, title, example in RULES:
            box = QCheckBox(title); box.setChecked(getattr(settings, key))
            ex = QLabel(example); ex.setObjectName("muted"); ex.setIndent(24); ex.setWordWrap(True)
            pl.addWidget(box); pl.addWidget(ex)
            self.checks[key] = box
        pl.addStretch(1)
        tabs.addTab(page, "Quy chuẩn viết")

        words = QWidget(); wl = QVBoxLayout(words)
        self.combo, self.stack = QComboBox(), QStackedWidget()
        self.editors: list[GroupEditor] = []
        names = list(GROUPS) + sorted(p.stem for p in folder.glob("*.csv") if p.stem not in GROUPS)
        for name in names:
            title, hint = GROUPS.get(name, (name, "Nhóm riêng, dùng khi ghép số, ký hiệu."))
            editor = GroupEditor(folder / f"{name}.csv", hint)
            self.editors.append(editor)
            self.stack.addWidget(editor)
            self.combo.addItem(title)
        self.combo.currentIndexChanged.connect(self.stack.setCurrentIndex)
        wl.addWidget(self.combo); wl.addWidget(self.stack, 1)
        tabs.addTab(words, "Từ viết tắt")

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Lưu"); bb.button(QDialogButtonBox.Cancel).setText("Hủy")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def accept(self) -> None:
        problems = [p for e in self.editors for p in e.problems()]
        if problems:
            QMessageBox.warning(self, "Chưa lưu được", "\n".join(problems[:8]))
            return
        for e in self.editors:
            if e.changed():
                write_group(e.path, e.rows())
        super().accept()

    def result_settings(self) -> Settings:
        return replace(self.settings, **{k: b.isChecked() for k, b in self.checks.items()})
