"""Mẫu mục lục: các cột, kiểu dữ liệu, cách điền. Là DỮ LIỆU (JSON), không phải mã: đổi mục lục = đổi/ tạo file mẫu.

Không import vea.excel, vea.ui, vea.speech, vea.ai (có test kiến trúc).
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..rules.text import key

TYPES = ("text", "date", "int", "choice", "serial")
# thứ tự thử các cách điền một ô: scan = đọc từ văn bản; previous = như dòng trên; default = giá trị mặc định;
# voice/manual = để trống cho người dùng nhập (giọng nói hoặc gõ)
FILLS = ("scan", "previous", "default", "voice", "manual")


@dataclass
class Column:
    id: str
    label: str                                  # tiêu đề ghi ra / hiển thị
    aliases: list[str] = field(default_factory=list)   # tên gọi khác để khớp tiêu đề trong Excel
    type: str = "text"
    field_id: str = ""                          # mã trường rút từ văn bản (thư viện trường); rỗng = không quét
    fill: list[str] = field(default_factory=lambda: ["voice"])
    default: str = ""
    choices: list[str] = field(default_factory=list)
    pad: int = 0                                # số chữ số tối thiểu của kiểu int ("01")

    def __post_init__(self):
        if self.type not in TYPES:
            raise ValueError(f"Cột “{self.label}”: kiểu “{self.type}” không có (có: {', '.join(TYPES)})")
        bad = [f for f in self.fill if f not in FILLS]
        if bad:
            raise ValueError(f"Cột “{self.label}”: cách điền lạ {bad} (có: {', '.join(FILLS)})")

    def names(self) -> list[str]:
        return [self.label, *self.aliases]


@dataclass
class Schema:
    name: str
    columns: list[Column]
    style: dict = field(default_factory=dict)   # {"abbreviate": bool, "case": "title"|"sentence"}: cách viết tên cơ quan

    def __post_init__(self):
        ids = [c.id for c in self.columns]
        if len(ids) != len(set(ids)):
            raise ValueError("Mẫu mục lục có hai cột trùng mã")

    def column(self, column_id: str) -> Column:
        return next(c for c in self.columns if c.id == column_id)

    def scan_fields(self) -> list[str]:
        """Các trường cần rút từ văn bản, theo thứ tự cột, không trùng."""
        out: list[str] = []
        for c in self.columns:
            if c.field_id and "scan" in c.fill and c.field_id not in out:
                out.append(c.field_id)
        return out

    # ---- khớp tiêu đề trong Excel
    def match_headers(self, headers: list[str]) -> dict[str, int]:
        """{mã cột: chỉ số tiêu đề}. Mỗi tiêu đề chỉ dùng một lần; khớp đúng trước, rồi khớp chứa nhau (bỏ dấu)."""
        keys = [key(h) for h in headers]
        taken: set[int] = set()
        found: dict[str, int] = {}
        for stage in ("exact", "contain"):
            for c in self.columns:
                if c.id in found:
                    continue
                names = [key(n) for n in c.names() if key(n)]
                for i, k in enumerate(keys):
                    if i in taken or not k:
                        continue
                    ok = k in names if stage == "exact" else any(f" {n} " in f" {k} " or f" {k} " in f" {n} " for n in names)
                    if ok:
                        found[c.id] = i
                        taken.add(i)
                        break
        return found

    # ---- lưu / nạp
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Schema":
        return cls(data["name"], [Column(**c) for c in data["columns"]], dict(data.get("style", {})))

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "Schema":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def slug(text: str) -> str:
    return re.sub(r"\s+", "_", key(text)) or "cot"
