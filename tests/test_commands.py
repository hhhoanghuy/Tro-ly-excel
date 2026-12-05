"""Bộ phân tích lệnh: (1) 15 câu lệnh mẫu của bộ dữ liệu, (2) cách nói khác, (3) câu KHÔNG được hiểu thành lệnh."""
import pytest

from vea.speech.commands import Intent, parse, parse_confirmation


def P(text, name, **params):
    return pytest.param(text, name, params, id=f"{name}:{text[:40]}")


DATASET = [  # 15 câu LENH của bộ kiểm thử (dạng STT trả về: chữ thường, không dấu câu)
    P("chuyển xuống dòng tiếp theo", "MOVE", direction="down", count=1),
    P("sang cột bên phải", "MOVE", direction="right", count=1),
    P("quay lại ô bên trái", "MOVE", direction="left", count=1),
    P("đi tới ô bê mười hai", "GOTO_CELL", address="B12"),
    P("tìm nguyễn thị thu trang", "FIND", query="nguyễn thị thu trang"),
    P("đọc thông tin của trần văn sơn", "READ_RECORD", query="trần văn sơn"),
    P("đọc dòng hiện tại", "READ_ROW"),
    P("đọc ô đang chọn", "READ_CELL"),
    P("tìm nhân viên chưa có ngày sinh", "FIND_EMPTY", column="ngày sinh"),
    P("lọc danh sách theo phòng kế toán", "FILTER", rest="phòng kế toán"),
    P("đọc lại kết quả tìm kiếm", "READ_RESULTS"),
    P("hoàn tác thao tác vừa rồi", "UNDO"),
    P("ghi nội dung này vào ô đang chọn", "WRITE_PENDING"),
    P("tìm mã nhân viên en vê không một hai năm", "FIND", query="NV0125"),
    P("dừng đọc", "STOP_READING"),
]

VARIANTS = [  # cách nói khác (viết sau khi có luật; vẫn do người viết luật nghĩ ra nên có thể thiên lệch)
    P("xuống dòng", "MOVE", direction="down", count=1),
    P("xuống ba dòng", "MOVE", direction="down", count=3),
    P("lên dòng trước", "MOVE", direction="up", count=1),
    P("lên hai dòng", "MOVE", direction="up", count=2),
    P("sang phải", "MOVE", direction="right", count=1),
    P("sang cột tiếp theo", "MOVE", direction="right", count=1),
    P("qua trái", "MOVE", direction="left", count=1),
    P("sang trái hai ô", "MOVE", direction="left", count=2),
    P("đi tới ô a năm", "GOTO_CELL", address="A5"),
    P("nhảy tới ô xê ba mươi", "GOTO_CELL", address="C30"),
    P("tìm kiếm phạm thị giang", "FIND", query="phạm thị giang"),
    P("tìm ông trần văn sơn", "FIND", query="trần văn sơn"),
    P("tìm nhân viên lê minh dũng", "FIND", query="lê minh dũng"),
    P("đọc thông tin nguyễn văn an", "READ_RECORD", query="nguyễn văn an"),
    P("đọc thông tin của bà đặng thị xuân", "READ_RECORD", query="đặng thị xuân"),
    P("đọc hàng hiện tại", "READ_ROW"),
    P("đọc ô hiện tại", "READ_CELL"),
    P("liệt kê nhân viên chưa có số điện thoại", "FIND_EMPTY", column="số điện thoại"),
    P("tìm những người thiếu ngày sinh", "FIND_EMPTY", column="ngày sinh"),
    P("lọc theo phòng ban kế toán", "FILTER", rest="phòng ban kế toán"),
    P("bỏ lọc", "CLEAR_FILTER"),
    P("hiện tất cả", "CLEAR_FILTER"),
    P("đọc kết quả", "READ_RESULTS"),
    P("hoàn tác", "UNDO"),
    P("dừng lại", "STOP_READING"),
    P("tạm dừng", "PAUSE_READING"),
    P("đọc tiếp", "RESUME_READING"),
    P("ghi vào ô đang chọn", "WRITE_PENDING"),
    # cách nói bổ sung sau khi đo trên tập mới (lỗi thiếu luật thật; KHÔNG dùng để tuyên bố tăng độ chính xác)
    P("lùi về cột bên trái", "MOVE", direction="left", count=1),
    P("đọc thông tin chi tiết của mạc đăng khoa", "READ_RECORD", query="mạc đăng khoa"),
    P("đọc lại kết quả vừa tìm", "READ_RESULTS"),
    P("dừng đọc ngay", "STOP_READING"),
]


