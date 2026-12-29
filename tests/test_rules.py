"""Bộ quy tắc rút trường: dựng kết quả OCR giả (chữ + tọa độ) nên không cần Tesseract."""
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("rapidfuzz")

from vea.ocr.types import OcrLine, OcrResult, OcrWord, rect_quad
from vea.rules import combine, extract, load_rules
from vea.rules.engine import RuleSet
from vea.rules.known import known_from_xlsx
from vea.rules.lexicon import Lexicon, apply_casing

ROOT = Path(__file__).resolve().parents[1]
RULES = load_rules()


def line(text, x, y, conf=0.96, h=24):
    width = 12 * len(text)
    words = tuple(OcrWord(w, rect_quad(x, y, x + width, y + h), conf) for w in text.split())
    return OcrLine(text, rect_quad(x - width / 2, y, x + width / 2, y + h), conf, words)


def page(agency=("ỦY BAN NHÂN DÂN", "HUYỆN CHI LĂNG"), number="Số: 2192/TB-UBND", date="Chi Lăng, ngày 05 tháng 12 năm 2024",
         title=("THÔNG BÁO",), subject=("Về việc thu hồi đất để làm đường",), after=("Căn cứ Luật Đất đai số 31/2024/QH15;",),
         number_conf=0.95, offset=0, frame_id=""):
    lines = [line("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", 700 + offset, 80), line("Độc lập - Tự do - Hạnh phúc", 700 + offset, 110)]
    lines += [line(t, 200 + offset, 80 + 30 * i) for i, t in enumerate(agency)]
    if number:
        lines.append(line(number, 200 + offset, 180, number_conf))
    if date:
        lines.append(line(date, 700 + offset, 182))
    y = 260
    for text in (*title, *subject):
        lines.append(line(text, 450 + offset, y)); y += 34
    for text in after:
        lines.append(line(text, 450 + offset, y + 60)); y += 34
    lines.sort(key=lambda l: (l.quad[0][1], l.quad[0][0]))
    return OcrResult(lines, 1200, 1600, "gia", frame_id=frame_id)


def values(result, known=None):
    return {k: v.value for k, v in extract(result, RULES, known).fields.items()}


def test_extracts_the_four_fields_in_the_catalogue_format():
    got = values(page())
    assert got == {"so_ky_hieu": "2192/TB-UBND", "ngay": "05/12/2024", "tac_gia": "UBND Huyện Chi Lăng",
                   "trich_yeu": "Thông báo\nVề việc thu hồi đất để làm đường"}


def test_position_is_relative_to_the_motto_not_to_the_frame():
    assert values(page(offset=150)) == values(page())


def test_number_in_the_body_is_never_taken_as_the_document_number():
    got = extract(page(number="", after=("Căn cứ Quyết định số 90/QĐ-TTg ngày 18/01/2022;",)), RULES)
    assert got.fields["so_ky_hieu"].status == "missing" and got.fields["so_ky_hieu"].value == ""


def test_blank_number_and_date_on_a_draft_stay_empty():
    got = extract(page(number="Số: /QĐ-UBND", date="Hà Nội, ngày tháng năm 2025"), RULES).fields
    assert got["so_ky_hieu"].status == got["ngay"].status == "missing"


def test_impossible_date_is_not_accepted():
    assert extract(page(date="Chi Lăng, ngày 31 tháng 2 năm 2024"), RULES).fields["ngay"].status == "missing"


def test_low_confidence_asks_for_review():
    got = extract(page(number_conf=0.5), RULES).fields["so_ky_hieu"]
    assert got.status == "review" and got.value == "2192/TB-UBND"


def test_without_the_motto_header_fields_stay_empty():
    result = OcrResult([line("HỢP ĐỒNG TƯ VẤN", 400, 100), line("Số: 12/HĐ", 400, 160)], 800, 600, "gia")
    got = extract(result, RULES)
    assert all(got.fields[f].status == "missing" for f in ("so_ky_hieu", "ngay", "tac_gia")) and got.notes


