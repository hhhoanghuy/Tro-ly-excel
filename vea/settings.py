"""Cài đặt người dùng, lưu ở settings.json tại thư mục gốc."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "settings.json"


@dataclass
class Settings:
    mic: str = ""                    # "" = micro vật lý mặc định
    voice: str = "Quốc Tuấn"
    speak: bool = True               # đọc câu trả lời bằng giọng
    dictation_key: str = "rctrl"
    command_key: str = "rshift"
    use_gpu: bool = True
    auto_write: bool = False         # ghi thẳng vào ô sau khi đọc chính tả
    rule_capitalize_first: bool = True
    rule_abbreviate: bool = True
    rule_proper_names: bool = True
    rule_column_values: bool = True
    rule_two_digit: bool = True
    rule_strip_so: bool = True
    archive_root: str = ""           # thư mục kho hồ sơ
    ai_enabled: bool = False         # bật = câu hỏi và dữ liệu tra được sẽ gửi tới Anthropic
    ai_model: str = "claude-opus-5-5"
    scan_profile: str = ""           # đường dẫn hồ sơ quét văn bản đang dùng ("" = mẫu 8 cột)
    scan_key: str = "pause"          # phím tắt “Lưu tạm” (chỉ hoạt động khi cửa sổ Quét đang mở)
    x: int = -1
    y: int = -1


def rules_of(s: Settings):
    from .text.column_fit import Rules
    return Rules(**{f.name: getattr(s, f"rule_{f.name}") for f in fields(Rules)})


def load(path: Path = PATH) -> Settings:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    known = {f.name: f.type for f in fields(Settings)}
    s = Settings()
    for k, v in data.items():
        if k in known and isinstance(v, type(getattr(s, k))):
            setattr(s, k, v)
    return s


def save(s: Settings, path: Path = PATH) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(s), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)                       # ghi nguyên tử


def save_position(x: int, y: int, path: Path = PATH) -> None:
    """Lúc đóng ứng dụng chỉ lưu vị trí cửa sổ: không ghi đè cài đặt đã đổi ở nơi khác trong lúc ứng dụng chạy."""
    s = load(path)
    s.x, s.y = max(0, x), max(0, y)
    save(s, path)
