# Bàn giao: Quét văn bản bằng camera → dòng mục lục (cập nhật 2026-12-29)

Dành cho người merge và thử lại trên máy khác. Nhánh: `ocr-phase1` (chưa gộp vào `main`).
Trạng thái: toàn bộ test đạt (607 đạt, 2 bỏ qua). **Chưa thử bằng camera iPhone thật** trên luồng mới; mọi số đo dưới đây là ảnh dựng từ PDF công khai.

## 1. Việc đã làm kể từ bản bàn giao trước (`7bf2fd9`)

| Commit | Nội dung |
|---|---|
| `9f7c6cc` | `vea/catalog`: mẫu mục lục học từ Excel; điền và soát dòng (G1, G2) |
| `88f318c` | Thư viện trường `data/ocr_rules/thu_vien_truong.json`; trường tự thêm, vùng khoanh, văn bản không quốc hiệu (G3) |
| `9375b84` | `vea/scan`: hồ sơ, camera, ghi dòng, phím tắt, dạy vùng bằng ví dụ (G5, G6) |
| `9bde85d` | Giao diện: cửa sổ Quét văn bản + hộp cấu hình hồ sơ |
| `d52d83b`… | Tài liệu (kế hoạch `docs/KE_HOACH_CAU_HINH.md`, D-035) |
| (đợt này) | Sửa lỗi sửa dấu "phường"→"phượng", cách viết tên cơ quan khớp mục lục thật, lối chạy riêng `scan_only`, tài liệu này |

## 2. Cách chạy

**Chỉ thử quét (không cần mô hình giọng nói):**
```
.\.venv\Scripts\python.exe -m vea.ui.scan_only
```
**Cả ứng dụng giọng nói** (cần đủ bước 1–3 của README "Dựng trên máy mới"): `.\.venv\Scripts\pythonw.exe -m vea.ui`, rồi bấm "Quét văn bản bằng camera…".

Chuẩn bị trên máy mới:
1. `git fetch`, `git checkout ocr-phase1` (hoặc merge vào nhánh bạn dùng). Tạo `.venv` và cài `requirements-bench.lock.txt` (README).
2. Cài **Tesseract 5** và chọn thêm ngôn ngữ **Vietnamese**. Nếu cài ngoài `C:\Program Files\Tesseract-OCR`, đặt biến `VEA_TESSERACT` trỏ tới `tesseract.exe`.
3. Iriun Webcam trên iPhone và máy tính, cùng wifi.
4. Mở Excel với **một bản sao** mục lục để thử (ứng dụng ghi dòng mới vào sheet đang chọn).

## 3. Danh sách kiểm tra khi thử (theo thứ tự)

1. Bấm **Thử camera**. Nó in độ sáng từng camera 0–3; camera ghi "CÓ HÌNH" là camera cần dùng. Nếu không phải số 0: Cấu hình → "Camera số". Ghi nhận: tất cả camera ảo trên máy này đều trả khung đen khi iPhone chưa nối (độ sáng 1–8/255); ứng dụng từ chối quét ảnh đen và báo lý do.
2. Bấm **Cấu hình…** → "Học từ mục lục .xlsx…" chọn một mục lục mẫu (chỉ được đọc). Xem bảng cột, chỉnh nếu cần, bấm Lưu hồ sơ.
3. Đặt văn bản trước camera, bấm **Lưu tạm** hoặc phím **Pause** (chỉ hoạt động khi cửa sổ Quét đang mở). Một dòng mới xuất hiện dưới dữ liệu. Ô có ⚠ cần soát.
4. **Hoàn tác dòng vừa thêm**: dòng biến mất hoàn toàn trong một lần. Kiểm tra dòng cũ không bị đổi.
5. **Soát lỗi cả bảng**: danh sách chỉ báo, không sửa; số dòng khớp dòng thật trong Excel.
6. Thử **trường tự thêm** theo nhãn ("Người ký") và theo vùng (kéo khung trên ảnh mẫu).
7. Thử khi sheet bị khóa hoặc có ô lọt vào dòng đích: phải báo lỗi, không ghi nửa chừng.

