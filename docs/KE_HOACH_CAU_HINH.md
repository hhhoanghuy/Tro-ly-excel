# Kế hoạch: phần mềm cấu hình được cho nhiều kiểu mục lục và nhiều loại văn bản

Trạng thái: **ĐỀ XUẤT, CHƯA DUYỆT, chưa viết mã nào.** Soạn 2026-12-29.

## 1. Mục tiêu
Một người chỉnh lý hồ sơ ở cơ quan khác, với mục lục khác và loại văn bản khác, dùng được phần mềm bằng cách **chọn hoặc tạo cấu hình**, không ai phải sửa mã. Đổi cơ quan, thêm một cột, thêm một loại văn bản = thêm hoặc sửa file dữ liệu.

## 2. Hiện trạng (kiểm trên mã ngày 2026-12-29)
| Thứ | Cấu hình được? | Ghi chú |
|---|---|---|
| Danh sách trường và quy tắc từng trường | Có | `data/ocr_rules/muc_luc.json` (4 trường) |
| Cụm từ sửa dấu, bảng viết tắt, ngưỡng tin cậy, cỡ phóng đọc lại | Có | file dữ liệu |
| **Vùng vị trí** (số, ngày, tác giả, dưới số) | **Không** | cứng trong `Layout` (engine.py), neo vào quốc hiệu |
| **Phương pháp rút** (6 phương pháp) | **Không** | thêm phương pháp phải sửa mã |
| **Khớp cột mục lục** | **Không** | `known.py` tìm cột theo đúng tên tiêu đề = nhãn trường; mục lục đặt tên cột khác là không khớp |
| Phân loại văn bản | **Không có** | một bộ quy tắc cho mọi thứ; văn bản không có quốc hiệu cho kết quả trống |
| Mặc định, chép dòng trên, soát lỗi cuối buổi | **Không có** | chưa làm |

Bằng chứng về nhu cầu (22 mục lục thật, 965 dòng, chỉ thống kê): **cả 22 file dùng cùng một mẫu 8 cột** (STT, Số ký hiệu, Ngày, Tác giả, Trích yếu, Số lượng bản, Hộp số, Ghi chú). Tôi **chưa có bằng chứng nào về mẫu khác**, nên phải thử bằng biến thể giả lập. Chỉ 32% dòng có số ký hiệu; số và ngày chỉ chiếm 8% ký tự phải gõ; trích yếu 62%, tác giả 20%; 23% ký tự là giá trị lặp.

## 3. Mô hình đề xuất: ba lớp dữ liệu, gom thành một "hồ sơ làm việc"
**A. Mẫu mục lục** (file JSON, sinh từ một file Excel mẫu rồi người dùng xác nhận)
- Cột: tên hiển thị, **các tên gọi khác** (để khớp tiêu đề), kiểu (văn bản, ngày, số nguyên, danh sách đóng, STT tự tăng, hằng số).
- Nguồn nhập từng cột, theo thứ tự thử: ảnh/OCR, giọng nói, chép dòng trên, giá trị mặc định, gõ tay.
- Kiểm tra hợp lệ từng cột (ngày hợp lệ, số lượng là số, ghi chú thuộc danh sách).
- Cách viết: tên cơ quan viết tắt hay viết đủ, kiểu viết hoa.

**B. Mẫu văn bản** (mỗi loại một file JSON)
- Cách nhận ra loại (từ khóa, neo như "quốc hiệu", "Hợp đồng số", "Biên bản").
- Cách tìm từng trường: **neo + vùng tương đối** (bên dưới, bên phải, cùng dòng, bao nhiêu dòng chữ) + phương pháp.
- Ánh xạ trường → cột mục lục.
- Loại "gói hồ sơ" (hồ sơ đấu giá, phiếu, biên bản bàn giao đất): không cố rút, chỉ điền sẵn theo mẫu và nhập bằng giọng.

**C. Gói từ vựng**: tên cơ quan, địa danh, loại văn bản, cụm từ. Học từ chính mục lục của người dùng, cộng gói công khai đã có.

**Hồ sơ làm việc** = một mẫu mục lục + danh sách mẫu văn bản + gói từ vựng + chính sách nhập. Người dùng chọn hồ sơ khi mở phần mềm.

**Phần mã làm một lần** (động cơ, không còn sửa theo từng khách):
- Động cơ neo-và-vùng tổng quát thay cho `Layout` cứng. Mẫu "công văn" hiện nay chuyển thành một file dữ liệu.
- Vài phương pháp chung hơn: cặp nhãn-giá trị ("Bên A:", "Tổng cộng:"), dòng sau một từ khóa, tìm trong cả trang.
- Động cơ nhập dòng (chép dòng trên, mặc định, tự tăng, kiểm lỗi). Độc lập với Excel và giao diện.

## 4. Công cụ cho người dùng (không cần viết mã)
1. **Học từ mục lục mẫu:** chọn file .xlsx (chỉ đọc), máy dò dòng tiêu đề, cột, kiểu, giá trị phổ biến, kiểu viết, rồi hiện để bạn sửa và xác nhận.
2. **Dạy bằng ví dụ:** chụp một văn bản mẫu, kéo khung quanh chỗ chứa từng trường, máy lưu thành neo + vùng tương đối và **thử ngay trên các ảnh khác** để bạn thấy đúng sai.
3. **Trình sửa hồ sơ** trong giao diện: đổi tên cột, thứ tự cột, mặc định, danh sách đóng.

## 5. Các giai đoạn, từng giai đoạn có tiêu chí nghiệm thu đo được
Mỗi giai đoạn dừng lại báo cáo và chờ bạn duyệt rồi mới sang giai đoạn sau.

