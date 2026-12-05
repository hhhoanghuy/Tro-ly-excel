"""Thử lớp Excel trên Excel ĐANG MỞ của bạn.

  python -m vea.excel.cli state
  python -m vea.excel.cli find "Nguyễn Văn An" [--column "họ tên"] [--workbook ten_file] [--sheet ten_sheet]
  python -m vea.excel.cli empty "ngày sinh"
  python -m vea.excel.cli row [số_dòng]            # không có số dòng: dòng của ô đang chọn
  python -m vea.excel.cli read [ô]
  python -m vea.excel.cli goto C5 | move down 2    # chỉ đổi ô đang chọn, không đổi dữ liệu
  python -m vea.excel.cli write "nội dung" [ô] --allow-write [--kind text|number|date] [--yes]
  python -m vea.excel.cli undo --allow-write

Mặc định CHỈ ĐỌC. Lệnh write/undo bị từ chối nếu thiếu --allow-write. Ứng dụng không bao giờ tự lưu file Excel.
Nhật ký hoàn tác: <thư mục gốc>/.cache/excel_journal.jsonl
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys

from pathlib import Path

from ..excel import ExcelController, ExcelError, NeedsConfirmation, UndoJournal

ROOT = Path(__file__).resolve().parents[2]


def _utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass


def main(argv: list[str] | None = None) -> int:
    _utf8_console()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("state")
    for name in ("find", "empty"):
        s = sub.add_parser(name); s.add_argument("text"); s.add_argument("--column"); s.add_argument("--limit", type=int, default=10)
    s = sub.add_parser("row"); s.add_argument("number", nargs="?", type=int)
    s = sub.add_parser("read"); s.add_argument("address", nargs="?")
    s = sub.add_parser("goto"); s.add_argument("address")
    s = sub.add_parser("move"); s.add_argument("direction", choices=["up", "down", "left", "right"]); s.add_argument("n", nargs="?", type=int, default=1)
    s = sub.add_parser("write"); s.add_argument("value"); s.add_argument("address", nargs="?")
    s.add_argument("--kind", default="text", choices=["text", "number", "date"]); s.add_argument("--yes", action="store_true", help="đồng ý ghi đè ô có dữ liệu")
    s.add_argument("--yes-formula", action="store_true", help="đồng ý ghi đè ô có công thức")
    for s in (sub.choices["write"], sub.add_parser("undo")):
        s.add_argument("--allow-write", action="store_true")
    for s in list(sub.choices.values()):
        s.add_argument("--workbook"); s.add_argument("--sheet")
    a = p.parse_args(argv)
    if a.cmd in ("write", "undo") and not a.allow_write:      # kiểm tra TRƯỚC khi chạm vào Excel
        print("Từ chối: lệnh này thay đổi dữ liệu Excel. Thêm --allow-write nếu bạn chắc chắn.")
        return 2

    try:
        c = ExcelController.attach(UndoJournal(ROOT / ".cache" / "excel_journal.jsonl"))
        wb, sh = a.workbook, a.sheet
        if a.cmd == "state":
            st = c.state()
            print(f"Excel {'sẵn sàng' if st.ready else 'ĐANG BẬN'} · ô đang chọn: {st.active_cell} · vùng chọn: {st.selection}")
            for w in st.workbooks:
                print(f"{'*' if w.active else ' '} {w.name}{' (chỉ đọc)' if w.read_only else ''}: {', '.join(w.sheets)}")
        elif a.cmd == "find":
            t, ms = c.find(a.text, a.column, wb, sh, a.limit)
            print(f"{len(ms)} kết quả trong sheet '{t.sheet}' ({len(t.rows)} dòng, tiêu đề ở dòng {t.header_row}):")
            for m in ms:
                print(f"  {m.address:<6} điểm {m.score:>5}  [{m.reason}]  {m.cell_text}   ← {t.headers[m.col_index]}")
        elif a.cmd == "empty":
            t, col, rows = c.find_empty(a.text, wb, sh)
            print(f"Cột '{t.headers[col]}': {len(rows)} dòng trống")
            for r in rows[:a.limit if hasattr(a, 'limit') else 20]:
                print(f"  dòng {t.excel_row(r)}: {t.record(r).get(next((h for h in t.headers if h), ''), '')}")
        elif a.cmd == "row":
            for k, v in c.read_row(a.number, wb, sh).items():
                print(f"  {k}: {v}")
        elif a.cmd == "read":
            i = c.read_cell(a.address, wb, sh)
            print(f"{i.workbook} / {i.sheet} / {i.address}: '{i.text}' | công thức: {i.formula!r} | định dạng: {i.number_format}"
                  f"{' | ô gộp ' + i.merge_area if i.merged else ''}{' | KHÓA' if i.locked else ''}")
        elif a.cmd == "goto":
            print("Đã chọn", c.goto(a.address, wb, sh).address)
        elif a.cmd == "move":
            i, clamped = c.move(a.direction, a.n)
            print("Đã chọn", i.address + ("  (đã tới mép sheet)" if clamped else ""))
        elif a.cmd in ("write", "undo"):
            if a.cmd == "undo":
                r = c.undo()
                print(f"Đã hoàn tác ô {r.address}, nay là '{r.restored_text}'")
            else:
                v = a.value
                if a.kind == "number":
                    v = float(v.replace(",", ".")); v = int(v) if v.is_integer() else v
                elif a.kind == "date":
                    v = dt.datetime.strptime(v, "%d/%m/%Y").date()
                try:
                    r = c.write_cell(v, a.address, kind=a.kind, workbook=wb, sheet=sh, confirm_overwrite=a.yes, confirm_formula=a.yes_formula)
                except NeedsConfirmation as e:
                    print(f"CẦN XÁC NHẬN: {e.message}\n  Chạy lại với {'--yes-formula' if e.reason == 'formula' else '--yes'} nếu đồng ý (có thể hoàn tác bằng 'undo').")
                    return 3
                print(f"Đã ghi ô {r.address} (trước đó: '{r.old_text}'). " + "; ".join(r.notes))
        return 0
    except ExcelError as e:
        print(f"LỖI: {e.message}")
        if hasattr(e, "candidates"):
            print("  Gợi ý:", ", ".join(e.candidates))
        return 1


if __name__ == "__main__":
    sys.exit(main())