def test_two_level_agency_is_two_lines():
    got = values(page(agency=("UBND THÀNH PHỐ HÀ NỘI", "SỞ TÀI NGUYÊN VÀ MÔI TRƯỜNG")))["tac_gia"]
    assert got.split("\n")[0] == "UBND Thành phố Hà Nội" and got.split("\n")[1].startswith("Sở Tài")


def test_known_values_fix_tone_marks_but_only_when_unique():
    wrong = page(agency=("ỦY BAN NHÂN DÂN", "HUYỆN CHI LẶNG"))
    fixed = extract(wrong, RULES, {"tac_gia": ["UBND Huyện Chi Lăng"]}).fields["tac_gia"]
    assert fixed.value == "UBND Huyện Chi Lăng" and fixed.status == "review"      # đã sửa dấu → vẫn cho người dùng xem
    unsure = extract(wrong, RULES, {"tac_gia": ["UBND Huyện Chi Lăng", "UBND Huyện Chi Láng"]}).fields["tac_gia"]
    assert "Lặng" in unsure.value


def test_exact_known_value_is_accepted():
    assert extract(page(), RULES, {"tac_gia": ["UBND Huyện Chi Lăng"]}).fields["tac_gia"].status == "ok"


def test_title_stops_before_the_legal_basis():
    got = values(page(subject=("Về việc phê duyệt dự án", "đường liên xã")))["trich_yeu"]
    assert got == "Thông báo\nVề việc phê duyệt dự án đường liên xã"


def test_title_is_always_left_for_the_user_to_check():
    assert extract(page(), RULES).fields["trich_yeu"].status == "review"


def test_underline_noise_is_not_part_of_the_agency():
    result = page()
    result.lines.append(line("ma", 200, 140, 0.13))
    assert values(result)["tac_gia"] == "UBND Huyện Chi Lăng"


def test_title_stops_where_the_line_spacing_opens_up():
    result = page(subject=("Khắc phục tình trạng ngập", "trên địa bàn"), after=())
    result.lines.append(line("Những năm gần đây mưa lớn gây ra ngập", 450, 260 + 3 * 34 + 20))
    assert values(result)["trich_yeu"] == "Thông báo\nKhắc phục tình trạng ngập trên địa bàn"


def test_title_type_tolerates_a_wrong_tone_mark():
    assert values(page(title=("QUYÉT ĐỊNH",)))["trich_yeu"].startswith("Quyết định\n")


def test_frames_that_disagree_on_the_number_leave_it_empty():
    reads = [extract(page(frame_id="a"), RULES), extract(page(number="Số: 1192/TB-UBND", frame_id="b"), RULES),
             extract(page(frame_id="c"), RULES)]
    got = combine(reads, RULES).fields
    assert got["so_ky_hieu"].value == "" and got["so_ky_hieu"].alternatives == ["1192/TB-UBND", "2192/TB-UBND"]
    assert got["ngay"].value == "05/12/2024"


def test_value_seen_in_one_frame_only_needs_review():
    reads = [extract(page(number=""), RULES), extract(page(number=""), RULES), extract(page(), RULES)]
    assert combine(reads, RULES).fields["so_ky_hieu"].status == "review"


def test_custom_field_by_keyword_and_bad_method_rejected():
    rules = RuleSet({"fields": [{"id": "noi_nhan", "label": "Nơi nhận", "rules": [{"method": "keyword", "keyword": "Kính gửi"}]}]})
    got = extract(page(after=("Kính gửi: Sở Tài chính.",)), rules).fields["noi_nhan"]
    assert got.value == "Sở Tài chính."
    with pytest.raises(ValueError):
        RuleSet({"fields": [{"id": "x", "label": "x", "rules": [{"method": "doan"}]}]})


