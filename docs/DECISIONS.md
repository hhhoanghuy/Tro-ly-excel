# DECISIONS — Nhật ký quyết định kiến trúc

Trạng thái: Đề xuất → Đã duyệt → Thay thế.

## D-001: Mặc định chạy STT/TTS trên CPU
- Trạng thái: Đã duyệt (2026-11-22)
- Bối cảnh: GPU thực tế là GTX 1050 **2 GB**, chưa có CUDA toolkit; ctranslate2 mới cần CUDA 12 + cuDNN 9.
- Quyết định: CPU int8 là cấu hình chuẩn. GPU chỉ là tùy chọn thử nghiệm (S5).

## D-002: Tách Dictation và Command bằng thao tác người dùng, không đoán
- Trạng thái: Đã duyệt
- Quyết định: Hai phím giữ-để-nói riêng hoặc nút micro có hai chế độ hiển thị rõ. Văn bản Dictation **không bao giờ** được phân tích thành lệnh.

## D-003: Bộ phân tích lệnh dựa trên luật, không dùng LLM
- Trạng thái: Đã duyệt
- Quyết định: Mẫu câu + từ đồng nghĩa + trích tham số. Không khớp chắc chắn → hỏi lại, không thực thi.

## D-004: Mọi dữ liệu, model, venv, cache đặt trên ổ D:
- Trạng thái: Đã duyệt
- Thực hiện: `.venv`, `.cache/` (HF_HOME, PIP_CACHE_DIR, TORCH_HOME ép trong `bench/config.py`).

## D-005: Python 3.12
- Trạng thái: Đã duyệt. venv tạo bằng 3.12.10.

## D-006: Không dùng giọng/dữ liệu phi thương mại hoặc không rõ license trong sản phẩm
- Trạng thái: Đã duyệt
- Loại Piper `vivos-x_low` (CC BY-NC-SA) và `25hours_single-low` (Unknown). VIVOS chỉ dùng đánh giá nội bộ.

## D-007: Chính sách license cho khả năng phân phối thương mại
- Trạng thái: Đã duyệt (2026-11-22)
- Quyết định: Ưu tiên MIT/BSD/Apache-2.0. Không phụ thuộc bắt buộc vào thành phần GPL (Piper chỉ là tùy chọn tách rời). LGPL chấp nhận khi liên kết động (ví dụ libsndfile). Ghi mọi thành phần vào docs/LICENSES.md, tách license code / model / giọng / dữ liệu.

## D-008: Ghi âm qua WASAPI, lưu chuẩn 16 kHz mono PCM16
- Trạng thái: Đề xuất
- Bối cảnh: Đo trên máy: WASAPI/MME ổn định; WDM-KS trả 0 mẫu; Voicemeeter trả im lặng khi chưa định tuyến; Bluetooth HFP chỉ 8 kHz.
- Quyết định: Ghi ở tần số gốc của thiết bị (48 kHz), chuyển về 16 kHz bằng `scipy.signal.resample_poly`, trộn về mono. Lưu thiết bị theo (tên, host API), không lưu index. Stream mở liên tục và giữ pre-roll 0,3 s để không mất âm đầu khi bấm nút – cùng cơ chế sẽ dùng cho push-to-talk ở Phase 3.

## D-010: Push-to-talk bằng phím: theo dõi thả phím và cắt tiếng phím
- Trạng thái: Đề xuất (2026-11-22, từ lần ghi âm đầu tiên của người dùng)
- Bối cảnh: (1) Người dùng tự nhiên *giữ* phím; kiểu bấm-để-bật/bấm-để-tắt bị bàn phím tự lặp phím (~0,2 s) làm dừng ghi ngay. (2) Micro laptop thu tiếng phím: xung khoảng −29 dBFS ngay sau lúc bấm và trong 0,2 s cuối, ở cả 4 bản ghi đầu tiên.
- Quyết định: Bắt đầu khi nhận phím từ cửa sổ đang chọn; dừng khi phím vật lý được thả (đọc trạng thái phím). Bỏ các lần giữ < 0,6 s. Cắt [lúc bấm − 60 ms, lúc bấm + 100 ms] và mọi thứ từ [lúc thả − 60 ms], vị trí tính theo số mẫu đã nhận + độ trễ đầu vào của stream (WASAPI: 40 ms). Pre-roll tăng lên 0,5 s để vẫn còn khoảng lặng đầu sau khi cắt.
- Áp dụng cho Phase 3: phím tắt toàn cục của ứng dụng cũng sinh tiếng phím → dùng cùng cơ chế trong `bench/recorder.py`.

## D-011: STT chính = PhoWhisper-small int8 (ctranslate2) trên GPU; dự phòng = PhoWhisper-tiny int8 trên CPU
- Trạng thái: Đề xuất (2026-11-29) – dựa trên 4 câu, **phải xác nhận lại trên 120 câu trước khi chốt**
- Bối cảnh: Trên CPU i5-8300H, mọi model cỡ small đều ~4,5–5 s cho câu 5 s (không đạt ≤ 3 s). GPU GTX 1050 chạy small int8 trong ~1,1 s. PhoWhisper giảm WER ~4 lần so với Whisper chung.
- Quyết định đề xuất: GPU là đường chính; tiny CPU (0,9 s, WER cao hơn) làm dự phòng khi không có CUDA/VRAM. Medium (WER thấp nhất 5,9% nhưng ~3 s) chỉ là tùy chọn "chính xác cao" cho máy mạnh hơn.
- Hệ quả: (1) Phải đóng gói/kiểm tra điều khoản tái phân phối của cuBLAS/cuDNN (NVIDIA, không phải MIT/BSD) – chưa xác minh. (2) Cần cơ chế phát hiện hết VRAM và tự chuyển CPU. (3) Điều này thay đổi D-001 (mặc định chạy CPU): D-001 được thay bằng "CPU là dự phòng bắt buộc, GPU là đường chính nếu có".
- Loại: Vosk cho đọc chính tả (S4: WER 98,5%).

