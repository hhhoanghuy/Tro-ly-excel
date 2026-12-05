# Mở rộng: trợ lý quản lý kho hồ sơ (đề xuất, chờ duyệt)

Yêu cầu (2026-12-02): không chỉ một file mà cả thư mục nhiều cấp; quản lý tài nguyên, tìm kiếm, thao tác file, xây dựng bảng biểu; có thể dùng AI qua API.

## Dữ liệu thật (thư mục "làm cho V", chỉ đọc, 2026-12-02)
- 9.796 file, 1.212 thư mục con, sâu tới 12 cấp, 877 MB. Hàng nghìn file là mã nguồn (.js, .ts, .map…) không thuộc hồ sơ.
- 624 file .xlsx, đọc được cả: **615 file mẫu mục lục văn bản** (STT, Số ký hiệu, Ngày, Tác giả, Trích yếu, Số lượng bản, Hộp số, Ghi chú), 9 file danh mục hồ sơ (số tạm, số chính thức, tên dự án, hộp số…). Khoảng 64.000 dòng (ước tính; có thể gồm bản trùng).
- Chưa khảo sát: .xls, Word, PDF/ảnh quét.

## Các phần (làm lần lượt, mỗi phần có nghiệm thu)

| Phần | Làm được gì | Rủi ro dữ liệu | Cần AI? |
|---|---|---|---|
| A. Kho và tìm kiếm | Chọn thư mục kho; lập chỉ mục (SQLite FTS5, có sẵn trong Python), cập nhật khi file đổi; tìm văn bản/hồ sơ trên toàn kho; "quyết định 225 ở hồ sơ nào, hộp nào"; mở file tới đúng dòng; hỏi và trả lời bằng giọng | Không (chỉ đọc) | Không |
| B. Kiểm tra và bảng biểu | Phát hiện STT trùng/thiếu, ngày sai, thiếu số ký hiệu, file trùng; mục lục tổng hợp, thống kê theo hộp/năm/cơ quan, xuất ra **file Excel mới**; sau đó là nhãn hộp (Word) theo mẫu đang dùng | Thấp (chỉ tạo file mới) | Không |
| C. Thao tác file | Tạo hồ sơ mới từ mẫu, đổi tên theo quy chuẩn, chuyển/sao chép; luôn xem trước, xác nhận, có nhật ký hoàn tác; không xóa hẳn | Cao | Không |
| D. AI (tùy chọn, mặc định tắt) | Hiểu câu nói tự do thành lệnh; yêu cầu tổng hợp phức tạp. AI chỉ được **chọn trong các thao tác đã định sẵn**, không tự sửa file | Riêng tư, chi phí | Có |

## AI: đánh đổi
- Điểm yếu đã đo mà AI có thể giúp: hiểu lệnh nói tự do chỉ đúng 60–67%. AI không sửa được lỗi nghe sai của STT, chỉ đoán ý tốt hơn. **Chưa đo mức cải thiện.**
- API đám mây (ví dụ Claude): cần Internet, tính phí theo lượng dùng; nội dung gửi đi rời khỏi máy. Nếu dùng, chỉ nên gửi **câu lệnh**, không gửi nội dung hồ sơ.
- Mô hình chạy trên máy: không gửi dữ liệu ra ngoài, nhưng máy này (GPU 2 GB, STT và TTS đang dùng phần lớn tài nguyên) chạy chậm; **chưa thử**.

## Kiến trúc thêm
```
vea/archive/   quét thư mục, chỉ mục SQLite (data/index.db, nằm trong thư mục dự án), tìm kiếm
vea/reports/   kiểm tra lỗi, tổng hợp, xuất xlsx/docx
vea/files/     thao tác file có xem trước + nhật ký hoàn tác
vea/ai/        giao diện nhà cung cấp AI (tùy chọn); đầu ra luôn qua cùng lớp xác nhận như lệnh giọng
vea/ui/        thêm thẻ "Kho hồ sơ" và "Báo cáo"
```
Excel COM chỉ dùng cho file đang mở; đọc hàng loạt đọc trực tiếp file (openpyxl, chỉ đọc), không mở 600 file trong Excel.

## Đã làm: phần A (2026-12-02)
`vea/archive/`: 624 file xlsx → 615 mục lục, 58.106 văn bản, 9 danh mục, 0 lỗi; quét đầu 69 s, quét lại 0,2 s; chỉ mục 34 MB; truy vấn 9–72 ms.
Giới hạn: chỉ .xlsx/.xlsm và sheet đầu; chưa đọc .xls, Word, PDF; hộp lấy từ file danh mục sửa gần nhất (có thể không phải bản đúng nhất).

## Đã làm: phần D (AI), B (kiểm tra, bảng biểu), C (thao tác file) – 2026-12-02
- AI (`vea/ai/`): Claude API, mặc định tắt; key trong Windows Credential Manager; mô hình mặc định claude-opus-5-5. Công cụ đọc kho/sheet, kiểm tra lỗi, và đề xuất lệnh (qua xác nhận). **Chưa gọi API thật** (chưa có key) – mới kiểm thử bằng client giả.
- Báo cáo (`vea/reports/`): kho thật 226 hồ sơ sau gộp (389 bản trùng), 21.762 văn bản: 1.264 thiếu ngày, 74 hồ sơ thiếu số thứ tự, 35 ngày không hợp lệ, 1 số trùng.
- Thao tác file (`vea/files/`): tạo hồ sơ, chuẩn hóa tên, chuyển/sao chép; xem trước, không ghi đè, không xóa hẳn, hoàn tác. **Chưa chạy trên kho thật.**

## Còn tồn đọng
Chưa ai thử ứng dụng bằng giọng và micro thật.
