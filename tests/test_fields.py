"""Thư viện trường, trường tự thêm, vùng khoanh, văn bản không có quốc hiệu. Ảnh/OCR giả."""
import json
from pathlib import Path

import pytest

from test_rules import RULES, line, page
from vea.ocr.types import OcrResult
from vea.rules import extract
from vea.rules.engine import Layout, build_ruleset, load_library, region_rect


def run(result, field_ids, custom=None, known=None):
    rs = build_ruleset(field_ids, custom)
    return extract(result, rs, known).fields


def test_library_core_fields_keep_the_rules_of_the_original_rule_file():
    original = {f["id"]: f for f in json.loads((Path(__file__).resolve().parents[1] / "data" / "ocr_rules" / "muc_luc.json").read_text(encoding="utf-8"))["fields"]}
    for spec in load_library():
        if spec["id"] in original:
            old = original[spec["id"]]
            assert spec["rules"][:len(old["rules"])] == old["rules"], spec["id"]
            assert {k: v for k, v in spec.items() if k not in ("rules", "aliases", "measured", "description")} == {k: v for k, v in old.items() if k != "rules"}


def test_ruleset_contains_only_the_chosen_fields_in_the_chosen_order():
    fields = run(page(), ["trich_yeu", "so_ky_hieu"])
    assert list(fields) == ["trich_yeu", "so_ky_hieu"] and fields["so_ky_hieu"].value == "2192/TB-UBND"


def test_unknown_field_is_an_error_not_silently_skipped():
    with pytest.raises(ValueError):
        build_ruleset(["so_ky_hieu", "khong_co"])
    with pytest.raises(ValueError):
        build_ruleset(["so_ky_hieu"], [{"id": "so_ky_hieu", "label": "Trùng", "kind": "label", "labels": ["x"]}])


def test_new_library_fields():
    f = run(page(), ["loai_van_ban", "dia_danh"])
    assert f["loai_van_ban"].value == "Thông báo" and f["dia_danh"].value == "Chi Lăng"
    assert f["loai_van_ban"].status == "review" and f["dia_danh"].status == "review"         # chưa đo → luôn cần xem
    f = run(page(after=("Kính gửi: Sở Tài nguyên và Môi trường", "Căn cứ Luật Đất đai")), ["kinh_gui"])
    assert f["kinh_gui"].value.startswith("Sở Tài nguyên")


def test_custom_label_field_takes_the_text_after_the_label_even_with_a_wrong_tone_mark():
    custom = [{"id": "nguoi_ky", "label": "Người ký", "kind": "label", "labels": ["Người ký", "Ký bởi"], "zone": "all"}]
    result = page(after=("Người kỹ: Nguyễn Văn An",))
    f = run(result, ["nguoi_ky"], custom)["nguoi_ky"]
    assert f.value == "Nguyễn Văn An" and f.status == "review" and "tự thêm" in " ".join(f.reasons)


def test_custom_label_value_can_be_on_the_next_line():
    custom = [{"id": "ben_a", "label": "Bên A", "kind": "label", "labels": ["Bên A"]}]
    lines = [line("HỢP ĐỒNG MUA BÁN", 450, 100), line("Bên A:", 200, 160), line("Công ty Cổ phần Ví Dụ", 200, 190)]
    f = run(OcrResult(lines, 1200, 1600, "gia"), ["ben_a"], custom)["ben_a"]
    assert f.value == "Công ty Cổ phần Ví Dụ" and "dưới nhãn" in " ".join(f.reasons)


def test_region_taught_from_one_page_reads_the_same_spot_on_a_shifted_page():
    """Dạy bằng ví dụ: khoanh vùng trên trang mẫu, rồi đọc đúng chỗ đó trên trang khác (chữ khác, bị dịch trong khung)."""
    def form(code, dx, dy):
        return OcrResult([line("PHIẾU THU", 450 + dx, 100 + dy), line("Mã phiếu:", 200 + dx, 200 + dy), line(code, 330 + dx, 200 + dy),
                          line("Người nộp tiền", 200 + dx, 400 + dy), line("Tổng cộng 1.200.000", 700 + dx, 800 + dy)], 1200, 1600, "gia")
    sample = form("PT-0042", 0, 0)
    layout = Layout(sample)
    code_line = next(l for l in sample.lines if l.text == "PT-0042")
    rect = region_rect(layout, code_line.quad)
    custom = [{"id": "ma_phieu", "label": "Mã phiếu", "kind": "region", "rect": rect}]
    assert run(sample, ["ma_phieu"], custom)["ma_phieu"].value == "PT-0042"
    moved = run(form("PT-0099", 60, 45), ["ma_phieu"], custom)["ma_phieu"]
    assert moved.value == "PT-0099" and moved.status == "review"
    with pytest.raises(ValueError):
        build_ruleset(["x"], [{"id": "x", "label": "X", "kind": "region", "rect": [0.5, 0.5, 0.2, 0.2]}])


