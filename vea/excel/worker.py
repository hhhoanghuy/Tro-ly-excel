"""Luồng STA riêng cho COM: mọi lệnh Excel chạy tuần tự trên một luồng, giao diện/STT/TTS không bị khóa.

    w = ExcelWorker()                    # tự gắn vào Excel đang chạy khi cần
    fut = w.submit(lambda c: c.find("Nguyễn Văn An"))
    result = fut.result(timeout=10)
    w.close()
"""
from __future__ import annotations

import gc
import queue
import threading
from concurrent.futures import Future
from typing import Any, Callable

import pythoncom

from .controller import ExcelController
from .journal import UndoJournal


class ExcelWorker:
    def __init__(self, journal: UndoJournal | None = None, app_factory: Callable[[], Any] | None = None):
        self._q: queue.Queue = queue.Queue()
        self._journal = journal or UndoJournal()
        self._app_factory = app_factory
        self._ctl: ExcelController | None = None
        self._thread = threading.Thread(target=self._run, name="excel-com", daemon=True)
        self._thread.start()

    def _controller(self) -> ExcelController:
        if self._ctl is None:
            if self._app_factory:
                self._ctl = ExcelController(self._app_factory(), self._journal)
            else:
                self._ctl = ExcelController.attach(self._journal)
        return self._ctl

    def _run(self) -> None:
        pythoncom.CoInitialize()
        try:
            while True:
                item = self._q.get()
                if item is None:
                    return
                if item == "reset":
                    self._ctl = None
                    gc.collect()
                    continue
                fn, fut = item
                if not fut.set_running_or_notify_cancel():
                    continue
                try:
                    fut.set_result(fn(self._controller()))
                except BaseException as e:   # noqa: BLE001 – lỗi trả về cho người gọi
                    fut.set_exception(e)
        finally:
            # Thả mọi tham chiếu COM trước khi CoUninitialize (đúng thứ tự dọn dẹp, vô hại).
            # LƯU Ý: nếu Excel đã tắt trước đó, việc giải phóng proxy làm COM tự xử lý lỗi RPC_E_DISCONNECTED (0x80010108); khi chạy
            # dưới pytest, faulthandler in "Windows fatal exception 0x80010108" dù KHÔNG có lỗi gì (đã kiểm chứng: tắt faulthandler
            # → stderr trống, mã thoát 0, test qua). Không phải lỗi của ứng dụng.
            ctl, self._ctl = self._ctl, None
            if ctl is not None:
                ctl.app = None
            del ctl
            gc.collect()
            pythoncom.CoUninitialize()

    def submit(self, fn: Callable[[ExcelController], Any]) -> Future:
        fut: Future = Future()
        self._q.put((fn, fut))
        return fut

    def reset(self) -> None:
        """Bỏ kết nối hiện tại; lệnh sau sẽ gắn lại vào Excel (người dùng đã đóng/mở lại Excel)."""
        self._q.put("reset")

    def close(self) -> None:
        self._q.put(None)
        self._thread.join(timeout=5)
