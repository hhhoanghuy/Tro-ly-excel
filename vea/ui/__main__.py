"""Khởi chạy ứng dụng:  pythonw -m vea.ui   (nhật ký: logs/app.log)"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading

from ..settings import ROOT, load, rules_of, save, save_position


def _setup_log() -> None:
    (ROOT / "logs").mkdir(exist_ok=True)
    stream = open(ROOT / "logs" / "app.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = stream                 # pythonw không có console
    logging.basicConfig(stream=stream, level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main() -> int:
    _setup_log()
    # chỉ cho chạy một bản: hai bản cùng nghe phím sẽ ghi âm và ghi Excel hai lần
    ctypes.windll.kernel32.CreateMutexW(None, False, "VoiceExcelAssistant.single")
    already = ctypes.windll.kernel32.GetLastError() == 183

    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication(sys.argv)
    if already:
        QMessageBox.information(None, "Trợ lý Excel", "Ứng dụng đang chạy sẵn.")
        return 0

    from ..ai import AiAssistant, has_key, load_key
    from ..ai.tools import build_tools
    from ..archive import ArchiveIndex
    from ..excel import ExcelWorker, UndoJournal
    from ..files import FileOps
    from ..speech.assistant import Assistant, Config
    from ..speech.audio import KeyPoller, PttRecorder, list_microphones, pick_microphone
    from ..speech.stt import SttEngine
    from ..speech.tts import TtsClient
    from .window import Bridge, MainWindow

    settings = load()
    bridge = Bridge()
    worker = ExcelWorker(journal=UndoJournal(ROOT / ".cache" / "excel_journal.jsonl"))
    bot = Assistant(None, None, worker, ui=bridge, config=Config(auto_write=settings.auto_write, rules=rules_of(settings)),
                    archive=ArchiveIndex(ROOT / "data" / "index.db"))
    parts: dict = {"tts": None, "poller": None, "recorder": None}

    def file_ops():
        root = win.settings.archive_root
        return FileOps(root, ROOT / ".cache" / "file_ops.jsonl") if root else None

    def setup_ai(s) -> None:
        if s.ai_enabled and has_key():
            bot.ai = AiAssistant(build_tools(bot), load_key, model=s.ai_model)
        else:
            bot.ai = None

    def start_keys(s) -> None:
        if parts["poller"]:
            parts["poller"].stop()
        parts["poller"] = KeyPoller(bot.on_ptt, s.dictation_key, s.command_key)
        parts["poller"].start()

    def apply(s) -> None:
        save(s)
        bot.cfg.auto_write = s.auto_write
        bot.cfg.rules = rules_of(s)
        setup_ai(s)
        tts = parts["tts"]
        if tts:
            tts.voice = s.voice
            if not s.speak:
                tts.stop()
            bot.tts = tts if s.speak else None
        if bot.recorder:
            start_keys(s)

    win = MainWindow(bot, bridge, settings, on_settings=apply,
                     mics=lambda: sorted({m.name for m in list_microphones()}),
                     voices=lambda: parts["tts"].voices if parts["tts"] else [])
    win.resize(430, min(760, app.primaryScreen().availableGeometry().height() - 40))
    setup_ai(settings)
    bot.file_ops = file_ops
    if settings.x >= 0:
        win.move(settings.x, settings.y)
    else:
        geo = app.primaryScreen().availableGeometry()
        win.move(geo.right() - win.width() - 20, geo.top() + 5)

    class Loaded(QObject):
        done = Signal(str, bool)

    loaded = Loaded()

    def on_loaded(text: str, ok: bool) -> None:
        if ok:
            win.set_ready(text)
            start_keys(win.settings)
        else:
            win.state.setText(text)

    loaded.done.connect(on_loaded)

    def load_models() -> None:
        try:
            bot.stt = SttEngine(prefer_gpu=settings.use_gpu).load()
            try:
                mic = pick_microphone(settings.mic or None)
            except LookupError:
                mic = pick_microphone(None)
            recorder = PttRecorder(mic)
            recorder.open()
            bot.recorder = parts["recorder"] = recorder
            where = "card đồ họa" if bot.stt.device == "cuda" else "CPU (chế độ dự phòng, kém chính xác hơn)"
            loaded.done.emit(f"Sẵn sàng · nhận diện bằng {where} · micro: {mic.name}", True)
        except Exception as e:  # noqa: BLE001
            logging.exception("nạp STT/micro")
            loaded.done.emit(f"Không khởi động được phần nghe: {e}", False)
            return
        try:                                       # giọng đọc nạp sau (khoảng 15 s), không chặn việc nghe
            tts = TtsClient(voice=settings.voice).start()
            parts["tts"] = tts
            bot.tts = tts if win.settings.speak else None
            if bot.tts:                              # nghe được câu này nghĩa là loa và giọng đọc hoạt động
                tts.speak("Trợ lý đã sẵn sàng.")
            bridge("status", state="idle", note="Giọng đọc đã sẵn sàng.")
        except Exception as e:  # noqa: BLE001
            logging.exception("nạp TTS")
            bridge("error", message=f"Không khởi động được giọng đọc: {e}")

    threading.Thread(target=load_models, daemon=True).start()
    win.show()
    if settings.archive_root:
        win.archive_window().rescan()           # cập nhật chỉ mục nền: chỉ đọc file mới hoặc đã đổi
    code = app.exec()

    win.timer.stop()
    save_position(win.x(), win.y())
    if parts["poller"]:
        parts["poller"].stop()
    if parts["recorder"]:
        parts["recorder"].close()
    if parts["tts"]:
        parts["tts"].close()
    bot.close()
    worker.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
