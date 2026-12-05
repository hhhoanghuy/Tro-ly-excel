"""Chạy mọi luồng bằng câu gõ (thay giọng nói) qua Assistant.handle_text: Excel riêng ẩn + dữ liệu giả, kho giả, thư mục tạm.\nChạy từ thư mục gốc: .venv/Scripts/python.exe -X utf8 -m bench.flows_text docs/kiem_thu_bang_chu.md"""
import sys
import tempfile
import time
from pathlib import Path

import openpyxl

sys.path.insert(0, "tests")
from test_archive import dossier                         # noqa: E402
from test_assistant import FakeTts, build_excel          # noqa: E402
from test_move_item import DATA                          # noqa: E402
from vea.archive import ArchiveIndex                     # noqa: E402
from vea.excel import ExcelWorker, UndoJournal           # noqa: E402
from vea.files import FileOps                            # noqa: E402
from vea.speech.assistant import Assistant               # noqa: E402

tmp = Path(tempfile.mkdtemp(dir="D:/TTS-STT/.cache/tmp", prefix="flows_"))
root = tmp / "kho"
dossier(root / "2024" / "Hồ sơ số 38 Chiếu sáng.xlsx", 38, "Cải tạo hệ thống chiếu sáng thôn Vân Điềm",
        [("225/QĐ-UBND", "22/08/2024", "UBND thị trấn", "Quyết định phê duyệt dự toán chiếu sáng"),
         ("15/TTr-QLDA", "05/09/2024", "Ban QLDA", "Tờ trình đề nghị phê duyệt kế hoạch lựa chọn nhà thầu"),
         ("", "", "", "")])
dossier(root / "2025" / "Hồ sơ số 42 Nhà văn hoá.xlsx", 42, "Chỉnh trang nhà văn hoá khu chợ Kim",
        [("90/QĐ-UBND", "22/05/2025", "UBND huyện", "Quyết định phê duyệt quyết toán nhà văn hoá"),
         ("90/QĐ-UBND", "22/05/2025", "UBND huyện", "Quyết định phê duyệt quyết toán nhà văn hoá")])   # trùng: để kiểm tra phát hiện lỗi
cat = openpyxl.Workbook()
ws = cat.active
ws.append(["Hồ sơ số tạm ", "Số chính thức", "TIÊU ĐỀ HỒ SƠ (TÊN DỰ ÁN)", "BẢNG CHỮ VIẾT TẮT", "HỘP SỐ"])
for box in (48, 49):
    ws.append(["09", "42", "CHỈNH TRANG NHÀ VĂN HÓA KHU CHỢ KIM", "VH", box])
cat.save(root / "danh mục.xlsx")
index = ArchiveIndex(tmp / "index.db")
index.scan(root)


HO = ("- Diện tích thu hồi (m²): 432\n- Vị trí xứ đồng: Cửa Đình\n- Thông báo thu hồi đất (633/TB-UBND): 3 bản\n"
      "- Quyết định thu hồi đất: 5735/QĐ-UBND - 4 bản\n- Quyết định phê duyệt phương án bồi thường (/QĐ-UBND):\n"
      "- Biên bản bàn giao mặt bằng: 9 bản\n- Biên bản họp gia đình: 0\n"
      "- Dự thảo phương án chi tiết (kèm theo BB thẩm định): 5 bản\n- Dự thảo phương án chi tiết (kèm theo TB): 5 bản\n"
      "- căn cước công dân: 3 bản")
GPMB = [("HỒ SƠ SỐ: 01 GPMB", "", "", "", ""), ("STT", "Số, ký hiệu văn bản", "Ngày tháng văn bản", "Tác giả văn bản", "Trích yếu nội dung văn bản"),
        ("II. Hồ sơ từng hộ", "", "", "", ""), ("07", "", "", "Hộ Thử Một", HO)]


def build():
    app = build_excel()
    ws2 = app.Workbooks.Add().Worksheets(1)
    ws2.Name = "HoSo"
    ws2.Range("A1:C100").NumberFormat = "@"
    ws2.Range("A1:C8").Value = tuple(DATA)
    ws3 = app.Workbooks.Add().Worksheets(1)              # hồ sơ GPMB giả: một hộ = một ô danh mục nhiều dòng
    ws3.Name = "GPMB"
    ws3.Range("A1:A50").NumberFormat = "@"
    for r, row in enumerate(GPMB, 1):
        for k, v in enumerate(row, 1):
            if v:
                ws3.Cells(r, k).Value2 = v
    app.Workbooks(1).Activate()
    return app


