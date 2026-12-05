"""TTS phía ứng dụng: khởi chạy máy chủ TTS (venv riêng), nhận âm thanh dạng luồng, phát có đệm; phát/tạm dừng/tiếp tục/dừng."""
from __future__ import annotations

import json
import os
import struct
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
AUDIO, END, ERROR, READY = 1, 2, 3, 4
GEN_RTF = 1.4                    # tốc độ tạo âm thanh so với thời gian thực (đo ở Phase 1: 1,34–1,38 trên CPU này)
SEC_PER_CHAR = 0.055             # ước lượng độ dài nói theo số ký tự (đo: 6,2 s cho ~115 ký tự)


class PlaybackBuffer:
    """Bộ đệm phát: chờ đủ lượng đệm rồi mới phát; cạn giữa chừng thì đệm lại thay vì giật."""

    def __init__(self, sample_rate: int):
        self.sr = sample_rate
        self._q: deque[np.ndarray] = deque()
        self._lock = threading.Lock()
        self._n = 0
        self._need = 0.0
        self._started = False
        self._ended = True
        self._paused = False
        self.on_finished: Callable[[], None] | None = None
        self.underruns = 0

    @property
    def buffered_s(self) -> float:
        with self._lock:
            return self._n / self.sr

    @property
    def active(self) -> bool:
        with self._lock:
            return not (self._ended and self._n == 0)

    def begin(self, need_s: float) -> None:
        with self._lock:
            self._q.clear(); self._n = 0
            self._need, self._started, self._ended, self._paused = max(0.0, need_s), False, False, False
            self.underruns = 0

    def push(self, a: np.ndarray) -> None:
        with self._lock:
            self._q.append(a); self._n += len(a)

    def finish(self) -> None:
        with self._lock:
            self._ended = True

    def clear(self) -> None:
        with self._lock:
            self._q.clear(); self._n = 0; self._ended = True; self._started = False; self._paused = False

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def read(self, frames: int) -> np.ndarray:
        """Gọi từ luồng âm thanh. Luôn trả đúng `frames` mẫu."""
        out = np.zeros(frames, dtype=np.float32)
        done = False
        with self._lock:
            if self._paused:
                return out
            if not self._started:
                if self._n / self.sr >= self._need or (self._ended and self._n > 0):
                    self._started = True
                else:
                    return out
            got = 0
            while got < frames and self._q:
                a = self._q[0]
                take = min(len(a), frames - got)
                out[got:got + take] = a[:take]
                got += take
                if take == len(a):
                    self._q.popleft()
                else:
                    self._q[0] = a[take:]
            self._n -= got
            if got < frames:
                if self._ended:
                    done = self._n == 0
                else:                               # cạn khi còn đang tạo: đệm lại một chút rồi mới phát tiếp
                    self.underruns += 1
                    self._started, self._need = False, 0.6
            elif self._ended and self._n == 0:
                done = True
        if done and self.on_finished:
            cb, self.on_finished = self.on_finished, None
            cb()
        return out


def estimate_prebuffer(text: str) -> float:
    """Lượng âm thanh cần đệm trước khi phát để không bị ngắt: phần chênh giữa tốc độ tạo và tốc độ phát."""
    est = SEC_PER_CHAR * len(text)
    return max(0.3, est * (GEN_RTF - 1.0) + 0.3)


