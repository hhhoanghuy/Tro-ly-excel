"""Phím tắt toàn cục cho “Lưu tạm”: bấm một phím (mặc định Pause) ở bất kỳ cửa sổ nào, kể cả khi đang ở Excel."""
from __future__ import annotations

import ctypes
import threading
import time
from typing import Callable

from ..speech.audio import VK


class EdgeKey:
    """Gọi callback một lần mỗi lần NHẤN phím (không lặp khi giữ). state_fn/clock thay được để kiểm thử."""

    def __init__(self, key: str, callback: Callable[[], None], poll_hz: float = 50.0, cooldown_s: float = 0.6,
                 state_fn: Callable[[int], bool] | None = None, clock: Callable[[], float] = time.monotonic):
        if key not in VK:
            raise ValueError(f"Phím “{key}” không có (có: {', '.join(VK)})")
        self.vk, self.callback, self.dt, self.cooldown = VK[key], callback, 1.0 / poll_hz, cooldown_s
        self._state = state_fn or (lambda vk: bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000))
        self._clock = clock
        self._down = False
        self._last = -1e9
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self) -> None:
        down = self._state(self.vk)
        if down and not self._down and self._clock() - self._last >= self.cooldown:
            self._last = self._clock()
            self.callback()
        self._down = down

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="scan-key", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            self.tick()
            time.sleep(self.dt)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
