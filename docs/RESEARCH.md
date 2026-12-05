# RESEARCH — Khảo sát model STT/TTS tiếng Việt

Cập nhật: 2026-11-22 (Phase 1). Nguồn: trang GitHub/Hugging Face/PyPI gốc, đọc trực tiếp ngày 2026-11-22.
Quy ước: **[XM]** = đã xác minh từ nguồn gốc; **[CXM]** = chưa xác minh, không được dùng làm căn cứ quyết định.

## 1. Môi trường thực tế (đã đo trên máy)

| Hạng mục | Brief ghi | Thực tế đo được | Hệ quả |
|---|---|---|---|
| OS | Windows 11 Pro | **Windows 10 Pro 22H2 (build 19045)** | Win10 đã hết hỗ trợ (10/2025); kiểm thử trên Win10, nhưng cần chạy được trên Win11 |
| CPU | i5-12400F | **i5-8300H (laptop, 4 nhân/8 luồng)**, có AVX2, **không có AVX-512/VNNI** | CPU yếu hơn máy benchmark của các tác giả model khoảng 1,5–2 lần; không dùng được int8 của VieNeu |
| RAM | chưa rõ | **15,9 GB**, trống ~6,2 GB khi đang mở VS Code + Chrome | STT + TTS + app nên dùng tối đa ~3 GB |
| GPU | GTX 1060 3GB | **GTX 1050 2 GB** (Pascal, CC 6.1), driver 551.76 | VRAM không đủ cho model medium trở lên; mặc định chạy CPU, GPU để thử nghiệm sau |
| Ổ C: | — | **còn 7,7 GB** | Không được để model/cache/venv trên C:. Dùng ổ D: (còn 53,9 GB) |
| Python | — | `python` → 3.14.3 (mặc định); có **3.12.10** qua `py -3.12` | Dùng 3.12 cho venv dự án (hệ sinh thái ML ổn định hơn) |
| Công cụ | — | git, ffmpeg 8.1.1, pip. **Không có** uv, conda, CUDA toolkit | Đủ cho Phase 1 |
| Excel | — | **Office ProPlus 2021 x64** (16.0.20326), COM `Excel.Application` đã đăng ký | COM automation dùng được |
| Micro | — | Realtek Microphone Array + nhiều thiết bị ảo Voicemeeter | App phải cho chọn thiết bị ghi âm, không dùng thiết bị mặc định mù quáng |
| Giọng Windows | — | Chỉ có giọng tiếng Anh (David, Zira, Mark) | Chưa có giọng TTS tiếng Việt sẵn của Windows |

## 2. Speech-to-Text

| Tiêu chí | PhoWhisper | faster-whisper | OpenAI Whisper | Qwen3-ASR | Vosk |
|---|---|---|---|---|---|
| Bản chất | Model: Whisper fine-tune 844 giờ tiếng Việt (VinAI) | **Runtime** (CTranslate2), chạy weight Whisper | Model + runtime PyTorch | Model LLM-based (Alibaba) | Toolkit Kaldi + model |
| License | **BSD-3-Clause** [XM] (file LICENSE GitHub + card HF small/medium) | **MIT** [XM] | MIT [CXM, phổ biến] | **Apache-2.0** [XM] (GitHub + card HF) | **Apache-2.0** [XM] (bảng model Vosk) |
| Phiên bản | tiny 39M, base 74M, **small 244M, medium 769M**, large 1.55B [XM] | 1.2.1 (31/10/2025) [XM]; ctranslate2 4.9.0 (10/11/2026) có wheel Windows cp312/cp314 [XM] | — | 0.6B (thực tế 0.9B tham số, BF16 ≈ 1,8 GB) [XM], 1.7B | small-vn-0.4 (~32 MB), vn-0.4 (~78 MB) [XM] |
| Tiếng Việt | Chuyên tiếng Việt, đa vùng miền [XM] | Phụ thuộc model nạp vào | Đa ngôn ngữ | Có hỗ trợ vi; **không có WER riêng tiếng Việt** chính thức [XM] | WER 15,7 trên VIVOS [XM] |
| Chạy CPU/Windows | Định dạng HF transformers; cần **chuyển sang CTranslate2** để chạy bằng faster-whisper (chưa có bản chuyển chính thức) | CPU int8 tốt; GPU cần CUDA 12 + cuDNN 9 [XM] | Chậm trên CPU | Ví dụ chính thức dùng `cuda:0`, vLLM/CUDA; **không nêu đường chạy CPU/Windows** [XM] | Rất nhẹ, streaming, chạy CPU tốt |
| Offline | Có (sau khi tải weight) | Có | Có | Có | Có |
| Đánh giá sơ bộ | **Ứng viên chính cho Dictation** | **Runtime được chọn để benchmark** | Bỏ qua: cùng weight với faster-whisper nhưng chậm hơn | Rủi ro cao trên máy này: nặng, thiên GPU | **Ứng viên cho Command** (hỗ trợ giới hạn từ vựng/grammar) và fallback siêu nhẹ |

