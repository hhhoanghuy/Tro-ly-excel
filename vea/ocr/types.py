"""Kiểu dữ liệu chung của mọi bộ đọc. Tọa độ luôn theo ĐIỂM ẢNH CỦA ẢNH ĐƯA VÀO (đã xoay theo EXIF)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]          # trên-trái, trên-phải, dưới-phải, dưới-trái


def rect_quad(left: float, top: float, right: float, bottom: float) -> Quad:
    return ((left, top), (right, top), (right, bottom), (left, bottom))


def bounds(quad: Quad) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in quad], [p[1] for p in quad]
    return min(xs), min(ys), max(xs), max(ys)


@dataclass(frozen=True)
class OcrWord:
    text: str
    quad: Quad
    confidence: float                              # 0..1


@dataclass(frozen=True)
class OcrLine:
    text: str
    quad: Quad
    confidence: float                              # 0..1
    words: tuple[OcrWord, ...] = ()


@dataclass
class OcrResult:
    lines: list[OcrLine]                           # theo thứ tự đọc: trên xuống, trái sang phải
    width: int
    height: int
    engine: str
    seconds: float = 0.0
    frame_id: str = ""                             # khung hình đã đọc; hộp chỉ được vẽ lên đúng khung này
    notes: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    def to_dict(self) -> dict:
        return asdict(self)
