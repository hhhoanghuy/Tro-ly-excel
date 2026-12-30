# ROADMAP

| Phase | Mục tiêu | Trạng thái |
|---|---|---|
| 1. Research & Benchmark | Chọn STT/TTS dựa trên đo thực tế | **Đã đóng 2026-11-29** (người dùng duyệt). Tồn đọng: số liệu giọng thật (mới 4 câu), license cuBLAS/cuDNN, ITN (D-013), nghe giọng TTS |
| 2. Excel Integration | Kết nối, đọc/ghi/tìm/điều hướng, undo | **Đang làm (bắt đầu 2026-11-29)** |
| 3. Speech Engine | Push-to-talk, STT, TTS, Command Processor | **Đang làm (bắt đầu 2026-11-29)** – lõi xong, rà soát D-024; **độ chính xác lệnh chưa đạt 95%**, chưa thử micro/loa/bàn phím thật |
| 4. Desktop UI | Micro nổi, trạng thái, cài đặt | **Bản đầu đã chạy (2026-12-02)**: `vea/ui/` + lối tắt Desktop. Bản vẽ giao diện mới (6 màn, `docs/giao_dien_ban_ve.html`) **chờ người dùng duyệt**; giữ bước bản nháp đến khi thử xong |
| Mở rộng | Kho hồ sơ nhiều cấp, tìm kiếm, báo cáo, thao tác file, AI (tùy chọn) | **Đã cài (2026-12-02)**: `vea/archive`, `vea/reports`, `vea/files`, `vea/ai`; chưa chạy thao tác file trên kho thật, AI chưa gọi API thật (chưa có key) |
| 5. Testing & Deployment | Kiểm thử, đóng gói | Chưa bắt đầu |

## Phase 1 – chi tiết

- [x] 1.1 Kiểm tra môi trường máy
- [x] 1.2 Khảo sát model, xác minh repo/license/khả năng offline (docs/RESEARCH.md)
- [x] 1.3 So sánh tài nguyên
- [x] 1.4 Kế hoạch benchmark (docs/BENCHMARK.md)
- [x] 1.5 Duyệt kế hoạch + mục tiêu nghiệm thu (2026-11-22)
- [x] 1.6 B0: venv, công cụ micro/ghi âm/quản lý bản ghi/chấm điểm, bộ 120 câu, từ điển CSV
- [ ] 1.6b Người dùng ghi âm phiên `spk01_quiet` (120 câu) và một phần `spk01_noisy`
- [x] 1.7 B1 – faster-whisper + Whisper small (đã duyệt 2026-11-29; kết quả sơ bộ trên 4 câu: không đạt độ trễ/WER, xem BENCHMARK.md)
- [x] 1.7b (xong ở Phase 3: trả lời bằng giọng cho lệnh hỏi/tìm kiếm) Cần thiết kế sau (Phase 2–3): trợ lý trả lời nhanh bằng giọng nói cho lệnh hỏi/tìm kiếm (không phải đọc lại câu vừa nói)
- [x] 1.8a B2 PhoWhisper tiny/small/medium chuyển CT2 int8 + đo (CPU) – xong 2026-11-29
- [x] 1.8b S5 GPU GTX 1050 – xong: small int8 ~1,1 s. S4 Vosk – xong, loại (WER 98,5%). Đã dọn: venv chuyển đổi, bản gốc PyTorch, vosk, model base, cache pip/npm trên C:
- [ ] 1.8c Chạy lại S2/S5 trên đủ 120 câu (cần người dùng ghi xong) – bước quyết định cuối cùng cho STT
- [x] 1.8d T1 VieNeu-TTS v3 Turbo CPU (đã duyệt 2026-11-29): đo xong, mẫu WAV chờ người dùng nghe
- [x] 1.8d2 Phiên tổng hợp `synth_quoctuan` (120 câu, giọng TTS Quốc Tuấn) để thử quy trình khi người dùng remote chưa có micro; chỉ mang tính tham khảo
- [x] 1.8d3 Phiên 120 câu giọng Quốc Tuấn (theo chỉ đạo người dùng) làm bộ kiểm thử STT chính: đã đo small/tiny/medium; `hotwords` danh mục dài bị loại; đối chiếu mờ họ tên cho kết quả tốt (D-014, chưa kiểm chứng trên bảng thật)
- [x] 1.8d4 Thiết kế ITN (D-013) – làm ở Phase 3 (3.1)
- [x] 1.8e Đo STT+TTS chạy cùng lúc (2026-12-03, giọng máy): thả phím → có tiếng trung vị 1,38 s (tối đa 1,61 s); RAM 1,67 GB; VRAM +360 MB – xem BENCHMARK
- [x] GPMB (2026-12-04, D-025): thêm hộ, điền/sửa từng mục bằng lời, đọc tóm tắt, mục còn thiếu, báo cáo; chưa thử bằng giọng trên file thật
- [x] Câu lệnh tự nhiên (2026-12-04, D-026): bỏ từ đệm, câu hỏi; TEST held-out 73,3% → 76,7% (câu gõ)
- [ ] 1.9 Chốt model, cập nhật TECH_STACK.md và DECISIONS.md

