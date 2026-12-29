# Voice Excel Assistant

Trợ lý văn thư điều khiển Microsoft Excel bằng giọng nói tiếng Việt: đọc chính tả vào ô, ra lệnh điều hướng/tìm kiếm, và đọc nội dung ô bằng giọng tiếng Việt. Chạy local, không cần Internet sau khi cài model.

## Trạng thái
Phase 1 – Research & Benchmark. Đã xong B0 (môi trường, công cụ ghi âm, bộ câu kiểm thử). Chưa có ứng dụng chính. Xem [docs/ROADMAP.md](docs/ROADMAP.md).

## Dựng trên máy mới

Cần Windows 10/11 x64, Excel, Python 3.12. Chạy trong PowerShell tại thư mục dự án; khoảng 4 GB đĩa sau khi xóa phần tạm. Card NVIDIA (đã thử GTX 1060 3 GB) giúp nhận diện nhanh hơn; không có thì tự dùng CPU.

```powershell
$env:PIP_CACHE_DIR = "$PWD\.cache\pip"
# 1. Ứng dụng
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-bench.lock.txt
# 2. Giọng đọc (venv riêng; model giọng tự tải ở lần chạy đầu)
py -3.12 -m venv .venv_tts
.\.venv_tts\Scripts\python.exe -m pip install -r requirements-tts.lock.txt
# 3. Model nhận diện giọng nói: tải PhoWhisper của VinAI rồi chuyển đổi, dùng venv tạm
py -3.12 -m venv .cache\venv-convert
.\.cache\venv-convert\Scripts\python.exe -m pip install torch "transformers<5" ctranslate2==4.9.1
.\.cache\venv-convert\Scripts\python.exe -m bench.convert_stt small tiny
# 4. Kiểm tra
.\.venv\Scripts\python.exe -m pytest
```

Xong có thể xóa `.cache\venv-convert`. Chạy ứng dụng: `.\.venv\Scripts\pythonw.exe -m vea.ui`.
Micro: dùng loại cắm dây hoặc USB. Tai nghe Bluetooth ở chế độ đàm thoại (Hands-Free) bị ứng dụng bỏ qua vì chất lượng thu quá thấp.

## Môi trường benchmark

Yêu cầu: Windows 10/11 x64, Python 3.12 (`py -3.12`).

```powershell
cd D:\TTS-STT
py -3.12 -m venv .venv
$env:PIP_CACHE_DIR = "D:\TTS-STT\.cache\pip"
.\.venv\Scripts\python.exe -m pip install -r requirements-bench.lock.txt
```

Mọi cache (Hugging Face, pip, torch) được ép về `D:\TTS-STT\.cache\` khi chạy các công cụ trong `bench/`.

## Ghi âm bộ dữ liệu kiểm thử

Chạy trong PowerShell hoặc Windows Terminal (cần bàn phím trực tiếp, không chạy trong ô output của VS Code):

```powershell
cd D:\TTS-STT
$py = ".\.venv\Scripts\python.exe"

# 1. Chọn micro (mặc định đã chọn: Microphone Array – WASAPI)
& $py -m bench.mic_test list --physical
& $py -m bench.mic_test select "Microphone Array" --hostapi WASAPI

# 2. Thử micro bằng giọng nói: đọc một câu trong 5 giây, nghe lại
& $py -m bench.mic_test meter --seconds 10
& $py -m bench.mic_test test --seconds 5 --speech --play --save

# 3. Ghi 120 câu (dừng giữa chừng được; lần sau tự tiếp tục từ câu chưa ghi)
& $py -m bench.record_dataset --session spk01_quiet