## D-012: TTS ứng viên chính = VieNeu-TTS v3 Turbo trên CPU (fp32, ONNX); Piper chỉ tham khảo
- Trạng thái: Đề xuất (2026-11-29) – chờ người dùng nghe mẫu và chấm điểm
- Bằng chứng: âm thanh đầu ~0,8 s, RTF ~1,35 (chậm hơn thời gian thực), RAM 1,3 GB, Apache-2.0 cho code + model + giọng (D-007 đạt).
- Hệ quả thiết kế: câu trả lời của trợ lý phải **ngắn** hoặc **chia câu** và đệm trước khi phát để không bị ngắt; STT chiếm GPU nên TTS dùng CPU – tránh chạy đồng thời hai bên (người dùng nói xong rồi mới đọc trả lời).
- Chưa quyết: có chuyển TTS sang GPU hay không (cần PyTorch ~3 GB, VRAM chật).

## D-019: Dictation được chỉnh theo cột đích trước khi ghi
- Trạng thái: Người dùng yêu cầu (2026-12-02), đã cài.
- Viết hoa chữ đầu; viết tắt theo `data/lexicon/viet_tat_trong_cau.csv` (UBND); cột ít giá trị ("Bản gốc", "Photo") và cột số 2 chữ số lấy theo giá trị sẵn có; bỏ "số" ở cột ký hiệu; địa danh viết hoa theo bảng. Mọi thay đổi được hiển thị; hoàn tác được.
- Giới hạn: cột cần ≥ 5 giá trị sẵn có mới suy luận được.

## D-020: Thao tác đủ bằng giọng; mọi thao tác có trả lời; quy chuẩn sửa được trong app (2026-12-02, yêu cầu người dùng)
- Thêm lệnh ghi / ghi là / sửa thành / xóa ô / tiến / lùi / đến dòng / dòng trống / duyệt kết quả / trợ giúp. Xóa ô luôn hỏi lại; xóa dòng/sheet không hỗ trợ.
- Trả lời bằng giọng cho mọi lệnh (trừ dừng/tạm dừng đọc); đọc chính tả đáp "Đã nhận.".
- Xác nhận ghi đè khóa đúng ô đã hỏi (sửa lỗi ghi nhầm ô khi người dùng đổi ô trước khi trả lời).
- Gợi ý STT mới cho lệnh: 20/21 so với 17/21 (giọng Quốc Tuấn, gợi ý chứa chính các từ lệnh nên lạc quan).
- Viết tắt loại văn bản theo Phụ lục III NĐ 30/2020, nguồn thứ cấp (vietjack.me) – **cần đối chiếu Công báo**.

## D-021: "Chuyển số thứ tự A xuống B" = chuyển cả văn bản (người dùng chọn 2026-12-02)
- Cột STT giữ nguyên, các mục ở giữa dồn lại, dòng tiêu đề mục đứng yên; hỏi lại bằng giọng trước khi làm; hoàn tác cả nhóm.
- Từ chối khi có công thức, ô gộp, ô khóa, trùng/thiếu số. Không chuyển màu, chữ đậm, chiều cao dòng, ghi chú ô.

## D-022: Mở rộng thành quản lý kho hồ sơ; AI qua API (người dùng chọn 2026-12-02)
- Thứ tự: tìm kiếm toàn kho trước (đã làm). AI qua API, **được gửi cả nội dung** (người dùng chọn); chưa làm, cần API key của người dùng.
- Chỉ mục SQLite FTS5 tại `data/index.db` (chứa nội dung văn bản – giữ trên máy, không đưa lên mạng/git). File gốc chỉ đọc.

## D-023: AI chỉ qua công cụ định sẵn; thao tác file có xem trước và hoàn tác (2026-12-02)
- AI: Dictation không bao giờ gửi; câu lệnh quen thuộc xử lý tại máy; chỉ câu "hỏi …" hoặc câu lệnh không hiểu (khi đã bật) mới gửi. Đề xuất thay đổi dữ liệu phải được người dùng đồng ý. Không đặt temperature/top_p (API hiện hành từ chối).
- File: chỉ trong thư mục kho; "hoàn tác" tạo/sao chép chuyển file vào `.thung_rac`, từ chối nếu file đã bị sửa.
- Sửa ITN: một chữ viết tắt mà câu còn tiếp không tạo số ký hiệu ("hồ sơ số 06 dự án …").

## D-016: Phím giữ-để-nói = Ctrl phải (đọc chính tả) / Shift phải (lệnh); bấm thêm phím hoặc chuột thì HỦY
- Trạng thái: Đề xuất (2026-11-30, Phase 3); cấu hình được.
- Lý do: F9 = tính lại, Alt = kích hoạt Ribbon trong Excel; Ctrl/Shift đứng một mình không làm gì. Đọc trạng thái phím vật lý (không hook, không chặn phím). Bấm thêm bất kỳ phím/chuột nào khi đang giữ → hủy (Ctrl+C, Ctrl+click không bị coi là lời nói). Giữ < 0,35 s → bỏ. Người dùng nhấn phím khi trợ lý đang đọc → trợ lý im ngay (barge-in).
- Chưa kiểm chứng trên bàn phím thật (người dùng đang remote); logic đã kiểm thử bằng trạng thái phím giả lập (7 bài).