Ghi chú:
- PhoWhisper: GitHub và card HF đều ghi BSD-3-Clause; kết quả tìm kiếm ban đầu có nguồn ghi Apache-2.0 — đã đối chiếu file LICENSE gốc: **BSD-3-Clause**. Tác giả đề nghị trích dẫn paper (không phải điều khoản license).
- OpenAI Whisper không benchmark riêng: faster-whisper cho kết quả tương đương với cùng weight, tốn ít RAM và nhanh hơn trên CPU (theo README faster-whisper, chưa đo trên máy này).
- Qwen3-ASR: số liệu Fleurs/MLC-SLM là trung bình nhiều ngôn ngữ có chứa tiếng Việt, không phải WER tiếng Việt. Có bản GGUF/int4 cộng đồng [CXM].

## 3. Text-to-Speech

| Tiêu chí | VieNeu-TTS v3 Turbo | Piper (piper1-gpl) | Giọng Windows (SAPI/OneCore) |
|---|---|---|---|
| License code | **Apache-2.0** [XM] | **GPL-3.0** [XM] (từ v1.3.0); repo cũ rhasspy/piper (MIT) **đã archive 06/10/2025** [XM] | Thuộc Windows |
| License weight/giọng | Apache-2.0 cho weight, ONNX, giọng preset; FAQ cho phép dùng thương mại [XM]. Dữ liệu huấn luyện không công bố; việc người nói đồng ý là tuyên bố của tác giả | Từng giọng khác nhau [XM]: `vais1000-medium` **CC BY 4.0**; `vivos-x_low` **CC BY-NC-SA 4.0 (phi thương mại)**; `25hours_single-low` **Unknown** | — |
| Kích thước | 0.1B tham số, 48 kHz [XM]; dung lượng file chưa rõ | vais1000-medium ~63 MB, 22,05 kHz [XM] | 0 |
| CPU | ONNX Runtime, không cần PyTorch [XM]. RTF fp32 0,55–0,62 trên i5-12400 6 nhân [XM]. **int8 cần VNNI → máy này không có** (có thể ra tiếng méo) [XM] | Nhẹ, nhanh (chưa đo) | Rất nhẹ |
| Giọng miền Bắc | 13 giọng Bắc (card HF, SDK 3.7.1) [XM]; danh sách trong README khác card → dùng `list_preset_voices()` thực tế | 1 giọng dùng được về license (vais1000) | **Chưa có giọng tiếng Việt cài sẵn** |
| Windows | Có hỗ trợ (benchmark tác giả trên Win11) [XM] | Có wheel Windows (v1.5.0 sửa build Windows) [XM] | Có |
| Rủi ro | Dự án một tác giả; **v4 đóng nguồn**, chỉ có qua API — v3 Turbo có thể ngừng phát triển | GPL-3.0: nếu đóng gói chung vào app phân phối thì app chịu nghĩa vụ GPL | Cần cài gói ngôn ngữ tiếng Việt; chất lượng chưa kiểm tra |
| Đánh giá sơ bộ | **Ứng viên chính** | **Fallback nhẹ** (chỉ dùng giọng vais1000) | Tùy chọn kiểm tra thêm nếu cài được giọng tiếng Việt |

Ước tính (chưa đo): CPU i5-8300H yếu hơn i5-12400 khoảng 1,5–2 lần → RTF fp32 của VieNeu có thể ~0,9–1,2. Cần **phát theo câu/streaming** để giảm độ trễ đọc. Phải đo thực tế trước khi chốt.

Các model TTS khác (F5-TTS tiếng Việt, viXTTS, MMS-TTS vie…): **chưa xác minh license** trong phiên này; nhiều khả năng là phi thương mại. Không đưa vào benchmark vòng 1.

## 4. Excel & Desktop (license)

| Thư viện | License | Trạng thái |
|---|---|---|
| xlwings (bản mở nguồn) | BSD-3-Clause [XM]; gói con `xlwings.pro` là PolyForm Noncommercial / license trả phí [XM] | Chỉ dùng phần mở nguồn |
| pywin32 | PSF [CXM] | Xác minh khi cài (Phase 2) |
| openpyxl | MIT [CXM] — đã cài sẵn 3.1.5 trên Python 3.12 | Chỉ cho xử lý file offline |
| PySide6 | LGPLv3/thương mại [CXM chi tiết] | Xác minh ở Phase 4; nếu dùng LGPL thì đóng gói dạng thư mục (onedir), không sửa Qt |
| PyInstaller | GPL-2.0 + bootloader exception, cho phép đóng gói sản phẩm thương mại [XM] | Phase 5 |
| sounddevice | MIT [CXM] | Xác minh khi cài |

## Nguồn
- https://github.com/VinAIResearch/PhoWhisper · https://huggingface.co/vinai/PhoWhisper-small · https://huggingface.co/vinai/PhoWhisper-medium
- https://pypi.org/project/faster-whisper/ · https://pypi.org/project/ctranslate2/
- https://github.com/QwenLM/Qwen3-ASR · https://huggingface.co/Qwen/Qwen3-ASR-0.6B
- https://alphacephei.com/vosk/models
- https://github.com/pnnbao97/VieNeu-TTS · https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo
- https://github.com/rhasspy/piper · https://github.com/OHF-Voice/piper1-gpl · https://huggingface.co/rhasspy/piper-voices/tree/main/vi/vi_VN
- https://docs.xlwings.org/en/latest/license.html · https://pyinstaller.org/en/stable/license.html