@pytest.mark.parametrize("text,name,params", DATASET + VARIANTS)
def test_known_commands(text, name, params):
    it = parse(text)
    assert it.name == name, (it, text)
    for k, v in params.items():
        got = it.params.get(k)
        if isinstance(v, str) and k in ("query", "column", "rest"):
            from vea.excel.textutil import normalize
            assert normalize(got or "") == normalize(v), (k, got, v)
        else:
            assert got == v, (k, got, v)


@pytest.mark.parametrize("text", [
    "xin chào", "hôm nay trời đẹp", "ghi chú họp lúc ba giờ chiều", "nguyễn văn an sinh năm một nghìn chín trăm tám mươi lăm",
    "kính gửi các phòng ban", "", "ừ", "tôi muốn đi ăn trưa", "xóa toàn bộ dữ liệu", "xóa dòng này", "lưu file lại", "đóng excel",
])
def test_not_a_command_means_unknown(text):
    assert parse(text).name == "UNKNOWN"


def test_destructive_requests_are_never_mapped():
    for t in ("xóa toàn bộ dữ liệu", "xóa dòng này", "xóa sheet", "đóng file", "lưu file lại", "thoát excel"):
        it = parse(t)
        assert it.name == "UNKNOWN", (t, it)


def test_only_state_changing_intents_are_flagged():
    flagged = {n for n, c in [(parse(x).name, parse(x).state_changing) for x in
               ("hoàn tác", "ghi vào ô đang chọn", "tìm nguyễn văn an", "xuống dòng", "lọc theo phòng kế toán", "đọc dòng hiện tại")] if c}
    assert flagged == {"UNDO", "WRITE_PENDING"}


@pytest.mark.parametrize("text,name,needs_confirm", [
    ("rừng đọc", "STOP_READING", True),                   # 87,5 điểm: khớp mờ yếu → hỏi lại
    ("tam dương", "PAUSE_READING", False),                # ≥ 92 và không đổi dữ liệu → chạy ngay
    ("đi vào ô đang chọn", "WRITE_PENDING", True),        # đổi dữ liệu: khớp mờ luôn hỏi lại
    ("hoàn tát", "UNDO", True),
    ("chuyển gian cột kế tiếp", "MOVE", True),
])
def test_fuzzy_catalog_matches_with_confirmation_policy(text, name, needs_confirm):
    it = parse(text)
    assert it.name == name and it.fuzzy, it
    assert it.needs_confirmation is needs_confirm, (it.confidence, it)
    strict = parse(text, fuzzy=False)                    # tắt lớp so mờ: hoặc không hiểu, hoặc phải hỏi lại
    assert not strict.known or strict.needs_confirmation or not strict.fuzzy, strict


@pytest.mark.parametrize("text", ["hoàn tất", "hoàn tất thao tác vừa rồi", "hoàn tát", "đã hoàn tất"])
def test_hoan_tat_never_undoes_without_asking(text):
    """'Hoàn tất' là từ thông dụng và là cách STT hay nghe nhầm 'hoàn tác': không bao giờ được hoàn tác mà không hỏi."""
    it = parse(text)
    if it.name == "UNDO":
        assert it.needs_confirmation, it
    else:
        assert it.name == "UNKNOWN", it


def test_only_exact_hoan_tac_runs_immediately():
    for t in ("hoàn tác", "hoàn tác thao tác vừa rồi"):
        it = parse(t)
        assert it.name == "UNDO" and not it.needs_confirmation, it


def test_exact_matches_are_never_marked_fuzzy():
    for t in ("dừng đọc", "đọc dòng hiện tại", "hoàn tác", "xuống dòng", "độc dòng này"):
        it = parse(t)
        assert it.known and not it.fuzzy and not it.needs_confirmation, it


def test_ordinary_sentences_are_never_fuzzy_commands():
    """An toàn: không câu đọc chính tả nào của bộ 120 câu (trừ nhóm lệnh) được hiểu thành lệnh, kể cả bằng so khớp mờ."""
    from bench.dataset import load_sentences
    bad = []
    for s in load_sentences():
        if s.group == "LENH":
            continue
        for text in (s.text, s.read_aloud):
            it = parse(text)
            if it.known:
                bad.append((s.id, text, it.name))
    assert not bad, bad


@pytest.mark.parametrize("text,expected", [
    ("đồng ý", True), ("xác nhận", True), ("có", True), ("vâng", True), ("chắc chắn", True),
    ("không", False), ("hủy", False), ("thôi", False), ("bỏ qua", False),
    ("có thể", None), ("ừm để xem", None), ("", None), ("hoàn tất", None),
])
def test_confirmation_is_conservative(text, expected):
    assert parse_confirmation(text) is expected
