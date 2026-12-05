"""Ghi âm push-to-talk có pre-roll, chuyển về 16 kHz mono PCM16, và đo chất lượng tín hiệu.

Stream mở liên tục trong cả phiên; khi chưa ghi, callback chỉ giữ một bộ đệm vòng (pre-roll)
để không mất âm tiết đầu nếu người dùng nói ngay khi bấm phím.
"""
from __future__ import annotations

import collections
import threading
import time
from dataclasses import dataclass, field
from math import gcd
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
from scipy.signal import resample_poly

from .audio_devices import InputDevice
from .config import TARGET_SR

PREROLL_S = 0.5
FRAME_S = 0.02
TAIL_DRAIN_S = 0.2       # chờ phần âm còn trong bộ đệm driver
CLICK_GUARD_S = 0.06     # tiếng phím xuất hiện hơi trước thời điểm nhận sự kiện
CLICK_AFTER_S = 0.10     # độ dài tiếng bấm phím (đo trên máy này: 1–2 khung 20 ms)
CAPTURE_VERSION = "ptt-trim-v1"


@dataclass
class Take:
    audio: np.ndarray            # float32 mono, ở tần số gốc của thiết bị
    native_sr: int
    channels_opened: int
    overflows: int
    channel_rms_db: list[float] = field(default_factory=list)
    trimmed_s: float = 0.0       # thời lượng đã cắt bỏ (tiếng phím đầu/cuối)

    def to_target(self) -> np.ndarray:
        return resample(self.audio, self.native_sr, TARGET_SR)


