# LICENSES — Sổ đăng ký license

Định hướng hiện tại: dùng nội bộ. Kiến trúc phải phân phối thương mại được về sau.
Chính sách (D-007): ưu tiên MIT/BSD/Apache-2.0; không phụ thuộc bắt buộc vào GPL; không dùng thành phần phi thương mại trong bản phân phối.

Loại: **code** = mã nguồn/thư viện · **model** = trọng số · **voice** = giọng mẫu · **data** = dữ liệu (huấn luyện hoặc kiểm thử).
Xác minh: **meta** = metadata gói đã cài · **file** = file LICENSE/COPYING đi kèm · **web** = trang gốc (xem docs/RESEARCH.md) · **—** = chưa xác minh.

## Đã cài (B0)

| Thành phần | Phiên bản | Loại | License | Xác minh | Phân phối thương mại |
|---|---|---|---|---|---|
| numpy | 2.5.5 | code | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | meta | Được |
| scipy | 1.18.1 | code | BSD | meta | Được |
| sounddevice | 0.5.6 | code | MIT | meta | Được |
| PortAudio (DLL đi kèm sounddevice) | V19.7.0-devel | code | MIT | file (README đi kèm) | Được |
| soundfile | 0.14.0 | code | BSD-3-Clause | meta | Được |
| libsndfile (DLL đi kèm soundfile) | — | code | **LGPL-2.1** | file (COPYING) | Được nếu liên kết động (DLL riêng, có thể thay thế) + kèm văn bản license |
| jiwer | 4.0.0 | code | Apache-2.0 | meta | Được (chỉ dùng cho benchmark, không cần đưa vào app) |
| RapidFuzz | 3.14.6 | code | MIT | meta | Được |
| click | 8.5.1 | code | BSD-3-Clause | meta | Được |
| psutil | 7.2.2 | code | BSD-3-Clause | meta | Được |
| cffi | 2.1.1 | code | MIT-0 | meta | Được |
| pycparser | 3.12 | code | BSD-3-Clause | meta | Được |
| typing_extensions | 4.16.0 | code | PSF-2.0 | meta | Được |
| faster-whisper | 1.2.1 | code | MIT | meta + web | Được |
| ctranslate2 | 4.9.1 | code | MIT | meta + web | Được |
| av (PyAV) | 19.0.2 | code | BSD-3-Clause; **bản wheel đóng kèm FFmpeg – license FFmpeg (LGPL/GPL tùy bản build) chưa xác minh** | meta | **Cần kiểm tra trước khi phân phối** (nếu chỉ nhận mảng PCM 16 kHz thì có thể bỏ PyAV) |
| onnxruntime | 1.32.0 | code | MIT | meta | Được |
| tokenizers | 0.23.3 | code | Apache-2.0 | meta (classifier) | Được |
| huggingface_hub / hf-xet | 2.5.0 / 1.8.0 | code | Apache-2.0 | meta | Được (chỉ dùng khi tải model) |
| tqdm | 4.70.1 | code | MPL-2.0 AND MIT | meta | Được (MPL: giữ nguyên file nguồn của tqdm) |
| filelock, PyYAML, packaging, protobuf, flatbuffers, fsspec | — | code | MIT / Apache-2.0 / BSD | meta | Được |
| PySide6-Essentials + shiboken6 | 6.12.1 | code | **LGPL-3.0-only** OR GPL-2.0-only OR GPL-3.0-only | meta | Được theo LGPL-3.0 nếu để Qt dạng DLL thay thế được (đóng gói onedir), kèm văn bản license |
| openpyxl 3.1.5 + et_xmlfile 2.0.0 | — | code | MIT | meta | Được |
| anthropic | 2.16.0 | code | Apache-2.0 | meta | Được |
| pydantic | 2.14.4 | code | MIT | meta | Được |
| pydantic_core | 2.50.5 | code | MIT | meta | Được |
| anyio | 4.16.0 | code | MIT | meta | Được |
| jiter | 0.19.0 | code | MIT | meta | Được |
| sniffio | 1.3.1 | code | MIT OR Apache-2.0 | meta | Được |
| docstring_parser | 0.18.0 | code | MIT | meta | Được |
| certifi | 2026.11.20 | code | MPL-2.0 | meta | Được |
| h11 | 0.16.0 | code | MIT | meta | Được |
| idna | 3.20 | code | BSD-3-Clause | meta | Được |
| annotated-types | 0.8.0 | code | MIT | meta | Được |
| typing-inspection | 0.4.5 | code | MIT | meta | Được |
| pywin32 | 312 | code | PSF (classifier "Python Software Foundation License") | meta | Được |
| pytest (+ pluggy, iniconfig, colorama) | 9.2.0 | code, chỉ để kiểm thử | MIT (BSD cho colorama) | meta | Không đóng gói vào sản phẩm |
| nvidia-cublas-cu12 / nvidia-cudnn-cu12 / nvidia-cuda-nvrtc-cu12 | 12.9.2.10 / 9.28.1.4 / 12.9.86 | code (DLL, đóng sẵn nhị phân) | **LicenseRef-NVIDIA-Proprietary** (không phải MIT/BSD/Apache) | meta; điều khoản tái phân phối (EULA của NVIDIA) **chưa đọc** | **Chưa xác minh** – phải đọc điều khoản tái phân phối cuBLAS/cuDNN trước khi đóng gói. Chỉ cần cho đường GPU; đường CPU không dùng. Dung lượng ~2 GB |