def test_known_values_are_read_from_a_catalogue_by_header_name(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["HỒ SƠ SỐ 1"])
    ws.append(["STT", "Số, ký hiệu văn bản", "Tác giả \nvăn bản"])
    ws.append(["01", "1/QĐ", "UBND Huyện A\nBan QLDA"])
    wb.save(tmp_path / "m.xlsx")
    assert known_from_xlsx(tmp_path / "m.xlsx", RULES) == {"tac_gia": ["UBND Huyện A\nBan QLDA"]}


def test_rules_package_does_not_pull_excel_ui_speech_or_ai():
    code = ("import sys, vea.rules, vea.rules.cli; "
            "bad = [m for m in sys.modules if m.startswith(('vea.excel', 'vea.ui', 'vea.speech', 'vea.ai', 'PySide6', 'win32com'))]; "
            "print(bad); sys.exit(1 if bad else 0)")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_marks_are_fixed_only_for_known_phrases_and_digits_untouched():
    lexicon = Lexicon(["thu hồi đất", "thành phố"])
    assert lexicon.fix("Thông báo thu hỏi đát tại Thành Phó, số 12") == "Thông báo thu hồi đất tại Thành Phố, số 12"
    assert lexicon.fix("thu 2 đát, hỏi") == "thu 2 đát, hỏi"                  # chữ số, dấu câu ngắt cụm; một chữ đơn: không đoán
    assert Lexicon(["bàn giao", "ban giao"]).fix("bạn giao") == "bạn giao"      # hai cách viết → không chọn
    assert Lexicon(["Hòa Bình"]).fix("Hoà Bình") == "Hoà Bình"                  # hai kiểu đặt dấu cùng đúng


def test_a_word_inside_a_valid_phrase_is_not_changed():
    assert Lexicon(["chỉ thị", "chi thi công"]).fix("chỉ thị công") == "chỉ thị công"


def test_fixed_marks_always_need_review_and_keep_what_was_read():
    got = extract(page(subject=("Về việc thu hỏi đát để làm đường",)), RULES).fields["trich_yeu"]
    assert got.value == "Thông báo\nVề việc thu hồi đất để làm đường" and got.status == "review"
    assert got.alternatives == ["Thông báo\nVề việc thu hỏi đát để làm đường"]


def test_agency_casing():
    assert apply_casing("Bộ Xây Dựng", RULES.phrases) == "Bộ Xây dựng"
    assert values(page(agency=("BỘ XÂY DỰNG",)))["tac_gia"] == "Bộ Xây dựng"


def test_number_label_read_with_another_tone_mark():
    assert values(page(number="Só:152 /KH-UBND"))["so_ky_hieu"] == "152/KH-UBND"


def test_title_starting_with_xet_duyet_is_not_the_legal_basis():
    assert values(page(subject=("Xét duyệt quyết toán vốn",)))["trich_yeu"] == "Thông báo\nXét duyệt quyết toán vốn"


def test_one_line_title_does_not_swallow_the_body():
    result = page(subject=("Kết luận Hội nghị tháng 6",), after=())
    result.lines.append(line("Ngày 24 tháng 6 huyện tổ chức hội nghị", 450, 260 + 2 * 34 + 20))
    assert values(result)["trich_yeu"] == "Thông báo\nKết luận Hội nghị tháng 6"


def test_title_stops_after_the_closing_full_stop():
    got = values(page(subject=("Về việc thông qua Danh mục của Quốc hội.", "— rác dưới gạch")))["trich_yeu"]
    assert got == "Thông báo\nVề việc thông qua Danh mục của Quốc hội."


def test_a_date_is_never_marked_as_sure():
    got = extract(page(), RULES).fields["ngay"]
    assert got.value == "05/12/2024" and got.status == "review" and "ngày" in got.reasons[0]


