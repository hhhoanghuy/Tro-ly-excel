"""Từ các khung hình → các trường rút được (đối chiếu nhiều khung). Không ghi ảnh ra đĩa, không đụng Excel."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from PIL import Image

from ..rules import combine, extract
from ..rules.engine import FieldValue
from ..rules.handwriting import flag_handwriting
from ..rules.verify import verify
from .profile import Profile


@dataclass
class ScanResult:
    fields: dict[str, FieldValue]
    frames: int
    seconds: float
    notes: list[str] = field(default_factory=list)


class Scanner:
    def __init__(self, profile: Profile, engine=None):
        problems = profile.validate()
        if problems:
            raise ValueError("Hồ sơ chưa dùng được: " + "; ".join(problems))
        self.profile = profile
        self.ruleset = profile.ruleset()
        if engine is None:
            from ..ocr import create_engine
            engine = create_engine("tesseract", small_text=float(profile.options.get("small_text", 0) or 0))
        self.engine = engine
        self.known = self._known()

    def _known(self) -> dict[str, list[str]] | None:
        """Giá trị đã có trong mục lục mẫu (chỉ đọc) của hồ sơ: để viết đúng tên cơ quan, sửa dấu. Lỗi đọc → bỏ qua, quét vẫn chạy."""
        path = self.profile.sample_path
        if not path:
            return None
        try:
            from ..catalog.xlsxio import read_grid
            from ..catalog.learn import clean_header, find_header
            grid = read_grid(path)
            head = find_header(grid)
            if head is None:
                return None
            matched = self.profile.schema.match_headers([clean_header(c) for c in grid[head]])
            out: dict[str, set[str]] = {}
            for col in self.profile.schema.columns:
                if col.field_id and col.id in matched and col.field_id in ("tac_gia", "trich_yeu", "dia_danh", "kinh_gui"):
                    i = matched[col.id]
                    for row in grid[head + 1:]:
                        if i < len(row) and row[i].strip():
                            out.setdefault(col.field_id, set()).add(row[i].strip())
            return {k: sorted(v) for k, v in out.items()} or None
        except Exception:               # noqa: BLE001 – file mẫu hỏng/đang khóa không được làm hỏng việc quét
            return None

    def read_one(self, image: Image.Image):
        extraction = extract(self.engine.read(image), self.ruleset, self.known, self.profile.schema.style)
        if self.profile.options.get("recheck", True) and hasattr(self.engine, "read_line"):
            verify(image, extraction, self.ruleset, self.engine.read_line)
        flag_handwriting(image, extraction, self.ruleset)
        return extraction

    def scan(self, images: list[Image.Image]) -> ScanResult:
        if not images:
            raise ValueError("Không có khung hình nào để quét")
        started = time.perf_counter()
        with ThreadPoolExecutor(len(images)) as pool:
            reads = list(pool.map(self.read_one, images))
        merged = combine(reads, self.ruleset)
        return ScanResult(merged.fields, len(images), time.perf_counter() - started, merged.notes)