Ghi lại cho từng văn bản: ô nào sai, ô sai có ⚠ hay không (mục tiêu: **không có ô sai mà thiếu ⚠**), và số giây mỗi lần quét. Số đo hiện có: 1,6–2,8 giây mỗi lần với 2 khung.

## 4. Số đo hiện có (ảnh dựng từ PDF công khai, chưa phải camera)

Toàn luồng (OCR thật, Excel riêng), 22 văn bản chưa dùng để viết quy tắc, đúng / trống / sai:

| Trường | Đúng | Trống | Sai |
|---|---:|---:|---:|
| Số ký hiệu | 15 | 7 | 0 |
| Ngày | 10 | 9 | 3 |
| Tác giả | 20 | 0 | 2 |
| Trích yếu | 14 | 1 | 7 |

- **Không có ô sai nào thiếu ⚠** trong lần đo này. Điều này không bảo đảm trên ảnh camera thật.
- Tác giả tăng từ 17 lên 20 nhờ sửa **mặc định** (viết đủ "Ủy ban nhân dân…", hoa chữ đầu câu, "Ủy" thay vì "Uỷ") theo mục lục thật. Đó là sửa cách viết, không phải nhận dạng tốt hơn.
- Trên mục lục thật (22 file, chỉ số tổng hợp): 161 dòng viết "Ủy ban nhân dân huyện…", chỉ 10 dòng viết "UBND". 70% hồ sơ **không có số ký hiệu**.
- Phát lại 965 dòng thật (không OCR): 13,1% ký tự điền sẵn đúng, **20,6% số ô tự điền bị sai**. Mọi ô tự điền đều hiển thị để soát.

## 5. Lỗi đã sửa đợt này (D-036)
- **"phường" bị đổi thành "phượng"** khi viết đủ "Ủy ban nhân dân phường X". Nguyên nhân: danh sách cụm từ có địa danh "Đan Phượng"; cặp không dấu "dan phuong" trùng "nhân **dân phường**". Bộ sửa dấu đổi chữ thứ hai dù chữ thứ nhất đã được xác nhận đúng. Giờ một cụm **đòi đổi chữ đã được xác nhận đúng thì bị bỏ cả cụm**. Một cách sửa rộng hơn (bỏ mọi cụm chồng lên chữ đã khóa) làm tác giả đúng giảm từ 66 xuống 21 trên bộ `web`, nên đã bỏ. Số đếm trên 4 bộ ảnh (web, held, moi, thi) không đổi sau khi sửa.
- **Tên cơ quan mặc định** nay là "Ủy ban nhân dân huyện X" (trước là "UBND"); chuẩn hóa "Uỷ"→"Ủy", đưa dấu rời (NFD) của OCR về NFC.
- **Camera trả khung đen** không còn bị quét ra kết quả trống: báo rõ lý do.

## 5b. Thay đổi 2026-12-30 (D-037)
- **Chữ nhỏ được đọc lại phóng 2×:** nếu dòng chữ cao dưới 23 px thì máy đọc lại ở 2× (chỉ tốn thêm 1–2 giây khi gặp). Bật mặc định cho luồng quét; tắt bằng tùy chọn hồ sơ `small_text` = 0 trong file hồ sơ `data/profiles_local/*.json`. Ảnh nhỏ: trích yếu cần sửa 452 → 96 ký tự trên ảnh dựng; chưa đo trên camera thật.
- **Khi thử trên máy kia, ghi lại:** trang chữ nhỏ (chụp xa) đọc có tốt lên không; ô nào sai; nếu máy tự phóng nhầm trên chữ lớn thì báo lại để chỉnh ngưỡng 23.
- **Chưa áp dụng:** nắn ảnh nghiêng (đo thấy giảm 43% ký tự phải sửa trên ảnh dựng nhưng cần khung hình camera thật trước), `tessdata_best` (kém hơn, không dùng).
- **Công cụ đo mới:** `python -m bench.keystrokes` (cần `testdata/ocr/thi|moi/eval`, không nằm trong git; dựng bằng `bench.ocr_web`). Số liệu đầy đủ: docs/BENCHMARK.md.