def test_agency_and_motto_read_as_one_line_are_split():
    result = page(agency=())
    words = []
    for text, x in (("ỦY", 100), ("BAN", 140), ("NHÂN", 190), ("DÂN", 250), ("CỘNG", 330), ("HÒA", 400), ("XÃ", 460),
                    ("HỘI", 500), ("CHỦ", 550), ("NGHĨA", 600), ("VIỆT", 680), ("NAM", 740)):
        words.append(OcrWord(text, rect_quad(x, 80, x + 35, 104), 0.95))
    result.lines[:] = [l for l in result.lines if not l.text.startswith("CỘNG")]
    result.lines.insert(0, OcrLine(" ".join(w.text for w in words), rect_quad(100, 80, 775, 104), 0.95, tuple(words)))
    result.lines.insert(1, line("HUYỆN CHI LĂNG", 200, 110))
    got = values(result)
    assert got["tac_gia"] == "UBND Huyện Chi Lăng" and got["so_ky_hieu"] == "2192/TB-UBND"


def test_learned_two_word_phrases_never_replace_a_word():
    lexicon = Lexicon([], learned=["quản lý", "trong năm"])
    assert lexicon.fix("quận ly") == "quận ly"
    assert Lexicon([], learned=["thu hồi đất"]).fix("thu hỏi đát") == "thu hồi đất"      # đủ 3 chữ thì được


FULL_STYLE = {"tac_gia": ["Ủy ban nhân dân huyện Đông Anh", "Công ty đấu giá hợp danh Ví Dụ", "Trung tâm phát triển quỹ đất"]}
SHORT_STYLE = {"tac_gia": ["UBND Huyện Đông Anh", "UBND Huyện Đông Anh\nBan QLDA ĐTXD"]}


def test_style_follows_the_catalogue_that_writes_names_in_full():
    got = extract(page(agency=("ỦY BAN NHÂN DÂN", "HUYỆN CHI LĂNG")), RULES, FULL_STYLE).fields["tac_gia"]
    assert got.value == "Ủy ban nhân dân huyện Chi Lăng" and got.status == "review"


def test_style_follows_the_catalogue_that_abbreviates():
    got = extract(page(agency=("ỦY BAN NHÂN DÂN", "HUYỆN CHI LĂNG")), RULES, SHORT_STYLE).fields["tac_gia"]
    assert got.value == "UBND Huyện Chi Lăng"


def test_known_agency_matches_across_abbreviation_styles():
    ocr = page(agency=("ỦY BAN NHÂN DÂN", "HUYỆN ĐÔNG ANH"))
    assert extract(ocr, RULES, FULL_STYLE).fields["tac_gia"].value == "Ủy ban nhân dân huyện Đông Anh"
    assert extract(ocr, RULES, SHORT_STYLE).fields["tac_gia"].value == "UBND Huyện Đông Anh"


def test_without_a_catalogue_the_default_style_is_unchanged():
    assert values(page())["tac_gia"] == "UBND Huyện Chi Lăng"


def test_page_without_motto_gets_a_reviewed_title_from_the_catalogue_types():
    result = OcrResult([line("BIÊN BẢN XÁC NHẬN", 400, 100), line("Trúng đấu giá quyền sử dụng đất", 400, 140),
                        line("Số: 12/BB", 400, 260)], 800, 600, "gia")
    known = {"trich_yeu": ["Biên bản xác nhận\nTrúng đấu giá A", "Biên bản xác nhận\nTrúng đấu giá B"]}
    got = extract(result, RULES, known).fields["trich_yeu"]
    assert got.value == "Biên bản xác nhận\nTrúng đấu giá quyền sử dụng đất" and got.status == "review"
    assert extract(result, RULES, known).fields["so_ky_hieu"].status == "missing"


def test_author_column_values_do_not_rewrite_the_title():
    """Mục lục 53 có “Đông Nam Á” ở cột tác giả; trích yếu “lao động năm 2024” từng bị sửa thành “nam” (đo 2026-12-29)."""
    known = {"tac_gia": ["UBND Huyện Đông Anh", "Ban quản lý dự án Đông Nam Á"], "trich_yeu": []}
    result = page(subject=("Về việc khen thưởng người lao động năm 2024",))
    assert "động năm 2024" in values(result, known)["trich_yeu"]


