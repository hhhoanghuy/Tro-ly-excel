"""OCR: đọc TSV, tọa độ, thứ tự đọc, ranh giới kiến trúc; bài có Tesseract thật thì bỏ qua nếu máy chưa cài."""
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PIL")

from PIL import Image, ImageDraw, ImageFont

from vea.ocr import OcrLine, OcrResult, OcrUnavailable, annotate, create_engine, load_image
from vea.ocr.engines import TesseractEngine, parse_tsv, reading_order
from vea.ocr.types import bounds, rect_quad

ROOT = Path(__file__).resolve().parents[1]
HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def tsv(*words):
    """(dòng, trái, trên, rộng, cao, độ tin, chữ)"""
    return "\n".join([HEADER] + [f"5\t1\t1\t1\t{ln}\t{i}\t{l}\t{t}\t{w}\t{h}\t{c}\t{text}" for i, (ln, l, t, w, h, c, text) in enumerate(words)])


def test_tsv_words_become_lines_with_union_box():
    lines = parse_tsv(tsv((1, 20, 30, 50, 40, 90, "Số:"), (1, 90, 38, 200, 42, 80, "225/QĐ-UBND"), (2, 20, 100, 60, 30, 70, '"Đông')))
    assert [l.text for l in lines] == ["Số: 225/QĐ-UBND", '"Đông']
    assert bounds(lines[0].quad) == (20, 30, 290, 80)
    assert 0.8 < lines[0].confidence < 0.9


def test_tsv_coordinates_are_returned_in_the_original_image_scale():
    line, = parse_tsv(tsv((1, 40, 60, 100, 80, 90, "chữ")), scale=2.0)
    assert bounds(line.quad) == (20, 30, 70, 70)


def test_tsv_skips_empty_and_rejected_words():
    assert parse_tsv(tsv((1, 0, 0, 5, 5, -1, "x"), (1, 0, 0, 5, 5, 50, " "))) == []


def test_a_line_spanning_two_columns_is_split_at_the_wide_gap():
    lines = parse_tsv(tsv((1, 60, 80, 90, 24, 96, "ỦY"), (1, 160, 80, 90, 24, 96, "BAN"), (1, 520, 80, 120, 24, 96, "CỘNG"), (1, 650, 80, 80, 24, 96, "HÒA")))
    assert [l.text for l in lines] == ["ỦY BAN", "CỘNG HÒA"]


def test_reading_order_is_top_down_then_left_to_right():
    make = lambda text, x, y: OcrLine(text, rect_quad(x, y, x + 100, y + 30), 1.0)
    got = reading_order([make("dưới", 10, 200), make("phải", 500, 14), make("trái", 10, 10)])
    assert [l.text for l in got] == ["trái", "phải", "dưới"]


def test_annotate_refuses_a_result_from_another_image():
    result = OcrResult([], 100, 100, "x")
    with pytest.raises(ValueError):
        annotate(Image.new("RGB", (200, 100)), result)


def test_annotate_does_not_change_the_source_image():
    image = Image.new("RGB", (300, 100), "white")
    result = OcrResult([OcrLine("a", rect_quad(50, 20, 200, 60), 1.0)], 300, 100, "x")
    drawn = annotate(image, result)
    assert image.getpixel((200, 40)) == (255, 255, 255) and drawn.getpixel((200, 40)) != (255, 255, 255)


