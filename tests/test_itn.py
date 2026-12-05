"""ITN: bộ câu viết SAU khi đã có luật (không lấy từ bộ 120 câu) + các câu KHÔNG được đổi."""
import pytest

from vea.text.itn import Itn

itn = Itn()


@pytest.mark.parametrize("spoken,expected", [
    # số đếm, tiền, phần trăm
    ("tôi cần hai mươi lăm cái ghế", "tôi cần 25 cái ghế"),
    ("giá là một triệu hai trăm nghìn đồng", "giá là 1.200.000 đồng"),
    ("tổng cộng tám trăm năm mươi nghìn đồng", "tổng cộng 850.000 đồng"),
    ("ngân sách ba tỷ đồng", "ngân sách 3.000.000.000 đồng"),
    ("chi phí hai triệu rưỡi đồng", "chi phí 2.500.000 đồng"),
    ("tăng mười hai phẩy năm phần trăm", "tăng 12,5%"),
    ("đạt chín mươi lăm phần trăm kế hoạch", "đạt 95% kế hoạch"),
    ("có một nghìn không trăm linh năm hồ sơ", "có 1.005 hồ sơ"),
    ("gồm một trăm linh tám người", "gồm 108 người"),
    ("hai mươi mốt tuổi", "21 tuổi"),
    ("hai nhăm ngày", "25 ngày"),
    # ngày tháng
    ("sinh ngày hai mươi tháng mười năm một nghìn chín trăm chín mươi hai", "sinh ngày 20/10/1992"),
    ("mười hai tháng một năm hai nghìn không trăm hai mươi ba", "12/01/2023"),
    ("ngày mồng ba tháng tư năm hai nghìn không trăm hai mươi hai", "ngày 03/04/2022"),
    ("họp vào ngày ba mươi mốt tháng ba", "họp vào ngày 31 tháng 3"),
    ("sáng nay tám giờ ba mươi phút", "sáng nay 8 giờ 30 phút"),
    # điện thoại, mã số
    ("gọi số không ba tám bảy sáu năm bốn ba hai một", "gọi số 0387654321"),
    ("không chín không một, hai ba bốn, năm sáu bảy", "0901234567"),
    ("mã nhân viên en vê không không một hai", "mã nhân viên NV0012"),
    ("ký hiệu cu tê không năm ba", "ký hiệu QT053"),
    ("ô bê hai mươi", "ô B20"),
    # số hiệu văn bản (từ điển văn thư mẫu)
    ("quyết định số năm mươi hai quyết định ủy ban nhân dân", "quyết định số 52/QĐ-UBND"),
    ("thông báo số mười chín thông báo văn phòng", "thông báo số 19/TB-VP"),
    # email (ranh giới phần tên chỉ đoán được nhờ từ dừng như "là")
    ("email là hành chính a còng sở chấm gov chấm vê en", "email là hanhchinh@so.gov.vn"),
])
def test_conversions(spoken, expected):
    assert itn(spoken).text == expected


def test_email_without_a_stop_word_is_not_guessed_wildly():
    out = itn("tôi ghi chú rằng a còng là ký hiệu").text
    assert "@" not in out                                  # không đủ chữ chấm/miền → không đoán


def test_latin_single_letters_only_count_next_to_cell_context():
    from vea.text.itn import Itn
    cmd = Itn(extra_trig_next={"dòng"}, cell_ref_after={"ô", "o"})
    assert cmd("đi tới ô d hai").text == "đi tới ô D2"
    assert cmd("đi tới ô b mười hai").text == "đi tới ô B12"
    assert itn("tìm mã nhân viên n v không một hai năm").text == "tìm mã nhân viên NV0125"      # 2 chữ + số: đủ ngữ cảnh
    for plain in ("a b c d", "phương án b", "mục d hai", "ô d hai"):                         # chế độ đọc chính tả: không tự đổi
        assert itn(plain).text == plain, plain


@pytest.mark.parametrize("text", [
    "không có gì", "không tìm thấy nhân viên nào", "một số người đã đến", "tôi có một câu hỏi",
    "hôm nay là thứ năm", "thứ hai tuần sau", "quý hai năm nay", "hai bên cùng đồng ý",
    "năm nay công ty có nhiều thay đổi", "ba người đi họp", "anh ấy không đến", "a nói rằng đó là sai",
    "chúng tôi đã làm xong một việc", "mười người", "ông ba nói",
])
def test_ordinary_text_is_left_alone(text):
    assert itn(text).text == text, itn(text).spans


def test_spans_report_every_change_so_user_can_undo():
    r = itn("giá ba triệu đồng ngày mười hai tháng năm năm hai nghìn không trăm hai mươi")
    kinds = [s.kind for s in r.spans]
    assert "money" in kinds and "date" in kinds
    assert all(s.original and s.written for s in r.spans)


def test_whole_value_for_bare_dictation():
    assert itn("không chín một hai ba bốn năm sáu bảy tám").whole_value.kind == "phone"
    assert itn("mười lăm tháng ba năm hai nghìn không trăm hai mươi lăm").whole_value.written == "15/03/2025"
    assert itn("xin chào các bạn").whole_value is None


def test_leading_zero_and_long_numbers_stay_text_like():
    r = itn("mã số thuế không một không một hai ba bốn năm sáu bảy")
    assert r.text == "mã số thuế 0101234567"            # giữ số 0 đầu, không nhóm hàng nghìn
    assert r.spans[0].kind in ("digits", "phone")


@pytest.mark.parametrize("sentence", ["hồ sơ số sáu dự án đường liên thôn", "mục số năm kế hoạch triển khai năm nay",
                                      "phòng số ba thông báo cho mọi người"])
def test_one_document_type_followed_by_more_words_is_not_a_reference_number(sentence):
    out = itn(sentence).text
    assert "/" not in out, out


def test_reference_number_at_the_end_or_with_two_parts_still_works():
    assert itn("công văn số mười hai kế hoạch").text == "công văn số 12/KH"
    assert itn("số mười hai quyết định ủy ban nhân dân về việc phê duyệt").text.startswith("số 12/QĐ-UBND ")