## D-017: TTS chạy ở tiến trình riêng (venv `.venv_tts`), giao tiếp qua ống; đệm phát theo độ dài câu
- Trạng thái: Đề xuất. `vieneu` kéo gradio/librosa/numba (~700 MB) và TTS dùng nhiều CPU; tách riêng giúp lỗi TTS không làm sập ứng dụng, huỷ giữa chừng dứt khoát (0,06 s).
- Giới hạn đã đo: TTS tạo chậm hơn thời gian nói (1,5–1,85×) → câu dài phải đợi mới có tiếng (~4–5 s cho một dòng dữ liệu). Bộ đệm phát chờ đủ lượng đệm theo ước lượng, cạn giữa chừng thì đệm lại thay vì giật. **Quy tắc thiết kế: câu trả lời ngắn (≤ ~80 ký tự là lý tưởng).** Hướng xử lý nếu không chấp nhận được: VieNeu v3 Nano (RTF ~0,1–0,2 theo tác giả; **chưa thử**, giọng khác Quốc Tuấn) hoặc TTS trên GPU (cần PyTorch ~3 GB, VRAM chật).

## D-018: Chính sách xác nhận lệnh – an toàn dữ liệu trước, tiện lợi sau
- Trạng thái: Đề xuất, đã cài đặt và kiểm thử.
- Chạy thẳng: lệnh chỉ đọc/di chuyển/lọc khi khớp chính xác hoặc khớp mờ ≥ 92. Hỏi lại bằng lời: mọi khớp mờ < 92; **mọi lệnh đổi dữ liệu** (hoàn tác, ghi vào ô) khi không khớp chính xác; ghi đè ô có dữ liệu hoặc công thức (công thức cần xác nhận riêng). Không hiểu → nói "Tôi chưa hiểu lệnh", không đoán. Trả lời xác nhận không rõ 2 lần → hủy (không bao giờ coi là đồng ý).
- "Hoàn tất" (STT hay nghe nhầm "hoàn tác") luôn hỏi lại. Đọc chính tả KHÔNG BAO GIỜ thành lệnh (D-002), đã có test cho từng câu giống lệnh.
- Hệ quả chưa giải quyết: độ chính xác lệnh tự do chỉ ~60–67% trên giọng máy; cần bộ lệnh chuẩn người dùng học thuộc + gợi ý STT (chỉ small) + đối chiếu mờ tham số với Excel thật. **Mục tiêu 95% chưa đạt, đề xuất đo lại bằng giọng người thật với bộ lệnh chuẩn.**

## D-015: Excel = COM qua pywin32 trực tiếp (không dùng xlwings); đọc bảng ở phía Python; mọi thao tác ghi qua Journal
- Trạng thái: Đề xuất (2026-11-29, bắt đầu Phase 2)
- Lý do: pywin32 (PSF) đủ cho Application/Workbook/Worksheet/Range; xlwings là lớp bọc thêm, có phần PRO phi thương mại (D-007). Chưa có nhu cầu thật cho xlwings.
- Thiết kế:
  1. **Chỉ gắn vào Excel đang chạy** (`GetActiveObject`); không tự mở Excel, không tự lưu file, không đóng workbook.
  2. Tìm kiếm/lọc làm **trong Python** trên bản chụp `UsedRange.Value` (chuẩn hóa tiếng Việt, so mờ), không dùng `Range.Find` (không bỏ dấu/so mờ được).
  3. **Ghi** chỉ vào ô đơn; từ chối khi Excel đang sửa ô, workbook chỉ đọc, sheet bị khóa; ô đã có dữ liệu/công thức cần xác nhận tường minh.
  4. Kiểu giá trị tường minh (`text`/`number`/`date`), vì Excel đang ở locale en-US sẽ tự đổi "05/03/1978" thành ngày *tháng 5* và làm mất số 0 đầu của số điện thoại/mã số thuế. `text` được đặt định dạng `@` khi cần; mọi thay đổi định dạng đều có trong Journal.
  5. **Journal hoàn tác riêng của ứng dụng** (giá trị/công thức/định dạng cũ), vì ghi qua COM xóa lịch sử Ctrl+Z của Excel. Hoàn tác kiểm tra ô chưa bị người dùng sửa sau đó (không thì báo xung đột). Ghi thêm tệp JSONL để khôi phục sau sự cố.
  6. COM chạy trên **một luồng riêng** (STA) với hàng đợi; giao diện/STT/TTS không gọi COM trực tiếp.
  7. Excel bận (đang sửa ô): thử lại ngắn rồi báo `ExcelBusy`, không bỏ qua im lặng.
- **Phát hiện khi triển khai (đều đã đo trên máy này, Excel 2021 x64, Windows 10, locale en-US):**
  - `GetActiveObject("Excel.Application")` **không thấy Excel vừa mở** cho tới khi cửa sổ Excel được kích hoạt (lỗi `MK_E_UNAVAILABLE` −2147221021). Đã thêm đường dự phòng lấy đối tượng từ cửa sổ workbook (`AccessibleObjectFromWindow`), kiểm chứng trên Excel thật: gắn được. Hệ quả: Excel đang ở màn hình bắt đầu (chưa có workbook) vẫn không gắn được → báo "chưa mở file".
  - **Ghi `datetime` qua `.Value` làm lệch ngày** (pywin32 đổi giờ địa phương UTC+7 → UTC: 12/03/1985 thành 11/03/1985 17:00). Đường đọc đúng. → ghi ngày bằng số serial qua `Value2` (kiểu `date` của controller làm đúng như vậy).
  - COM động **bỏ qua tham số tên ở `Workbooks.Open(ReadOnly=True)`** (phải truyền vị trí) và **không gọi được `Range.Address(False, False)`** (dùng `.Address` rồi bỏ `$`).
  - `_restore` luôn đặt `NumberFormat` làm hỏng hoàn tác trên sheet bảo vệ → chỉ đặt khi khác.
  - Đóng/thoát Excel bằng thông điệp cửa sổ có thể bật hộp thoại chặn mọi cuộc gọi COM (`Call was rejected by callee`) – `ExcelBusy` xử lý đúng trường hợp này.

