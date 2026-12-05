# Từ điển văn thư

Mỗi file `*.csv` trong thư mục này là một nhóm (tên file = tên nhóm). Thêm nhóm mới chỉ cần tạo thêm file CSV; không phải sửa code.

| Cột | Bắt buộc | Ý nghĩa |
|---|---|---|
| `term` | có | Dạng viết chuẩn sẽ ghi vào Excel |
| `aliases` | không | Cách nói/viết khác, phân tách bằng `|` |
| `abbreviation` | không | Chữ viết tắt dùng trong ký hiệu văn bản |
| `notes` | không | Ghi chú |

- Mã hóa UTF-8 (có thể mở và lưu bằng Excel với "CSV UTF-8").
- Dữ liệu hiện tại là **MẪU** để kiểm thử. Thay bằng danh mục thực tế của đơn vị trong `custom.csv` hoặc sửa từng file.
- Kiểm tra sau khi sửa: `python -m bench.lexicon validate`

Dự kiến dùng (từ B1 trở đi): làm gợi ý từ vựng (hotwords/initial prompt) cho STT và chuẩn hóa sau nhận diện (ví dụ "ủy ban nhân dân" → `UBND` trong ký hiệu văn bản).