def test_pattern_field_and_bad_pattern():
    custom = [{"id": "thua", "label": "Thửa đất", "kind": "pattern", "pattern": r"thửa\s+số\s+(\d+)", "zone": "all"}]
    f = run(page(after=("Thửa đất thửa số 245 tờ bản đồ 12",)), ["thua"], custom)["thua"]
    assert f.value == "245"
    with pytest.raises(Exception):
        build_ruleset(["x"], [{"id": "x", "label": "X", "kind": "pattern", "pattern": "(chưa đóng"}])


def test_document_without_motto_gets_number_and_date_from_the_top_but_documents_with_motto_are_unchanged():
    no_motto = OcrResult([line("BIÊN BẢN BÀN GIAO", 450, 90), line("Số: 15/BB-BQL", 450, 130), line("Hôm nay, ngày 03 tháng 02 năm 2023, tại văn phòng", 450, 170)], 1200, 1600, "gia")
    f = run(no_motto, ["so_ky_hieu", "ngay"])
    assert f["so_ky_hieu"].value == "15/BB-BQL" and f["ngay"].value == "03/02/2023"
    with_motto = run(page(number=None, date=None), ["so_ky_hieu", "ngay"])
    assert with_motto["so_ky_hieu"].status == "missing"                     # có quốc hiệu mà không có số: vẫn để trống như cũ


def test_number_in_the_body_is_still_not_taken_without_motto():
    result = OcrResult([line("BIÊN BẢN", 450, 90), line("Căn cứ Luật Đất đai số 31/2024/QH15", 450, 130)], 1200, 1600, "gia")
    assert run(result, ["so_ky_hieu"])["so_ky_hieu"].status == "missing"


def test_teach_region_roundtrip_on_a_fixed_form():
    """Dạy một vùng trên trang mẫu → trang khác cùng biểu mẫu nhưng chữ lệch vị trí vẫn lấy đúng vùng đó."""
    from PIL import Image
    from vea.scan.teach import teach_region

    from test_scan import FakeEngine

    def form(dx, dy, value):
        lines = [line("PHIẾU TRẢ GIÁ", 600 + dx, 100 + dy), line("Họ tên:", 200 + dx, 300 + dy), line(value, 500 + dx, 300 + dy),
                 line("Ghi chú cuối phiếu", 400 + dx, 900 + dy)]
        return OcrResult(lines, 1200, 1600, "gia")
    img = Image.new("RGB", (1200, 1600), "white")
    rect, text, why = teach_region(img, (0.30, 0.17, 0.62, 0.21), FakeEngine([form(0, 0, "Nguyễn Văn An")]))
    assert why == "" and text == "Nguyễn Văn An" and len(rect) == 4
    spec = {"id": "tu_ho_ten", "label": "Họ tên", "kind": "region", "rect": rect}
    rs = build_ruleset(["tu_ho_ten"], [spec])
    moved = extract(form(40, 25, "Trần Thị Bình"), rs)
    assert moved.fields["tu_ho_ten"].value == "Trần Thị Bình" and moved.fields["tu_ho_ten"].status == "review"


def test_teach_region_reports_why_it_cannot_teach():
    from PIL import Image
    from vea.scan.teach import teach_region
    from test_scan import FakeEngine
    img = Image.new("RGB", (1200, 1600), "white")
    assert "nhỏ" in teach_region(img, (0.5, 0.5, 0.5, 0.5), FakeEngine([]))[2]
    assert "Không đọc được chữ" in teach_region(img, (0.1, 0.1, 0.5, 0.5), FakeEngine([OcrResult([], 1200, 1600, "gia")]))[2]
    res = OcrResult([line("Có chữ ở dưới", 600, 1500)], 1200, 1600, "gia")
    assert "không có chữ" in teach_region(img, (0.1, 0.05, 0.4, 0.1), FakeEngine([res]))[2].lower()
