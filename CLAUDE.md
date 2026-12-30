# CLAUDE.md — Voice Excel Assistant

Ứng dụng Windows desktop điều khiển Microsoft Excel bằng giọng nói tiếng Việt (STT + TTS), chạy local, offline.

## Quy tắc làm việc
- Làm theo từng phase (docs/ROADMAP.md). Không triển khai nhiều phase cùng lúc; chờ người dùng duyệt trước khi sang bước tiếp.
- Không viết ứng dụng chính khi kiến trúc phase hiện tại chưa được duyệt.
- Không tải model lớn / cài hàng loạt khi chưa được duyệt từng bước.
- Không tự thêm LLM hay API trả phí.
- Không ghi đè, xóa, thay đổi dữ liệu Excel ngoài yêu cầu; thao tác rủi ro phải có xác nhận hoặc undo.
- Không khẳng định license khi chưa đọc nguồn gốc. Ghi [XM]/[CXM] trong docs/RESEARCH.md.
- Dictation và Command tách bằng thao tác người dùng; không bao giờ diễn giải văn bản đọc chính tả thành lệnh.
- Báo cáo ngắn gọn, dựa trên bằng chứng.

## Môi trường (đã đo 2026-11-22)
- Windows 10 Pro 22H2, i5-8300H 4C/8T (AVX2, không VNNI), RAM 16 GB, GTX 1050 2 GB, Excel 2021 x64.
- **Ổ C: chỉ còn ~7,7 GB** → venv, model, cache đặt trên D:. `HF_HOME=D:\TTS-STT\.cache\huggingface`.
- Dùng Python 3.12 (`py -3.12`), không dùng 3.14 mặc định.

## Lệnh thường dùng
- Python của dự án: `D:\TTS-STT\.venv\Scripts\python.exe` (chạy công cụ bằng `-m bench.<module>` từ thư mục gốc)
- `bench.mic_test list|select|test|stability|meter` – micro
- `bench.record_dataset --session <tên>` – ghi bộ câu (cần console thật, dùng msvcrt)
- `bench.dataset validate|status|check|export|show` – bộ câu và bản ghi
- `bench.lexicon validate|list|lookup` – từ điển văn thư
- `bench.scoring --manifest ... --hyp ...` – WER/CER/thực thể
- Cài thêm gói: đặt `PIP_CACHE_DIR=D:\TTS-STT\.cache\pip` trước khi `pip install`; cập nhật `requirements-bench.lock.txt` và docs/LICENSES.md.

- Phase 2 – Excel: `vea/excel/` (controller, search, journal, textutil, worker, cli); kiểm thử `python -m pytest tests`; thử trên Excel thật `python -m vea.excel.cli ...`

- Phase 3 – giọng nói: `vea/speech/` + `vea/text/`; chạy thử `python -m vea.app_cli --type --excel-test`; kiểm thử `python -m pytest` (pytest.ini đã cấu hình)

- Phase 4 – giao diện: `vea/ui/` (PySide6), chạy `pythonw -m vea.ui`, log `logs/app.log`, cài đặt `settings.json`

- Kho hồ sơ: `vea/archive/` (SQLite FTS5, `data/index.db` chứa nội dung hồ sơ thật – không đưa ra ngoài máy). File trong kho chỉ được đọc.

- OCR: `vea/ocr/` (không import excel/ui/speech/ai), CLI `python -m vea.ocr.cli`; đo `bench.ocr_synth` → `bench.ocr_bench` (bộ lai chạy bằng `.venv_ocr`)

- Rút trường: `vea/rules/` + `data/ocr_rules/*.json`; đo `bench.rules_eval` (`bench.ocr_web --set web|held|moi|thi` dựng ảnh; `bench.build_lexicon` gom cụm từ; cả bốn bộ đã dùng để sửa: đo tiến bộ thật cần tập mới). Dựng PDF phải gọi `init_forms()` + `may_draw_forms=True`, nếu không mất số/ngày ký số

- Chữ viết tay: `vea/rules/handwriting.py` (chỉ cảnh báo + ảnh cắt, không đọc chữ tay; D-033); huấn luyện lại `python -m bench.hand_fit --hand testdata/ocr/tay/hat --write` (ảnh tay chỉ cục bộ). Mỗi trường chỉ dùng giá trị của đúng cột mục lục để sửa dấu (D-032)

- Quét văn bản vào mục lục: `vea/catalog/` (mẫu mục lục, độc lập excel/ui), `vea/scan/` (hồ sơ `data/profiles_local/`, camera, `append_row`), `vea/ui/scan_dialog.py` + `profile_dialog.py`; đo `python -m bench.catalog_learn <thư mục mục lục>` (chỉ in số tổng hợp) và `python -m bench.keystrokes` (số ký tự phải gõ/sửa theo kiểu ảnh xấu; D-037). Quét chỉ ghi ô trống của dòng mới, không lưu ảnh, không Save/Close (D-035). Chạy riêng `python -m vea.ui.scan_only`; bàn giao và cách thử: docs/BAN_GIAO.md