worker = ExcelWorker(journal=UndoJournal(tmp / "j.jsonl"), app_factory=build)
worker.submit(lambda c: c.state()).result(timeout=90)
tts = FakeTts()
bot = Assistant(None, tts, worker, archive=index)
bot.reports_dir = tmp / "reports"
opened = []
bot.open_file = opened.append
bot.file_ops = lambda: FileOps(root, tmp / "files.jsonl")


def x(fn):
    return worker.submit(fn).result(timeout=60)


def at():
    return x(lambda c: c.state().active_cell)


def txt(addr, book=None):
    def f(c):
        ws = c.app.Workbooks(book).Worksheets(1) if book else c.app.ActiveSheet
        return ws.Range(addr).Text
    return x(f)


def goto(addr):
    return lambda: x(lambda c: c.goto(addr))


def put(addr, value):
    return lambda: x(lambda c: setattr(c.app.ActiveSheet.Range(addr), "Formula", value))


SHEETS = {1: "DS", 2: "HoSo", 3: "GPMB"}


def book(n):
    """Kích hoạt file theo tên sheet đầu (thứ tự Workbooks(i) của phiên bản Excel ẩn không theo thứ tự tạo)."""
    def f(c):
        for i in range(1, c.app.Workbooks.Count + 1):
            if c.app.Workbooks(i).Worksheets(1).Name == SHEETS[n]:
                wb = c.app.Workbooks(i)
                for _ in range(5):                       # Excel ẩn, nhiều file: lần kích hoạt đầu đôi khi không có tác dụng
                    wb.Windows(1).Activate()
                    if c.app.ActiveWorkbook.Name == wb.Name:
                        return
                raise RuntimeError(f"không kích hoạt được {wb.Name}")
        raise LookupError(SHEETS[n])
    return lambda: x(f)


def has(*words):
    return lambda r: all(w.lower() in (r.speak + " " + r.display).lower() for w in words)


rows = []


def step(group, mode, text, check, before=None, after=None):
    if before:
        before()
    n = len(tts.said)
    t0 = time.time()
    r = bot.handle_text(text, mode)
    ms = (time.time() - t0) * 1000
    if after:
        after()
    spoken = tts.said[n:]
    try:
        ok = bool(check(r))
    except Exception as e:  # noqa: BLE001
        ok, r.display = False, f"{r.display} [kiểm tra lỗi: {e}]"
    if mode == "command" and r.speak and r.speak not in " ".join(spoken) and r.intent not in ("ASK_AI",):
        ok, r.display = False, r.display + " [KHÔNG ĐỌC RA LOA]"
    rows.append((group, "Chính tả" if mode == "dictation" else "Lệnh", text, r.kind, (r.speak or r.display).replace("\n", " "), ms, ok))