## Dữ liệu của dự án

| Thành phần | Loại | License | Ghi chú |
|---|---|---|---|
| data/testset/sentences.csv | data | Do dự án soạn | Toàn bộ là dữ liệu giả lập; không có dữ liệu cá nhân thật |
| recordings/* | data | Thuộc người đọc | Giọng nói người dùng – chỉ lưu cục bộ, không đưa lên mạng, không phân phối |
| data/lexicon/*.csv | data | Do dự án soạn (MẪU) | Thay bằng danh mục thực tế của đơn vị |

## Ứng viên (chưa cài – từ RESEARCH.md)

| Thành phần | Loại | License | Xác minh | Ghi chú |
|---|---|---|---|---|
| faster-whisper | code | MIT | web | |
| ctranslate2 | code | MIT | web | |
| PhoWhisper tiny / small / medium – **đã tải và tự chuyển sang CTranslate2 int8** (39 / 237 / 739 MB) | model | BSD-3-Clause | web + metadata HF (`license:bsd-3-clause`) cho small, medium; **tiny: chưa đọc riêng** | Bản chuyển đổi là tác phẩm phái sinh: giữ nguyên thông báo bản quyền BSD-3 của VinAI khi phân phối. Dữ liệu huấn luyện 844 giờ: license dữ liệu **chưa xác minh**. Bản gốc `.bin` (pickle) đã xóa sau khi chuyển |
| PhoWhisper-base | model | — | — | Đã chuyển thử rồi **xóa** (kém tiny trên mẫu thử, không có giá trị riêng) |
| Systran/faster-whisper-small (Whisper small bản CT2) – **đã tải ở B1**, 461 MB | model | MIT | metadata Hugging Face (`license:mit`) | Dữ liệu huấn luyện của OpenAI Whisper không công bố đầy đủ |
| Vosk 0.3.45 | code | Apache-2.0 (classifier trên PyPI; trường License ghi UNKNOWN) | meta | **Đã gỡ** sau S4 (không đạt) |
| vosk-model-vn-0.4 | model | Apache-2.0 (bảng model Vosk; README đi kèm chỉ ghi WER) | web | **Đã xóa** sau S4 |
| Qwen3-ASR | model/code | Apache-2.0 | web | Chỉ thử nếu cần |
| vieneu 3.8.5 (venv riêng `.venv_tts`) – **đã cài ở T1** | code | Apache-2.0 | meta + web | Không cài `resemble-perth` nên **không gắn watermark** vào âm thanh (đã đọc mã nguồn `base.py`) |
| VieNeu-TTS v3 Turbo (đường CPU/ONNX fp32) – **đã tải** | model + voice | Apache-2.0 | metadata HF (`license:apache-2.0`) + card HF | 25 giọng mẫu cùng giấy phép. Dữ liệu huấn luyện không công bố; sự đồng ý của người nói là tuyên bố của tác giả |
| OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano (84 MB, vieneu tự tải) – **đã tải** | model | Apache-2.0 | metadata HF | Repo có mã Python kèm theo (`modeling_*.py`) |
| sea-g2p 0.11.0 (chuẩn hóa văn bản + phiên âm của VieNeu) | code | Apache-2.0 (classifier) | meta | |
| gradio 6.32.0, gradio_client | code | Apache-2.0 | meta | `vieneu` bắt buộc cài nhưng giao diện web không dùng; có thể loại khi đóng gói |
| librosa 1.0.1 / numba 0.68.1 / llvmlite 0.50.0 | code | ISC / BSD / BSD-2 AND Apache-2.0 WITH LLVM-exception | meta | Nặng (numba); xem xét loại khi đóng gói |
| kaldi-native-fbank 1.23.3 | code | Apache-2.0 | meta | |
| **soxr 1.2.0** | code | **LGPL-2.1-or-later** | meta | Được nếu liên kết động + kèm văn bản license (giống libsndfile) |
| Piper (piper1-gpl) | code | **GPL-3.0** | web | Chỉ dùng làm tùy chọn, tách rời, không bắt buộc (D-007) |
| Piper vi_VN-vais1000-medium | voice | dữ liệu CC BY 4.0 | web (MODEL_CARD) | Cần ghi công |
| Piper vi_VN-vivos-x_low | voice | dữ liệu CC BY-NC-SA 4.0 | web | **Loại** – phi thương mại |
| Piper vi_VN-25hours_single-low | voice | dữ liệu Unknown | web | **Loại** – không rõ license |
| VIVOS (tập kiểm thử công khai) | data | CC BY-NC-SA 4.0 | — | Chỉ dùng đánh giá nội bộ, không đưa vào sản phẩm |

## Cập nhật 2026-12-05 (dựng máy mới)
- `.venv_tts` nay khóa phiên bản ở `requirements-tts.lock.txt` (gradio 6.33.0, soxr 1.2.0 – LGPL như đã ghi).
- torch, transformers: **chỉ** dùng trong venv tạm để chuyển model (`bench.convert_stt`), không đóng gói vào ứng dụng. License theo trang gốc (BSD-3-Clause, Apache-2.0) – chưa tự xác minh lại.
- PhoWhisper small, tiny: tải lại từ `vinai/` và chuyển CT2 int8 trên máy này.

### OCR (2026-12-05)
| Thành phần | Loại | License | Nguồn đã đọc | Dùng ở đâu |
|---|---|---|---|---|
| Tesseract 5.4 | code | Apache-2.0 | `doc/LICENSE` trong bản cài | `vea/ocr` |
| Dữ liệu `vie` của Tesseract | model | Apache-2.0 theo kho tessdata – **[CXM]**, chưa đọc nguồn của đúng file trên máy | — | `vea/ocr` |
| Pillow 13.0.0 | code | MIT-CMU | metadata | `vea/ocr` |
| opencv-python-headless 5.1.0.95 | code | Apache-2.0 (gói kèm thư viện bên thứ ba, chưa rà) | metadata | `bench.camera_probe` |
| rapidocr 3.10.0 | code | Apache-2.0 | metadata, `licenses/LICENSE` | chỉ `.venv_ocr` (so sánh) |
| Mô hình PP-OCR đi kèm RapidOCR | model | Apache-2.0, bản quyền Baidu/PaddleOCR | `licenses/MODEL_LICENSES.md` (đọc phần đầu) | chỉ so sánh |
| shapely 2.2.0 / pyclipper 1.4.0 / omegaconf | code | BSD-3 / MIT / BSD | metadata | chỉ `.venv_ocr` |
| tqdm / requests / PyYAML / colorlog / six / protobuf / flatbuffers | code | MPL-2.0+MIT / Apache-2.0 / MIT / MIT / MIT / BSD-3 / Apache-2.0 | metadata | chỉ `.venv_ocr` |
| pypdfium2 5.15.2 | code | BSD-3-Clause, Apache-2.0 (kèm license thư viện phụ thuộc) | metadata | `bench.ocr_web` (`.venv_ocr`) |
| Dữ liệu `vie` tessdata_best (12 MB, tùy chọn, không nằm trong Git) | model | Apache-2.0 theo kho tessdata_best – **[CXM]**, chưa đọc | github.com/tesseract-ocr/tessdata_best | thử nghiệm |
| 15 văn bản trên cổng cơ quan nhà nước (không nằm trong Git, chỉ lưu URL và đáp án) | data | **[CXM]** | URL trong `data/testset/ocr_web.json` | chỉ đo nội bộ |

## Dữ liệu: văn bản hành chính công khai (2026-12-05)
- PDF tải từ cổng cơ quan nhà nước, chỉ để đo và gom cụm từ; không đưa vào repo (`testdata/` bị loại).
- Repo chứa: địa chỉ nguồn và đáp án (`data/testset/ocr_web*.json`), cụm 2–3 chữ phổ biến (`data/ocr_rules/cum_tu_hoc.txt`).
- Theo Luật Sở hữu trí tuệ, văn bản hành chính không thuộc đối tượng bảo hộ quyền tác giả [CXM: chưa đọc lại điều luật gốc].

## Cập nhật 2026-12-06 (máy ở nhà)
| Thành phần | Loại | License | Nguồn đã đọc | Dùng ở đâu |
|---|---|---|---|---|
| `vie.traineddata` của tessdata_fast (0,5 MB, SHA-256 `79df64ca…d5bfa1`, đặt ở `.cache/tessdata`, không nằm trong Git) | model | Apache-2.0 | file `LICENSE` của kho github.com/tesseract-ocr/tessdata_fast (đọc phần đầu) | `vea/ocr` qua biến `VEA_TESSDATA` |

Pillow 13.0.0 và opencv-python-headless 5.1.0.95 đã cài vào `.venv`.