## Phase 1 đã đóng (2026-11-29) – các quyết định D-011, D-011b, D-012, D-012b được người dùng duyệt đóng phase theo đề xuất
Các mục còn mở, đã ghi vào ROADMAP: số liệu STT trên giọng thật, license cuBLAS/cuDNN (NVIDIA), module ITN (D-013), đối chiếu họ tên với Excel (D-014, chưa kiểm chứng), người dùng nghe giọng TTS.

## D-011b: Cập nhật D-011 sau phiên 120 câu (2026-11-29, giọng Quốc Tuấn theo chỉ đạo người dùng)
- STT chính: **PhoWhisper-small int8 trên GPU, beam 1** (WER 2,2%, trễ TB 1,0 s / max 1,7 s; beam 5 cho 2,3% và 1,1 s/2,1 s – không lợi hơn). Dự phòng: PhoWhisper-tiny int8 trên CPU (WER 4,1%, 0,9 s). Loại: medium (4,1 s, max 9,1 s), Whisper chung, Vosk, `hotwords` danh mục dài.
- Rủi ro đã biết: số liệu từ giọng máy; chênh với giọng thật chưa đo (4 câu thật: 7,4% so với 2,3% của giọng máy cho PhoWhisper-small).

## D-014: Sửa họ tên bằng đối chiếu mờ với cột tên trong Excel (có xác nhận)
- Trạng thái: Đề xuất; **chưa kiểm chứng** trên bảng thật.
- Bằng chứng: tên đúng 84,8% → 97,8% (small) và 73,9% → 100% (tiny) với danh sách 46 tên, ngưỡng 80 (xem BENCHMARK.md và các giới hạn).
- Quyết định đề xuất: danh sách tên lấy từ bảng Excel đang mở; kết quả sửa hiển thị cho người dùng xác nhận; không sửa im lặng. Khi ghi vào Excel luôn giữ nguyên văn STT nếu người dùng từ chối.

## D-013: Cần module chuyển lời nói → chữ viết (ITN) tách khỏi STT; chấm STT theo lời đã đọc
- Trạng thái: **Đã cài đặt (2026-11-30, `vea/text/itn.py`)**: số đếm, tiền, %, thập phân, ngày tháng, điện thoại/mã số, mã chữ+số, số hiệu văn bản theo từ điển (QĐ-UBND…), email, địa chỉ ô; mọi chỗ đã đổi được báo lại để người dùng hoàn về nguyên văn. Đo ở BENCHMARK (Phase 3).
- (Đề xuất ban đầu 2026-11-29 giữ bên dưới.)
- Bằng chứng: trên 120 câu tổng hợp, STT nghe đúng số/ngày/tiền/mã (WER nhóm SO 0,9%) nhưng luôn trả về chữ ("mười lăm tháng mười hai…"), không phải "15/12/2026". Excel cần dạng viết.
- Quyết định đề xuất: thêm bước ITN theo luật (số đọc → chữ số, ngày tháng, tiền "triệu/nghìn", số điện thoại, "en vê không một hai năm" → NV0125, "a còng" → @, ký hiệu văn bản dùng từ điển viết tắt trong `data/lexicon/`). Dictation phải cho người dùng **xem và sửa trước khi ghi vào Excel** (đã có trong yêu cầu) vì ITN có thể sai.
- Hệ quả benchmark: WER/thực thể tính theo lời đã đọc; mục tiêu "ngày/tiền ≥ 95%" chỉ đánh giá được sau khi có ITN. Đây là việc của Phase 3 (Command/Dictation processor), chưa làm.

## D-012b: Giọng trợ lý – ứng viên Quốc Tuấn (nam, Bắc, "tự nhiên")
- Trạng thái: Đề xuất, chờ người dùng nghe (2026-11-29). Người dùng muốn giọng **trợ lý** đọc câu trả lời, không phải giọng quảng cáo; VieNeu v3 Turbo không chọn được phong cách (tham số `style` bị bỏ qua). Round-trip STT: Quốc Tuấn 2,1% (Minh Đức 0,7% là phương án rõ lời hơn nhưng đọc chậm hơn).

## D-009: Từ điển văn thư là dữ liệu CSV, không hard-code
- Trạng thái: Đề xuất
- Quyết định: Mỗi file CSV trong `data/lexicon/` là một nhóm (term, aliases, abbreviation, notes). Thêm nhóm/mục không cần sửa code. Dùng cho gợi ý STT và chuẩn hóa ký hiệu từ B1.

