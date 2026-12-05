"""Bộ phân tích lệnh trên câu GÕ (không qua STT): cách nói tự nhiên, viết TRƯỚC khi sửa luật (2026-12-04).

  python -m bench.cmd_text_eval            # điểm DEV (kèm chi tiết lỗi) và TEST (chỉ điểm)
  python -m bench.cmd_text_eval --show-test

Quy trình trung thực (CLAUDE.md): chỉ sửa luật theo lỗi của DEV; TEST chỉ in điểm, không in chi tiết, cho tới lần đo cuối.
Cả hai tập do cùng người viết luật soạn → vẫn có thiên lệch; đây là đo trên chữ, chưa gồm lỗi nghe của STT.
"""
from __future__ import annotations

import argparse

from vea.excel.textutil import normalize
from vea.speech.commands import parse

DEV = [
    ("cho tôi xuống hai dòng", "MOVE", {"direction": "down", "count": 2}),
    ("nhảy lên ba hàng", "MOVE", {"direction": "up", "count": 3}),
    ("qua bên phải một ô", "MOVE", {"direction": "right", "count": 1}),
    ("về ô bên trái", "MOVE", {"direction": "left"}),
    ("tới dòng ba mươi hai", "GOTO_ROW", {"row": 32}),
    ("chọn ô b mười", "GOTO_CELL", {"address": "B10"}),
    ("đọc lại dòng này giúp tôi", "READ_ROW", {}),
    ("ô này ghi gì", "READ_CELL", {}),
    ("tìm giúp tôi Nguyễn Thị Hoa", "FIND", {"query": "Nguyễn Thị Hoa"}),
    ("ai chưa có số điện thoại", "FIND_EMPTY", {"column": "số điện thoại"}),
    ("lọc những người phòng kế toán", "FILTER", {}),
    ("bỏ hết bộ lọc đi", "CLEAR_FILTER", {}),
    ("hủy thao tác vừa rồi", "UNDO", {}),
    ("ghi nội dung vào ô", "WRITE_PENDING", {}),
    ("sửa lại thành trưởng phòng", "EDIT", {"value": "trưởng phòng"}),
    ("xóa nội dung ô hiện tại", "CLEAR_CELL", {}),
    ("tra trong kho quyết định giao đất", "SEARCH_ARCHIVE", {"query": "quyết định giao đất"}),
    ("hồ sơ nhà văn hóa nằm ở hộp nào", "FIND_BOX", {"query": "hồ sơ nhà văn hóa"}),
    ("mở kết quả thứ hai", "OPEN_RESULT", {"number": 2}),
    ("kết quả kế tiếp", "NEXT_RESULT", {}),
    ("đổi số thứ tự 5 thành 7", "MOVE_ITEM", {"source": 5, "target": 7}),
    ("kiểm tra hồ sơ số 12", "CHECK", {"number": "12"}),
    ("tôi có thể nói những gì", "HELP", {}),
    ("thôi đừng đọc nữa", "STOP_READING", {}),
    ("đọc tiếp đi", "RESUME_READING", {}),
    ("hộ này còn thiếu những gì", "GPMB_MISSING", {}),
    ("ghi diện tích ba trăm mét vuông", "GPMB_SET", {"field": "area", "value": "300"}),
    ("căn cước công dân ba bản", "GPMB_SET", {"field": "count", "value": "3"}),
    ("hôm nay trời đẹp quá", "UNKNOWN", {}),
    ("ghi chú cuộc họp ngày mai", "UNKNOWN", {}),
]

TEST = [
    ("xuống thêm một dòng nữa", "MOVE", {"direction": "down", "count": 1}),
    ("lên trên hai ô", "MOVE", {"direction": "up", "count": 2}),
    ("dịch sang phải hai cột", "MOVE", {"direction": "right", "count": 2}),
    ("sang trái ba ô", "MOVE", {"direction": "left", "count": 3}),
    ("nhảy đến hàng mười lăm", "GOTO_ROW", {"row": 15}),
    ("đi đến ô c hai mươi", "GOTO_CELL", {"address": "C20"}),
    ("đọc cho tôi nghe dòng hiện tại", "READ_ROW", {}),
    ("đọc nội dung ô này", "READ_CELL", {}),
    ("tìm cho tôi Trần Văn Bình", "FIND", {"query": "Trần Văn Bình"}),
    ("những ai thiếu ngày sinh", "FIND_EMPTY", {"column": "ngày sinh"}),
    ("lọc theo phòng hành chính", "FILTER", {}),
    ("hiện lại tất cả", "CLEAR_FILTER", {}),
    ("hoàn tác lại", "UNDO", {}),
    ("ghi vào đây", "WRITE_PENDING", {}),
    ("đổi thành phó giám đốc", "EDIT", {"value": "phó giám đốc"}),
    ("xóa ô đang chọn", "CLEAR_CELL", {}),
    ("tìm trong kho tờ trình thẩm định", "SEARCH_ARCHIVE", {"query": "tờ trình thẩm định"}),
    ("dự án đường liên thôn ở hộp số mấy", "FIND_BOX", {"query": "dự án đường liên thôn"}),
    ("mở file số ba", "OPEN_RESULT", {"number": 3}),
    ("xem kết quả trước", "PREV_RESULT", {}),
    ("chuyển số 9 lên số 4", "MOVE_ITEM", {"source": 9, "target": 4}),
    ("rà soát toàn bộ kho", "CHECK", {"number": None}),
    ("hướng dẫn sử dụng", "HELP", {}),
    ("tạm dừng lại", "PAUSE_READING", {}),
    ("im đi", "STOP_READING", {}),
    ("đọc thông tin hộ này", "GPMB_READ", {}),
    ("quyết định thu hồi đất số 1234", "GPMB_SET", {"field": "number", "value": "1234"}),
    ("bỏ mục sổ hộ khẩu", "GPMB_REMOVE", {"item": "sổ hộ khẩu"}),
    ("tôi muốn uống cà phê", "UNKNOWN", {}),
    ("biên bản họp ngày hôm qua rất dài", "UNKNOWN", {}),
]


def _same(got, want) -> bool:
    if isinstance(want, str) and isinstance(got, str):
        return normalize(got, tones=False) == normalize(want, tones=False)
    return got == want


def score(items) -> tuple[int, list[str]]:
    ok, bad = 0, []
    for text, name, params in items:
        it = parse(text)
        good = it.name == name and all(_same(it.params.get(k), v) for k, v in params.items())
        # khớp mờ vẫn tính đúng nếu đúng lệnh: hệ thống sẽ hỏi lại hoặc chạy (lệnh chỉ đọc, điểm cao)
        ok += good
        if not good:
            bad.append(f"  {text!r}: muốn {name} {params} | được {it.name} {it.params}{' (mờ)' if it.fuzzy else ''}")
    return ok, bad


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--show-test", action="store_true", help="in chi tiết lỗi của TEST (chỉ dùng ở lần đo cuối)")
    a = p.parse_args()
    for label, items, show in (("DEV", DEV, True), ("TEST", TEST, a.show_test)):
        ok, bad = score(items)
        print(f"{label}: {ok}/{len(items)} = {ok / len(items):.1%}")
        if show:
            print("\n".join(bad))


if __name__ == "__main__":
    main()