C, D = "command", "dictation"
# ---------------------------------------------------------------- 1. Di chuyển
G = "1. Di chuyển"
step(G, C, "xuống dòng", lambda r: at() == "A2", before=lambda: (book(1)(), goto("A1")()))
step(G, C, "sang phải", lambda r: at() == "B2")
step(G, C, "lùi", lambda r: at() == "A2")
step(G, C, "tiến", lambda r: at() == "B2")
step(G, C, "lên dòng", lambda r: at() == "B1")
step(G, C, "đi tới ô d tư", lambda r: at() == "D4")
step(G, C, "đi tới ô dê hai", lambda r: at() == "D2")
step(G, C, "đến dòng năm", lambda r: at().endswith("5"))
step(G, C, "đến dòng tư", lambda r: at().endswith("4"))
step(G, C, "dòng trống", lambda r: at().endswith("7"))
# ---------------------------------------------------------------- 2. Đọc
G = "2. Đọc"
step(G, C, "đọc ô", has("Chuyên viên"), before=goto("D2"))
step(G, C, "đọc dòng", has("Nguyễn Văn An"))
step(G, C, "đọc thông tin Phạm Thị Giang", has("Giang", "Kế toán"))
# ---------------------------------------------------------------- 3. Tìm, lọc
G = "3. Tìm, lọc"
step(G, C, "tìm Lê Minh Dũng", lambda r: has("Dũng")(r) and at().endswith("5"))
step(G, C, "tìm kế toán", has("3"))
step(G, C, "kết quả tiếp theo", has("Kết quả 2"))
step(G, C, "kết quả trước", has("Kết quả 1"))
step(G, C, "đọc kết quả", lambda r: r.kind != "error")
step(G, C, "tìm những người thiếu ngày sinh", lambda r: has("2")(r) and r.kind != "error")
step(G, C, "lọc theo phòng ban kế toán", lambda r: r.kind != "error" and x(lambda c: c.app.ActiveSheet.AutoFilterMode))
step(G, C, "bỏ lọc", lambda r: r.kind != "error" and not x(lambda c: c.app.ActiveSheet.FilterMode))
# ---------------------------------------------------------------- 4. Đọc chính tả và ghi
G = "4. Chính tả → ghi"
step(G, D, "ủy ban nhân dân huyện đông anh", lambda r: r.kind == "dictation" and txt("D10") == "", before=goto("D10"))
step(G, C, "ghi", lambda r: txt("D10") != "" and "D10" in r.speak)
step(G, D, "hai mươi lăm tháng ba năm hai nghìn không trăm hai mươi lăm", lambda r: r.kind == "dictation", before=goto("E10"))
step(G, C, "ghi", lambda r: x(lambda c: (c.app.ActiveSheet.Range("E10").Value2, c.app.ActiveSheet.Range("E10").NumberFormat)) == (45741.0, "dd/mm/yyyy"))
step(G, D, "không chín một hai ba bốn năm sáu bảy tám", lambda r: r.kind == "dictation", before=goto("F10"))
step(G, C, "ghi", lambda r: txt("F10") == "0912345678")
step(G, D, "giá một triệu hai trăm nghìn đồng thời hạn hai năm", lambda r: r.display == "giá 1.200.000 đồng thời hạn hai năm", before=goto("D11"))
step(G, C, "ghi", lambda r: "1.200.000" in txt("D11") and "hai năm" in txt("D11"))
step(G, D, "xóa ô", lambda r: r.kind == "dictation" and txt("D12") == "", before=goto("D12"))
step(G, C, "ghi", lambda r: txt("D12").lower() == "xóa ô")
step(G, C, "ghi là phó phòng", lambda r: txt("D13") == "Phó phòng", before=goto("D13"))
step(G, C, "ghi", lambda r: r.kind == "error" and txt("D14") == "", before=goto("D14"))
step(G, C, "sửa", has("sửa thành"))
# ---------------------------------------------------------------- 5. Ghi đè, xóa, hoàn tác, xác nhận
G = "5. Ghi đè / xóa / hoàn tác"
step(G, D, "giám đốc", lambda r: True, before=goto("D2"))
step(G, C, "ghi", lambda r: r.kind == "confirm" and "Chuyên viên" in r.speak)
step(G, C, "hủy", lambda r: txt("D2") == "Chuyên viên")
step(G, D, "giám đốc", lambda r: True)
step(G, C, "ghi", lambda r: r.kind == "confirm")
step(G, C, "u", lambda r: r.kind == "confirm" and txt("D2") == "Chuyên viên")            # tiếng ồn: hỏi lại, không ghi
step(G, C, "đồng ý", lambda r: txt("D2") == "Giám đốc")
step(G, C, "hoàn tác", lambda r: txt("D2") == "Chuyên viên")
step(G, C, "sửa thành trưởng ban", lambda r: r.kind == "confirm")
step(G, C, "vâng ạ", lambda r: txt("D2") == "Trưởng ban")
step(G, C, "hoàn tác", lambda r: txt("D2") == "Chuyên viên")
step(G, C, "xóa ô", lambda r: r.kind == "confirm" and "Phó phòng" in r.speak, before=goto("D13"))
step(G, C, "đồng ý", lambda r: txt("D13") == "")
step(G, C, "hoàn tác", lambda r: txt("D13") == "Phó phòng")
step(G, C, "xóa ô", lambda r: r.kind == "confirm", after=lambda: setattr(bot.awaiting, "created", bot.awaiting.created - 60))
step(G, C, "đồng ý", lambda r: "hết hạn" in r.speak and txt("D13") == "Phó phòng")
step(G, C, "xóa ô", lambda r: r.kind == "confirm", after=put("D13", "người khác vừa sửa"))
step(G, C, "đồng ý", lambda r: r.kind == "error" and txt("D13") == "người khác vừa sửa")
step(G, C, "ghi là x", lambda r: r.kind == "confirm" and "công thức" in r.speak, before=lambda: (put("G2", "=1+1")(), goto("G2")()))
step(G, C, "hủy", lambda r: txt("G2") == "2")
step(G, C, "hoàn tất", lambda r: r.kind == "confirm")                                       # nghe giống "hoàn tác": phải hỏi
step(G, C, "không", lambda r: True)
step(G, C, "hoàn tác", lambda r: r.kind == "confirm" and "lần mở trước" in r.speak, before=lambda: setattr(bot, "started", time.time() + 5))
step(G, C, "hủy", lambda r: True, after=lambda: setattr(bot, "started", time.time() - 3600))