## 6. Giới hạn đã biết (đừng tin quá mức)
- **Chữ viết tay:** chỉ cảnh báo và hiện ảnh cắt, không đọc (D-033). Cảnh báo có thể báo nhầm trên ảnh camera (một lần chụp Nghị định bị báo "có vẻ chữ tay" cho cả số lẫn ngày). Chưa chỉnh ngưỡng vì chưa có đủ ảnh in thật từ camera.
- **Ngày** sai khoảng 3/22 và luôn "cần xem".
- **OCR sai dấu** (ví dụ "PHÓ" thay "PHỐ", "Hái An" thay "Hải An"): giá trị có ⚠, người dùng sửa.
- **Hợp đồng, biên bản, giấy ủy quyền, hóa đơn:** không đo được bằng dữ liệu công khai (chỉ tìm thấy mẫu trống). Các trường `loai_van_ban`, `dia_danh`, `kinh_gui` và mọi trường tự thêm **chưa đo**, luôn "cần xem".
- Văn bản **không có quốc hiệu**: chỉ có quy tắc dự phòng cho số, ngày, loại văn bản.
- Vùng "dạy bằng ví dụ" chỉ hợp biểu mẫu có bố cục cố định.
- Không có LLM/API trong luồng này. Ollama chưa thử, quyết định theo dự đoán (D-034).

## 7. Những gì KHÔNG đồng bộ qua git (làm lại trên máy mới)
- `data/profiles_local/*.json`: hồ sơ cấu hình của bạn. Chép tay sang, hoặc "Học từ mục lục .xlsx" lại.
- `settings.json` (phím tắt, hồ sơ đang chọn), `data/index.db` (kho hồ sơ), `recordings/`, mục lục thật (.xlsx), ảnh chữ tay `testdata/ocr/tay/` (giấy phép chưa rõ).
- `testdata/ocr/*`: không có trên máy mới. Không chạy `bench.build_lexicon` ở đó (ghi đè từ điển bằng bản rỗng).

## 8. Quy tắc an toàn đã giữ (đừng bỏ khi sửa tiếp)
- Chỉ ghi vào **ô trống** của dòng mới, một nhóm hoàn tác (`ExcelController.write_cells`); từ chối khi sheet khóa hoặc ô đã có dữ liệu.
- Không Save/Close file Excel. Không lưu ảnh camera. Không gọi LLM/API. Test tích hợp chỉ dùng Excel riêng (`DispatchEx`), dữ liệu giả.
- `vea/catalog`, `vea/rules`, `vea/ocr` không import excel/ui/speech/ai (có test kiến trúc).
- Mọi giá trị không chắc phải có ⚠; ngày và trường mới luôn "cần xem".

## 9. Việc còn lại
1. **G7:** làm hồ sơ thật, bấm giờ từng dòng trước và sau (cơ sở: 102.376 ký tự đánh máy; trích yếu chiếm 62%). Đây là số đo quan trọng nhất và chưa có.
2. Đo ảnh camera thật và chỉnh ngưỡng cảnh báo chữ tay nếu báo nhầm nhiều.
3. Đo hợp đồng, biên bản, giấy ủy quyền khi có vài văn bản thật đã che thông tin nhạy cảm.
4. Chưa quyết: VietOCR để giảm lỗi dấu (cần cài torch, nặng; chờ duyệt), áp đọc nhiều cỡ phóng cho cả ngày (giảm 13 ngày sai nhưng mất 25 ngày đúng).
