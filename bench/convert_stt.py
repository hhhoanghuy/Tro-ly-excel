"""Tải PhoWhisper (bản gốc của VinAI, BSD-3) và chuyển sang CTranslate2 int8 vào models/.

Chỉ chạy một lần khi dựng máy mới, bằng một venv TẠM (không cài torch vào venv của ứng dụng):

    py -3.12 -m venv .cache\\venv-convert
    .\\.cache\\venv-convert\\Scripts\\python.exe -m pip install torch "transformers<5" ctranslate2==4.9.1
    .\\.cache\\venv-convert\\Scripts\\python.exe -m bench.convert_stt small tiny

Xong có thể xóa .cache\\venv-convert và bản gốc trong .cache\\huggingface.
"""
from __future__ import annotations

import sys

from .config import MODELS_DIR, setup_console   # import config trước: ép cache Hugging Face vào thư mục dự án


def convert(size: str) -> None:
    from ctranslate2.converters import TransformersConverter
    from transformers import WhisperFeatureExtractor, WhisperTokenizerFast

    source = f"vinai/PhoWhisper-{size}"
    out = MODELS_DIR / f"phowhisper-{size}-ct2-int8"
    if (out / "model.bin").exists():
        print(f"{out.name}: đã có, bỏ qua")
        return
    TransformersConverter(source, low_cpu_mem_usage=True).convert(str(out), quantization="int8")
    # faster-whisper cần tokenizer.json ngay trong thư mục model; thiếu thì nó đi tải từ mạng (mất khả năng offline)
    WhisperTokenizerFast.from_pretrained(source).backend_tokenizer.save(str(out / "tokenizer.json"))
    WhisperFeatureExtractor.from_pretrained(source).to_json_file(str(out / "preprocessor_config.json"))
    print(f"{out.name}: xong")


def main() -> None:
    setup_console()
    for size in sys.argv[1:] or ["small", "tiny"]:
        convert(size)


if __name__ == "__main__":
    main()
