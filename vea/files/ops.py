"""Thao tác file an toàn.

- Chỉ trong thư mục kho; không bao giờ ghi đè file đã có; không xóa hẳn.
- `plan_*` chỉ lập danh sách (để xem trước); `apply` mới thực hiện, kiểm tra hết trước, lỗi giữa chừng thì trả lại.
- Nhật ký JSONL để hoàn tác cả lượt. Hoàn tác "tạo/sao chép" chuyển file vào <kho>/.thung_rac, và chỉ khi file chưa bị sửa.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

TRASH = ".thung_rac"                    # bắt đầu bằng "." nên bộ quét kho bỏ qua
MAX_PATH = 250
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
HEADERS = ["STT", "Số, ký hiệu văn bản", "Ngày tháng văn bản", "Tác giả \nvăn bản", "Trích yếu nội dung văn bản ", "Số lượng bản", "Hộp số", "Ghi chú"]
WIDTHS = [6, 20, 14, 28, 60, 10, 8, 14]


class FileOpError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class FileOp:
    kind: str           # create | rename | move | copy
    src: str
    dst: str


def safe_name(text: str) -> str:
    return " ".join(_BAD.sub(" ", text).split()).rstrip(". ")


def standard_name(number: str, project: str, folder: Path) -> str:
    """'Hồ sơ số 06 Dự án <tên>.xlsx', cắt bớt tên dự án để đường dẫn không quá dài."""
    project = safe_name(project)
    if not project.lower().startswith("dự án"):
        project = f"Dự án {project}"
    head = f"Hồ sơ số {str(number).zfill(2)} "
    room = min(200, MAX_PATH - len(str(folder)) - 1) - len(head) - len(".xlsx")
    if room < 12:
        raise FileOpError("Đường dẫn thư mục quá dài, không đặt được tên chuẩn.")
    if len(project) > room:
        project = project[:room].rsplit(" ", 1)[0].rstrip(". ,")
    return f"{head}{project}.xlsx"


def _sha(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


class FileOps:
    def __init__(self, root: Path, journal: Path):
        self.root = Path(root).resolve()
        self.journal = Path(journal)
        if not self.root.is_dir():
            raise FileOpError("Chưa chọn thư mục kho.")

    def inside(self, path) -> Path:
        p = Path(path).resolve()
        if p != self.root and self.root not in p.parents:
            raise FileOpError(f"Ngoài thư mục kho: {p}")
        return p

    # ------------------------------------------------------------------ lập kế hoạch
    def plan_new_dossier(self, number: str, project: str, folder: Path | None = None) -> FileOp:
        if not str(number).isdigit():
            raise FileOpError("Số hồ sơ phải là số.")
        if not safe_name(project):
            raise FileOpError("Chưa có tên dự án.")
        folder = self.inside(folder or self.root / "Hồ sơ mới")
        dst = folder / standard_name(number, project, folder)
        if dst.exists():
            raise FileOpError(f"Đã có file {dst.name}.")
        return FileOp("create", "", str(dst))

    def plan_standard_names(self, index, folder: Path) -> list[FileOp]:
        """Mục lục trong `folder` có tên khác tên chuẩn (lấy số hồ sơ và dự án từ NỘI DUNG file)."""
        folder = self.inside(folder)
        with closing(index._db()) as db:
            rows = db.execute("SELECT path, number, title FROM files WHERE kind='docs' ORDER BY path").fetchall()
        ops, taken = [], set()
        for r in rows:
            src = Path(r["path"])
            if folder not in src.parents or not src.exists() or not r["number"] or r["title"] == src.stem:
                continue
            name = standard_name(r["number"], r["title"], src.parent)
            if name == src.name:
                continue
            dst = src.parent / name
            n = 2
            while str(dst).lower() in taken or (dst.exists() and str(dst).lower() != str(src).lower()):
                dst = src.parent / f"{Path(name).stem} ({n}).xlsx"
                n += 1
            taken.add(str(dst).lower())
            ops.append(FileOp("rename", str(src), str(dst)))
        return ops

    def plan_transfer(self, files: list, destination, copy: bool = False) -> list[FileOp]:
        dest = self.inside(destination)
        ops = []
        for f in files:
            src = self.inside(f)
            if not src.is_file():
                raise FileOpError(f"Không thấy file {src.name}.")
            dst = dest / src.name
            if dst.exists():
                raise FileOpError(f"Thư mục đích đã có {src.name}.")
            ops.append(FileOp("copy" if copy else "move", str(src), str(dst)))
        return ops

    # ------------------------------------------------------------------ thực hiện
    def _precheck(self, ops: list[FileOp]) -> None:
        seen = set()
        for op in ops:
            dst = self.inside(op.dst)
            if op.src:
                src = self.inside(op.src)
                if not src.is_file():
                    raise FileOpError(f"Không còn file {src.name}.")
            same = op.src and str(Path(op.src)).lower() == str(dst).lower()
            if (dst.exists() and not same) or str(dst).lower() in seen:
                raise FileOpError(f"Đã có file {dst.name}; không ghi đè.")
            if len(str(dst)) > MAX_PATH + 5:
                raise FileOpError(f"Đường dẫn quá dài: {dst.name}")
            seen.add(str(dst).lower())

    def apply(self, ops: list[FileOp], meta: dict | None = None) -> int:
        if not ops:
            return 0
        self._precheck(ops)
        done: list[dict] = []
        try:
            for op in ops:
                dst = Path(op.dst)
                dst.parent.mkdir(parents=True, exist_ok=True)
                if op.kind == "create":
                    self._create(dst, meta or {})
                elif op.kind == "copy":
                    with open(op.src, "rb") as s, open(dst, "xb") as d:       # "x": thất bại nếu đã có
                        d.write(s.read())
                else:
                    os.rename(op.src, dst)                                     # Windows: không ghi đè
                done.append({**asdict(op), "sha": _sha(dst)})
        except (OSError, FileOpError) as e:
            try:
                self._revert(done)
            except OSError:                       # không trả lại được: ghi nhật ký để còn hoàn tác sau
                self._log({"batch": time.time_ns(), "ops": done, "undone": False})
                raise FileOpError(f"Lỗi giữa chừng, {len(done)} file đã chuyển mà chưa trả lại được. Đóng file rồi bấm hoàn tác.") from None
            hint = " (file đang mở trong Excel?)" if isinstance(e, PermissionError) else ""
            raise FileOpError(f"Không thực hiện được{hint}: {getattr(e, 'message', e)}. Đã trả lại như cũ.") from None
        self._log({"batch": time.time_ns(), "ops": done, "undone": False})
        return len(done)

    @staticmethod
    def _create(dst: Path, meta: dict) -> None:
        import openpyxl
        from openpyxl.styles import Alignment, Border, Font, Side
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Sheet1"
        thin = Side(style="thin")
        for i, width in enumerate(WIDTHS):
            ws.column_dimensions[chr(65 + i)].width = width
        ws.merge_cells("A1:H1")
        ws["A1"] = f"HỒ SƠ SỐ: {str(meta.get('number', '')).zfill(2)}\nDự án: {meta.get('project', '')}"
        ws["A1"].font = Font(name="Times New Roman", size=14, bold=True)
        ws["A1"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws["A1"].data_type = "s"
        ws.row_dimensions[1].height = 48
        for c, h in enumerate(HEADERS, 1):
            cell = ws.cell(2, c, h)
            cell.font = Font(name="Times New Roman", size=12, bold=True)
        for r in range(2, 33):
            for c in range(1, 9):
                cell = ws.cell(r, c)
                cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
                cell.alignment = Alignment(vertical="center", wrap_text=True, horizontal="center" if r == 2 else None)
                cell.number_format = "@"
                if r > 2:
                    cell.font = Font(name="Times New Roman", size=12)
            if r > 2:
                ws.cell(r, 1, str(r - 2).zfill(2))
        ws.freeze_panes = "A3"
        with open(dst, "xb") as f:
            wb.save(f)

    def _revert(self, done: list[dict]) -> None:
        """Trả lại cả lượt; lỗi giữa chừng thì đưa những file đã trả về chỗ trước đó (không để nửa vời)."""
        moved: list[tuple[Path, Path]] = []
        try:
            for op in reversed(done):
                dst = Path(op["dst"])
                if op["kind"] in ("create", "copy"):
                    target = self.root / TRASH / f"{time.time_ns()}_{dst.name}"[:200]
                    target.parent.mkdir(exist_ok=True)
                else:
                    target = Path(op["src"])
                os.rename(dst, target)
                moved.append((dst, target))
        except OSError:
            for was, now in reversed(moved):
                os.rename(now, was)
            raise

    # ------------------------------------------------------------------ hoàn tác, nhật ký
    def _log(self, record: dict) -> None:
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        with self.journal.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def last_batch(self) -> dict | None:
        if not self.journal.exists():
            return None
        latest: dict[int, dict] = {}
        for line in self.journal.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                latest[r["batch"]] = r
            except (ValueError, KeyError):
                continue
        return next((latest[k] for k in sorted(latest, reverse=True) if not latest[k]["undone"]), None)

    def undo(self) -> int:
        batch = self.last_batch()
        if batch is None:
            raise FileOpError("Không có thao tác file nào để hoàn tác.")
        for op in batch["ops"]:                       # kiểm tra hết trước khi động vào
            dst = Path(op["dst"])
            self.inside(dst)
            if not dst.exists():
                raise FileOpError(f"File {dst.name} không còn ở chỗ cũ; không hoàn tác.")
            if op["kind"] in ("create", "copy") and _sha(dst) != op["sha"]:
                raise FileOpError(f"File {dst.name} đã được sửa sau đó; không hoàn tác để tránh mất dữ liệu.")
            if op["src"] and op["kind"] in ("move", "rename") and Path(op["src"]).exists() and op["src"].lower() != op["dst"].lower():
                raise FileOpError(f"Chỗ cũ đã có file khác: {Path(op['src']).name}.")
        try:
            self._revert(batch["ops"])
        except OSError:
            raise FileOpError("Không hoàn tác được: có file đang mở trong Excel.") from None
        self._log({**batch, "undone": True})
        return len(batch["ops"])