class TtsClient:
    def __init__(self, python_exe: Path | None = None, voice: str = "Quốc Tuấn", threads: int = 4,
                 sink: Callable[[np.ndarray], None] | None = None, output_device: int | None = None):
        self.python = python_exe or ROOT / ".venv_tts" / "Scripts" / "python.exe"
        self.voice, self.threads, self.output_device = voice, threads, output_device
        self._sink = sink                             # kiểm thử: nhận âm thanh thay vì phát ra loa
        self.proc: subprocess.Popen | None = None
        self.sample_rate = 48_000
        self.voices: list[str] = []
        self.ready = threading.Event()
        self.error: str | None = None
        self._job = 0
        self._done = threading.Event(); self._done.set()
        self.buffer: PlaybackBuffer | None = None
        self._stream = None
        self.last_stats: dict = {}
        self._lock = threading.Lock()

    # ---- vòng đời
    def start(self, timeout: float = 120.0) -> "TtsClient":
        env = dict(os.environ, VEA_TTS_THREADS=str(self.threads), PYTHONIOENCODING="utf-8",
                   HF_HOME=str(ROOT / ".cache" / "huggingface"), HF_HUB_DISABLE_SYMLINKS_WARNING="1")
        self.proc = subprocess.Popen([str(self.python), "-X", "utf8", "-m", "vea.speech.tts_server"], cwd=ROOT, env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._reader, name="tts-reader", daemon=True).start()
        if not self.ready.wait(timeout):
            self.close()
            raise RuntimeError(self.error or "Máy chủ TTS không sẵn sàng sau %.0f giây" % timeout)
        if self.error:
            raise RuntimeError(self.error)
        self.buffer = PlaybackBuffer(self.sample_rate)
        if self._sink is None:
            import sounddevice as sd
            self._stream = sd.OutputStream(samplerate=self.sample_rate, channels=1, dtype="float32", device=self.output_device,
                                           callback=lambda out, frames, t, s: out.__setitem__(slice(None), self.buffer.read(frames)[:, None]))
            self._stream.start()
        return self

    def close(self) -> None:
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.stdin.write((json.dumps({"cmd": "quit"}) + "\n").encode()); self.proc.stdin.flush()
                self.proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()                 # tiến trình con do chính ứng dụng này khởi chạy
        if self._stream is not None:
            self._stream.stop(); self._stream.close(); self._stream = None

    def _reader(self) -> None:
        f = self.proc.stdout
        while True:
            hdr = f.read(9)
            if len(hdr) < 9:
                self.error = self.error or "Máy chủ TTS đã thoát"
                self.ready.set(); self._done.set()
                return
            kind, job, n = struct.unpack("<BII", hdr)
            data = f.read(n) if n else b""
            if kind == READY:
                info = json.loads(data); self.sample_rate = info["sample_rate"]; self.voices = info["voices"]
                self.ready.set()
            elif kind == ERROR:
                self.error = json.loads(data).get("error", "lỗi TTS")
                self.ready.set(); self._done.set()
            elif kind == AUDIO and job == self._job:
                a = np.frombuffer(data, dtype=np.float32)
                if self._sink:
                    self._sink(a)
                elif self.buffer:
                    self.buffer.push(a)
            elif kind == END and job == self._job:
                self.last_stats = json.loads(data)
                if self.buffer and not self._sink:
                    self.buffer.finish()
                self._done.set()

    # ---- phát
    def speak(self, text: str, voice: str | None = None, on_finished: Callable[[], None] | None = None) -> int:
        """Bắt đầu đọc (không chặn). Đang đọc câu khác thì dừng câu đó."""
        if not text.strip():
            return 0
        self.stop()
        with self._lock:
            self._job += 1
            job = self._job
            self._done.clear()
            if self.buffer and not self._sink:
                self.buffer.on_finished = on_finished
                self.buffer.begin(estimate_prebuffer(text))
            msg = {"cmd": "say", "id": job, "text": text, "voice": voice or self.voice}
            self.proc.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")); self.proc.stdin.flush()
        return job

    def wait(self, timeout: float | None = None) -> bool:
        ok = self._done.wait(timeout)
        if ok and self.buffer and not self._sink:
            t0 = time.time()
            while self.buffer.active and (timeout is None or time.time() - t0 < timeout):
                time.sleep(0.05)
        return ok

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None and not self._done.is_set():
            self.proc.stdin.write((json.dumps({"cmd": "cancel"}) + "\n").encode()); self.proc.stdin.flush()
        if self.buffer:
            self.buffer.clear()
            self.buffer.on_finished = None

    def pause(self) -> None:
        if self.buffer:
            self.buffer.pause()

    def resume(self) -> None:
        if self.buffer:
            self.buffer.resume()

    @property
    def speaking(self) -> bool:
        return bool(self.buffer and self.buffer.active) or not self._done.is_set()