## Phase 2 – chi tiết (bắt đầu 2026-11-29)

- [x] 2.1 Thiết kế (D-015) và lớp Excel `vea/excel/` (đọc, ghi, tìm, điều hướng, lọc, hoàn tác, nhiều workbook, luồng COM riêng)
- [x] 2.2 Bộ kiểm thử: 25 bài thuần Python + 28 bài tích hợp trên Excel thật (phiên bản riêng, ẩn, dữ liệu giả) – 53 qua
- [x] 2.3 Gắn vào Excel đang chạy: đường ROT + đường cửa sổ (đã kiểm chứng đường cửa sổ trên Excel thật)
- [ ] 2.4 Kiểm thử end-to-end `tests/test_excel_attach.py` (mở Excel thật + công cụ CLI) – **chưa chạy được**: Excel chẩn đoán còn hộp thoại chờ người dùng
- [ ] 2.5 Người dùng thử CLI trên file Excel thật của mình (bảng thật, tiêu đề thật, bộ lọc/ô gộp thật)
- [ ] 2.6 Nghiệm thu Phase 2: tiêu chí ở BENCHMARK/ROADMAP – đọc/ghi/tìm/điều hướng đúng trên bảng thật; không mất dữ liệu; hoàn tác đúng

## Phase 3 – chi tiết (bắt đầu 2026-11-29)

- [x] 3.1 ITN (`vea/text/`), từ điển văn thư nạp từ CSV – 43 bài + đo trên bộ mẫu
- [x] 3.2 Bộ phân tích lệnh (`vea/speech/commands.py`) + so khớp mờ có chính sách xác nhận (D-018) – ~150 bài
- [x] 3.3 Ghi âm giữ-để-nói, phím Ctrl/Shift phải, hủy khi bấm thêm phím (`audio.py`, D-016) – 7 bài
- [x] 3.4 STT (`stt.py`): small GPU → tiny CPU; cổng im lặng; chặn chuỗi lặp; gợi ý lệnh chỉ cho small
- [x] 3.5 TTS tiến trình riêng + bộ đệm phát + dừng/tạm dừng/tiếp tục (`tts.py`, `tts_server.py`, D-017) – 8 bài + đo thật
- [x] 3.6 Điều phối (`assistant.py`): Dictation/Command tách bằng phím, trả lời bằng giọng, xác nhận bằng lời – 21 bài trên Excel thật
- [x] 3.7 Đầu-cuối bằng âm thanh (giọng máy → STT thật → Excel thật) – 5 bài; chương trình dòng lệnh `python -m vea.app_cli`
- [ ] 3.8 **Thử trên phần cứng thật** (người dùng): micro, phím, loa; cảm nhận độ trễ đọc; báo lỗi
- [ ] 3.9 **Độ chính xác lệnh ≥ 95% với giọng người thật** (bộ lệnh chuẩn) – chưa đạt, xem D-018
- [x] 3.11 Rà soát toàn bộ (D-024): sửa lỗi chuyển số, xác nhận, hoàn tác, kho, file, phím kẹt; kiểm tra Data Validation khi ghi; lưu cài đặt khi đóng không ghi đè – 461 bài qua
- [x] 3.12 Chạy mọi luồng bằng câu gõ: 88/88 bước (`bench/flows_text.py`) – không thay được thử bằng giọng thật (3.8)
- [ ] 3.10 Đối chiếu mờ họ tên với bảng Excel (D-014) trong luồng tìm kiếm; thử VieNeu Nano cho câu trả lời nhanh (D-017)

Tiêu chí nghiệm thu Phase 1: có số đo thực tế trên máy này cho S1–S4, T1; chọn được cấu hình đạt mục tiêu ở BENCHMARK.md mục 3, hoặc có phân tích nguyên nhân và phương án thay thế được duyệt.