## D-024: Rà soát toàn bộ trước khi dùng thật (2026-12-03)
- Chuyển số: "tư, linh, lẻ, lăm, nhăm, mốt" chỉ là số khi đứng đúng vị trí (trước đó "chị Linh" → "chị 0", "đầu tư năm nay" → "đầu 45 nay").
- "Đồng ý" so có dấu theo danh sách đóng ("u", "cỏ" không còn là đồng ý; "ừ" cũng không). Từ chối vẫn bỏ dấu.
- Câu hỏi xác nhận hết hạn sau 45 s; ô/bảng đổi sau khi hỏi thì không thực hiện.
- Hoàn tác bằng giọng thao tác của lần mở trước hoặc ở file/trang khác: hỏi trước.
- Hoàn tác file: hoặc hết hoặc không; không trả lại được thì vẫn ghi nhật ký.
- Phím giữ quá 60 s bị cắt. Tên riêng theo bảng chỉ áp cho ô ≤ 10 từ, không vắt qua dấu câu.
- Giới hạn còn lại: "một trăm tư", "hai nghìn tư" chưa chuyển đúng (ra "100 tư"); "một mốt" bị đọc thành 11.
- Các bài trong `tests/test_audit.py` viết theo chính lỗi tìm được: chỉ chống tái phát, không phải số đo tổng quát.
- Bổ sung (vòng soát thứ hai): "năm" là đơn vị thời gian không còn bị đọc thành chữ số 5 ("thời hạn hai năm" trước đó ghi "thời hạn 25"); thêm "ô dê hai", "ô d 4", "mở kết quả hai".
- Còn lại: "mười năm người", "thời gian mười năm" giữ nguyên chữ; lệnh "… xuống mười năm" không nhận (cần nói "mười lăm"); "hai năm triệu" chuyển sai ("hai 5.000.000").
- Vòng 3 (2026-12-03): số nói tắt ("một trăm tư" = 140, "một triệu hai" = 1.200.000 – trước đó ra 1.000.002, "hai lăm triệu" = 25.000.000); "một mốt" không còn là 11; "xuống mười năm" = 15.
- Ghi qua COM không bị Excel chặn theo Data Validation: nay tự kiểm tra sau khi ghi, sai thì khôi phục và báo. Danh sách gõ tay tự so (COM báo sai khi dấu ngăn cách vùng miền khác ","); loại quy tắc khác dùng `Validation.Value`.
- Đóng ứng dụng chỉ lưu vị trí cửa sổ (trước đó lưu đè cả file cài đặt, làm mất thư mục kho đã đặt khi ứng dụng đang chạy).
- Kho: không mở rộng sang trang 2+ và .xls/.doc/.pdf – đo trên kho thật: 0 file có bảng mục lục ở trang 2+, 12 file .xls/.doc/.pdf.
- Vòng 4 – chạy mọi luồng bằng câu gõ (88 bước, `bench/flows_text.py`, kết quả `docs/kiem_thu_bang_chu.md`). Lỗi thật tìm được và đã sửa: "lọc theo phòng ban kế toán" tách nhầm cột "phòng ban kế"; câu hỏi đổi STT đọc số ký hiệu thay vì tên văn bản; câu hỏi lại khi khớp mờ đọc chữ không dấu ("hoan tac"); kiểm tra hồ sơ không phát hiện văn bản nhập trùng → thêm loại "Số ký hiệu lặp lại (cần xem)" (kho thật: 346 nhóm trong 66 hồ sơ; chỉ báo cáo, không sửa).

## D-025: Hồ sơ GPMB – sửa từng dòng trong ô danh mục của một hộ (2026-12-04)
Bối cảnh: thư mục GPMB ghi mỗi hộ một dòng, ô Trích yếu là danh mục ~20 mục nhiều dòng ("- Thông báo thu hồi đất (633/TB-UBND): 3 bản"). Đo trên 142 ô thật (2 file): 95/139 hộ có danh mục giống hộ ngay trên; cách viết số hiệu không thống nhất (trong ngoặc 475 dòng, sau dấu hai chấm 295, lẫn trong nhãn 5).
Quyết định:
- `vea/text/gpmb.py` đọc ô thành các dòng; mọi sửa đổi chỉ thay phần giá trị của MỘT dòng, giữ nguyên cách viết của dòng đó và mọi dòng khác (không tự chuẩn hóa dữ liệu người dùng). Số hiệu của dòng = số sau dấu hai chấm hoặc trong ngoặc cuối nhãn; số lẫn giữa nhãn ("phúc đáp công văn số 1069/…") là văn bản được nhắc tới, không bị thay. Ngày (10/06/2024) không bị coi là số hiệu.
- Lệnh: "thêm hộ <tên>" (dòng trống ngay dưới hộ cuối; chép danh mục hộ trên, bỏ số hiệu/diện tích/xứ đồng/ghi chú lạc, giữ số bản; STT +1 giữ kiểu "07"→"08"; luôn hỏi; ghi STT+tên+danh mục một nhóm, hoàn tác một lần; từ chối nếu dòng đích có dữ liệu). "diện tích 432", "xứ đồng …", "<văn bản> số 5735", "<mục> N bản": mục đang trống thì ghi luôn, đã có giá trị thì hỏi; "bỏ mục …" luôn hỏi. "đọc hộ này"/"đọc dòng" (dòng GPMB đọc tóm tắt), "hộ này còn thiếu gì".
- Tìm mục theo lời: trùng nhãn > khớp phần đầu > khớp mờ; hiểu chữ viết tắt trong nhãn (QĐ, BB, TB, UBND). Hai mục cùng khớp → hỏi lại bằng phần khác nhau ("kèm theo biên bản thẩm định; kèm theo thông báo"), không đoán.
- Ô nhiều dòng bắt đầu bằng "-" không bị đổi định dạng sang Text (Excel giữ là chữ; kiểm tra đọc lại vẫn chặn nếu Excel đổi nội dung).
- Báo cáo kiểm tra: dòng hộ GPMB không bị báo "thiếu ngày tháng" (trước đây ~140 cảnh báo sai), thay bằng "Hộ GPMB còn thiếu mục".
Đo: đọc–sửa–đọc lại trên 142 ô thật: 0 dòng sai. Tìm mục với 18 cách gọi thường gặp trên 142 ô: phần lớn chọn đúng ngay; hỏi lại khi hộ có nhiều mục "Dự thảo phương án…" (34/142) – đúng ý đồ.
Giới hạn: chưa chạy trên file GPMB thật bằng giọng nói; câu "Báo cáo thẩm định E-HSMT gói thầu số 01" (3/58 106 trích yếu trong kho) bị hiểu là lệnh GPMB nếu đọc ở chế độ lệnh – trình xử lý từ chối vì không có mục tương ứng, không ghi gì.

