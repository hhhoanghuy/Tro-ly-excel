"""Chạy RIÊNG cửa sổ Quét văn bản (không nạp mô hình giọng nói, không cần STT/TTS):  python -m vea.ui.scan_only

Dùng để thử quét camera → dòng mục lục trên máy chưa dựng phần giọng nói. Excel mở sẵn file mục lục (bản sao để thử).
Không bao giờ Lưu hay Đóng file Excel. Nhật ký: logs/scan.log."""
from __future__ import annotations

import ctypes
import logging
import sys
from types import SimpleNamespace

from ..settings import ROOT, load, save


def main() -> int:
    (ROOT / "logs").mkdir(exist_ok=True)
    logging.basicConfig(filename=ROOT / "logs" / "scan.log", level=logging.WARNING, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ctypes.windll.kernel32.CreateMutexW(None, False, "VoiceExcelAssistant.scanonly")
    already = ctypes.windll.kernel32.GetLastError() == 183

    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication(sys.argv)
    if already:
        QMessageBox.information(None, "Quét văn bản", "Cửa sổ Quét văn bản đang mở sẵn.")
        return 0
    from ..excel import ExcelWorker, UndoJournal
    from .scan_dialog import ScanDialog
    from .window import STYLE

    app.setStyleSheet(STYLE)
    settings = load()
    worker = ExcelWorker(journal=UndoJournal(ROOT / ".cache" / "excel_journal.jsonl"))
    holder = {"s": settings}

    def on_settings(s) -> None:
        holder["s"] = s
        save(s)

    dlg = ScanDialog(SimpleNamespace(excel=worker), settings, on_settings=on_settings)
    dlg.show()
    code = app.exec()
    worker.close()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