def validation():
    def f(c):
        r = c.app.ActiveSheet.Range("C20")
        r.Validation.Delete()
        r.Validation.Add(3, 1, 1, "Kế toán,Văn phòng")
        c.goto("C20")
    x(f)


step(G, C, "ghi là phòng ma", lambda r: r.kind == "error" and "chỉ nhận" in r.display and txt("C20") == "", before=validation)
step(G, C, "ghi là văn phòng", lambda r: txt("C20").lower() == "văn phòng")
# ---------------------------------------------------------------- 6. Đổi số thứ tự (file hồ sơ)
G = "6. Đổi số thứ tự"
step(G, C, "chuyển số thứ tự 17 xuống 18", lambda r: r.kind == "confirm" and "Biên bản" in r.speak, before=book(2))
step(G, C, "đồng ý", lambda r: txt("B5") == "225/QĐ-UBND" and txt("B6") == "15/2024/TT" and txt("A5") == "17")
step(G, C, "hoàn tác", lambda r: txt("B5") == "15/2024/TT")
step(G, C, "chuyển số thứ tự 16 xuống 17", lambda r: r.kind == "confirm" and "mục khác" in r.speak)
step(G, C, "hủy", lambda r: txt("B3") == "A/16")
step(G, C, "chuyển số thứ tự 90 xuống 91", lambda r: r.kind == "error")
step(G, D, "chuyển số thứ tự 17 xuống 18", lambda r: r.kind == "dictation" and txt("B5") == "15/2024/TT")   # chính tả không bao giờ là lệnh
# ---------------------------------------------------------------- 7. Kho hồ sơ
G = "7. Kho hồ sơ"
step(G, C, "tìm trong kho chiếu sáng", has("chiếu sáng"))
step(G, C, "kết quả tiếp theo", has("Kết quả 2"))
step(G, C, "mở kết quả 1", lambda r: "38" in x(lambda c: c.app.ActiveWorkbook.Name) and r.kind != "error")
step(G, C, "nhà văn hóa khu chợ kim ở hộp nào", has("48", "49"))
step(G, C, "tìm hồ sơ số 42", has("42"))
step(G, C, "kiểm tra hồ sơ số 42", lambda r: r.kind != "error" and "42" in r.speak)
step(G, C, "kiểm tra hồ sơ số 999", has("Không có"))
step(G, C, "xuất báo cáo", lambda r: r.kind != "error")
step(G, C, "lập mục lục tổng hợp", lambda r: r.kind != "error" and opened and Path(str(opened[-1])).exists())
# ---------------------------------------------------------------- 8. Thao tác file
G = "8. Thao tác file"
new = root / "Hồ sơ mới"
step(G, C, "tạo hồ sơ số 700 dự án thử nghiệm giọng nói", lambda r: r.kind == "confirm" and not new.exists())
step(G, C, "đồng ý", lambda r: any(new.glob("Hồ sơ số 700*.xlsx")))
step(G, C, "hoàn tác file", lambda r: r.kind == "confirm")
step(G, C, "đồng ý", lambda r: not any(new.glob("Hồ sơ số 700*.xlsx")) and any((root / ".thung_rac").iterdir()))
step(G, C, "hoàn tác file", has("Không có"))
# ---------------------------------------------------------------- 8b. Hồ sơ GPMB (một hộ = một ô nhiều dòng)
G = "8b. Hồ sơ GPMB"
step(G, C, "đọc hộ này", has("Hộ Thử Một", "432", "Cửa Đình"), before=lambda: (book(3)(), goto("E4")()))
step(G, C, "đọc dòng này", lambda r: has("Hộ Thử Một")(r) and "(m²)" not in r.speak)
step(G, C, "hộ này còn thiếu gì", has("Quyết định phê duyệt"))
step(G, C, "quyết định phê duyệt số năm nghìn bảy trăm bảy mươi ba", lambda r: r.kind == "command" and "(5773/QĐ-UBND):" in txt("E4"))
step(G, C, "hoàn tác", lambda r: "(/QĐ-UBND):" in txt("E4"))
step(G, C, "thông báo thu hồi số sáu trăm hai mươi chín", lambda r: r.kind == "confirm" and "633" in r.speak)
step(G, C, "đồng ý", lambda r: "(629/TB-UBND): 3 bản" in txt("E4"))
step(G, C, "họp gia đình hai bản", lambda r: "- Biên bản họp gia đình: 2 bản" in txt("E4"))
step(G, C, "dự thảo năm bản", lambda r: r.kind == "error" and "thẩm định" in r.speak and "thông báo" in r.speak)   # hai mục: hỏi lại
step(G, C, "dự thảo kèm theo thông báo sáu bản", lambda r: r.kind == "confirm")
step(G, C, "đồng ý", lambda r: "(kèm theo TB): 6 bản" in txt("E4") and "(kèm theo BB thẩm định): 5 bản" in txt("E4"))
step(G, C, "bỏ mục căn cước", lambda r: r.kind == "confirm" and "căn cước" in txt("E4"))
step(G, C, "hủy", lambda r: "căn cước" in txt("E4"))
step(G, C, "thêm hộ Nguyễn Văn Thử", lambda r: r.kind == "confirm" and "dòng 5" in r.speak and "08" in r.speak)
step(G, C, "đồng ý", lambda r: txt("A5") == "08" and txt("D5") == "Nguyễn Văn Thử" and txt("E5").startswith("- Diện tích thu hồi (m²):\n"))
step(G, C, "diện tích một trăm hai mươi", lambda r: txt("E5").startswith("- Diện tích thu hồi (m²): 120\n"))
step(G, C, "xứ đồng đồng mới", lambda r: "- Vị trí xứ đồng: Đồng Mới" in txt("E5"))
step(G, C, "hoàn tác", lambda r: "Đồng Mới" not in txt("E5"))
step(G, C, "hoàn tác", lambda r: "(m²): 120" not in txt("E5"))
step(G, C, "hoàn tác", lambda r: txt("A5") == "" and txt("D5") == "" and txt("E5") == "")
step(G, C, "diện tích 50", lambda r: r.kind == "error" and "không phải một hộ GPMB" in r.display, before=goto("E2"))
step(G, D, "thêm hộ Nguyễn Văn Thử", lambda r: r.kind == "dictation" and txt("D5") == "")               # chính tả không bao giờ là lệnh
# ---------------------------------------------------------------- 9. Khác
G = "9. Khác"
step(G, C, "trợ giúp", has("hoàn tác"))
step(G, C, "dừng đọc", lambda r: tts.calls[-1] == "stop")
step(G, C, "tạm dừng", lambda r: tts.calls[-1] == "pause")
step(G, C, "đọc tiếp", lambda r: tts.calls[-1] == "resume")
step(G, C, "hỏi trong kho có bao nhiêu hồ sơ", has("AI đang tắt"))
step(G, C, "con mèo đang ngủ trên mái nhà", lambda r: r.kind == "error" and "chưa hiểu" in r.speak.lower())
step(G, C, "", lambda r: r.kind != "command")

# ---------------------------------------------------------------- in kết quả
try:
    x(lambda c: [c.app.Workbooks(i).Close(False) for i in range(c.app.Workbooks.Count, 0, -1)])
    x(lambda c: c.app.Quit())
finally:
    worker.close()
bot.close()
out = Path(sys.argv[1])
lines = ["| # | Nhóm | Phím | Câu nói (gõ) | Kiểu trả lời | App trả lời | ms | Kết quả |", "|---|---|---|---|---|---|---:|---|"]
for i, (g, m, t, k, s, ms, ok) in enumerate(rows, 1):
    lines.append(f"| {i} | {g} | {m} | {t or '(trống)'} | {k} | {s[:150].replace('|', '/')} | {ms:.0f} | {'ĐẠT' if ok else '**LỖI**'} |")
out.write_text("\n".join(lines), encoding="utf-8")
bad = [r for r in rows if not r[6]]
print(f"{len(rows)} bước, đạt {len(rows) - len(bad)}, lỗi {len(bad)}")
for g, m, t, k, s, ms, ok in bad:
    print(" LỖI:", g, "|", m, "|", t, "|", k, "|", s[:220])

import shutil  # noqa: E402
shutil.rmtree(tmp, ignore_errors=True)
