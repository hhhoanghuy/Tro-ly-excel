"""Đường dẫn và biến môi trường dùng chung. Mọi cache/model đặt trên ổ D: (ổ C: thiếu dung lượng)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".cache"
MODELS_DIR = ROOT / "models"
DATA_DIR = ROOT / "data"
TESTSET_CSV = DATA_DIR / "testset" / "sentences.csv"
LEXICON_DIR = DATA_DIR / "lexicon"
RECORDINGS_DIR = ROOT / "recordings"
SETTINGS_FILE = ROOT / "bench_settings.json"

TARGET_SR = 16000  # định dạng chuẩn cho STT: 16 kHz, mono, PCM 16-bit


def apply_env() -> None:
    """Ép cache của các thư viện ML/pip về thư mục dự án."""
    os.environ["HF_HOME"] = str(CACHE_DIR / "huggingface")
    os.environ["PIP_CACHE_DIR"] = str(CACHE_DIR / "pip")
    os.environ["TORCH_HOME"] = str(CACHE_DIR / "torch")
    os.environ["XDG_CACHE_HOME"] = str(CACHE_DIR)
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"  # Windows không có symlink: cache vẫn dùng được


def add_cuda_dlls() -> list[str]:
    """Cho ctranslate2 tìm cuBLAS/cuDNN cài bằng pip (gói nvidia-*-cu12) trong site-packages\\nvidia\\*\\bin."""
    added = []
    if os.name != "nt":
        return added
    for d in sorted(Path(sys.prefix, "Lib", "site-packages", "nvidia").glob("*/bin")):
        os.add_dll_directory(str(d))
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
        added.append(str(d))
    return added


def setup_console() -> None:
    """Console Windows mặc định cp1252 không in được tiếng Việt."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    if os.name == "nt":
        os.system("")  # bật mã màu ANSI trên Windows console


apply_env()