class _AlwaysHand:
    threshold = 0.0

    def is_handwriting(self, gray):
        return True


def test_handwriting_flag_blocks_ok_and_is_limited_to_watched_fields():
    from PIL import Image
    from vea.rules.handwriting import REASON, flag_handwriting
    ex = extract(page(), RULES)
    assert ex.fields["so_ky_hieu"].status == "ok"
    flag_handwriting(Image.new("RGB", (1200, 1600), "white"), ex, RULES, _AlwaysHand())
    assert ex.fields["so_ky_hieu"].status == "review" and ex.fields["so_ky_hieu"].handwriting
    assert REASON in ex.fields["so_ky_hieu"].reasons and ex.fields["ngay"].handwriting
    assert not ex.fields["tac_gia"].handwriting and not ex.fields["trich_yeu"].handwriting     # tên cơ quan: bộ này nhầm 68% chữ in


def test_handwriting_flag_survives_frame_consensus():
    from PIL import Image
    from vea.rules.handwriting import flag_handwriting
    reads = [extract(page(frame_id=str(i)), RULES) for i in range(3)]
    flag_handwriting(Image.new("RGB", (1200, 1600), "white"), reads[1], RULES, _AlwaysHand())
    merged = combine(reads, RULES).fields["so_ky_hieu"]
    assert merged.handwriting and merged.status == "review"


def test_missing_detector_file_does_not_block_extraction(tmp_path):
    from vea.rules.handwriting import load_detector
    assert load_detector(tmp_path / "khong_co.json") is None


def test_header_band_sits_under_the_motto_and_the_crop_strip_is_added():
    from PIL import Image
    from vea.rules.cli import boxes_image
    result = page(number=None, date=None)                       # số và ngày để trống → người dùng cần nhìn ảnh
    ex = extract(result, RULES)
    assert ex.header_band is not None and ex.header_band[0][1] > 80 + 24      # dưới dòng quốc hiệu
    image = Image.new("RGB", (1200, 1600), "white")
    assert boxes_image(image, ex).height > image.height                       # có dải ảnh cắt ở dưới
    assert boxes_image(image, extract(page(), RULES)).height == image.height  # đủ số và ngày: không thêm gì


def test_phrase_that_contradicts_a_confirmed_word_is_not_half_applied():
    """“nhân dân phường” trùng cặp không dấu của địa danh “Đan Phượng”: không được đổi “phường” thành “phượng”."""
    lex = RULES.lexicon(())
    for text in ("Ủy Ban Nhân Dân Phường Bác Sơn", "ỦY BAN NHÂN DÂN PHƯỜNG NGỌC XUYÊN", "nhân dân phường Tân Lập"):
        assert "ượ" not in lex.fix(text), lex.fix(text)
    assert lex.fix("Huyện Đan Phương").lower().count("phượng") <= 1          # cụm không bị mâu thuẫn vẫn được áp dụng như cũ


def test_agency_is_written_like_the_real_catalogues():
    """Bảng thật: “Ủy ban nhân dân huyện X” (hoa chữ đầu câu, dấu trên chữ y); chữ in hoa của OCR, dấu cũ “Uỷ” hoặc dấu rời (NFD) đều về cùng một dạng."""
    import unicodedata
    style = {"abbreviate": False, "case": "sentence"}
    for first in ("ỦY BAN NHÂN DÂN", "UỶ BAN NHÂN DÂN", unicodedata.normalize("NFD", "ỦY BAN NHÂN DÂN")):
        res = page(agency=(first, "HUYỆN CHI LĂNG"))
        got = extract(res, RULES, None, style).fields["tac_gia"].value
        assert got == "Ủy ban nhân dân huyện Chi Lăng", got
