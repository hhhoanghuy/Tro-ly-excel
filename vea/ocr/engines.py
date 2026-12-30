"""Các bộ đọc để SO SÁNH (chưa chốt bộ nào).

- tesseract: Tesseract `vie` chạy như tiến trình riêng, ảnh đưa qua stdin.
- hybrid:    RapidOCR chỉ TÌM VÙNG CHỮ, Tesseract đọc từng vùng.
- rapid:     RapidOCR trọn bộ. Bộ ký tự của mô hình đi kèm thiếu phần lớn chữ tiếng Việt có dấu
             (đo 2026-12-05) nên chỉ giữ để đối chứng, không dùng cho sản phẩm.
RapidOCR không nằm trong môi trường của ứng dụng: import muộn, thiếu thì báo OcrUnavailable.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from .types import OcrLine, OcrResult, OcrWord, Quad, bounds, rect_quad


class OcrUnavailable(RuntimeError):
    """Bộ đọc không dùng được trên máy này (chưa cài, thiếu dữ liệu tiếng Việt)."""


# ---------------------------------------------------------------- Tesseract
COLUMN_GAP = 2.0                       # khoảng trống > 2 lần chiều cao chữ = hai cột khác nhau
_NOISE = re.compile(r"^[_|~=`]+$")     # nét gạch chân, viền giấy bị đọc thành "chữ"; để lại thì nối hai cột làm một
def find_tesseract() -> str:
    candidates = [os.environ.get("VEA_TESSERACT"), shutil.which("tesseract"),
                  r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"]
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise OcrUnavailable("Không tìm thấy tesseract.exe (đặt biến VEA_TESSERACT nếu cài ở chỗ khác)")


def find_tessdata(lang: str) -> str:
    """Thư mục dữ liệu khác (ví dụ tessdata_best) khi đặt VEA_TESSDATA. "" = dữ liệu đi kèm bản cài.

    Chỉ dùng khi chọn rõ: tessdata_best chưa được đo trên bộ ảnh của dự án.
    """
    folder = os.environ.get("VEA_TESSDATA", "")
    return folder if folder and (Path(folder) / f"{lang}.traineddata").exists() else ""


def parse_tsv(tsv: str, scale: float = 1.0) -> list[OcrLine]:
    """TSV của Tesseract → các dòng. `scale` là hệ số đã phóng ảnh trước khi đọc: tọa độ được chia lại."""
    groups: dict[tuple[str, str, str, str], list[OcrWord]] = {}
    for row in tsv.splitlines()[1:]:
        cells = row.split("\t")                       # không dùng csv: chữ đọc được có thể chứa dấu nháy
        if len(cells) < 12 or cells[0] != "5":
            continue
        text, conf = cells[11].strip(), float(cells[10])
        if not text or conf < 0 or _NOISE.match(text):
            continue
        left, top, width, height = (int(v) / scale for v in cells[6:10])
        key = (cells[1], cells[2], cells[3], cells[4])
        groups.setdefault(key, []).append(OcrWord(text, rect_quad(left, top, left + width, top + height), conf / 100))
    lines = []
    for words in (part for group in groups.values() for part in split_columns(group)):
        boxes = [bounds(w.quad) for w in words]
        quad = rect_quad(min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        weight = sum(len(w.text) for w in words)
        conf = sum(w.confidence * len(w.text) for w in words) / weight
        lines.append(OcrLine(" ".join(w.text for w in words), quad, conf, tuple(words)))
    return reading_order(lines)


def split_columns(words: list[OcrWord]) -> list[list[OcrWord]]:
    """Tách một dòng của Tesseract ở khoảng trống rất rộng: hai cột đầu văn bản (cơ quan | quốc hiệu) hay bị gộp."""
    heights = sorted(bounds(w.quad)[3] - bounds(w.quad)[1] for w in words)
    limit = COLUMN_GAP * heights[len(heights) // 2]
    parts = [[words[0]]]
    for word in words[1:]:
        if bounds(word.quad)[0] - bounds(parts[-1][-1].quad)[2] > limit:
            parts.append([])
        parts[-1].append(word)
    return parts


def reading_order(lines: list[OcrLine]) -> list[OcrLine]:
    """Trên xuống; các dòng ngang hàng (hai cột đầu văn bản) thì trái sang phải."""
    rows: list[list[OcrLine]] = []
    for line in sorted(lines, key=lambda l: (bounds(l.quad)[1] + bounds(l.quad)[3]) / 2):
        _, top, _, bottom = bounds(line.quad)
        middle = (top + bottom) / 2
        if rows:
            _, t0, _, b0 = bounds(rows[-1][0].quad)
            if t0 <= middle <= b0:
                rows[-1].append(line)
                continue
        rows.append([line])
    return [line for row in rows for line in sorted(row, key=lambda l: bounds(l.quad)[0])]


def median_line_height(lines: list[OcrLine], min_chars: int = 8) -> float:
    """Chiều cao trung vị (điểm ảnh) của các dòng đủ dài; 0 nếu không có dòng nào."""
    heights = sorted(bounds(l.quad)[3] - bounds(l.quad)[1] for l in lines if len(l.text.strip()) >= min_chars)
    return heights[len(heights) // 2] if heights else 0.0


def is_small_text(lines: list[OcrLine], limit: float) -> bool:
    height = median_line_height(lines)
    return 0 < height < limit


class TesseractEngine:
    name = "tesseract"

    def __init__(self, lang: str = "vie", psm: int = 3, scale: float = 1.0, timeout: float = 60.0, thresholding: int = 2,
                 tessdata: str | None = None, small_text: float = 0.0, small_scale: float = 2.0):
        # small_text > 0: trung vị chiều cao dòng dưới ngưỡng này (điểm ảnh) → đọc lại ở small_scale.
        # Đã đo: chỉ ảnh có chữ nhỏ được lợi; phóng cố định làm hỏng ảnh mờ.
        self.small_text, self.small_scale = small_text, small_scale
        self.tessdata = find_tessdata(lang) if tessdata is None else tessdata      # "" = dữ liệu đi kèm bản cài Tesseract
        self.thresholding = thresholding      # 2 = Sauvola (thích nghi, chịu được sáng không đều); 0 = Otsu toàn trang
        self.exe, self.lang, self.psm, self.scale, self.timeout = find_tesseract(), lang, psm, scale, timeout
        langs = self._run(["--list-langs"], b"").split()
        if lang not in langs:
            raise OcrUnavailable(f"Tesseract chưa có dữ liệu ngôn ngữ “{lang}”")

    def _run(self, args: list[str], data: bytes) -> str:
        where = ["--tessdata-dir", self.tessdata] if self.tessdata else []
        done = subprocess.run([self.exe, *where, *args], input=data, capture_output=True, timeout=self.timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if done.returncode != 0:
            raise OcrUnavailable(f"Tesseract lỗi: {done.stderr.decode('utf-8', 'replace')[:300]}")
        return done.stdout.decode("utf-8", "replace")

    def tsv(self, image: Image.Image, psm: int) -> str:
        buffer = io.BytesIO()
        image.save(buffer, "PNG", compress_level=1)
        return self._run(["stdin", "stdout", "-l", self.lang, "--psm", str(psm), "-c", f"thresholding_method={self.thresholding}",
                          "-c", "tessedit_create_tsv=1"],      # không dùng tên cấu hình "tsv": nó nằm trong thư mục tessdata của bản cài
                         buffer.getvalue())

    def read_line(self, image: Image.Image) -> str:
        """Đọc một ảnh chỉ có MỘT dòng chữ."""
        return " ".join(w.text for line in parse_tsv(self.tsv(image.convert("L"), 7)) for w in line.words)

    def _read_at(self, image: Image.Image, scale: float) -> list[OcrLine]:
        source = image.convert("L")
        if scale != 1.0:
            source = source.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
        return parse_tsv(self.tsv(source, self.psm), scale)

    def read(self, image: Image.Image) -> OcrResult:
        started = time.perf_counter()
        lines, notes = self._read_at(image, self.scale), []
        if self.small_text and self.scale == 1.0 and is_small_text(lines, self.small_text):
            lines = self._read_at(image, self.small_scale)
            notes.append(f"chữ nhỏ (dòng cao dưới {self.small_text:g} px): đọc lại ở {self.small_scale:g}×")
        return OcrResult(lines, image.width, image.height, self.name, time.perf_counter() - started, notes=notes)


# ---------------------------------------------------------------- RapidOCR
def _rapid(**params):
    try:
        from rapidocr import RapidOCR
    except ImportError as e:
        raise OcrUnavailable("Chưa cài rapidocr (xem requirements-ocr.lock.txt, môi trường .venv_ocr)") from e
    return RapidOCR(params={"Global.log_level": "error", **params})


def _bgr(image: Image.Image):
    import numpy as np
    return np.asarray(image.convert("RGB"))[:, :, ::-1].copy()


def _quad(points) -> Quad:
    return tuple((float(x), float(y)) for x, y in points)          # type: ignore[return-value]


class RapidEngine:
    name = "rapid"

    def __init__(self):
        self.engine = _rapid()

    def read(self, image: Image.Image) -> OcrResult:
        started = time.perf_counter()
        out = self.engine(_bgr(image))
        lines = []
        if out.txts is not None:
            lines = [OcrLine(t, _quad(b), float(s)) for t, b, s in zip(out.txts, out.boxes, out.scores)]
        return OcrResult(reading_order(lines), image.width, image.height, self.name, time.perf_counter() - started)


class HybridEngine:
    name = "hybrid"

    def __init__(self, workers: int = 4, pad: float = 0.15):
        self.detector, self.workers, self.pad = _rapid(), workers, pad
        self.reader = TesseractEngine(thresholding=0)      # vùng nhỏ từng dòng: ngưỡng thích nghi đọc kém hơn (đã đo)

    def _crop(self, image: Image.Image, quad: Quad) -> Image.Image:
        """Nắn vùng chữ nghiêng thành chữ nhật, chừa lề (dấu trên/dưới chữ Việt hay bị cắt mất)."""
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = quad
        width = max(1, round(max(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5, ((x2 - x3) ** 2 + (y2 - y3) ** 2) ** 0.5)))
        height = max(1, round(max(((x3 - x0) ** 2 + (y3 - y0) ** 2) ** 0.5, ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5)))
        data = (x0, y0, x3, y3, x2, y2, x1, y1)        # PIL QUAD: trên-trái, dưới-trái, dưới-phải, trên-phải
        flat = image.transform((width, height), Image.Transform.QUAD, data, Image.Resampling.BICUBIC, fillcolor=255)
        margin = round(height * self.pad)
        out = Image.new("L", (width + 4 * margin, height + 2 * margin), 255)
        out.paste(flat, (2 * margin, margin))
        if out.height < 48:
            out = out.resize((round(out.width * 48 / out.height), 48), Image.Resampling.LANCZOS)
        return out

    def _read_region(self, image: Image.Image, quad: Quad) -> OcrLine | None:
        found = parse_tsv(self.reader.tsv(self._crop(image, quad), 7))
        words = [w for line in found for w in line.words]
        if not words:
            return None
        conf = sum(w.confidence * len(w.text) for w in words) / sum(len(w.text) for w in words)
        return OcrLine(" ".join(w.text for w in words), quad, conf)        # hộp là hộp của bộ tìm vùng chữ

    def read(self, image: Image.Image) -> OcrResult:
        started = time.perf_counter()
        out = self.detector(_bgr(image), use_det=True, use_cls=False, use_rec=False)
        quads = [] if out.boxes is None else [_quad(b) for b in out.boxes]
        gray = image.convert("L")
        with ThreadPoolExecutor(self.workers) as pool:
            lines = [l for l in pool.map(lambda q: self._read_region(gray, q), quads) if l]
        return OcrResult(reading_order(lines), image.width, image.height, self.name, time.perf_counter() - started)


ENGINES = {c.name: c for c in (TesseractEngine, HybridEngine, RapidEngine)}


def create_engine(name: str, **options):
    if name not in ENGINES:
        raise OcrUnavailable(f"Không có bộ đọc “{name}” (có: {', '.join(ENGINES)})")
    return ENGINES[name](**options)
