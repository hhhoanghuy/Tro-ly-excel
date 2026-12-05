"""STT: PhoWhisper-small int8 trên GPU (D-011b); dự phòng PhoWhisper-tiny int8 trên CPU.

Hai bẫy đã gặp và được chặn tại đây:
- Whisper bịa chữ khi nghe im lặng/tạp âm → cổng năng lượng trước khi nhận diện.
- Gợi ý lệnh (initial_prompt) làm PhoWhisper-tiny sinh chuỗi lặp vô nghĩa (đo: 0% đúng) → chỉ dùng cho small.
"""
from __future__ import annotations

import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
COMMAND_PROMPT = ("Lệnh: ghi, sửa thành, xóa ô, tiến, lùi, xuống dòng, lên dòng, đến dòng, dòng trống, tìm, kết quả tiếp theo, "
                  "chuyển số thứ tự, tìm trong kho, tìm hồ sơ, kiểm tra hồ sơ, xuất báo cáo, tạo hồ sơ, hoàn tác file, ở hộp nào, mở kết quả, đọc dòng hiện tại, hoàn tác, dừng đọc, trợ giúp, đồng ý, hủy.")
MIN_SPEECH_DBFS = -52.0          # mức tiếng nói (percentile 95 của khung 20 ms) thấp hơn → coi như im lặng
MIN_SECONDS = 0.35


def add_cuda_dlls() -> list[str]:
    """Cho ctranslate2 tìm cuBLAS/cuDNN cài bằng pip (gói nvidia-*-cu12)."""
    added = []
    if os.name != "nt":
        return added
    for d in sorted(Path(sys.prefix, "Lib", "site-packages", "nvidia").glob("*/bin")):
        os.add_dll_directory(str(d))
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
        added.append(str(d))
    return added


def speech_level_dbfs(audio: np.ndarray, sr: int = 16000) -> float:
    f = int(sr * 0.02)
    n = len(audio) // f
    if n == 0:
        return -120.0
    rms = np.sqrt(np.mean(audio[: n * f].reshape(n, f) ** 2, axis=1))
    return float(20 * np.log10(max(float(np.percentile(rms, 95)), 1e-6)))


_REPEAT = re.compile(r"(\b\w+(?:\s+\w+){0,3}\b)(?:[\s,.]+\1){4,}", re.IGNORECASE | re.UNICODE)


def looks_degenerate(text: str) -> bool:
    """Chuỗi lặp vô nghĩa kiểu 'tại tại tại tại tại…' (model bị kẹt vòng lặp)."""
    return bool(_REPEAT.search(text))


@dataclass
class SttResult:
    text: str
    seconds: float                  # thời gian nhận diện (sau khi thả phím)
    model: str
    device: str
    rejected: str = ""              # lý do bỏ: "im lặng" | "quá ngắn" | "lặp vô nghĩa"


class SttEngine:
    def __init__(self, models_dir: Path | None = None, prefer_gpu: bool = True, threads: int = 4):
        self.models_dir = models_dir or ROOT / "models"
        self.prefer_gpu, self.threads = prefer_gpu, threads
        self.model = None
        self.model_name = ""
        self.device = ""
        self.load_notes: list[str] = []

    def load(self) -> "SttEngine":
        from faster_whisper import WhisperModel
        tried = []
        plans = ([("small", "cuda")] if self.prefer_gpu else []) + [("small", "cpu")] * 0 + [("tiny", "cpu")]
        for name, device in plans:
            path = self.models_dir / f"phowhisper-{name}-ct2-int8"
            if not path.exists():
                tried.append(f"{name}/{device}: thiếu model {path}")
                continue
            try:
                if device == "cuda":
                    add_cuda_dlls()
                m = WhisperModel(str(path), device=device, compute_type="int8", cpu_threads=self.threads)
                m.transcribe(np.zeros(16000, dtype=np.float32), language="vi", beam_size=1)   # khởi động và kiểm tra thật sự chạy được
                self.model, self.model_name, self.device = m, name, device
                self.load_notes = tried
                return self
            except Exception as e:  # noqa: BLE001 – hết VRAM, thiếu CUDA…
                tried.append(f"{name}/{device}: {type(e).__name__}: {str(e)[:120]}")
        raise RuntimeError("Không nạp được model STT nào: " + "; ".join(tried))

    def transcribe(self, audio: np.ndarray, mode: str = "dictation") -> SttResult:
        t0 = time.perf_counter()
        base = dict(model=self.model_name, device=self.device)
        if len(audio) < MIN_SECONDS * 16000:
            return SttResult("", time.perf_counter() - t0, rejected="quá ngắn", **base)
        if speech_level_dbfs(audio) < MIN_SPEECH_DBFS:
            return SttResult("", time.perf_counter() - t0, rejected="im lặng", **base)
        prompt = COMMAND_PROMPT if (mode == "command" and self.model_name == "small") else None
        segs, _ = self.model.transcribe(audio, language="vi", beam_size=5 if self.model_name == "small" else 1, vad_filter=False,
                                        condition_on_previous_text=False, without_timestamps=True, initial_prompt=prompt,
                                        temperature=0.0)
        text = " ".join(s.text.strip() for s in segs).strip()
        if looks_degenerate(text):
            return SttResult("", time.perf_counter() - t0, rejected="lặp vô nghĩa", **base)
        return SttResult(text, time.perf_counter() - t0, **base)