def test_load_image_applies_exif_rotation(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6                                   # xoay 90 độ khi xem
    Image.new("RGB", (80, 40), "white").save(tmp_path / "a.jpg", exif=exif)
    assert load_image(tmp_path / "a.jpg").size == (40, 80)


def test_unknown_engine_is_reported():
    with pytest.raises(OcrUnavailable):
        create_engine("khong-co")


def test_ocr_package_does_not_pull_excel_ui_speech_or_ai():
    code = ("import sys, vea.ocr, vea.ocr.cli; "
            "bad = [m for m in sys.modules if m.startswith(('vea.excel', 'vea.ui', 'vea.speech', 'vea.ai', 'PySide6', 'win32com', 'pythoncom'))]; "
            "print(bad); sys.exit(1 if bad else 0)")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.fixture(scope="module")
def tesseract():
    try:
        return TesseractEngine()
    except OcrUnavailable as e:
        pytest.skip(str(e))


def test_tesseract_reads_vietnamese_and_boxes_match_the_ink(tesseract):
    font_path = Path("C:/Windows/Fonts/times.ttf")
    if not font_path.exists():
        pytest.skip("không có phông Times")
    image = Image.new("RGB", (1000, 260), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(font_path), 44)
    draw.text((60, 40), "Số: 225/QĐ-UBND", font=font, fill="black")
    draw.text((60, 150), "Về việc phê duyệt kế hoạch", font=font, fill="black")
    result = tesseract.read(image)
    assert [l.text for l in result.lines] == ["Số: 225/QĐ-UBND", "Về việc phê duyệt kế hoạch"]
    for line, y in zip(result.lines, (40, 150)):
        left, top, right, bottom = bounds(line.quad)
        ink = draw.textbbox((60, y), line.text, font=font)
        assert abs(left - ink[0]) <= 6 and abs(top - ink[1]) <= 8 and abs(right - ink[2]) <= 8 and abs(bottom - ink[3]) <= 8


def test_underline_read_as_a_word_does_not_join_two_columns():
    from vea.ocr.engines import parse_tsv
    row = lambda n, left, text: "\t".join(["5", "1", "1", "1", "1", str(n), str(left), "10", "100", "20", "95", text])
    tsv = "\n".join(["header", row(1, 0, "DÂN"), row(2, 130, "_"), row(3, 260, "CỘNG")])
    assert [l.text for l in parse_tsv(tsv)] == ["DÂN", "CỘNG"]



def _line(text, top, bottom):
    from vea.ocr.types import OcrLine, rect_quad
    return OcrLine(text, rect_quad(0, top, 300, bottom), 0.9)


def test_small_text_is_decided_by_the_median_height_of_long_lines_only():
    from vea.ocr.engines import is_small_text, median_line_height
    lines = [_line("Số: 225/QĐ-UBND", 0, 20), _line("Về việc phê duyệt kế hoạch", 40, 60), _line("Kính gửi", 80, 140)]
    assert median_line_height(lines) == 20                  # dòng ngắn ("Kính gửi", tiêu đề lớn) không kéo trung vị
    assert is_small_text(lines, 23) and not is_small_text(lines, 20)
    assert median_line_height([]) == 0 and not is_small_text([], 23)           # không có dòng nào → không phóng


def test_small_text_page_is_reread_enlarged_and_boxes_stay_in_original_pixels(tesseract):
    font_path = Path("C:/Windows/Fonts/times.ttf")
    if not font_path.exists():
        pytest.skip("không có phông Times")
    image = Image.new("RGB", (900, 120), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(font_path), 17)           # dòng cao ~20 px
    draw.text((30, 20), "Về việc phê duyệt kế hoạch lựa chọn", font=font, fill="black")
    draw.text((30, 70), "Số: 225/QĐ-UBND ngày tháng năm", font=font, fill="black")
    plain = tesseract.read(image)
    assert plain.notes == []                                # mặc định không phóng
    auto = TesseractEngine(small_text=23).read(image)
    assert auto.notes and "2×" in auto.notes[0]
    assert len(auto.lines) == 2
    for line, y in zip(auto.lines, (20, 70)):
        ink = draw.textbbox((30, y), line.text, font=font)
        _, top, _, bottom = bounds(line.quad)
        assert abs(top - ink[1]) <= 8 and abs(bottom - ink[3]) <= 8
    big = Image.new("RGB", (900, 200), "white")             # chữ đủ lớn thì không đọc lại
    ImageDraw.Draw(big).text((30, 40), "Về việc phê duyệt kế hoạch", font=ImageFont.truetype(str(font_path), 44), fill="black")
    assert TesseractEngine(small_text=23).read(big).notes == []
