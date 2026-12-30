"""Hồ sơ làm việc: mẫu mục lục + trường tự thêm + tùy chọn quét. Là file JSON, người dùng tạo/sửa bằng giao diện, không sửa mã.

Hồ sơ của người dùng nằm ở data/profiles_local/ (không đưa lên git: có thể chứa tên cơ quan thật).
Hồ sơ mẫu 8 cột nằm ở data/profiles/ (chỉ giá trị chung).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..catalog import Column, Schema
from ..catalog.learn import clean_header
from ..rules.engine import RuleSet, build_ruleset, load_library

ROOT = Path(__file__).resolve().parents[2]
LOCAL_DIR = ROOT / "data" / "profiles_local"
SHIPPED_DIR = ROOT / "data" / "profiles"

DEFAULT_OPTIONS = {"camera": 0, "frames": 3, "seconds": 1.5, "scan_key": "pause", "recheck": True,
                   "small_text": 23}      # dòng chữ cao dưới 23 px thì đọc lại phóng 2× (0 = tắt); đã đo, xem BENCHMARK


@dataclass
class Profile:
    name: str
    schema: Schema
    custom_fields: list[dict] = field(default_factory=list)       # trường tự thêm (xem rules.engine.custom_spec)
    sample_path: str = ""                                         # mục lục mẫu (chỉ đọc) để học cách viết tên cơ quan, sửa dấu
    options: dict = field(default_factory=lambda: dict(DEFAULT_OPTIONS))

    def field_ids(self) -> list[str]:
        return self.schema.scan_fields()

    def ruleset(self) -> RuleSet:
        return build_ruleset(self.field_ids(), self.custom_fields)

    def validate(self) -> list[str]:
        """Danh sách vấn đề của cấu hình (rỗng = dùng được)."""
        problems: list[str] = []
        known = {f["id"] for f in load_library()} | {c["id"] for c in self.custom_fields}
        for c in self.schema.columns:
            if c.field_id and c.field_id not in known:
                problems.append(f"Cột “{c.label}” lấy từ trường “{c.field_id}” không có trong thư viện hay trường tự thêm")
            if "scan" in c.fill and not c.field_id:
                problems.append(f"Cột “{c.label}” chọn quét nhưng chưa chọn trường nào")
        try:
            self.ruleset()
        except ValueError as e:
            problems.append(str(e))
        return problems

    def to_dict(self) -> dict:
        return {"name": self.name, "schema": self.schema.to_dict(), "custom_fields": self.custom_fields,
                "sample_path": self.sample_path, "options": self.options}

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        return cls(d["name"], Schema.from_dict(d["schema"]), list(d.get("custom_fields", [])), d.get("sample_path", ""),
                   {**DEFAULT_OPTIONS, **d.get("options", {})})

    def save(self, path: str | Path | None = None) -> Path:
        target = Path(path) if path else LOCAL_DIR / f"{_slug(self.name)}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(target)
        return target

    @classmethod
    def load(cls, path: str | Path) -> "Profile":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def _slug(name: str) -> str:
    from ..catalog.schema import slug
    return slug(name)


def default_profile() -> Profile:
    """Mẫu 8 cột thường gặp của mục lục văn bản: STT, số ký hiệu, ngày, tác giả, trích yếu, số lượng bản, hộp số, ghi chú."""
    cols = [
        Column("stt", "STT", ["TT", "Số TT"], "serial", fill=["manual"]),
        Column("so_ky_hieu", "Số, ký hiệu văn bản", [], "text", "so_ky_hieu", ["scan", "voice"]),
        Column("ngay", "Ngày tháng văn bản", [], "date", "ngay", ["scan", "voice"]),
        Column("tac_gia", "Tác giả văn bản", [], "text", "tac_gia", ["scan", "voice"]),
        Column("trich_yeu", "Trích yếu nội dung văn bản", [], "text", "trich_yeu", ["scan", "voice"]),
        Column("so_luong_ban", "Số lượng bản", ["Số lượng"], "int", "", ["previous", "default", "voice"], default="01", pad=2),
        Column("hop_so", "Hộp số", [], "text", "", ["previous", "voice"]),
        Column("ghi_chu", "Ghi chú", [], "choice", "", ["previous", "default", "voice"], default="Bản gốc",
               choices=["Bản gốc", "Bản chính", "Bản photo"]),
    ]
    return Profile("Mẫu 8 cột", Schema("Mẫu 8 cột", cols, {"abbreviate": False, "case": "sentence"}))      # mục lục thật: 161 dòng “Ủy ban nhân dân huyện…”, 10 dòng “UBND”


def list_profiles() -> list[Path]:
    return sorted([*SHIPPED_DIR.glob("*.json"), *LOCAL_DIR.glob("*.json")])


def label_of(path: Path) -> str:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("name", path.stem)
    except (OSError, ValueError):
        return path.stem


def from_catalog(path: str | Path, name: str | None = None) -> tuple[Profile, list[str], dict]:
    """Học hồ sơ từ một mục lục .xlsx (chỉ đọc): (hồ sơ đề xuất, ghi chú, thống kê)."""
    from ..catalog.xlsxio import learn_from_xlsx
    schema, notes, stats = learn_from_xlsx(path, load_library(), name)
    return Profile(schema.name, schema, [], str(Path(path))), notes, stats


__all__ = ["Profile", "default_profile", "from_catalog", "list_profiles", "label_of", "clean_header", "LOCAL_DIR", "SHIPPED_DIR"]