## D-026: Câu lệnh tự nhiên – bỏ từ đệm, câu hỏi (2026-12-04)
- Khi không khớp lệnh, bỏ từ đệm ở đầu/cuối ("cho tôi", "giúp tôi", "thôi", "đi", "nữa", "nhé", "với"…) rồi khớp lại. So CÓ dấu nên "hộ" (hộ GPMB) không bị bỏ như "hộ tôi". Chỉ áp dụng ở chế độ lệnh (chính tả không bao giờ qua bộ phân tích).
- Thêm dạng câu hỏi: "ô này ghi gì", "ai/những ai chưa có …", "tôi có thể nói những gì"; "bỏ hết bộ lọc", "hiện lại tất cả", "dịch sang phải", "xuống thêm một dòng", "đọc cho tôi nghe dòng …", "tạm dừng lại", "hướng dẫn sử dụng".
- Đo theo quy tắc trung thực: tập DEV 30 câu + TEST 30 câu viết trước khi sửa (`bench/cmd_text_eval.py`). Kết quả ở BENCHMARK.


## D-027: Viết lại `vea/reports/` (2026-12-05, người dùng yêu cầu)
- Bối cảnh: mã gốc chưa bao giờ vào Git vì `.gitignore` có dòng `reports/` (khớp cả package). Máy cũ không lấy lại được. Đã sửa thành `/reports/`.
- Quyết định: viết mới theo các test và chỗ gọi hiện có; chỉ đọc chỉ mục kho, chỉ tạo file mới (mở chế độ `x`), mọi chuỗi ghi dạng chữ.
- **Không phải bản gốc:** các số đo trên kho thật ở MO_RONG.md và D-024 thuộc bản cũ, chưa đo lại với bản này.
- Giới hạn: chỉ mục không giữ dòng "Khuyết"/dòng chỉ có STT nên các số đó có thể bị báo "thiếu số thứ tự"; "Số ký hiệu lặp lại" nghĩa là trùng cả số ký hiệu và ngày trong một hồ sơ.

## D-028: OCR – gói độc lập, so sánh trước khi chốt (2026-12-05)
- `vea/ocr/` chỉ nhận ảnh và trả dòng + hộp + độ tin cậy; không import Excel, UI, giọng nói, AI (có test). Ảnh đưa cho Tesseract qua stdin, không ghi file tạm.
- **Chưa chốt bộ đọc.** Ứng viên dẫn đầu tạm thời: Tesseract `vie` (nhanh, không thêm thư viện nặng). Loại mô hình đọc chữ của RapidOCR cho tiếng Việt (thiếu bộ ký tự); phần tìm vùng chữ của nó vẫn là ứng viên.
- RapidOCR để ở môi trường riêng `.venv_ocr` (`requirements-ocr.lock.txt`); ứng dụng không phụ thuộc.
- Chỉ chốt sau khi đo trên ảnh chụp thật bằng camera sẽ dùng.

## D-029: Rút trường bằng quy tắc, không đoán (2026-12-05)
- `vea/rules/`: quy tắc trong `data/ocr_rules/muc_luc.json` (phương pháp: regex, từ khóa, ngày, cơ quan, trích yếu, công văn; thứ tự = ưu tiên). Chỉ phụ thuộc `vea.ocr`.
- Vị trí tính theo quốc hiệu/tiêu ngữ, không theo tọa độ khung. Không thấy quốc hiệu → các trường đầu trang để trống (hợp đồng, hóa đơn… sẽ như vậy).
- Ba trạng thái: đủ tin / cần xem / trống. Trích yếu và tên cơ quan tự viết hoa luôn là "cần xem".
- Tên cơ quan chỉ sửa dấu theo bảng khi khóa bỏ dấu trùng khít và duy nhất; không bao giờ sửa chữ số.
- Nhiều khung: số ký hiệu và ngày khác nhau giữa các khung → để trống, đưa phương án.
- "Số lượng bản" và "Ghi chú" (loại) không lấy từ OCR: nhập bằng giọng ở giai đoạn 5.

## D-030: Sửa dấu theo cụm từ, ngày luôn phải soát (2026-12-05)
- `vea/rules/lexicon.py`: chỉ đổi dấu, cụm ≥ 2 chữ, khóa bỏ dấu trùng khít và từ điển có một cách viết; không đụng chữ số. Từ điển = `data/ocr_rules/cum_tu.txt` + cột Tác giả/Trích yếu của mục lục (`--known`). Giá trị đã sửa luôn "cần xem", bản OCR đọc nằm ở phương án khác.
- Danh sách địa danh hiện chỉ có tỉnh (trước sáp nhập 2025) và quận huyện Hà Nội.
- Viết hoa tên cơ quan theo mẫu của người dùng ("UBND Huyện …", "Thành phố", "Bộ Xây dựng").
- Ngày: không bao giờ "đủ tin" (độ tin cậy OCR không phân biệt được chữ số đọc nhầm).
- Quốc hiệu dính với tên cơ quan được tách trong `Layout` (không sửa cách đọc của Tesseract); riêng "từ" chỉ gồm nét gạch bị bỏ khi đọc TSV.

