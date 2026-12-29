"""Cấu hình hồ sơ quét: chọn cột của mục lục, trường nào lấy từ văn bản, kiểu, giá trị mặc định, trường tự thêm, camera.
Mọi thứ lưu thành file JSON trong data/profiles_local/ — đổi mục lục không phải sửa mã."""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QWidget, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..catalog import Column, Schema
from ..catalog.schema import TYPES, slug
from ..rules.engine import load_library
from ..scan import Profile, default_profile, from_catalog, list_profiles
from ..scan.profile import LOCAL_DIR, label_of
from ..settings import Settings

TYPE_NAMES = {"text": "Chữ", "date": "Ngày (dd/mm/yyyy)", "int": "Số nguyên", "choice": "Chọn trong danh sách", "serial": "Số thứ tự (tự +1)"}
NONE = "(không đọc từ văn bản)"
KEYS = [("pause", "Pause"), ("scrolllock", "Scroll Lock"), ("f13", "F13"), ("f14", "F14"), ("f15", "F15"), ("f16", "F16")]
COLS = ["Tên cột trong Excel", "Tên gọi khác (; ngăn cách)", "Lấy từ", "Kiểu", "Như dòng trên", "Mặc định", "Danh sách chọn (; ngăn cách)"]


class RegionPicker(QLabel):
    """Ảnh mẫu thu nhỏ để kéo khung chuột quanh vùng cần lấy. Phát `picked(trái, trên, phải, dưới)` theo tỉ lệ 0–1 của ảnh."""
    picked = Signal(float, float, float, float)
    MAX = (560, 640)

    def __init__(self):
        super().__init__("Chưa có ảnh mẫu")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(*self.MAX)
        self.setStyleSheet("border:1px solid #c9ced6; background:#f6f7f9; color:#6b7380")
        self._pix: QPixmap | None = None
        self._a = self._b = None
        self._rect: QRect | None = None

    def set_image(self, im) -> None:
        im = im.convert("RGB")
        data = im.tobytes("raw", "RGB")
        qi = QImage(data, im.width, im.height, im.width * 3, QImage.Format_RGB888).copy()
        self._pix = QPixmap.fromImage(qi).scaled(*self.MAX, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._rect = None
        self.setPixmap(self._pix)
        self.setFixedSize(self._pix.size())

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self._pix is not None:
            self._a = self._b = e.position().toPoint()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._a is not None:
            self._b = e.position().toPoint()
            self._rect = QRect(self._a, self._b).normalized()
            self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._a is None or self._pix is None:
            return
        self._b = e.position().toPoint()
        self._rect = QRect(self._a, self._b).normalized().intersected(self.rect())
        self._a = None
        self.update()
        w, h = self._pix.width(), self._pix.height()
        r = self._rect
        self.picked.emit(r.left() / w, r.top() / h, r.right() / w, r.bottom() / h)

    def paintEvent(self, e) -> None:  # noqa: N802
        super().paintEvent(e)
        if self._rect is not None:
            qp = QPainter(self)
            qp.setPen(QPen(QColor("#d64545"), 2))
            qp.setBrush(QColor(214, 69, 69, 40))
            qp.drawRect(self._rect)
            qp.end()


class CustomFieldDialog(QDialog):
    """Thêm trường tự định nghĩa: tìm theo nhãn trên văn bản (ví dụ “Người ký”, “Địa chỉ”) hoặc theo mẫu chữ."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Thêm trường tự định nghĩa")
        form = QFormLayout(self)
        self.label = QLineEdit(); self.label.setPlaceholderText("Ví dụ: Người ký")
        self.kind = QComboBox(); self.kind.addItem("Theo nhãn trên văn bản (giá trị nằm sau nhãn)", "label"); self.kind.addItem("Theo mẫu chữ (biểu thức chính quy)", "pattern"); self.kind.addItem("Theo vùng trên trang (kéo khung trên ảnh mẫu)", "region")
        self.text = QLineEdit(); self.text.setPlaceholderText("Nhãn, cách nhau bằng ;  Ví dụ: Người ký; Ký tên")
        self.lines = QSpinBox(); self.lines.setRange(1, 8); self.lines.setValue(1)
        form.addRow("Tên trường", self.label)
        form.addRow("Cách tìm", self.kind)
        form.addRow("Nhãn / mẫu", self.text)
        form.addRow("Số dòng tối đa của giá trị", self.lines)
        self.region_box = QWidget()
        rb = QVBoxLayout(self.region_box); rb.setContentsMargins(0, 0, 0, 0)
        btns = QHBoxLayout()
        b_file = QPushButton("Chọn ảnh mẫu…"); b_file.clicked.connect(self._pick_file)
        b_cam = QPushButton("Chụp từ camera"); b_cam.clicked.connect(self._pick_camera)
        btns.addWidget(b_file); btns.addWidget(b_cam); btns.addStretch(1)
        rb.addLayout(btns)
        self.picker = RegionPicker(); self.picker.picked.connect(self._on_picked)
        rb.addWidget(self.picker)
        self.preview = QLabel("Kéo khung chuột quanh vùng chứa thông tin cần lấy."); self.preview.setWordWrap(True)
        rb.addWidget(self.preview)
        form.addRow(self.region_box)
        self._rect: list[float] | None = None
        self._engine = None
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self._kind_changed()
        hint = QLabel("Trường tự thêm chưa được đo độ chính xác nên luôn được đánh dấu cần soát.")
        hint.setObjectName("muted"); hint.setWordWrap(True)
        form.addRow(hint)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self._ok); box.rejected.connect(self.reject)
        form.addRow(box)
        self.result_field: dict | None = None

    def _kind_changed(self) -> None:
        region = self.kind.currentData() == "region"
        self.region_box.setVisible(region)
        for w in (self.text, self.lines):
            w.setEnabled(not region)
        self.adjustSize()

    def _pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Chọn ảnh một văn bản mẫu (ảnh chỉ được mở, không bị sửa)", "", "Ảnh (*.png *.jpg *.jpeg *.bmp)")
        if path:
            from PIL import Image
            self.set_sample(Image.open(path))

    def _pick_camera(self) -> None:
        from ..scan.camera import CameraError, capture_frames, ensure_lit
        try:
            frames = capture_frames(0, 0.8, 1)
            ensure_lit(frames)
        except CameraError as e:
            QMessageBox.warning(self, "Camera", str(e))
            return
        self.set_sample(frames[0])

    def set_sample(self, image) -> None:
        self._sample = image
        self._rect = None
        self.picker.set_image(image)
        self.preview.setText("Kéo khung chuột quanh vùng chứa thông tin cần lấy.")

    def _on_picked(self, l: float, t: float, r: float, b: float) -> None:
        from ..scan.teach import teach_region
        if self._engine is None:
            from ..ocr import create_engine
            self._engine = create_engine("tesseract")
        self.preview.setText("Đang đọc vùng…")
        QApplication.processEvents()
        rect, text, why = teach_region(self._sample, (l, t, r, b), self._engine)
        self._rect = rect
        self.preview.setText(("Máy đọc được trong khung: “" + text + "”. Nếu chưa đúng chữ thì kéo lại khung, hoặc dùng ảnh mẫu rõ hơn.") if rect else why)

    def _ok(self) -> None:
        name, text = self.label.text().strip(), self.text.text().strip()
        if self.kind.currentData() == "region":
            if not name:
                QMessageBox.warning(self, "Thiếu thông tin", "Cần nhập tên trường.")
                return
            if not self._rect:
                QMessageBox.warning(self, "Chưa có vùng", "Chọn ảnh mẫu rồi kéo khung quanh vùng cần lấy.")
                return
            self.result_field = {"id": "tu_" + (slug(name) or "truong"), "label": name, "kind": "region", "rect": self._rect}
            self.accept()
            return
        if not name or not text:
            QMessageBox.warning(self, "Thiếu thông tin", "Cần nhập tên trường và nhãn (hoặc mẫu chữ).")
            return
        kind = self.kind.currentData()
        field_id = "tu_" + (slug(name) or "truong")
        if kind == "label":
            spec = {"id": field_id, "label": name, "kind": "label", "labels": [s.strip() for s in text.split(";") if s.strip()], "max_lines": self.lines.value()}
        else:
            try:
                re.compile(text)
            except re.error as e:
                QMessageBox.warning(self, "Mẫu chữ sai", f"Biểu thức không hợp lệ: {e}")
                return
            spec = {"id": field_id, "label": name, "kind": "pattern", "pattern": text}
        self.result_field = spec
        self.accept()


class ProfileDialog(QDialog):
    def __init__(self, profile: Profile, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cấu hình quét văn bản")
        self.resize(1180, 640)
        self.settings = replace(settings)
        self.profile = Profile.from_dict(profile.to_dict())      # sửa trên bản sao, bấm Lưu mới có hiệu lực
        self.saved_path: Path | None = None
        self.library = {f["id"]: f for f in load_library()}

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.name = QLineEdit(self.profile.name)
        self.existing = QComboBox(); self.existing.addItem("Mở hồ sơ có sẵn…", None)
        for p in list_profiles():
            self.existing.addItem(label_of(p), str(p))
        self.existing.activated.connect(self._open_existing)
        b_new = QPushButton("Mẫu 8 cột"); b_new.clicked.connect(lambda: self._load_profile(default_profile()))
        b_learn = QPushButton("Học từ mục lục .xlsx…"); b_learn.clicked.connect(self._learn)
        top.addWidget(QLabel("Tên hồ sơ")); top.addWidget(self.name, 1); top.addWidget(self.existing); top.addWidget(b_new); top.addWidget(b_learn)
        root.addLayout(top)
        self.info = QLabel(); self.info.setObjectName("muted"); self.info.setWordWrap(True)
        root.addWidget(self.info)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        for i, w in enumerate((190, 170, 210, 190, 90, 110, 200)):
            self.table.setColumnWidth(i, w)
        self.table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.table, 1)

        rows = QHBoxLayout()
        b_add = QPushButton("Thêm cột"); b_add.clicked.connect(lambda: self._add_row(Column(f"cot_{self.table.rowCount() + 1}", "Cột mới")))
        b_del = QPushButton("Xóa cột đang chọn"); b_del.clicked.connect(self._del_row)
        b_up = QPushButton("▲"); b_up.clicked.connect(lambda: self._move(-1))
        b_dn = QPushButton("▼"); b_dn.clicked.connect(lambda: self._move(1))
        b_custom = QPushButton("Thêm trường tự định nghĩa…"); b_custom.clicked.connect(self._add_custom)
        for b in (b_add, b_del, b_up, b_dn): rows.addWidget(b)
        rows.addStretch(1); rows.addWidget(b_custom)
        root.addLayout(rows)

        opts = QHBoxLayout()
        self.camera = QSpinBox(); self.camera.setRange(0, 9)
        self.frames = QSpinBox(); self.frames.setRange(1, 6)
        self.key = QComboBox()
        for k, label in KEYS:
            self.key.addItem(label, k)
        self.abbrev = QCheckBox("Viết tắt tên cơ quan (UBND…)")
        for w, lab in ((self.camera, "Camera số"), (self.frames, "Số khung mỗi lần"), (self.key, "Phím Lưu tạm")):
            opts.addWidget(QLabel(lab)); opts.addWidget(w)
        opts.addWidget(self.abbrev); opts.addStretch(1)
        root.addLayout(opts)
        self.problems = QLabel(); self.problems.setWordWrap(True); self.problems.setStyleSheet("color:#9b1c1c")
        root.addWidget(self.problems)
        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Save).setText("Lưu hồ sơ"); box.button(QDialogButtonBox.Cancel).setText("Hủy")
        box.accepted.connect(self._save); box.rejected.connect(self.reject)
        root.addWidget(box)
        self._load_profile(self.profile)

    # ---- nạp / hiển thị
    def _field_choices(self) -> list[tuple[str, str]]:
        out = [(NONE, "")]
        for fid, f in self.library.items():
            out.append((f["label"] + ("" if f.get("measured", True) else "  (chưa đo)"), fid))
        for c in self.profile.custom_fields:
            out.append((c["label"] + "  (tự thêm)", c["id"]))
        return out

    def _load_profile(self, p: Profile) -> None:
        self.profile = Profile.from_dict(p.to_dict())
        self.name.setText(self.profile.name)
        self.table.setRowCount(0)
        for c in self.profile.schema.columns:
            self._add_row(c)
        o = self.profile.options
        self.camera.setValue(int(o.get("camera", 0))); self.frames.setValue(int(o.get("frames", 3)))
        self.key.setCurrentIndex(max(0, self.key.findData(self.settings.scan_key)))
        self.abbrev.setChecked(bool(self.profile.schema.style.get("abbreviate", False)))
        n = len(self.profile.custom_fields)
        self.info.setText("Mỗi dòng là một cột của mục lục. Cột “Lấy từ” chọn thông tin nào trên văn bản sẽ được đọc vào cột đó."
                          + (f" Có {n} trường tự thêm." if n else "") + (f"  Mục lục mẫu: {Path(self.profile.sample_path).name}" if self.profile.sample_path else ""))

    def _add_row(self, c: Column) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        it = QTableWidgetItem(c.label); it.setData(Qt.UserRole, c.id); self.table.setItem(r, 0, it)
        self.table.setItem(r, 1, QTableWidgetItem("; ".join(c.aliases)))
        src = QComboBox()
        for label, fid in self._field_choices():
            src.addItem(label, fid)
        src.setCurrentIndex(max(0, src.findData(c.field_id)))
        self.table.setCellWidget(r, 2, src)
        typ = QComboBox()
        for t in TYPES:
            typ.addItem(TYPE_NAMES[t], t)
        typ.setCurrentIndex(typ.findData(c.type))
        self.table.setCellWidget(r, 3, typ)
        prev = QCheckBox(); prev.setChecked("previous" in c.fill)
        holder = QWidgetCenter(prev); self.table.setCellWidget(r, 4, holder)
        self.table.setItem(r, 5, QTableWidgetItem(c.default))
        self.table.setItem(r, 6, QTableWidgetItem("; ".join(c.choices)))

    def _del_row(self) -> None:
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)

    def _move(self, d: int) -> None:
        r = self.table.currentRow(); t = r + d
        if r < 0 or not (0 <= t < self.table.rowCount()):
            return
        cols = self._collect_columns()
        cols[r], cols[t] = cols[t], cols[r]
        self.table.setRowCount(0)
        for c in cols:
            self._add_row(c)
        self.table.setCurrentCell(t, 0)

    def _open_existing(self, i: int) -> None:
        path = self.existing.itemData(i)
        if path:
            try:
                self._load_profile(Profile.load(path))
            except (OSError, ValueError, KeyError) as e:
                QMessageBox.warning(self, "Không mở được", str(e))

    def _learn(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Chọn một mục lục mẫu (chỉ được đọc, không bị sửa)", "", "Excel (*.xlsx)")
        if not path:
            return
        try:
            p, notes, _stats = from_catalog(path, Path(path).stem)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Không học được", str(e))
            return
        self._load_profile(p)
        QMessageBox.information(self, "Đã học từ mục lục mẫu", "\n".join(notes[:14]) + "\n\nHãy xem lại bảng rồi bấm Lưu hồ sơ.")

    def _add_custom(self) -> None:
        dlg = CustomFieldDialog(self)
        if dlg.exec() and dlg.result_field:
            self.profile.custom_fields = [c for c in self.profile.custom_fields if c["id"] != dlg.result_field["id"]] + [dlg.result_field]
            cols = self._collect_columns()
            cols.append(Column(dlg.result_field["id"], dlg.result_field["label"], field_id=dlg.result_field["id"], fill=["scan", "voice"]))
            self.table.setRowCount(0)
            for c in cols:
                self._add_row(c)

    # ---- thu lại từ bảng
    def _collect_columns(self) -> list[Column]:
        cols: list[Column] = []
        used: set[str] = set()
        for r in range(self.table.rowCount()):
            label = (self.table.item(r, 0).text() or "").strip() or f"Cột {r + 1}"
            cid = self.table.item(r, 0).data(Qt.UserRole) or slug(label) or f"cot_{r + 1}"
            while cid in used:
                cid += "_"
            used.add(cid)
            aliases = [s.strip() for s in self.table.item(r, 1).text().split(";") if s.strip()]
            field_id = self.table.cellWidget(r, 2).currentData() or ""
            typ = self.table.cellWidget(r, 3).currentData()
            prev = self.table.cellWidget(r, 4).box.isChecked()
            default = self.table.item(r, 5).text().strip()
            choices = [s.strip() for s in self.table.item(r, 6).text().split(";") if s.strip()]
            if typ == "serial":
                fill = ["manual"]
            else:
                fill = (["scan"] if field_id else []) + (["previous"] if prev else []) + (["default"] if default else []) + ["voice"]
            pad = len(default) if typ == "int" and default.isdigit() and default.startswith("0") else 0
            cols.append(Column(cid, label, aliases, typ, field_id, fill, default, choices if typ == "choice" else [], pad))
        return cols

    def _save(self) -> None:
        cols = self._collect_columns()
        name = self.name.text().strip() or "Hồ sơ mới"
        style = dict(self.profile.schema.style)
        style["abbreviate"] = self.abbrev.isChecked()
        used = {c.field_id for c in cols if c.field_id}
        self.profile.custom_fields = [c for c in self.profile.custom_fields if c["id"] in used]       # bỏ trường tự thêm không còn cột nào dùng
        try:
            schema = Schema(name, cols, style)
        except ValueError as e:
            self.problems.setText(str(e)); return
        prof = Profile(name, schema, self.profile.custom_fields, self.profile.sample_path,
                       {**self.profile.options, "camera": self.camera.value(), "frames": self.frames.value()})
        bad = prof.validate()
        if bad:
            self.problems.setText("Chưa lưu được: " + "; ".join(bad)); return
        if not any(c.field_id for c in cols):
            self.problems.setText("Chưa chọn cột nào lấy từ văn bản. Chọn ít nhất một ở cột “Lấy từ”."); return
        self.profile = prof
        self.settings.scan_key = self.key.currentData()
        self.saved_path = prof.save()
        self.accept()



class QWidgetCenter(QWidget):
    """Ô bảng chứa một hộp tick ở giữa."""

    def __init__(self, box: QCheckBox):
        super().__init__()
        self.box = box
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(box, 0, Qt.AlignCenter)