| Giai đoạn | Nội dung | Nghiệm thu |
|---|---|---|
| **G1** Mẫu mục lục + học từ Excel | Định dạng file mẫu; công cụ dò từ file .xlsx; khớp cột bằng tên gọi khác | Trên 22 mục lục thật: tìm đúng dòng tiêu đề và đủ cột 22/22. Trên **10 biến thể giả lập** (đổi tên cột, đổi thứ tự, thêm cột "Số tờ", thiếu cột): khớp đúng hết hoặc báo rõ cột chưa khớp. Không ghi Excel |
| **G2** Động cơ nhập dòng | Chép dòng trên, mặc định theo mục lục, STT tự tăng, danh sách đóng, soát lỗi cuối buổi | **Phát lại 965 dòng thật:** số ký tự phải gõ trước/sau (hiện 102.376 ký tự); lỗi bơm có chủ đích được bắt bao nhiêu phần trăm; báo nhầm bao nhiêu dòng đúng |
| **G3** Tổng quát hóa động cơ vùng + phân loại | Chuyển bộ quy tắc hiện tại thành mẫu "công văn" bằng dữ liệu; thêm bộ phân loại loại văn bản bằng từ khóa | **Hồi quy bằng 0:** số liệu trên 220 ảnh giữ nguyên (số 131/3/86, ngày 90/39/91, tác giả 186/33/1, trích yếu 129/82/9). Phân loại đúng ≥ 90% trên ảnh công khai các loại |
| **G4** Thêm loại văn bản mới bằng dữ liệu | Hợp đồng, biên bản, hóa đơn/phiếu thu, tờ trình/báo cáo, giấy ủy quyền. Tải ≥ 15 văn bản công khai mỗi loại, chia bộ phát triển và bộ giữ lại | Mỗi loại: không ô "đủ tin" nào sai trên bộ giữ lại; số ô đúng báo cáo riêng. Loại nào không đạt chỉ làm gợi ý |
| **G5** Dạy bằng ví dụ + trình sửa hồ sơ | Công cụ kéo khung, thử trên ảnh khác, sửa cột trong giao diện | **Bạn tự tạo một loại văn bản của mình trong ≤ 10 phút, không sửa mã** (bạn thử, tôi bấm giờ qua phản hồi) |
| **G6** Nối vào ứng dụng | Màn hình chụp → đối chiếu → xác nhận → ghi dòng mới | Ghi chỉ qua `ExcelController.write_cell` (xác nhận ghi đè, Journal); không Save/Close; kiểm tra tích hợp trên bản Excel riêng, dữ liệu giả |
| **G7** Thử thực địa | Làm hồ sơ thật | **Bấm giờ mỗi dòng trước/sau** trên cùng loại hồ sơ |

Thứ tự đề nghị: **G1 → G2 → G3 → G4 → G5 → G6 → G7.** G1 và G2 làm trước vì đo được lợi ích ngay (23% ký tự lặp, 70% dòng là hồ sơ gộp) và không phụ thuộc độ chính xác OCR.

## 6. Giữ nguyên các ràng buộc cũ
- Camera, OCR, quy tắc độc lập với Excel, giao diện, giọng nói, AI (có test kiến trúc).
- Không dùng LLM hay API trả phí trong luồng đọc thường; không gửi khung hình lên Claude.
- Không tự Save/Close file của bạn; mọi dòng mới do bạn xác nhận; file mục lục mẫu chỉ đọc.
- Không thay STT/TTS, không viết lại `ExcelController`.
- Dữ liệu thật (mục lục, `recordings/`, ảnh chữ tay) ở lại máy; repo công khai chỉ chứa dữ liệu công khai hoặc giả.

## 7. Rủi ro và giới hạn nói trước
- **Chưa thấy mẫu mục lục nào khác ngoài mẫu 8 cột.** Tính tổng quát của G1 chỉ được chứng minh trên biến thể giả lập, chưa trên mẫu thật của người khác.
- **Ảnh công khai không giống hồ sơ thật** (bản scan cũ, chữ mờ, dấu mộc đè chữ). Mọi số đo ở G3–G4 là cận trên.
- **Loại văn bản không có cấu trúc ổn định** (thư tay, văn bản scan nghiêng) sẽ chỉ được gợi ý hoặc để trống.
- **Trích yếu vẫn là chỗ yếu** (sai dấu, 62% công gõ). G2 và nhập bằng giọng giảm công nhưng không loại bỏ bước soát.
- "Dạy bằng ví dụ" có thể cho quy tắc quá khớp với một mẫu; vì thế luôn thử ngay trên ảnh khác trước khi lưu.
- Chưa đo tốc độ nhập bằng giọng trong ứng dụng này; con số tiết kiệm thời gian thật chỉ có sau G7.

## 8. Cần bạn quyết định
1. Duyệt thứ tự G1→G7, hay đổi thứ tự (ví dụ làm G4 loại văn bản trước)?
2. Các loại văn bản và mục lục khác mà bạn hoặc đồng nghiệp gặp nhiều nhất là gì? Có file mẫu mục lục khác (không nhạy cảm) cho G1 không?
3. Giao diện: làm trong ứng dụng PySide6 hiện có, hay công cụ riêng cho phần cấu hình?
4. Cho phép tôi tải thêm văn bản công khai các loại ở G4 (chỉ dùng đo cục bộ, không đưa vào repo)?
5. Mục lục của bạn có cột nào ngoài mẫu 8 cột (ví dụ Số tờ, Thời hạn bảo quản)?