## D-031: Cụm từ học từ văn bản công khai; đọc lại số/ngày (2026-12-05)
- Không huấn luyện mô hình. `bench.build_lexicon` gom cụm 2–3 chữ từ lớp chữ PDF (≥ 3 văn bản, ≥ 2 trang nguồn) → `data/ocr_rules/cum_tu_hoc.txt`. Không đọc bộ chấm.
- Cụm 2 chữ học được chỉ để nhận ra chữ đúng/nhập nhằng; cụm 3 chữ mới được thay. Danh sách soạn tay và mục lục của người dùng được thay như D-030.
- `vea/rules/verify.py`: số ký hiệu và ngày được cắt riêng, phóng 2× đọc lại; hai lần khác nhau → để trống, đưa phương án; đọc lại không ra → "cần xem". Chấp nhận mất một số giá trị đúng để bớt giá trị sai.

## D-032: Theo văn phong mục lục; sửa dấu theo từng cột; đọc lại số ký hiệu nhiều cỡ (2026-12-29)
- **Văn phong mục lục:** từ cột Tác giả suy ra viết tắt/viết đủ ("UBND" hay "Ủy ban nhân dân") và kiểu viết hoa ("Huyện"/"huyện"). Đối chiếu coi hai kiểu là một tên. Từ cột Trích yếu lấy các loại văn bản xuất hiện ≥ 2 lần để nhận tiêu đề khi trang không có quốc hiệu (luôn "cần xem"). Số liệu từ 24 mục lục thật: 29% dòng là văn bản có số ký hiệu, 70% là hồ sơ đấu giá/biên bản/giấy ủy quyền gần như không có số; phần lớn file viết đủ tên cơ quan, chỉ file 53 viết tắt.
- **Sửa dấu theo từng cột:** mỗi trường chỉ dùng giá trị của đúng cột đó. Lý do: “Đông Nam Á” ở cột Tác giả của mục lục 53 làm “lao động năm 2024” thành “nam” trong trích yếu (bộ `thi`, trích yếu đúng 40 → 36). Có test giữ lại.
- **Đọc lại số ký hiệu ở 3 cỡ phóng (1,5/2/3)**, đặt qua `verify_scales` trong file quy tắc; chỉ tin khi mọi lần khớp. Ngưỡng tin cậy số ký hiệu 0,9. Ngày giữ một lần ở cỡ 2 (ngày vốn luôn "cần xem").
- Số liệu và giới hạn: xem BENCHMARK.md mục “Bước A, B (2026-12-29)”.

## D-033: Chữ viết tay – chỉ cảnh báo và cho nhìn ảnh, không cố đọc (2026-12-29)
- Đo trước khi làm: Tesseract `vie` đọc đúng 0% trên 70 từ viết tay thật (HAT2023, tải từ Hugging Face, chỉ dùng đo cục bộ), 36/70 không ra gì. Vì vậy không ép bộ đọc hiện tại đọc chữ tay.
- `vea/rules/handwriting.py`: nhận biết vùng có vẻ viết tay bằng đặc trưng hình dạng nét (hồi quy logistic nhỏ, trọng số `data/ocr_rules/chu_tay.json`, huấn luyện bằng `bench.hand_fit`). Không thêm thư viện (OpenCV/NumPy/SciPy đã có). Giá trị bị đánh dấu luôn “cần xem” (không bao giờ “đủ tin”), kèm lý do; một khung thấy chữ tay là đủ (consensus).
- Chỉ áp dụng cho trường có `detect_handwriting` (số ký hiệu, ngày): đo trên chữ in, bộ này nhầm 68% ở tên cơ quan (chữ hoa đậm, hai dòng) nên không dùng ở đó.
- Hiển thị: ảnh có hộp được nối thêm dải ảnh cắt của vùng bị đánh dấu. Khi số hoặc ngày TRỐNG (trường hợp thường gặp với chữ tay), hiện ảnh cắt **dải đầu trang** dưới quốc hiệu để người dùng nhìn và nhập. Dải chỉ là vùng gợi ý, không khẳng định có chữ tay.
- Nhập chữ tay bằng giọng nói: dùng luồng nhập ô sẵn có (STT + xác nhận); chưa thêm gì ở bước này.
- Giới hạn: bỏ sót vẫn có; dữ liệu huấn luyện nhỏ (50 từ tay, từng từ chứ không phải biểu mẫu).

## D-034: Không thử Ollama / mô hình ảnh để đọc chữ tay (2026-12-29)
- Quyết định theo dự đoán, KHÔNG có số đo: chưa cài, chưa chạy mô hình nào.
- Lý do: (1) giá trị chữ tay vốn luôn “cần xem” và người dùng phải nhìn ảnh cắt, nên mô hình chỉ tiết kiệm công gõ, không giảm bước soát; (2) mô hình hay điền chữ “hợp lý” nên dễ khiến người dùng xác nhận nhầm, trái yêu cầu “không nhầm”; (3) máy: RAM trống dưới 2 GB khi Docker/WSL và BlueStacks chạy, GPU 3 GB đã dùng 2 GB nên phải chạy CPU, ước 10–40 giây một ảnh (chưa đo) so với vài giây khi đọc bằng giọng; (4) số đo công khai duy nhất tìm được: mô hình VLM 1,2B tinh chỉnh cho chữ tay tiếng Việt đạt lỗi ký tự 22%, khớp nguyên chuỗi 5%.
- Mở lại khi: có ảnh biểu mẫu viết tay thật của người dùng (số/ngày điền tay) để đo, và máy còn ≥ 6 GB RAM trống thường xuyên.

