"""Ghi âm giữ-để-nói (push-to-talk) và theo dõi phím toàn cục.

- Stream mở liên tục, giữ bộ đệm 0,5 s trước lúc bấm (pre-roll) để không mất âm đầu.
- Cắt tiếng bấm phím ở đầu/cuối (D-010).
- KeyPoller đọc trạng thái phím vật lý (không chặn phím, không cần hook): phím mặc định là Ctrl phải / Shift phải vì đứng một
  mình chúng không làm gì trong Excel (F9 = tính lại, Alt = kích hoạt Ribbon). Bấm thêm phím/chuột khi đang giữ → HỦY ghi âm,
  để Ctrl+C, Ctrl+click... không bị coi là lời nói.
"""
from __future__ import annotations

import collections
import ctypes
import threading
import time
from dataclasses import dataclass, field
from math import gcd
from typing import Callable

import numpy as np

TARGET_SR = 16_000
PREROLL_S = 0.5
TAIL_DRAIN_S = 0.2
CLICK_GUARD_S = 0.06
CLICK_AFTER_S = 0.10

VK = {"rctrl": 0xA3, "rshift": 0xA1, "lctrl": 0xA2, "lshift": 0xA0, "scrolllock": 0x91, "pause": 0x13,
      "f13": 0x7C, "f14": 0x7D, "f15": 0x7E, "f16": 0x7F}
_GENERIC = {0xA3: 0x11, 0xA2: 0x11, 0xA1: 0x10, 0xA0: 0x10}      # phím trái/phải ↔ phím chung (Ctrl/Shift)


def resample(x: np.ndarray, sr_in: int, sr_out: int = TARGET_SR) -> np.ndarray:
    if sr_in == sr_out or len(x) == 0:
        return x.astype(np.float32)
    from scipy.signal import resample_poly
    g = gcd(sr_in, sr_out)
    return resample_poly(x, sr_out // g, sr_in // g).astype(np.float32)


# ------------------------------------------------------------------ micro
@dataclass
class MicInfo:
    index: int
    name: str
    hostapi: str
    channels: int
    default_sr: int


_VIRTUAL = ("voicemeeter", "vb-audio", "vaio", "cable", "virtual", "fxsound", "stereo mix", "sound mapper", "primary sound")


def list_microphones(physical_only: bool = True) -> list[MicInfo]:
    import sounddevice as sd
    apis = sd.query_hostapis()
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] <= 0:
            continue
        api = apis[d["hostapi"]]["name"]
        name = " ".join(d["name"].split())
        low = name.lower()
        if physical_only and (any(v in low for v in _VIRTUAL) or "bthhfenum" in low or "hands-free" in low or api == "Windows WDM-KS"
                              or d["default_samplerate"] < TARGET_SR):
            continue
        out.append(MicInfo(i, name, api, int(d["max_input_channels"]), int(d["default_samplerate"])))
    rank = {"Windows WASAPI": 0, "MME": 1, "Windows DirectSound": 2}
    out.sort(key=lambda m: rank.get(m.hostapi, 9))
    return out


def pick_microphone(name: str | None = None, hostapi: str | None = None) -> MicInfo:
    mics = list_microphones(physical_only=name is None)
    if name:
        mics = [m for m in list_microphones(physical_only=False) if name.lower() in m.name.lower()
                and (hostapi is None or hostapi.lower() in m.hostapi.lower())]
    if not mics:
        raise LookupError("Không tìm thấy micro vật lý. Kiểm tra micro hoặc chọn thiết bị trong cài đặt.")
    return mics[0]


# ------------------------------------------------------------------ ghi âm
@dataclass
class Take:
    audio: np.ndarray                  # float32 mono 16 kHz
    seconds: float
    trimmed_s: float
    overflows: int