class Recorder:
    def __init__(self, device: InputDevice, samplerate: int | None = None):
        self.device = device
        self.sr = samplerate or device.default_sr
        self.channels = self._pick_channels()
        self._lock = threading.Lock()
        self._preroll: collections.deque[np.ndarray] = collections.deque()
        self._preroll_len = 0
        self._blocks: list[np.ndarray] | None = None
        self._overflows = 0
        self._press_idx = 0
        self._stream: sd.InputStream | None = None
        self.input_latency = 0.0

    def _pick_channels(self) -> int:
        # Ưu tiên mở 1 kênh; một số driver (WASAPI shared) chỉ chấp nhận số kênh gốc.
        for ch in (1, min(self.device.channels, 2), self.device.channels):
            try:
                sd.check_input_settings(device=self.device.index, channels=ch, samplerate=self.sr, dtype="float32")
                return ch
            except Exception:
                continue
        raise RuntimeError(f"Thiết bị {self.device.label} không chấp nhận {self.sr} Hz")

    def _callback(self, indata, frames, time_info, status):
        block = indata.copy()
        with self._lock:
            if status.input_overflow:
                self._overflows += 1
            if self._blocks is not None:
                self._blocks.append(block)
            else:
                self._preroll.append(block)
                self._preroll_len += len(block)
                limit = int(PREROLL_S * self.sr)
                while self._preroll and self._preroll_len - len(self._preroll[0]) >= limit:
                    self._preroll_len -= len(self._preroll.popleft())

    def open(self) -> None:
        self._stream = sd.InputStream(device=self.device.index, channels=self.channels, samplerate=self.sr,
                                      dtype="float32", blocksize=int(self.sr * FRAME_S), callback=self._callback)
        self._stream.start()
        self.input_latency = float(self._stream.latency)

    def close(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()

    def begin(self) -> None:
        with self._lock:
            self._blocks = list(self._preroll)
            self._press_idx = self._preroll_len
            self._overflows = 0

    def end(self, trim_clicks: bool = False) -> Take:
        """trim_clicks=True khi bắt đầu/kết thúc bằng phím: cắt tiếng bấm phím ở đầu và mọi thứ từ lúc thả phím.

        Vị trí sự kiện trong luồng mẫu = số mẫu đã nhận tại thời điểm sự kiện + độ trễ đầu vào của stream.
        """
        with self._lock:
            release_idx = sum(len(b) for b in self._blocks or [])
        time.sleep(TAIL_DRAIN_S)
        with self._lock:
            blocks, self._blocks = self._blocks or [], None
            overflows = self._overflows
            press_idx = self._press_idx
            self._preroll.clear()
            self._preroll_len = 0
        raw = np.concatenate(blocks) if blocks else np.zeros((0, self.channels), dtype=np.float32)
        total = len(raw)
        if trim_clicks and total:
            lat = int(self.input_latency * self.sr)
            guard, after = int(CLICK_GUARD_S * self.sr), int(CLICK_AFTER_S * self.sr)
            raw = raw[: max(0, release_idx + lat - guard)]
            p = press_idx + lat
            if p + after < len(raw):
                raw = np.concatenate([raw[: max(0, p - guard)], raw[p + after:]])
        trimmed = (total - len(raw)) / self.sr
        ch_rms = [_db(np.sqrt(np.mean(raw[:, c] ** 2))) if len(raw) else -120.0 for c in range(raw.shape[1])]
        mono = raw.mean(axis=1) if raw.shape[1] > 1 else raw[:, 0]
        return Take(mono.astype(np.float32), self.sr, self.channels, overflows, ch_rms, round(trimmed, 3))

    def record_seconds(self, seconds: float) -> Take:
        self.begin()
        time.sleep(seconds)
        return self.end()


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or len(x) == 0:
        return x.astype(np.float32)
    g = gcd(sr_in, sr_out)
    return resample_poly(x, sr_out // g, sr_in // g).astype(np.float32)


def save_wav(path: Path, audio_16k: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.clip(audio_16k, -1.0, 1.0), TARGET_SR, subtype="PCM_16")


def _db(v: float) -> float:
    return float(20 * np.log10(max(v, 1e-6)))


def analyze(audio: np.ndarray, sr: int) -> dict:
    """Chỉ số chất lượng. Ngưỡng tiếng nói = nền ồn + 10 dB."""
    if len(audio) == 0:
        return {"duration_s": 0.0, "peak_dbfs": -120.0, "rms_dbfs": -120.0, "clip_pct": 0.0,
                "noise_floor_dbfs": -120.0, "speech_dbfs": -120.0, "snr_db": 0.0,
                "lead_silence_s": 0.0, "trail_silence_s": 0.0, "dc_offset": 0.0}
    frame = max(1, int(sr * FRAME_S))
    n = len(audio) // frame
    frames = audio[: n * frame].reshape(n, frame) if n else audio.reshape(1, -1)
    frame_db = 20 * np.log10(np.maximum(np.sqrt(np.mean(frames ** 2, axis=1)), 1e-6))
    noise = float(np.percentile(frame_db, 10))
    speech = float(np.percentile(frame_db, 95))
    active = np.where(frame_db > noise + 10)[0]
    lead = float(active[0] * FRAME_S) if len(active) else len(frame_db) * FRAME_S
    trail = float((len(frame_db) - 1 - active[-1]) * FRAME_S) if len(active) else 0.0
    return {
        "duration_s": round(len(audio) / sr, 2),
        "peak_dbfs": round(_db(float(np.max(np.abs(audio)))), 1),
        "rms_dbfs": round(_db(float(np.sqrt(np.mean(audio ** 2)))), 1),
        "clip_pct": round(float(np.mean(np.abs(audio) >= 0.999) * 100), 3),
        "noise_floor_dbfs": round(noise, 1),
        "speech_dbfs": round(speech, 1),
        "snr_db": round(speech - noise, 1),
        "lead_silence_s": round(lead, 2),
        "trail_silence_s": round(trail, 2),
        "dc_offset": round(float(np.mean(audio)), 5),
    }


def quality_warnings(st: dict, expect_speech: bool = True) -> list[str]:
    w = []
    if st["duration_s"] == 0:
        return ["KHÔNG NHẬN ĐƯỢC MẪU NÀO – driver/host API không hoạt động (thường gặp với WDM-KS), chọn WASAPI hoặc MME"]
    if st["peak_dbfs"] <= -100:
        return ["im lặng tuyệt đối (số 0) – thiết bị không có nguồn tín hiệu (thiết bị ảo chưa định tuyến hoặc micro bị tắt)"]
    if st["clip_pct"] > 0.05:
        w.append(f"bị méo (clipping {st['clip_pct']}%) – giảm gain micro hoặc lùi xa")
    if expect_speech:
        if st["duration_s"] < 0.6:
            w.append("quá ngắn")
        if st["speech_dbfs"] < -40:
            w.append(f"tiếng quá nhỏ ({st['speech_dbfs']} dBFS) – nói to hơn hoặc tăng gain")
        if st["snr_db"] < 15:
            w.append(f"SNR thấp ({st['snr_db']} dB) – ồn hoặc không có tiếng nói")
        if st["lead_silence_s"] < 0.1:
            w.append("tiếng nói bắt đầu quá sát đầu file – có thể mất âm đầu")
        if st["trail_silence_s"] < 0.1:
            w.append("tiếng nói kết thúc sát cuối file – có thể mất âm cuối, thả phím chậm hơn")
    if abs(st["dc_offset"]) > 0.01:
        w.append(f"lệch DC {st['dc_offset']}")
    return w


def play(audio: np.ndarray, sr: int) -> None:
    sd.play(audio, sr)
    sd.wait()
