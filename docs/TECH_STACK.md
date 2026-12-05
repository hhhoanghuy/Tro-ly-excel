# TECH STACK

Trạng thái: **đề xuất tạm thời**, chờ kết quả benchmark (docs/BENCHMARK.md). Mục nào chưa chốt ghi "Ứng viên".

| Lớp | Lựa chọn | Trạng thái | Lý do |
|---|---|---|---|
| Ngôn ngữ | Python **3.12.10** (venv `D:\TTS-STT\.venv`) | Đã chốt | 3.14 quá mới với một số thư viện ML |
| Ghi âm (benchmark) | sounddevice 0.5.6 (PortAudio, WASAPI) + soundfile 0.14.0 + scipy 1.18.1 (resample) | Đang dùng ở B0 | MIT / BSD; libsndfile LGPL-2.1 liên kết động |
| Chấm điểm | jiwer 4.0.0 | Đang dùng ở B0 | Apache-2.0; chỉ cho benchmark |
| STT runtime | faster-whisper 1.2.1 + ctranslate2 4.9.1 | Đang dùng (B1–B5) | MIT; có wheel Windows; GPU qua cuBLAS 12 + cuDNN 9 cài bằng pip |
| STT model (Dictation) | **PhoWhisper-small int8 trên GPU** (đề xuất, chờ 120 câu); tiny int8 CPU làm dự phòng; medium tùy chọn | Đề xuất (D-011) | BSD-3; WER ~7% trên 4 câu, ~1,1 s |
| STT model (Command) | Dùng chung model Dictation + bộ phân tích luật (D-003). Vosk **loại** cho chính tả | Đề xuất | Vosk WER 98,5% (S4) |
| TTS chính | VieNeu-TTS v3 Turbo 3.8.5, CPU fp32 (ONNX), venv riêng `.venv_tts` | Đề xuất (D-012), chờ nghe mẫu | Apache-2.0; 25 giọng, nhiều giọng Bắc; âm thanh đầu ~0,8 s, RTF ~1,35, RAM 1,3 GB |
| TTS dự phòng | Piper + giọng vi_VN-vais1000-medium (CC BY 4.0) | Chưa thử; ưu tiên thấp | GPL-3.0 (D-007: không phụ thuộc bắt buộc) |
| Excel | **COM qua pywin32 312** trực tiếp (D-015); không dùng xlwings | Đã chốt, đang dùng (Phase 2) | PSF; Excel 2021 x64; kiểm thử 53 bài; cạm bẫy đã ghi ở DECISIONS D-015 |
| Tìm kiếm trên bảng | rapidfuzz (MIT) + chuẩn hóa tiếng Việt riêng | Đang dùng (Phase 2) | Chạy trong Python trên bản chụp `UsedRange` |
| Ghi âm | sounddevice | Quyết định ở Phase 3 | |
| UI | **PySide6-Essentials 6.12.1** (`vea/ui/`), cài đặt lưu `settings.json` | Đang dùng (Phase 4) | LGPL-3.0 |
| Đóng gói | PyInstaller (onedir) | Quyết định ở Phase 5 | |

Không dùng: LLM, API trả phí, dịch vụ online (theo nguyên tắc dự án).

Biến môi trường bắt buộc: `HF_HOME=D:\TTS-STT\.cache\huggingface` (ổ C: chỉ còn ~7,7 GB).
