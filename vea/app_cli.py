"""Trợ lý giọng nói cho Excel – bản dòng lệnh (Phase 3; giao diện đồ họa ở Phase 4).

  python -m vea.app_cli                  # dùng micro: GIỮ Ctrl phải = đọc chính tả · GIỮ Shift phải = ra lệnh
  python -m vea.app_cli --type           # không cần micro/loa: gõ  "d <lời>" (đọc chính tả) hoặc "c <lệnh>" (lệnh)
  python -m vea.app_cli --no-tts         # không đọc bằng giọng, chỉ in
  python -m vea.app_cli --excel-test     # mở Excel RIÊNG (ẩn, dữ liệu giả) để thử mà không đụng file của bạn

Gắn vào Excel đang mở của bạn; không bao giờ tự lưu file. Ghi vào ô chỉ khi bạn nói “ghi vào ô đang chọn”
(sau khi đã đọc chính tả), và hỏi lại trước khi ghi đè dữ liệu có sẵn.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .excel import ExcelController, ExcelWorker, UndoJournal
from .speech.assistant import Assistant, Config

ROOT = Path(__file__).resolve().parents[1]


def printer(kind: str, **kw) -> None:
    if kind == "status":
        label = {"recording": "● đang ghi", "transcribing": "… đang nhận diện", "idle": ""}.get(kw.get("state"), kw.get("state"))
        if label or kw.get("note"):
            print(f"\r[{label}{' ' + kw['note'] if kw.get('note') else ''}]".ljust(60))
    elif kind == "recognized":
        print(f"  nghe được ({kw['mode']}, {kw['seconds']:.1f}s, {kw['model']}/{kw['device']}): {kw['text']}")
    elif kind == "dictation":
        print(f"  BẢN NHÁP: {kw['text']}" + (f"   (đã đổi: {', '.join(s.original + ' → ' + s.written for s in kw['spans'])})" if kw["spans"] else ""))
        print("  → nói lệnh “ghi vào ô đang chọn” để ghi vào Excel, hoặc đọc lại để thay bản nháp")
    elif kind == "reply":
        print(f"  [{kw['reply_kind']}] {kw['display']}")
    elif kind == "error":
        print(f"  LỖI: {kw['message']}")


def test_excel():
    import datetime as dt

    import win32com.client
    app = win32com.client.DispatchEx("Excel.Application")
    app.Visible = True
    app.DisplayAlerts = False
    wb = app.Workbooks.Add()
    ws = wb.Worksheets(1)
    ws.Name = "DS"
    ws.Range("A1:E1").Value = ("Mã NV", "Họ tên", "Phòng ban", "Ngày sinh", "Số điện thoại")
    ws.Range("E2:E50").NumberFormat = "@"
    for i, (n, p, d, s) in enumerate([("Nguyễn Văn An", "Kế toán", dt.datetime(1985, 3, 12), "0912345001"),
                                      ("Trần Thị Thu Trang", "Văn phòng", None, "0912345002"),
                                      ("Lê Minh Dũng", "Tổ chức hành chính", dt.datetime(1979, 1, 5), None),
                                      ("Phạm Thị Giang", "Kế toán", None, "0912345004")]):
        r = i + 2
        ws.Cells(r, 1).Value = f"NV{i + 1:03d}"; ws.Cells(r, 2).Value = n; ws.Cells(r, 3).Value = p
        if d:
            ws.Cells(r, 4).Value2 = (d - dt.datetime(1899, 12, 30)).days
        if s:
            ws.Cells(r, 5).Value = s
    ws.Range("D2:D50").NumberFormat = "dd/mm/yyyy"
    ws.Columns("A:E").AutoFit()
    ws.Range("A1").Select()
    return app


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    if not sys.stdin.isatty():                       # nhập qua ống (|, <): mặc định cp1252 làm hỏng tiếng Việt
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--type", action="store_true", help="gõ chữ thay vì nói")
    p.add_argument("--no-tts", action="store_true")
    p.add_argument("--mic", help="một phần tên micro")
    p.add_argument("--dictation-key", default="rctrl"); p.add_argument("--command-key", default="rshift")
    p.add_argument("--excel-test", action="store_true")
    a = p.parse_args(argv)

    journal = UndoJournal(ROOT / ".cache" / "excel_journal.jsonl")
    worker = ExcelWorker(journal=journal, app_factory=test_excel if a.excel_test else None)
    stt = tts = recorder = poller = None
    try:
        if not a.type:
            from .speech.audio import KeyPoller, PttRecorder, pick_microphone
            from .speech.stt import SttEngine
            print("Nạp STT…", end=" ", flush=True)
            stt = SttEngine().load()
            print(f"{stt.model_name}/{stt.device}" + (f"  ({'; '.join(stt.load_notes)})" if stt.load_notes else ""))
            mic = pick_microphone(a.mic)
            print(f"Micro: {mic.name} ({mic.hostapi})")
            recorder = PttRecorder(mic); recorder.open()
        if not a.no_tts:
            from .speech.tts import TtsClient
            print("Nạp TTS (khoảng 15 giây)…", end=" ", flush=True)
            tts = TtsClient().start()
            print("xong")
        bot = Assistant(stt, tts, worker, ui=printer, recorder=recorder, config=Config())
        try:
            worker.submit(lambda c: c.state()).result(timeout=90)
        except Exception as e:  # noqa: BLE001
            print(f"Chưa gắn được Excel: {getattr(e, 'message', e)}")
        if a.type:
            print("Gõ  d <lời>  = đọc chính tả,  c <lệnh>  = lệnh,  q = thoát\n")
            for line in sys.stdin:
                line = line.lstrip("﻿").strip()                    # PowerShell chèn BOM vào đầu đường ống
                if line in ("q", "quit", "exit"):
                    break
                mode, _, text = line.partition(" ")
                if mode in ("d", "c") and text:
                    bot.handle_text(text, "dictation" if mode == "d" else "command")
                    if tts:
                        tts.wait(60)
                elif line:
                    print("  (bắt đầu bằng 'd ' hoặc 'c ')")
        else:
            from .speech.audio import KeyPoller
            poller = KeyPoller(bot.on_ptt, a.dictation_key, a.command_key)
            poller.start()
            print(f"\nSẵn sàng. GIỮ {a.dictation_key} để đọc chính tả, GIỮ {a.command_key} để ra lệnh; Ctrl+C để thoát.")
            while True:
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        if poller:
            poller.stop()
        if recorder:
            recorder.close()
        if tts:
            tts.close()
        worker.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