## D-035: Hồ sơ làm việc – quét văn bản điền thẳng một dòng mục lục (2026-12-29)
- Theo yêu cầu người dùng: bấm “Lưu tạm” (hoặc phím tắt, mặc định Pause, chỉ hoạt động khi cửa sổ Quét đang mở) → camera chụp 3 khung TRONG BỘ NHỚ (không lưu ảnh) → đọc → điền luôn một dòng mới; sai thì người dùng sửa hoặc Hoàn tác.
- An toàn giữ nguyên: chỉ ghi vào ô TRỐNG của dòng mới dưới dữ liệu, một nhóm hoàn tác (`ExcelController.write_cells`), từ chối khi sheet khóa hoặc ô đã có dữ liệu, không bao giờ Save/Close. Ô máy không chắc có ⚠ trong danh sách kết quả. Không dùng LLM/API.
- Cấu hình bằng DỮ LIỆU, không sửa mã: `Profile` (data/profiles_local/*.json, không đưa lên git) = mẫu mục lục (cột, kiểu, tên gọi khác, trường lấy từ văn bản, cách điền) + trường tự thêm (theo nhãn / mẫu chữ) + tùy chọn camera. Thư viện trường `data/ocr_rules/thu_vien_truong.json` (7 trường; 4 trường đã đo, `loai_van_ban`, `dia_danh`, `kinh_gui` CHƯA đo nên luôn “cần xem”). Trường tự thêm luôn “cần xem”.
- “Học từ mục lục .xlsx” (chỉ đọc) tự nhận tiêu đề, kiểu cột, cột chỉ có vài giá trị, giá trị mặc định, cách viết tên cơ quan. Không có phân loại loại văn bản tự động; văn bản không có quốc hiệu chỉ có quy tắc dự phòng (số, ngày, loại văn bản) và luôn “cần xem”.
- Dạy bằng ví dụ (`vea/scan/teach.py`): người dùng kéo khung chuột quanh vùng trên ảnh mẫu (từ file hoặc chụp camera, không ghi ảnh) → lưu vùng theo tỉ lệ so với khung chứa toàn bộ chữ của trang. Chỉ hợp biểu mẫu có bố cục cố định (kiểm thử: chữ lệch 40×25 điểm vẫn lấy đúng); không hợp văn bản bố cục đổi từng trang.
- Chưa làm: đo hợp đồng/biên bản/hóa đơn (G4 mới có cơ chế, không có mẫu công khai đã chấm); chưa đo bằng ảnh camera thật.

## D-036: Sửa dấu không áp dụng một nửa cụm; tên cơ quan mặc định theo mục lục thật (2026-12-29)
- Lỗi: “nhân dân phường X” bị đổi thành “…phượng…” vì cặp không dấu “dan phuong” trùng địa danh “Đan Phượng” trong danh sách cụm từ; chữ “dân” đã được khóa là đúng nên chỉ chữ “phường” bị đổi.
- Sửa: `Lexicon.fix` bỏ cả cụm khi cụm đòi đổi một chữ đã được xác nhận đúng. Thử cách rộng hơn (bỏ mọi cụm chồng lên chữ đã khóa) làm tác giả đúng bộ `web` tụt 66 → 21 nên KHÔNG dùng. Sau cách hẹp: số đếm 4 bộ ảnh không đổi, ca “phường” đúng, test hồi quy thất bại trên mã cũ.
- Mặc định hồ sơ “Mẫu 8 cột”: viết đủ, hoa chữ đầu câu (“Ủy ban nhân dân huyện X”), theo 22 mục lục thật (161 dòng viết đủ, 10 dòng “UBND”). `Uỷ` → `Ủy` (không dòng thật nào viết “Uỷ”); OCR trả dấu rời (NFD) được đưa về NFC trước khi so từ điển.
- Còn lại: OCR đọc sai dấu (“PHÓ”, “Hái An”) vẫn sai nhưng có ⚠.


## D-037: Phóng ảnh theo cỡ chữ; chưa nắn ảnh nghiêng; không dùng tessdata_best (2026-12-30)
- Đo bằng số ký tự người dùng phải gõ/sửa (bench.keystrokes), không chỉ đếm đúng/sai: người chỉnh lý hồ sơ mất thời gian nhất ở gõ trích yếu (70% ký tự).
- Áp dụng: `TesseractEngine(small_text=23)`: trung vị chiều cao dòng (dòng ≥ 8 ký tự) dưới 23 px thì đọc lại phóng 2×; bật mặc định cho luồng quét qua tùy chọn hồ sơ `small_text` (0 = tắt). Lý do không phóng cố định: làm ảnh mờ tệ đi (136 → 372). Tọa độ vẫn tính theo ảnh gốc (có test).
- Rủi ro đã biết: ngưỡng 23 px chọn từ chính bộ ảnh đo (dựng từ PDF). Camera ở khoảng cách khác có thể cần ngưỡng khác; chỉ phép thử bằng khung hình thật mới biết. Mở lại khi có số đo camera.
- Chưa áp dụng: dò trang giấy và nắn thẳng (B). Trên ảnh dựng giảm 43% ký tự phải sửa của kiểu nghiêng nhưng đó là trường hợp dễ nhất của dò trang; dò sai trên ảnh thật có thể cắt mất đầu trang (mất dữ liệu im lặng). Điều kiện mở lại: có khung hình camera thật; khi áp dụng phải có chốt chặn (không đủ tin → giữ ảnh gốc).
- Không dùng: `tessdata_best` (kém hơn và chậm hơn trên bộ đo). Tệp tải về nằm ở `models/tessdata_best/` (Git bỏ qua); chọn lại bằng biến `VEA_TESSDATA` hoặc `--tessdata` nếu muốn thử.