class PttRecorder:
    def __init__(self, mic: MicInfo, samplerate: int | None = None):
        import sounddevice as sd
        self.mic = mic
        self.sr = samplerate or mic.default_sr
        self.channels = next((c for c in (1, min(mic.channels, 2), mic.channels)
                              if self._ok(sd, c)), None)
        if self.channels is None:
            raise RuntimeError(f"Micro {mic.name} không chấp nhận {self.sr} Hz")
        self._lock = threading.Lock()
        self._pre: collections.deque = collections.deque()
        self._pre_len = 0
        self._blocks: list | None = None
        self._press_idx = 0
        self._over = 0
        self._stream = None
        self._latency = 0.0

    def _ok(self, sd, ch) -> bool:
        try:
            sd.check_input_settings(device=self.mic.index, channels=ch, samplerate=self.sr, dtype="float32")
            return True
        except Exception:  # noqa: BLE001
            return False

    def open(self) -> None:
        import sounddevice as sd
        self._stream = sd.InputStream(device=self.mic.index, channels=self.channels, samplerate=self.sr, dtype="float32",
                                      blocksize=int(self.sr * 0.02), callback=self._cb)
        self._stream.start()
        self._latency = float(self._stream.latency)

    def close(self) -> None:
        if self._stream is not None:
            self._stream.stop(); self._stream.close(); self._stream = None

    def __enter__(self):
        self.open(); return self

    def __exit__(self, *a):
        self.close()

    def _cb(self, indata, frames, t, status):
        b = indata.copy()
        with self._lock:
            if status.input_overflow:
                self._over += 1
            if self._blocks is not None:
                self._blocks.append(b)
            else:
                self._pre.append(b)
                self._pre_len += len(b)
                limit = int(PREROLL_S * self.sr)
                while self._pre and self._pre_len - len(self._pre[0]) >= limit:
                    self._pre_len -= len(self._pre.popleft())

    def begin(self) -> None:
        with self._lock:
            self._blocks = list(self._pre)
            self._press_idx = self._pre_len
            self._over = 0

    def cancel(self) -> None:
        with self._lock:
            self._blocks = None
            self._pre.clear(); self._pre_len = 0

    def end(self, trim_clicks: bool = True) -> Take:
        with self._lock:
            release_idx = sum(len(b) for b in self._blocks or [])
        time.sleep(TAIL_DRAIN_S)
        with self._lock:
            blocks, self._blocks = self._blocks or [], None
            over, press = self._over, self._press_idx
            self._pre.clear(); self._pre_len = 0
        raw = np.concatenate(blocks) if blocks else np.zeros((0, self.channels), dtype=np.float32)
        total = len(raw)
        if trim_clicks and total:
            lat, guard, after = int(self._latency * self.sr), int(CLICK_GUARD_S * self.sr), int(CLICK_AFTER_S * self.sr)
            raw = raw[: max(0, release_idx + lat - guard)]
            p = press + lat
            if p + after < len(raw):
                raw = np.concatenate([raw[: max(0, p - guard)], raw[p + after:]])
        mono = raw.mean(axis=1) if raw.ndim == 2 and raw.shape[1] > 1 else (raw[:, 0] if raw.ndim == 2 else raw)
        a16 = resample(mono.astype(np.float32), self.sr)
        return Take(a16, len(a16) / TARGET_SR, (total - len(raw)) / self.sr, over)


# ------------------------------------------------------------------ phím giữ-để-nói
@dataclass
class PttEvent:
    kind: str                     # "press" | "release" | "cancel"
    mode: str                     # "dictation" | "command"
    held_s: float = 0.0
    reason: str = ""


class KeyPoller:
    """Theo dõi hai phím giữ-để-nói. state_fn(vk)->bool và clock có thể thay để kiểm thử."""

    def __init__(self, on_event: Callable[[PttEvent], None], dictation_key: str = "rctrl", command_key: str = "rshift",
                 min_hold_s: float = 0.35, poll_hz: float = 100.0, state_fn: Callable[[int], bool] | None = None,
                 clock: Callable[[], float] = time.monotonic, max_hold_s: float = 60.0):
        self.on_event = on_event
        self.keys = {"dictation": VK[dictation_key], "command": VK[command_key]}
        self.min_hold_s = min_hold_s
        self.max_hold_s = max_hold_s
        self._stuck: int | None = None             # phím còn kẹt sau khi bị cắt: đợi nhả mới nhận lần mới
        self.dt = 1.0 / poll_hz
        self._state = state_fn or (lambda vk: bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000))
        self._clock = clock
        self._active: tuple[str, float] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self.run, name="ptt-keys", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def run(self) -> None:
        while not self._stop.is_set():
            self.tick()
            time.sleep(self.dt)

    def _others_down(self, mode: str) -> str | None:
        own = self.keys[mode]
        ignore = {own, _GENERIC.get(own, own), *(self.keys[m] for m in self.keys), *(_GENERIC.get(v, v) for v in self.keys.values())}
        for vk in range(1, 255):
            if vk in ignore or vk in (0xFF,):
                continue
            if self._state(vk):
                return f"phím/chuột {vk:#x}"
        return None

    def tick(self) -> None:
        now = self._clock()
        if self._stuck is not None:
            if self._state(self._stuck):
                return
            self._stuck = None
        if self._active is None:
            down = [m for m, vk in self.keys.items() if self._state(vk)]
            if len(down) == 1:
                other = self._others_down(down[0])
                if other is None:
                    self._active = (down[0], now)
                    self.on_event(PttEvent("press", down[0]))
            return
        mode, t0 = self._active
        other = self._others_down(mode)
        if other:                                          # đang là phím tắt khác (Ctrl+C...) hoặc bấm chuột
            self._active = None
            self.on_event(PttEvent("cancel", mode, now - t0, f"bấm thêm {other}"))
            time.sleep(0.25)
        elif now - t0 >= self.max_hold_s:                   # giữ quá lâu (phím kẹt): xử lý phần đã ghi, không ghi vô tận
            self._active, self._stuck = None, self.keys[mode]
            self.on_event(PttEvent("release", mode, now - t0, "đạt thời gian tối đa"))
        elif not self._state(self.keys[mode]):
            self._active = None
            held = now - t0
            if held < self.min_hold_s:
                self.on_event(PttEvent("cancel", mode, held, "giữ quá ngắn"))
            else:
                self.on_event(PttEvent("release", mode, held))