- Mở rộng: `vea/ai/` (Claude API, tắt mặc định; key trong Credential Manager; không gọi API thật khi test), `vea/reports/` (chỉ tạo file mới), `vea/files/` (xem trước, không ghi đè, không xóa hẳn)

## Quy ước Phase 3 (đã gặp lỗi thật)
- Chế độ Dictation KHÔNG BAO GIỜ chạy lệnh; lệnh đổi dữ liệu/khớp mờ phải hỏi bằng lời (D-002, D-018). Mọi thay đổi bộ phân tích lệnh phải giữ `test_ordinary_sentences_are_never_fuzzy_commands`.
- `initial_prompt`/`hotwords` làm hỏng STT: danh mục dài làm small thành 92% WER; prompt lệnh làm tiny sinh chuỗi lặp (0%). Prompt lệnh CHỈ cho PhoWhisper-small.
- Đo bộ phân tích lệnh bằng tập MỚI chưa dùng để viết luật; con số sau khi vá theo chính tập đó không được báo như tổng quát hóa. Ghi cả hai (xem BENCHMARK).
- Gọi sự kiện UI là `ui(kind, **data)`: không đặt tên trường là `kind`. Đừng dùng `python`/`python3` trần trong shell (là lệnh giả của Windows, treo mãi): luôn `.venv\Scripts\python.exe`.
- "Windows fatal exception 0x80010108" trong pytest là faulthandler in ra khi COM giải phóng Excel đã tắt, không phải lỗi (pytest.ini tắt faulthandler).

## Quy ước Excel/COM (đã gặp lỗi thật – xem DECISIONS D-015)
- Không ghi `datetime` qua `.Value` (lệch múi giờ) → dùng serial qua `Value2`. Không dùng tham số tên với `Workbooks.Open`; không gọi `Address(False, False)`.
- Ghi Excel luôn qua `ExcelController.write_cell` (kiểu tường minh, xác nhận ghi đè, Journal). Không bao giờ gọi Save/Close trên file của người dùng.
- Bài test tích hợp chỉ dùng phiên bản Excel riêng (`DispatchEx`), dữ liệu giả; không tự dừng tiến trình Excel nào: thoát bằng `Quit()` của chính phiên bản đó.
- `GetActiveObject` không thấy Excel chưa được kích hoạt: dùng `find_running_excel()`.

## Quy ước
- Ghi âm: WASAPI, ghi ở tần số gốc → 16 kHz mono PCM16. WDM-KS không dùng được trên máy này.
- `recordings/` chứa giọng người dùng: không đưa lên mạng, không xóa khi chưa hỏi.
- Mọi thư viện/model mới phải ghi vào docs/LICENSES.md (tách code/model/giọng/dữ liệu).

## Tài liệu
- docs/LICENSES.md — sổ đăng ký license
- docs/RESEARCH.md — khảo sát model, license
- docs/BENCHMARK.md — kế hoạch và kết quả đo
- docs/TECH_STACK.md — công nghệ (đề xuất/đã chốt)
- docs/ARCHITECTURE.md — kiến trúc
- docs/DECISIONS.md — quyết định kiến trúc
- docs/ROADMAP.md — tiến độ

Cập nhật tài liệu tương ứng sau mỗi bước.

## Quy ước sau rà soát (D-024)
- Sửa ITN: chạy thêm trên câu thường chứa từ trùng số (tư, linh, lẻ, năm) VÀ lệnh dùng số 4 ("đến dòng tư"). Một bản vá từng làm hỏng lệnh mà test cũ không thấy.
- Xác nhận bằng lời không bao giờ so bỏ dấu cho "đồng ý".
- Sau khi sửa luồng lệnh: chạy `python -m bench.flows_text docs/kiem_thu_bang_chu.md` (mọi luồng bằng câu gõ, Excel riêng, dữ liệu giả).
- Sửa bộ phân tích lệnh: `python -m bench.cmd_text_eval` (DEV/TEST câu gõ). TEST của 2026-12-04 đã dùng hết – đo tiến bộ thật cần tập mới.
- GPMB (`vea/text/gpmb.py`, `vea/speech/gpmb_actions.py`, D-025): chỉ thay phần giá trị của MỘT dòng trong ô, giữ cách viết; kiểm lại bằng vòng đọc–sửa–đọc trên ô thật (chỉ đọc file) trước khi đổi bộ đọc.
- Script Python viết qua heredoc của Bash trên máy này làm mất dấu gạch ngược (chuỗi xuống dòng thành ký tự thật, `\\` thành `\`) → dòng có dấu gạch ngược thì sửa bằng công cụ Edit.