## Camera + OCR + nhập liệu giọng nói (từ 2026-12-05)
Giai đoạn 0 – ổn định nền: **đạt tạm** (người dùng báo âm thanh ổn 2026-12-05).
- [x] Sửa `.gitignore`, viết lại `vea/reports/` (D-027); dựng môi trường, model, `requirements-tts.lock.txt`; 497 test đạt, 2 bỏ qua
- [x] Thử micro, tai nghe, phím giữ-để-nói với giọng người thật: người dùng báo tạm ổn; ghi thẳng vào ô (auto_write) đã bật trên máy này. Chưa đo độ chính xác (3.9 vẫn mở)
- [ ] `test_excel_attach`: bài gắn đạt 1 lần trên Excel 2019 32-bit, lần chạy lại không gắn được (Excel ở màn hình bắt đầu); phần hoàn tác chưa kiểm

Giai đoạn 1 – OCR độc lập và so sánh: **đang làm**.
- [x] `vea/ocr/` (kiểu dữ liệu, 3 bộ đọc, ảnh có hộp đánh số, CLI), `tests/test_ocr.py`
- [x] Ảnh giả + đo sơ bộ (`bench.ocr_synth`, `bench.ocr_bench`) – BENCHMARK, D-028
- [ ] 15 văn bản công khai trên mạng (người dùng giao tự thu thập): đã có bộ đo (`bench.ocr_web`), số tạm trong BENCHMARK; còn đo lại, thử `tessdata_best`
- [ ] **Ảnh chụp bằng camera thật** → đo lại, chốt bộ đọc
- [x] Mẫu mục lục thật đã xem (8 cột; "Loại" = cột Ghi chú) – file không đưa vào repo
- [ ] Camera iPhone: `bench.camera_probe` đã có; máy hiện chỉ thấy camera ảo (PRISM, OBS)
- [ ] (tùy kết quả ảnh thật) thử VietOCR cho lỗi dấu – cần torch, chờ duyệt

Giai đoạn 2 – bộ quy tắc: **đã cài (2026-12-05), chờ người dùng thử bằng camera**.
- [x] `vea/rules/` + `data/ocr_rules/muc_luc.json`, CLI, `tests/test_rules.py`, đo trên bộ phát triển và bộ giữ lại
- [x] `bench.camera_extract`: thử trực tiếp 3 khung, không ghi Excel
- [ ] Người dùng thử với văn bản thật qua camera
- [x] (2026-12-29, D-032) Văn phong theo mục lục, sửa dấu theo từng cột, đọc lại số ký hiệu 3 cỡ phóng
- [x] Chữ viết tay (bước C, D-033): cảnh báo + ảnh cắt, đã đo
- [x] Ollama (bước D): quyết định không thử (D-034), chưa có số đo; mở lại khi có ảnh chữ tay thật
- [ ] Giới hạn còn lại: sai dấu ở trích yếu; văn bản không có quốc hiệu (hợp đồng, biên bản kiểu khác, hóa đơn) chưa có quy tắc
Các giai đoạn 3–7: chưa bắt đầu.
- [x] Hồ sơ làm việc (D-035): `vea/catalog` (mẫu mục lục, học từ .xlsx, điền/soát dòng), `vea/scan` (hồ sơ, camera, ghi dòng), cửa sổ Quét văn bản + hộp cấu hình; 600 test đạt. Chờ người dùng thử bằng camera thật.
- [x] Dạy bằng ví dụ: kéo khung chọn vùng trong hộp cấu hình (`vea/scan/teach.py`).
- [ ] Đo hợp đồng/biên bản/giấy ủy quyền/hóa đơn: KHÔNG làm được bằng dữ liệu công khai (2026-12-29). Tìm trên web chỉ ra mẫu để trống (số, ngày chưa điền) hoặc file Google Docs/Word, gần như không có bản đã ký, đã điền. Không dùng mẫu trống để báo số đo. Cần vài văn bản thật của người dùng (đã che thông tin nhạy cảm) hoặc bỏ qua; đến lúc đó các trường loai_van_ban/dia_danh/kinh_gui vẫn ghi “chưa đo”.
- [x] (2026-12-30, D-037) Phóng ảnh theo cỡ chữ (đã áp dụng); nắn ảnh nghiêng (đã đo, chưa áp dụng); tessdata_best (đã đo, không dùng); công cụ `bench.keystrokes`
- [ ] Đo ảnh camera thật (cần ảnh thật của người dùng): để chỉnh ngưỡng 23 px và quyết định nắn ảnh nghiêng.