# 4. Kiểm tra và xuất
& $py -m bench.dataset status --session spk01_quiet
& $py -m bench.dataset check  --session spk01_quiet
& $py -m bench.dataset export --session spk01_quiet
```

Cách ghi: **GIỮ `Space` trong lúc nói, THẢ ra khi nói xong** (giữ-để-nói, giống ứng dụng thật). Giữ phím → đợi khoảng nửa giây → đọc → đợi nửa giây → thả.
Sau mỗi câu: `Enter` lưu và sang câu tiếp · `r` ghi lại · `p` nghe lại · `b` lưu nhưng đánh dấu lỗi · `s` bỏ qua · `q` thoát.
Câu nào có dòng "Cách đọc" thì đọc theo dòng đó. Tiếng bấm/thả phím được tự động cắt khỏi bản ghi.

**Chọn câu khi ghi:** công cụ mở đúng câu chưa ghi đầu tiên, nhưng bạn đi tới bất kỳ câu nào được.
- `n` hoặc `→`: câu sau · `b` hoặc `←`: câu trước
- `g`: nhập id (`TEN016`) hoặc mã nhóm (`TEN`) để nhảy tới
- `m`: xem tiến độ từng nhóm · `l`: liệt kê câu của nhóm hiện tại (✓ đã ghi, ! có cảnh báo, ✗ lỗi)
- Câu đã ghi hiện nhãn "đã ghi lần N"; ghi đè lên sẽ tăng số lần ghi.

Tùy chọn khi mở: `--group TEN` (chỉ một nhóm), `--ids HC001,TEN001`, `--redo SO004 --redo TEN016` (chỉ các câu này), `--legacy` (câu ghi bằng công cụ bản cũ), `--from-start` (bắt đầu từ câu đầu), `--file đường_dẫn.csv` (dùng bộ câu khác; cũng áp dụng cho `bench.dataset --file ... check`).

## Thử "nói xong là chữ hiện ngay" (STT trực tiếp)

```powershell
& $py -m bench.live_stt                  # PhoWhisper-small int8 trên GPU
& $py -m bench.live_stt --model tiny --device cpu
& $py -m bench.live_stt --lexicon        # gợi ý từ vựng từ data/lexicon/
```
GIỮ `Space` để nói, thả ra → hiện chữ và độ trễ từ lúc thả phím. `q` thoát. Nếu GPU hết VRAM, công cụ tự chuyển sang model tiny trên CPU.

## Nghe thử giọng đọc (TTS)

File mẫu: `results/tts/<giọng>/TT01.wav … TT08.wav` (Mai_Anh, Ngoc_Huyen, Truc_Ly, Hai_Dang). Chạy lại/đổi giọng:
```powershell
.\.venv_tts\Scripts\python.exe -m bench.tts_bench --list-voices
.\.venv_tts\Scripts\python.exe -m bench.tts_bench --voices "Mai Anh,Quỳnh Anh" --threads 4
```

## Chạy ứng dụng

Bấm đúp **"Tro ly Excel"** trên Desktop (tương đương `.\.venv\Scripts\pythonw.exe -m vea.ui`). Mở file Excel trước hoặc sau đều được.
- Chờ dòng "Sẵn sàng" (khoảng 10 giây; giọng đọc có sau khoảng 15 giây nữa).
- **Đọc chính tả:** giữ Ctrl phải (hoặc giữ nút), nói, thả. Xem/sửa bản nháp rồi bấm "Ghi vào ô đang chọn" hoặc ra lệnh bằng giọng.
- **Ra lệnh:** giữ Shift phải: "xuống dòng", "tìm ...", "đọc dòng hiện tại", "hoàn tác", "dừng đọc".
- Ứng dụng không tự lưu file Excel. Nhật ký lỗi: `logs/app.log`.

### Lệnh giọng nói (giữ Shift phải)
| Nói | Việc làm |
|---|---|
| ghi / ghi lại | ghi bản nháp vừa đọc vào ô đang chọn |
| ghi là … | ghi thẳng nội dung |
| sửa thành … | thay nội dung ô (hỏi lại trước khi ghi đè) |
| xóa ô | xóa nội dung ô (luôn hỏi lại) |
| hoàn tác | trả lại thao tác vừa làm |
| tiến / lùi | sang ô phải / trái |
| lên dòng / xuống dòng / đến dòng 40 / dòng trống | đổi dòng |
| tìm … / kết quả tiếp theo / kết quả trước | tìm kiếm |
| đọc ô / đọc dòng hiện tại / đọc thông tin … / dừng đọc | đọc |
| chuyển số thứ tự 17 xuống 18 | chuyển cả văn bản sang vị trí mới, STT giữ nguyên (hỏi lại trước; "hoàn tác" trả lại cả lần) |
| tìm trong kho … / tìm quyết định … / tìm hồ sơ … | tìm trong toàn bộ thư mục kho (khác "tìm …" là tìm trong sheet đang mở) |
| … ở hộp nào | tra file danh mục hộp |
| kết quả tiếp theo / mở kết quả 2 | duyệt và mở đúng file, đúng dòng |
| kiểm tra hồ sơ số 38 / kiểm tra kho / xuất báo cáo | kiểm tra lỗi, lập file báo cáo trong `reports/` |
| xuất mục lục tổng hợp | mọi văn bản trong kho ra một file Excel mới |
| tạo hồ sơ số 700 dự án … / hoàn tác file | tạo file mục lục trống theo mẫu trong `<kho>\Hồ sơ mới` (hỏi lại trước) |
| hỏi … | hỏi trợ lý AI (phải bật trong Cài đặt) |
| đồng ý / hủy | trả lời câu hỏi xác nhận |

**Bật AI:** Cài đặt → "Bật trợ lý AI" → dán API key Claude → Lưu. Khi bật, câu hỏi và dữ liệu tra được sẽ gửi tới Anthropic và bị tính phí. Chuẩn hóa tên, chuyển/sao chép file: Kho hồ sơ → "Thao tác file…".

Nút **Quy chuẩn**: bật/tắt quy tắc viết và thêm, sửa, xóa từ viết tắt.

## Trợ lý giọng nói (Phase 3)

```powershell
& $py -m vea.app_cli --type --excel-test    # KHÔNG cần micro/loa: gõ  d <lời đọc chính tả>  hoặc  c <lệnh>;  mở một Excel riêng, dữ liệu giả
& $py -m vea.app_cli                        # dùng micro + loa + Excel đang mở: GIỮ Ctrl phải = đọc chính tả, GIỮ Shift phải = ra lệnh
```
Ví dụ gõ thử: `c tìm trần thị thu trang` · `c xuống dòng` · `c tìm nhân viên chưa có ngày sinh` · `d không chín một hai ba bốn năm sáu bảy tám`
rồi `c đi tới ô ép mười hai` và `c ghi vào ô đang chọn` (ghi vào ô; nếu ô đang có dữ liệu, trợ lý hỏi lại và bạn trả lời `c đồng ý` / `c hủy`) · `c hoàn tác`.
Đọc chính tả **không bao giờ** chạy như lệnh; chỉ tạo bản nháp. Phím giữ-để-nói hủy nếu bạn bấm thêm phím/chuột (Ctrl+C không bị coi là lời nói).
Giới hạn đã biết: độ chính xác lệnh nói tự do còn thấp (xem docs/BENCHMARK.md); câu trả lời dài có tiếng đầu chậm 4–5 giây.

## Thử lớp Excel trên file Excel của bạn (Phase 2)

Mở Excel và file cần thử, rồi chạy trong PowerShell (mặc định **chỉ đọc**; ứng dụng không bao giờ tự lưu file):
```powershell
& $py -m vea.excel.cli state                              # các file/sheet đang mở, ô đang chọn
& $py -m vea.excel.cli find "Nguyễn Văn An"               # tìm (không cần gõ dấu); --column "họ tên" để giới hạn cột
& $py -m vea.excel.cli empty "ngày sinh"                  # những dòng còn trống ô ngày sinh
& $py -m vea.excel.cli row                                # đọc dòng của ô đang chọn
& $py -m vea.excel.cli goto C5 ; & $py -m vea.excel.cli move down 2     # đổi ô đang chọn (không đổi dữ liệu)
# Ghi/hoàn tác chỉ khi có --allow-write; ô có dữ liệu cần thêm --yes, ô có công thức cần --yes-formula
& $py -m vea.excel.cli write "0912345678" D10 --allow-write
& $py -m vea.excel.cli undo --allow-write
```
Nếu tên bảng/tiêu đề của bạn khác thường (tiêu đề không ở dòng đầu, nhiều bảng trên một sheet) hãy cho tôi biết kết quả `find`/`row` để chỉnh cách nhận diện tiêu đề.

Chạy kiểm thử: `& $py -m pytest tests` (53 bài; phần tích hợp dùng một phiên bản Excel riêng, ẩn, dữ liệu giả).

## Cấu trúc

```
bench/            công cụ Phase 1 (micro, ghi âm, bộ dữ liệu, từ điển, chấm điểm)
data/testset/     bộ 120 câu kiểm thử (sentences.csv)
data/lexicon/     từ điển văn thư dạng CSV, bổ sung được
recordings/       bản ghi giọng nói (chỉ lưu cục bộ)
models/           model STT/TTS (từ B1)
docs/             tài liệu dự án
```

## Quét văn bản bằng camera vào mục lục
Đã gắn vào ứng dụng (nút “Quét văn bản bằng camera…”). Chạy riêng, không cần mô hình giọng nói: `.\.venv\Scripts\python.exe -m vea.ui.scan_only`. Hướng dẫn thử, số đo và giới hạn: [docs/BAN_GIAO.md](docs/BAN_GIAO.md).

## Công cụ thử OCR (dòng lệnh)
Cần thêm, ngoài các bước "Dựng trên máy mới" (bước 1 là đủ để thử OCR):
- Tesseract 5 cho Windows, khi cài chọn thêm ngôn ngữ **Vietnamese** (`vie`).
- Iriun Webcam trên iPhone và trên máy tính.
- File mục lục .xlsx của bạn (không nằm trong repo) nếu muốn dùng `--known`.

Thử bằng camera (Enter = chụp, q = thoát; không ghi gì vào Excel). Đổi số sau `--camera` nếu máy có webcam sẵn:
```
.\.venv\Scripts\python.exe -m bench.camera_probe
.\.venv\Scripts\python.exe -m bench.camera_extract --camera 0 --known "muc luc.xlsx" --boxes
```
Công cụ khác:
```
.\.venv\Scripts\python.exe -m vea.ocr.cli anh.jpg --out results\ocr\xem
.\.venv\Scripts\python.exe -m vea.rules.cli anh.png --known "muc luc.xlsx" --out results\rules
```
`bench.build_lexicon` (dựng lại `data/ocr_rules/cum_tu_hoc.txt`) cần `.venv_ocr` và các PDF trong `testdata/` — thư mục này không có trên máy mới, **đừng chạy** ở đó vì sẽ ghi đè từ điển bằng bản rỗng.
