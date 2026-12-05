"""Nhật ký hoàn tác riêng của ứng dụng.

Lý do cần riêng: ghi vào Excel qua COM làm mất lịch sử Ctrl+Z của Excel. Mỗi lần ghi lưu trạng thái cũ
(công thức/giá trị, định dạng số) để khôi phục; kèm tệp JSONL để khôi phục sau sự cố.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class JournalEntry:
    id: int
    workbook: str            # tên workbook (kèm đường dẫn nếu có)
    sheet: str
    address: str
    old_formula: str         # Range.Formula trước khi ghi ("" nếu trống)
    old_number_format: str
    old_prefix: str          # PrefixCharacter ("'" nếu ô văn bản có dấu nháy)
    new_formula: str         # Range.Formula ngay sau khi ghi (để phát hiện người dùng sửa tiếp)
    kind: str
    created: float = field(default_factory=time.time)
    undone: bool = False
    note: str = ""
    group: str = ""          # các ô cùng một thao tác (đổi số thứ tự): hoàn tác cùng nhau


class UndoJournal:
    def __init__(self, path: Path | None = None, max_entries: int = 500):
        self.path = Path(path) if path else None
        self.max_entries = max_entries
        self.entries: list[JournalEntry] = []
        self._next = 1
        if self.path and self.path.exists():
            self._load()

    def add(self, **kw) -> JournalEntry:
        e = JournalEntry(id=self._next, **kw)
        self._next += 1
        self.entries.append(e)
        if len(self.entries) > self.max_entries:
            self.entries = self.entries[-self.max_entries:]
        self._append(e)
        return e

    def last_undoable(self) -> JournalEntry | None:
        for e in reversed(self.entries):
            if not e.undone:
                return e
        return None

    def mark_undone(self, entry: JournalEntry) -> None:
        entry.undone = True
        self._append(entry)   # dòng sau cùng của cùng id thắng khi nạp lại

    # ---- lưu trữ ----
    def _append(self, e: JournalEntry) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(e), ensure_ascii=False) + "\n")

    def _load(self) -> None:
        latest: dict[int, JournalEntry] = {}
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                d = json.loads(line)
                latest[d["id"]] = JournalEntry(**d)
            except (ValueError, KeyError, TypeError):
                continue   # dòng hỏng (ghi dở do sự cố) – bỏ qua, không làm hỏng cả nhật ký
        self.entries = [latest[k] for k in sorted(latest)][-self.max_entries:]
        self._next = (max(latest) + 1) if latest else 1
