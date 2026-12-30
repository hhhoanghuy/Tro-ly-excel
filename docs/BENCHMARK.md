# BENCHMARK — Kế hoạch và kết quả thử nghiệm

Trạng thái: B0 xong (công cụ + bộ câu). Chưa chạy model nào.

## 1. Bộ dữ liệu kiểm thử

File: `data/testset/sentences.csv` (UTF-8, mở được bằng Excel). 120 câu, toàn bộ dữ liệu giả lập.

| Nhóm | Nội dung | Số câu |
|---|---|---|
| HC | Văn bản hành chính thông thường | 30 |
| TEN | Họ tên tiếng Việt | 25 |
| SO | Ngày tháng, số tiền, số điện thoại | 20 |
| MA | Mã nhân viên, mã số thuế, ký hiệu văn bản | 15 |
| DC | Địa chỉ, phòng ban, chức vụ | 15 |
| LENH | Lệnh tìm kiếm, đọc, điều khiển Excel | 15 |

Cột: `id`, `group`, `text` (nội dung chuẩn – dạng viết sẽ ghi vào Excel), `spoken` (cách đọc khi khác `text`, có ở 43 câu), `entities` (thực thể bắt buộc đúng, phân tách `|`; câu lệnh dùng `intent:...`, `query:...`), `notes` (vị trí dễ nhầm).
Tổng 171 thực thể. Kiểm tra: `python -m bench.dataset validate`.

Trọng tâm gây nhầm đã đưa vào: tr/ch, s/x, d/gi/r, n/l (giọng Bắc); tên chỉ khác dấu (An/Ân/Ấn); Chánh/Chính; ký hiệu văn bản có `/` `-` không đọc ra được; số có hàng 0 ở giữa; "hai mốt", "ba nhăm".

Bản ghi: `recordings/<phiên>/<id>.wav` + `manifest.csv`. Đặt tên phiên `spk01_quiet` (yên tĩnh), `spk01_noisy` (có tạp âm, ghi một phần bộ câu).

## 2. Chỉ số đo

- **WER / CER** cho nhóm Dictation (HC, TEN, SO, MA, DC) – không tính câu lệnh.
- **Độ chính xác thực thể**: thực thể phải xuất hiện nguyên vẹn. Số/mã so sau khi bỏ khoảng trắng và dấu phân cách; chữ so theo ranh giới từ.
- **Độ chính xác câu lệnh** (LENH): đúng intent và tham số – tính từ Phase 3 khi có Command Parser. Ở B1–B3 chỉ đo tham số có được nhận diện đúng hay không.
- **Thời gian xử lý**: đo từ lúc kết thúc ghi âm đến khi có văn bản; không tính thời gian nói.
- **Tài nguyên** (báo cáo riêng): RAM đỉnh, VRAM, % CPU, thời gian nạp model lần đầu, dung lượng đĩa.

Chuẩn hóa trước khi so (`bench/textnorm.py`): NFC, vị trí dấu thanh cũ/mới (hoà→hòa, uỷ→ủy), chữ thường, bỏ dấu câu. **Không** bỏ dấu thanh, không đổi y/i. Chưa chuẩn hóa số ↔ chữ (thiết kế ở B1 khi có đầu ra thật).

## 3. Mục tiêu nghiệm thu (đã duyệt 2026-11-22)

Mục tiêu benchmark, không phải cam kết. Không điều chỉnh ngưỡng để kết quả trông tốt hơn; nếu không đạt thì phân tích nguyên nhân và đề xuất phương án khác.

| Chỉ tiêu | Mục tiêu |
|---|---:|
| WER tiếng Việt (Dictation) | ≤ 10% |
| Nhận diện tên người, ngày tháng, số tiền | ≥ 95% |
| Thời gian xử lý câu nói 5 giây (sau khi thả nút) | ≤ 3 giây |
| Độ chính xác câu lệnh Excel | ≥ 95% |
| TTS | Đọc tiếng Việt tự nhiên, rõ ràng (người dùng chấm 1–5) |
| RAM tổng ứng dụng khi hoạt động | ≤ 3 GB |

## 4. Ma trận thử nghiệm

| # | Cấu hình | Ưu tiên |
|---|---|---|
| S1 | faster-whisper + Whisper small, CPU int8 (mốc so sánh) | Bắt buộc |
| S2 | faster-whisper + PhoWhisper-small (chuyển CT2), CPU int8 | Bắt buộc |
| S3 | faster-whisper + PhoWhisper-medium (chuyển CT2), CPU int8 | Bắt buộc |
| S4 | Vosk vn-0.4 tự do + có grammar lệnh | Bắt buộc |
| S5 | S2/S3 trên GPU GTX 1050 | Tùy chọn |
| S6 | Qwen3-ASR-0.6B CPU | Chỉ khi S2/S3 không đạt |
| T1 | VieNeu-TTS v3 Turbo, CPU fp32 | Bắt buộc |
| T2 | Piper vi_VN-vais1000-medium (tùy chọn, GPL – không bắt buộc) | Tham khảo |

## 5. Kết quả

### B0 – Thiết bị ghi âm (2026-11-22, micro Realtek Microphone Array của laptop)

| Host API | Mở stream | Dữ liệu | Nền ồn | Ghi chú |
|---|---|---|---|---|
| **WASAPI** (đã chọn) | 48 kHz, 1 kênh | Có | −53 dBFS | 20 lần mở/đóng: 0 lỗi, mở TB 85 ms; ghi liên tục 60 s: đủ 60,14 s, 0 overflow |
| MME | 44,1 kHz, 1 kênh | Có | −54 dBFS | 10 lần mở/đóng: 0 lỗi; liên tục 30 s: 0 overflow |
| DirectSound | 44,1 kHz | Có | −55 dBFS | Chỉ thử ngắn |
| WDM-KS | mở được | **0 mẫu** | — | Không dùng được – công cụ đã cảnh báo và loại khỏi lựa chọn mặc định |
| Voicemeeter (ảo) | mở được | Im lặng tuyệt đối | — | Không có nguồn được định tuyến vào; công cụ đã cảnh báo |
| Tai nghe Bluetooth (HFP) | — | — | — | 8 kHz, dưới chuẩn 16 kHz – công cụ đã cảnh báo |

Tiếng nói thật (HC001–HC004, giọng người dùng, sau khi cắt tiếng phím): giọng −29 dBFS, nền ồn −48 dBFS, SNR 17–20 dB. Còn cảnh báo thả phím sát âm cuối ở 3/4 câu (do thói quen thao tác).

### B1–B5 tổng hợp (2026-11-29) – cùng 4 câu HC001–HC004, mỗi câu đo 2–3 lần lấy lần nhanh nhất

**Cảnh báo mẫu nhỏ:** n = 4 câu (66 từ). Một từ sai ≈ 1,5% WER; entity chỉ 6 mục (1 mục = 16,7%). Đủ để loại cấu hình quá chậm hoặc sai hàng loạt, **chưa đủ để xếp hạng cấu hình gần nhau** (ví dụ tiny > base chỉ là nhiễu). Phải chạy lại trên đủ 120 câu.

| # | Cấu hình | Thiết bị | WER | Thực thể | Độ trễ TB (câu ~5 s) | RAM đỉnh | VRAM thêm | Mục tiêu ≤ 3 s |
|---|---|---|---:|---:|---:|---:|---:|:--:|
| S1 | Whisper small (chung), beam 5 | CPU int8 | 30,9% | 1/6 | 5,7 s | 607 MB | — | ✗ |
| S1 | Whisper small (chung), beam 1 | CPU int8 | 33,8% | — | 4,4 s | 590 MB | — | ✗ |
| S2 | PhoWhisper-small, beam 1 | CPU int8 | 7,4% | 5/6 | 4,7 s | 576 MB | — | ✗ |
| S2 | PhoWhisper-small, beam 5 | CPU int8 | 7,4% | 5/6 | 5,2 s | 578 MB | — | ✗ |
| S2 | PhoWhisper-base, beam 1 | CPU int8 | 19,1% | 3/6 | 1,5 s | 351 MB | — | ✓ |
| S2 | PhoWhisper-tiny, beam 1 | CPU int8 | 10,3% | 3/6 | **0,9 s** | 283 MB | — | ✓ |
| **S5** | **PhoWhisper-small, beam 1** | **GPU int8** | 8,8% | 5/6 | **1,06 s** | 445 MB | 340 MB | ✓ |
| **S5** | **PhoWhisper-small, beam 5** | **GPU int8** | **7,4%** | 5/6 | **1,20 s** | — | 340 MB | ✓ |
| S5 | PhoWhisper-medium, beam 1 | GPU int8 | **5,9%** | 5/6 | 3,02 s | — | 491 MB | ≈ (sát ngưỡng) |
| S5 | PhoWhisper-tiny, beam 1 | GPU int8 | 14,7% | 2/6 | 0,31 s | 443 MB | 116 MB | ✓ |
| S4 | Vosk vn-0.4 (từ vựng tự do) | CPU | **98,5%** | 0/6 | 0,57 s sau khi thả (streaming) | 287 MB | — | ✓ nhưng vô dụng |

Đã xác minh bằng số đo:
1. **Độ chính xác tiếng Việt do model quyết định:** cùng kiến trúc, cùng CPU, PhoWhisper-small giảm WER từ ~31–34% xuống ~7% so với Whisper small chung. Lỗi còn lại của PhoWhisper: "tổng kết" → "tập kết", "thành phố/thủ phòng" ← "các phòng" (HC003).
2. **Tốc độ trên CPU này bị giới hạn bởi kích thước encoder:** small ~4,5–5 s, base 1,5 s, tiny 0,9 s, gần như không đổi theo độ dài câu. (Giả thuyết cửa sổ 30 s cố định chưa kiểm chứng riêng bằng câu ngắn, nhưng kích thước model đã giải thích đủ khác biệt.)
3. **GPU GTX 1050 (2 GB) chạy được ctranslate2 int8** với cuBLAS 12.9 + cuDNN 9.28 cài bằng pip: small nhanh hơn CPU 4,4 lần (4,7 s → 1,06 s) và dùng CPU chỉ ~1 nhân. GPU hỗ trợ `float32, int8, int8_float32` (không có float16 – Pascal).
4. **VRAM là ràng buộc thật:** GPU đã dùng ~0,8–1,1 GB cho màn hình + BlueStacks/ứng dụng khác, còn ~0,9–1,2 GB trống. Small (340 MB) và medium (491 MB) vừa, nhưng khi nhiều ứng dụng nặng cùng chạy có thể hết VRAM → app phải **tự rơi về CPU (tiny)**.
5. **Vosk không dùng được cho đọc chính tả** (từ vựng tự do): kết quả vô nghĩa dù WER công bố 15,7% (trên VIVOS, giọng đọc sạch). Chế độ lệnh dùng ngữ pháp giới hạn **chưa thử** (chưa có bản ghi nhóm LENH) – và vì PhoWhisper-small GPU đã ~1 s nên lợi ích của Vosk rất thấp.

Chưa xác minh / còn thiếu: WER trên 120 câu (mới có 4), đo nhóm TEN/SO/MA (số, mã, ký hiệu), độ chính xác lệnh, độ trễ câu rất ngắn, RAM+VRAM khi STT và TTS chạy cùng lúc, độ ổn định khi GPU bị tranh chấp VRAM, và chế độ `hotwords` từ từ điển.

### Thử trên hồ sơ thật của người dùng (bản sao, 2026-12-02)

3 dòng × 6 ô, giọng Quốc Tuấn → STT small GPU → ITN → ghi vào Excel (điều hướng bằng script, không bằng giọng). File gốc không đổi.
Đúng nội dung 12/18 ô. Sai: 3 ô câu rất ngắn ("Bản gốc" → "bọn gốc"/"bàn gốc", "không hai" → "ốc hai"), 1 ô ngày (STT rớt chữ "năm" → "mùng 5 tháng năm 2026"), "Đông Anh" → "đồng anh", "Photo" → "phô tô".
Lệch quy ước file: chữ ghi ra viết thường toàn bộ; ITN giữ chữ "số" trước ký hiệu ("số 125/QĐ-UBND").
Lỗi đã sửa trước khi thử: ghi ngày/số vào ô định dạng Text sẽ hiện số serial.

Sau khi thêm chỉnh theo cột (`vea/text/column_fit.py`), chạy lại **cùng 18 file âm thanh**: 18/18 đúng. Luật được viết theo chính các lỗi này nên **không phải ước lượng tổng quát**; cần thử trên hồ sơ và câu khác.

### Phase 3 – ITN, lệnh, STT dùng gợi ý, TTS phát (2026-11-30)

Mọi số liệu dưới đây dùng **giọng máy** (Quốc Tuấn) qua STT thật, chưa có giọng người thật; xem giới hạn ở mục "Phiên TỔNG HỢP".

**ITN (lời nói → chữ viết)**, đo bằng thực thể có chữ số của 43 cặp "lời đọc → dạng viết" (`bench.itn_eval`):

| Đầu vào | Đúng | Ghi chú |
|---|---:|---|
| Lời đọc chuẩn (trần của ITN) | 46/48 = 95,8% | Luật được viết sau khi đã xem các câu này → **thiên lệch lạc quan** |
| Đầu ra STT small (GPU) | 45/48 = 93,8% | Lỗi: SO017 quy ước "02/9" so với "2 tháng 9" (bộ mẫu không nhất quán); MA013 mã hợp đồng không có "số <số>" đứng trước; DC007 STT nghe sai "tầng một" |
| Đầu ra STT tiny (CPU) | 43/48 = 89,6% | thêm lỗi STT: "đông" thay "đồng", "tờ chỉnh", "kate" |

Kiểm thử ITN riêng trên 25 câu viết **sau** khi có luật + 15 câu **không được đổi** ("một số người", "thứ năm", "không có"…): qua hết. Chưa có số liệu trên văn bản thật của đơn vị.

**Độ chính xác lệnh** (STT → ITN → bộ phân tích; đúng = đúng intent và tham số), mục tiêu ≥ 95%:

| Tập | Số câu | small | small + gợi ý lệnh | tiny | Ghi chú |
|---|---:|---:|---:|---:|---|
| 15 câu mẫu (đã dùng để viết luật) | 15 | 73,3% → 93,3%* | — | 73,3% → 86,7%* | *sau khi chỉnh luật theo chính các câu này: **không có giá trị tổng quát** |
| 29 câu "held-out" lần 1 | 29 | **72,4%** → 89,7%* | 82,8% → 93,1%* | 72,4% → 93,1%* | số đầu = luật trước khi xem tập này (trung thực); *sau khi vá lỗi luật mà chính tập này lộ ra (đã thành tập phát triển) |
| **30 câu mới hoàn toàn, chạy 1 lần** | 30 | **60,0%** | **66,7%** | **56,7%** | **ước lượng trung thực** về khả năng tổng quát |

→ **Chưa đạt mục tiêu 95%** cho cách nói tự do. Lỗi chia hai loại: (a) luật thiếu cách nói (đã vá 4 chỗ sau khi đo, không dùng tập đó để tuyên bố tiến bộ); (b) **STT nghe sai từ then chốt trong câu ngắn** ("cho tôi xem" → "tụi tôi xem", "lên" → "nguyên", "Trần" → "chần", "Lê" → "lầy", "G5" → "cờ năm") – không sửa được bằng luật.
Kết cục trên 30 câu mới (small): 18 đúng và chạy thẳng · **2 chạy thẳng nhưng SAI (10% số lệnh chạy thẳng)** · 10 không hiểu (người dùng nói lại). Lệnh sai im lặng đều là lệnh **chỉ đọc/di chuyển** với tham số bị STT nghe sai.
**Lệnh ĐỔI DỮ LIỆU:** quét 670 đầu ra STT của câu đọc chính tả → **0** câu bị hiểu thành lệnh, **0** lệnh đổi dữ liệu chạy không hỏi. "Hoàn tác" chỉ chạy thẳng khi nghe đúng "hoàn tác"; "hoàn tất" luôn hỏi lại (STT hay nghe nhầm).

**Gợi ý lệnh cho STT (`initial_prompt` ~25 từ):** small **+10,4 điểm** trên 29 câu (72,4% → 82,8%) và +6,7 trên 30 câu mới; không làm hại đọc chính tả của small (WER 2,35% so với 2,28%). **Tiny + gợi ý = 0%**: chuỗi lặp vô nghĩa ("dòng da di dòng da di…") → **chỉ dùng cho small**, đã cài chốt trong `SttEngine`.

**TTS phát (VieNeu v3 Turbo, CPU, 4 luồng):** âm thanh đầu **0,77–1,23 s** bất kể độ dài; tốc độ tạo **1,5–1,85× chậm hơn thời gian nói** (Phase 1 đo 1,35×; máy đang chạy nhiều ứng dụng). Hệ quả: câu ~40 ký tự có tiếng đầu sau ≈ 2 s, ~80 ký tự ≈ 3,5 s, ~120 ký tự (đọc một dòng) ≈ 4–5 s. Huỷ giữa chừng: dừng sau **0,06 s**, câu kế tiếp có âm thanh đầu sau 0,84 s. TTS **tự đọc đúng** số, ngày, tiền, %, mã (6 câu thử, kiểm bằng STT nghe lại) → không cần bộ chuẩn hóa riêng cho TTS.

### Phiên TỔNG HỢP `synth_quoctuan`: cả 120 câu do giọng TTS Quốc Tuấn đọc (2026-11-29)

**Theo chỉ đạo của người dùng (2026-11-29), giọng Quốc Tuấn đọc thay cho 116 câu chưa ghi và phiên này là bộ kiểm thử STT chính của Phase 1.** Giới hạn cần nhớ: đây là giọng máy sạch, đọc chuẩn, không tạp âm → kết quả **lạc quan hơn giọng người thật**; chưa đo được mức chênh. Bản ghi thật `spk01_quiet` vẫn chỉ có 4/120 câu (đủ để thấy PhoWhisper-small đạt WER 7,4% trên giọng thật, cao hơn 2,3% của giọng máy – gợi ý mức chênh khoảng 3 lần, nhưng chỉ 4 câu). Tạo bằng `bench.synth_dataset` (tạo WAV 16 kHz, đệm lặng 0,5 s đầu/cuối); manifest đánh dấu `capture=synthetic`.

**Sửa cách chấm (phát hiện trong lần chạy này):** trước đó tôi so đầu ra STT với *dạng viết* ("15/12/2026"), trong khi người đọc *"mười lăm tháng mười hai năm hai nghìn không trăm hai mươi sáu"* và STT nghe **đúng** nhưng trả về chữ → nhóm SO/MA bị tính WER 84–115% oan. Nay chấm theo **lời đã đọc** (`--ref spoken`, mặc định); thực thể có chữ số được tách thành "chờ ITN" (chưa chấm). Các kết quả B1–B5 ở trên chỉ gồm HC001–HC004 (không có số) nên không bị ảnh hưởng.

| Cấu hình (120 câu tổng hợp) | WER Dictation | Thực thể chữ (họ tên, địa danh, từ HC) | WER lệnh | Độ trễ TB / max | RAM | VRAM |
|---|---:|---:|---:|---:|---:|---:|
| PhoWhisper-small GPU int8, beam 5 | **2,3%** | 89,9% (119) | 11,6% | 1,1 / 2,1 s | 449 MB | +315 MB |
| PhoWhisper-small GPU int8, beam 1 | 2,2% | 89,9% | 12,8% | 1,0 / 1,7 s | 447 MB | +342 MB |
| PhoWhisper-tiny CPU int8, beam 1 | 4,1% | 80,7% | 8,1% | 0,9 / 1,4 s | 287 MB | — |

Theo nhóm (small, beam 5): HC WER 0,9% · TEN 3,0% · SO 0,9% · MA 3,9% · DC 4,8% · LENH 11,6%.

Lỗi còn lại (đã xem từng câu):
- **Họ tên và địa danh hiếm:** "Phạm Thị Giang" → "giàng", "Tạ Quang Huy" → "tả quàng huy", "Phùng Thị Diệu Linh" → "chiêm phúng…", "Lại Thị Thảo" → "lợi thị thảo", "Kiều Văn Thắng" → "kiểu…", "Hàng Bông" → "hàng bồng". Tiny sai nhiều hơn rõ rệt (TEN thực thể 75% so với 90,6%).
- **Từ hành chính:** "Nơi nhận" → "lời nhận", "ký số" → "ghi số" (cả small và tiny).
- **Ký tự đơn và tiếng Anh:** "ô B12" → "ob mười hai", "tòa nhà B" → "tòa nhà bê", "email" → "í mèo".
- Số, ngày, tiền, số điện thoại, mã: STT nghe **đúng lời** (WER SO 0,9%) – phần còn thiếu là chuyển thành chữ viết (ITN).

Chưa xác minh: mọi con số trên với **giọng người thật**; mục tiêu "tên người, ngày tháng, số tiền ≥ 95%" **chưa thể kết luận** vì ngày/tiền cần ITN (46 thực thể chờ ITN) và họ tên mới đạt 90,6% trên giọng sạch; độ chính xác lệnh (intent) cần Command Parser.

Cấu hình bổ sung trên cùng 120 câu:

| Cấu hình | WER Dictation | Thực thể chữ | WER lệnh | Độ trễ TB / max | RAM | VRAM | Đạt ≤ 3 s |
|---|---:|---:|---:|---:|---:|---:|:--:|
| PhoWhisper-medium GPU int8, beam 1 | **1,7%** | 90,8% | 11,6% | **4,1 / 9,1 s** | 789 MB | +526 MB | ✗ |
| PhoWhisper-tiny GPU int8, beam 1 | 4,1% | 81,5% | 10,5% | **0,29 / 0,85 s** | 446 MB | +196 MB | ✓ |
| PhoWhisper-small GPU + `hotwords` = toàn bộ từ điển (478 ký tự) | **92%** | 71% | 521% | 2,5 / 7,3 s | 450 MB | +428 MB | ✗ |

- **Medium** chính xác nhất nhưng chậm 4,1 s (max 9,1 s) → không đạt mục tiêu; loại làm cấu hình mặc định.
- **`hotwords` với danh mục dài làm hỏng STT:** model sinh vòng lặp ("tại tại tại…", "tháng tháng tháng…"). **Không dùng.** Danh sách ngắn (vài từ) chưa thử.
- **Tiny trên GPU** chỉ 0,29 s, nhưng kém small rõ rệt về tên riêng (thực thể 81,5% so với 89,9%).

### Sửa họ tên bằng đối chiếu mờ với danh sách tên (`bench.name_fix`, thử trên 46 lần xuất hiện họ tên)

| Đầu ra STT | Tên đúng trước sửa | Sau sửa (ngưỡng 80) | Sửa nhầm |
|---|---:|---:|---:|
| PhoWhisper-small GPU beam 5 | 84,8% (39/46) | **97,8% (45/46)** | 1 (thực ra là sửa đúng "phẩm kế toán" → "phòng Kế toán" ở câu lệnh) |
| PhoWhisper-tiny CPU | 73,9% (34/46) | **100% (46/46)** | 0 |

Ngưỡng 70 sinh 11–12 sửa nhầm (ví dụ "trình thực hiện" → "Trịnh Thị Huệ", "Nguyễn Thị Thu Trang" → "Nguyễn Thị Minh Nguyệt", và làm hỏng 1 tên đúng) → ngưỡng ≈ 80.
**Giới hạn quan trọng:** (1) danh sách tên lấy từ chính bộ kiểm thử (tên đúng luôn có trong danh sách, tổng 46 tên) – chạy trên bảng thật hàng trăm/nghìn tên sẽ dễ nhầm hơn nhiều; (2) ngưỡng 80 được chọn sau khi xem kết quả trên cùng dữ liệu; (3) tên **không có** trong bảng không được sửa và có nguy cơ bị đổi thành tên gần giống – cách duy nhất để biết là thử với bảng thật. Vì vậy chỉ nên dùng như **gợi ý có xác nhận**, không tự thay thế.

### T1 – VieNeu-TTS v3 Turbo, CPU (ONNX, fp32), 4 luồng (2026-11-29)

Venv riêng `.venv_tts` (751 MB, không có PyTorch). 8 câu trả lời mẫu (dữ liệu giả lập), 4 giọng miền Bắc. WAV 48 kHz mono lưu ở `results/tts/<giọng>/TT01..TT08.wav` – **cần người dùng nghe và chấm 1–5**, tôi không đánh giá được độ tự nhiên.

| Giọng | Đến âm thanh đầu tiên (TB / max) | RTF TB |
|---|---:|---:|
| Mai Anh (nữ, Bắc, tin tức) | 0,89 / 1,16 s | 1,37 |
| Ngọc Huyền (nữ, Bắc, tự nhiên) | 0,72 / 0,85 s | 1,34 |
| Trúc Ly (nữ, Bắc, tự nhiên) | 0,77 / 1,00 s | 1,35 |
| Hải Đăng (nam, Bắc, tự nhiên) | 0,91 / 1,06 s | 1,38 |

Tài nguyên: nạp model 11 s (lần đầu, đọc đĩa), RAM +1,08 GB (đỉnh 1,29 GB), không dùng GPU. Đường int8 **không dùng được** vì CPU không có VNNI.

Đã xác minh bằng số đo:
1. **Âm thanh đầu tiên sau ~0,7–0,9 s** (đạt mục tiêu ≤ 1 s trên hầu hết câu; câu dài nhất đến 1,16 s).
2. **RTF ~1,35 > 1:** tạo âm thanh *chậm hơn* thời lượng nói (câu 6 s mất 8 s). Phát ngay khi có đoạn đầu sẽ **bị ngắt quãng** ở câu dài; phải đệm (đợi thêm ≈ 0,35 × thời lượng câu) hoặc chia câu ngắn. Câu trả lời ngắn (≤ 3 s) thì gần như mượt.
3. RAM STT (0,45 GB) + TTS (1,3 GB) ≈ 1,75 GB < 3 GB; VRAM STT 0,34 GB. **Chưa đo** khi STT và TTS chạy đồng thời (tranh chấp CPU 4 luồng) và chưa đo trong cùng một tiến trình (hiện là hai venv riêng).
4. Đường GPU (PyTorch + CUDA) có thể nhanh hơn nhưng phải cài PyTorch (~3 GB) và VRAM trống chỉ ~0,9 GB: **chưa thử**.

**Kiểm tra nghe-lại bằng STT (round-trip, `bench.tts_check`, PhoWhisper-small GPU, 8 câu/giọng)** – đo mức *rõ lời*, không đo độ tự nhiên:

| Giọng | WER nghe-lại | Ghi chú |
|---|---:|---|
| Minh Đức (nam, Bắc, tin tức) | 0,7% | Sạch nhất; đọc chậm hơn (TT01 dài 7,1 s) |
| Mai Anh (nữ, Bắc, tin tức) | 1,4% | |
| **Quốc Tuấn (nam, Bắc, tự nhiên)** | **2,1%** | TT03 mất/nhầm chữ đầu ("Không" → "cùng"); TT06 "hai mươi sáu" → "hai sáu" |
| Hải Đăng (nam, Bắc, tự nhiên) | 2,9% | |

- "hoàn tác" bị STT nghe thành "hoàn tất" ở 3/4 giọng (chỉ Minh Đức đúng). Chưa phân biệt được lỗi do TTS phát âm hay do STT thiên lệch từ thông dụng; đây cũng là từ nguy hiểm đã đánh dấu trong bộ câu lệnh (LENH012).
- Giọng Quốc Tuấn được gắn nhãn "phong cách tự nhiên" chứ không phải quảng cáo; tham số `style` bị bỏ qua trên v3 Turbo nên **không chọn được phong cách quảng cáo trực tiếp** – chỉ chọn giọng, hoặc thử tinh chỉnh `temperature`/`silence_p` (chưa thử).

Chưa xác minh: độ tự nhiên/phát âm tên riêng, số, ký hiệu (cần nghe); điểm chủ quan 1–5; độ ổn định khi câu có chữ viết tắt hoặc số chưa chuyển thành chữ (mới thử câu đã viết số bằng chữ).

### B1 – S1: faster-whisper + Whisper small (model chung, chưa tinh chỉnh tiếng Việt)

**Chỉ 4 câu (HC001–HC004)** – con số chỉ có giá trị tham khảo về tốc độ/RAM; WER chưa đủ mẫu để kết luận. CPU i5-8300H, 4 luồng, int8, Chrome + VS Code đang mở.

| Cấu hình | WER | CER | Thực thể | Độ trễ TB (câu ~5 s) | RTF | RAM đỉnh | Nạp model |
|---|---:|---:|---:|---:|---:|---:|---:|
| beam 5 | 30,9% | 18,1% | 1/6 | **5,7 s** (max 6,0) | 1,13 | 607 MB | 34 s (lần đầu, đọc đĩa) |
| beam 1 (greedy) | 33,8% | 19,1% | — | **4,4 s** (max 4,7) | 0,87 | 590 MB | 4 s (cache) |

Nhận xét (chỉ phần đã có bằng chứng):
- **Độ trễ không đạt** mục tiêu ≤ 3 s, kể cả greedy. CPU dùng ~330% của một nhân (4 luồng) nên đã dùng gần hết CPU; thêm luồng không giúp.
- Độ trễ gần như không đổi theo độ dài câu (câu 4,0 s và 5,9 s cùng ~4,4–6 s): Whisper luôn xử lý cửa sổ 30 s cố định ở phần encoder. Đây là **giả thuyết cần kiểm chứng** bằng câu rất ngắn (LENH) khi có dữ liệu.
- **Độ chính xác không đạt** (30–34% WER trên 4 câu): lỗi điển hình là nuốt/ghi sai từ ("ủy ban nhân dân huyện" → "ủy ban huệ, nhân dân huệ"), sai họ tên/viết tắt. HC004 đúng hoàn toàn. Whisper chung yếu với tiếng Việt văn thư, đúng như dự đoán – đây là mốc so sánh cho PhoWhisper.
- RAM hoàn toàn trong mục tiêu (≤ 3 GB): ~0,6 GB.
- Hệ quả cho PhoWhisper-small (cùng kiến trúc, 244M tham số): nhiều khả năng **cùng độ trễ ~4–6 s** trên CPU này. Cần giải pháp tốc độ (xem đề xuất) chứ không chỉ đổi model.

### Rà soát 2026-12-03 (D-024)
- `python -m pytest`: 443 đạt, 2 bỏ qua (`test_excel_attach`, chạy riêng theo ý muốn).
- `bench.itn_eval`: 46/48 = 95,8%, không đổi so với trước khi sửa.
- 10.430 trích yếu thật: 0 câu bị hiểu thành lệnh; 6.000 câu qua ITN: 0 chỗ đổi (trước sửa: 11). Dữ liệu này đã dùng để tìm lỗi nên không phải số đo tổng quát; đây là chữ gõ, không phải đầu ra STT.

### 1.8e – STT và TTS chạy cùng lúc (2026-12-03)
PhoWhisper-small int8 GPU trong tiến trình chính + VieNeu Turbo (Quốc Tuấn) tiến trình riêng; 5 câu giọng máy (lượt thứ hai, đã khởi động). Không tính thời gian thao tác Excel và phát hết câu.

| Đo | Kết quả | Mục tiêu |
|---|---|---|
| Thả phím → có tiếng trả lời | trung vị 1,38 s, tối đa 1,61 s (câu 4,8 s) | ≤ 3 s |
| Trong đó STT / TTS tới âm đầu | 0,70–1,08 s / 0,52–0,79 s | |
| RAM | 393 MB + 1.277 MB (TTS) = 1,67 GB | ≤ 3 GB (chưa tính Excel) |
| VRAM | +360 MB (tổng 1,37/2 GB, đã có 1 GB của phần mềm khác) | |

Chưa xác minh với giọng người thật và micro thật.

### Câu lệnh tự nhiên trên câu GÕ (2026-12-04, D-026)

`python -m bench.cmd_text_eval` – 30 câu DEV + 30 câu TEST, viết TRƯỚC khi sửa luật; chỉ sửa theo lỗi của DEV, TEST chỉ in điểm. Cả hai tập do cùng người viết luật soạn (thiên lệch) và là câu gõ (chưa gồm lỗi nghe của STT).

| Tập | Trước | Sau sửa theo DEV | Sau khi vá cả lỗi TEST |
|---|---:|---:|---:|
| DEV (dùng để sửa luật) | 66,7% | 100%* | 100%* |
| **TEST (held-out)** | **73,3%** | **76,7%** ← số trung thực | 100%* |

*đã vá theo chính tập đó: **không có giá trị tổng quát**. Sau lần đo cuối, 7 lỗi của TEST được vá vì đều là cách nói chung ("dịch sang phải", "hiện lại tất cả", "tạm dừng lại"…); muốn biết tiến bộ thật cần một tập mới nữa.

Chạy lại trên đầu ra STT cũ (không phải held-out – tập 30 câu đã dùng trước đây, nhưng thay đổi hôm nay không dựa vào nó): 30 câu mới (H2) small **60,0% → 73,3%**, small + gợi ý 66,7% → 76,7%, tiny 56,7% → 70,0% (gồm cả 4 chỗ vá trước đây, không tách riêng được). Lỗi còn lại chủ yếu là STT nghe sai từ then chốt ("rừng độc", "nguyên ba dòng", "ô cờ năm") – luật không sửa được.

An toàn sau thay đổi: 779 đầu ra STT của câu chính tả → **0** thành lệnh; 58 106 trích yếu trong kho thật → 3 (cùng một câu "Báo cáo thẩm định E-HSMT gói thầu số 01" → lệnh GPMB, trình xử lý từ chối vì không có mục, không ghi). Kiểm thử 497 đạt; luồng câu gõ 110/110.

### GPMB trên dữ liệu thật (2026-12-04, D-025, chỉ đọc, file trong kho)

142 ô hộ (2 file, không tính bản "DA LOC"): đọc → sửa số hiệu/số bản → đọc lại: **0/142 ô sai** (trước khi sửa bộ đọc: 2 167 dòng sai, do số nằm giữa nhãn và ngày bị coi là số hiệu). Mẫu hộ mới từ ô đầu: giữ 20 mục và số bản, bỏ số hiệu, diện tích, xứ đồng, "K172", "0". Tìm mục: "thông báo thu hồi", "quyết định thu hồi", "quyết định phê duyệt", "bàn giao", "căn cước", "họp gia đình", "tự kê khai", "giấy chứng nhận", "biên bản điều tra", "giấy xác nhận công an" đúng 142/142; "phương án kèm theo quyết định" 137 đúng + 5 hỏi lại; "dự thảo" 108 đúng + 34 hỏi lại (hộ có 2–4 mục dự thảo). Báo cáo kiểm tra kho thật: 33 hộ GPMB còn thiếu mục (bản được chọn của hồ sơ 01 là bản "DA LOC" đã điền gần đủ).

### Máy i5-12400F, GTX 1060 3 GB (2026-12-05, giọng máy Quốc Tuấn, 105 câu đọc chính tả)
Số đo mới trên máy khác, model tự chuyển lại bằng `bench.convert_stt`; không so trực tiếp từng con số với các mục trên.

| Cấu hình | WER | Thực thể chữ | Độ trễ TB / max |
|---|---:|---:|---:|
| PhoWhisper-small int8 GPU, beam 5 | 1,89% | 94,12% | 0,69 / 1,19 s |
| PhoWhisper-tiny int8 CPU (6 luồng), beam 1 | 2,48% | 90,76% | 0,67 / 1,40 s |
| PhoWhisper-small int8 CPU, beam 5 | không xong trong 550 s | — | — |

TTS (VieNeu, 4 luồng, sau khi nạp): tiếng đầu 0,39–0,51 s; câu 4,1 s tạo xong sau 3,7 s (nhanh hơn thời gian thực); nạp 9,9 s.
Chưa đo: giọng người thật, micro thật.

## OCR – đo sơ bộ trên ảnh GIẢ (2026-12-05, i5-12400F, chỉ CPU)

64 ảnh sinh bằng `bench.ocr_synth` (8 nội dung × 8 biến thể: sạch, nghiêng, mờ, nhiễu, tối lệch, 720p, phối cảnh, JPEG nén mạnh), 4 trường mẫu mỗi ảnh. Chữ in Times, một mẫu trình bày: **không đại diện cho ảnh chụp thật** (không con dấu, chữ ký, nếp gấp, bóng tay, bản photo cũ).

| Bộ đọc | Đúng nguyên văn trường | Đúng khi bỏ dấu | CER | Hộp phủ đáp án | p50 / p95 |
|---|---:|---:|---:|---:|---|
| Tesseract 5.4 `vie`, Sauvola | 78,9% | 93,4% | 1,39% | 86,0% | 0,53 / 0,78 s |
| RapidOCR tìm vùng + Tesseract đọc | 79,7% | 89,1% | 1,16% | 94,8% | 3,1 / 5,7 s |
| RapidOCR trọn bộ (đối chứng) | 34,0% | 55,1% | 8,16% | 94,8% | 3,4 / 4,8 s |

- Mô hình đọc chữ của RapidOCR 3.10 thiếu chữ tiếng Việt: PP-OCRv6 small có 46/134, latin PP-OCRv5 mobile có 35/134 chữ có dấu → không thể xuất đúng dấu.
- Tesseract, sửa trong lúc đo **trên chính bộ ảnh này** (không được báo như khả năng tổng quát): tách dòng ở khoảng trống rộng (đúng trường 68,0% → 76,6%), ngưỡng Sauvola (ảnh tối lệch 50% → 81%). Phóng ảnh 1,5× và 2× không cải thiện, chậm hơn.
- Theo trường (Tesseract): ngày 93,8%, tiêu đề 92,2%, số hiệu 87,5%, tên cơ quan **42,2%** nguyên văn nhưng 95,3% khi bỏ dấu → lỗi chủ yếu ở dấu thanh chữ in hoa đậm.
- Thời gian lai gồm một tiến trình Tesseract cho mỗi vùng chữ.
- Chưa đo: ảnh thật, RAM, VietOCR, EasyOCR, PaddleOCR, tỷ lệ chấp nhận sai/từ chối (cần quy tắc trích trường).

### Văn bản công khai (15 trang, 2026-12-05) – SỐ TẠM, chưa đo lại sau khi sửa cách chấm
Nguồn và đáp án: `data/testset/ocr_web.json`; dựng ảnh: `bench.ocr_web` (75 ảnh: rõ + giả lập phối cảnh, mờ, tối, 720p). Trang số hóa, không phải ảnh camera.
Tesseract (bản dữ liệu đi kèm bản cài): số hiệu 97,5%, ngày 75%, tác giả 22,7%, tiêu đề 6,7% đúng nguyên văn.
- Tác giả bị thấp một phần do cách chấm trộn hai cột; `bench.ocr_bench` đã sửa (ghép theo cột) nhưng **chưa chạy lại**.
- Lỗi quan sát được: sai dấu ("CHI LĂNG" → "CHI LẶNG" ở dòng có gạch chân, "ĐẤT" → "ĐÁT").
- Chưa đo: `tessdata_best` (đặt `VEA_TESSDATA`), phóng ảnh.

### Camera thật đầu tiên (2026-12-05): iPhone qua Iriun, quay màn hình hiển thị `w01.png`
1920x1080, khoảng 22 khung/giây. Từng khung đơn, số đo giai thoại (1 văn bản), không phải thống kê.
- Khung đủ phần đầu trang (độ nét 472), dữ liệu đi kèm bản cài: số hiệu và ngày đúng nguyên văn; tác giả sai dấu ("CHI LẶNG", 3% ký tự); tiêu đề sai dấu ("HÒI ĐÁT", 4%). Đọc 0,87 s.
- Khung sau (đã xê dịch, ngày và tác giả không còn đọc được): dữ liệu đi kèm đọc số hiệu thành "1192" thay vì "2192" (sai chữ số, không có dấu hiệu); `tessdata_best` và phóng 2x đọc đúng. Sai dấu ở tiêu đề còn ở cả bốn cấu hình. Thời gian 0,74 / 1,49 / 1,73 / 2,46 s (nhanh 1x / chính xác 1x / nhanh 2x / chính xác 2x).
- Hệ quả: không được ghi thẳng số hiệu từ một khung; cần đối chiếu nhiều khung và người dùng xác nhận.

## Quy tắc rút trường (giai đoạn 2, 2026-12-05) – Tesseract, dữ liệu đi kèm bản cài, một khung
`bench.rules_eval`. Ảnh dựng từ PDF số (rõ + giả lập phối cảnh, mờ, tối, 720p), **không phải ảnh camera**.
- Bộ phát triển (`ocr_web.json`, 15 văn bản, 75 ảnh): quy tắc được viết và sửa theo chính bộ này.
- Bộ giữ lại (`ocr_web_held.json`, 7 văn bản, 35 ảnh): tải và đo một lần sau khi đóng băng quy tắc; 5/7 cùng cổng với bộ phát triển nên chưa đại diện.

Đúng / số ảnh có đáp án (đúng nguyên văn theo định dạng mục lục):

| Trường | Phát triển | Giữ lại | "Đủ tin" mà sai |
|---|---|---|---|
| Số ký hiệu | 39/40 | 15/15 | 0 |
| Ngày | 31/40 (2 sai, 7 trống) | 11/15 (2 sai, 2 trống) | 0 |
| Tác giả, không có bảng | 19/75 | 8/35 | 0 |
| Tác giả, tên cơ quan đã có trong bảng (danh sách giả lập) | 51/75 | 22/35 | 0 |
| Trích yếu | 16/75 | 4/35 | 0 (luôn đánh dấu cần xem) |

- **Đính chính (2026-12-05):** 7 văn bản bộ phát triển (w24–w26, w29–w32) và 4 văn bản bộ giữ lại (h03, h05–h07) từng được ghi là "dự thảo bỏ trống số/ngày". Thực tế ít nhất phần lớn điền số/ngày bằng ô biểu mẫu (chữ ký số) mà lúc dựng ảnh bị bỏ sót (`pdfium` cần `init_forms()` + `may_draw_forms=True`). Số "70/70 và 40/40 để trống đúng" chỉ nói rằng phần mềm không bịa khi ảnh không có chữ; các số đo số ký hiệu/ngày ở trên chưa gồm những văn bản này. Đã dựng lại và đo lại, xem mục dưới.
- Ngày đọc sai (ví dụ 17 → 07) đều bị đánh dấu "cần xem" ở các lần đo này; không bảo đảm luôn vậy.
- `tessdata_best` trên bộ phát triển: số ký hiệu và ngày không hơn (có 2 và 5 giá trị sai), 2,56 s so với 1,06 s → giữ dữ liệu đi kèm.
- Phần lớn lỗi tác giả và trích yếu là sai dấu.

## Đo lại sau khi dựng đúng ảnh và sửa quy tắc (2026-12-05) – THAY cho bảng giai đoạn 2 ở trên
Ảnh có đủ ô biểu mẫu/chữ ký số. `web` 75 ảnh (phát triển), `held` 35 ảnh (từng là bộ giữ lại), `moi` 35 ảnh (7 văn bản mới, đã dùng để chẩn lỗi nên là phát triển).
Đúng / số ảnh, **trước → sau** đợt sửa, không dùng mục lục:

| Trường | web | held | moi |
|---|---|---|---|
| Số ký hiệu | 52 → 53 /75 | 21 → 21 /35 | 15 → 20 /35 |
| Ngày | 38 → 38 /75 | 16 → 16 /35 | 19 → 19 /35 |
| Tác giả | 19 → 41 /75 | 8 → 13 /35 | 13 → 21 /35 |
| Trích yếu | 16 → 28 /75 | 3 → 4 /35 | 6 → 17 /35 |

- Trước sửa có **4 ngày "đủ tin" mà sai** (độ tin cậy tới 0,92, trong khi nhiều ngày đúng dưới 0,9). Ngày giờ luôn "cần xem"; sau sửa không còn giá trị "đủ tin" nào sai trên 145 ảnh.
- Số và ngày điền bằng ô chữ ký số khó đọc hơn hẳn (phông khác, giãn cách lạ). Số đo cũ (39/40) không gồm loại này.
- Từ điển cụm từ `cum_tu.txt` được viết **sau khi** đã xem lỗi; mức tăng ở `web`/`moi` thiên lạc quan, `held` sát thực tế hơn.
- Thêm mục lục hồ sơ 53 làm từ điển: không cải thiện đáng kể trên các văn bản công khai này (đo trước bước tách quốc hiệu; chưa đo trên hồ sơ thật của người dùng).
- Camera thật (người dùng chụp 8 văn bản trên màn hình, TRƯỚC đợt sửa): số 4/8, ngày 5/8, không giá trị nào sai, phần còn lại trống. Chưa chụp lại sau sửa.

## Học cụm từ và đọc lại số/ngày (2026-12-05) – bộ chấm `thi` (15 văn bản, 75 ảnh dựng từ PDF)
Đúng / sai / trống, **trước → sau** đợt này, không dùng mục lục:

| Trường | Trước | Sau |
|---|---|---|
| Số ký hiệu | 55 / 1 / 19 | 51 / 1 / 23 |
| Ngày | 37 / 19 / 19 | 28 / 16 / 31 |
| Tác giả | 38 / 37 / 0 | 52 / 23 / 0 |
| Trích yếu | 35 / 32 / 8 | 40 / 27 / 8 |

- Không có giá trị "đủ tin" nào sai (cả trước và sau).
- Đổi dấu từng chữ: 74 đúng, 3 làm hỏng ("phường" → "phượng"), 18 vẫn sai theo cách khác.
- Lần chấm đầu (cụm 2 chữ học được cũng được thay): 86 đúng, **22 làm hỏng**; tác giả 55, trích yếu 34. Đã siết (D-031), nên bộ `thi` đã bị dùng một lần để sửa: số "sau" hơi lạc quan.
- Đọc lại lần hai trên `thi` lợi ít: ngày mất 9 giá trị đúng để bớt 3 sai, số mất 4 đúng, không bớt sai. Trên bộ phát triển (145 ảnh, cỡ phóng 2.0): số sai 17 → 4 (đúng 94 → 89), ngày sai 29 → 23 (đúng 73 → 62).
- 7/15 văn bản `thi` cùng một trang với bộ học (Chi Lăng): chưa đại diện cho nguồn lạ. Chưa đo bằng camera.

## Bước A, B (2026-12-29): văn phong mục lục, đọc lại số ký hiệu nhiều cỡ
Đo trên 4 bộ ảnh dựng từ PDF (220 ảnh: `web`, `held`, `moi`, `thi`), đã dùng để viết quy tắc → không phải số tổng quát hóa; chưa đo bằng camera. Cột: đúng / sai / để trống.

| Trường | Một lần đọc lại (cỡ 2) | Ba cỡ 1,5/2/3 + ngưỡng 0,9 |
|---|---|---|
| Số ký hiệu | 140 / 5 / 75 | 131 / 3 / 86 |
| Ngày (không đổi) | 90 / 39 / 91 | 90 / 39 / 91 |

- Không giá trị "đủ tin" nào sai. Hai cỡ (2+3) từng đo: 134 / 4 / 82; ba cỡ ít sai nhất nhưng mất thêm đúng. Đã chọn ba cỡ vì yêu cầu "không nhầm" cao hơn "ít phải gõ".
- Chữ viết tay GIẢ LẬP (4 phông script, 10 ảnh/phông, không phải chữ tay thật): trước bước B có 1 số sai ở mức "đủ tin" (2348 đọc thành 248); sau bước B không còn giá trị sai nào ở mức "đủ tin".
- Mục lục kèm theo (`--known`): tác giả không đổi giữa ba cấu hình (không mục lục / hồ sơ 53 / file viết đủ). Trích yếu: `thi` 40 / 27 ở cả ba sau khi sửa lỗi dùng chéo cột (trước khi sửa, hồ sơ 53 cho 36 / 31).

## Bước C (2026-12-29): nhận biết chữ viết tay
Dữ liệu tay: 70 ảnh từng từ (HAT2023, train split, giấy phép chưa rõ, chỉ cục bộ); 50 ảnh đủ lớn để tính đặc trưng. Chữ in: 8.008 từ cắt từ bộ `web` + `moi` (Tesseract, tin cậy ≥ 0,7).
- Tesseract `vie` trên 70 từ tay: đúng 0%, 3% nếu bỏ qua dấu và hoa/thường, lỗi ký tự trung bình 87%, 36/70 không ra gì.
- Bộ nhận biết, kiểm tra chéo 5 phần, AUC **0,91**. Ngưỡng 0 (đang dùng): bắt 86% từ tay (trong số 50 đã chấm; tính cả 20 ảnh quá nhỏ thì khoảng 61%), nhầm 11% từ in. Ngưỡng +1: 66% / 2,6%.
- Ở mức trường, chữ in, bộ chưa dùng huấn luyện (`held`, `thi`): số ký hiệu nhầm 1/18, ngày 1/18, trích yếu 0/21, **tên cơ quan 15/22 (68%) nên bị loại khỏi phạm vi**.
- Chữ tay GIẢ LẬP (4 phông script, số/ngày): 11/13 giá trị đọc được bị đánh dấu; không giá trị nào thành “đủ tin”; 67/80 ô để trống (khi trống, người dùng thấy dải ảnh đầu trang).
- Chưa đo trên biểu mẫu viết tay thật (số, ngày điền tay lên văn bản in): không có ảnh. Mọi con số trên chỉ là dấu hiệu.

## G1–G3 hồ sơ làm việc (2026-12-29)
- G1, 22 mục lục thật (chỉ đọc, chỉ số tổng hợp): tìm đúng dòng tiêu đề 22/22; nhận đủ 4 trường quét 22/22; 176 cột (số thứ tự 22, chữ 101, ngày 18, số nguyên 22, chọn-trong-danh-sách 13).
- G2, phát lại 965 dòng thật (học trên nửa đầu, điền nửa sau, KHÔNG dùng OCR): trước-điền đúng 4.621/35.155 ký tự (13,1%); 535 ô điền đúng, 139 ô điền sai (20,6% số ô tự điền): cột chọn 61, tác giả 44, số nguyên 24, chữ 10. Mọi ô tự điền đều hiển thị để người dùng soát. Soát lỗi bảng trên 924 dòng thật báo 34 ngày, 4 số thứ tự, 2 số ký hiệu trùng (chưa xem từng chỗ, có thể là ngày ghi dở).
- G3, đo lại 220 ảnh với bộ quy tắc dựng từ thư viện trường: 219/220 giống hệt; 1 ảnh `held` không quốc hiệu: số +1 đúng, ngày +1 sai (vẫn “cần xem”).
- Chưa đo: ảnh camera thật qua toàn bộ luồng Lưu tạm → Excel; chỉ có kiểm thử tự động (Excel riêng, camera/OCR giả).

## Toàn luồng Lưu tạm → Excel, OCR thật (2026-12-29)
- 22 văn bản chưa dùng để viết quy tắc (bộ `thi` + `moi`, ảnh dựng từ PDF, 2 khung giống nhau), Excel riêng: số ký hiệu 15 đúng / 7 trống / 0 sai; ngày 10 / 9 / 3; tác giả 20 / 0 / 2; trích yếu 14 / 1 / 7. Không ô sai nào thiếu ⚠. 1,6–2,8 giây mỗi lần quét.
- Tác giả: 17 đúng lúc đầu (mặc định “UBND”) → 20 sau khi đổi mặc định theo mục lục thật và sửa lỗi “phượng” (D-036). Đó là sửa cách viết, không phải nhận dạng tốt hơn. So sánh bỏ qua hoa/thường; cách viết hoa kiểm riêng bằng test.
- 4 camera ảo trên máy đo đều trả khung đen khi iPhone chưa nối (độ sáng 1–8/255): ứng dụng từ chối và báo lý do.


## Nâng cấp OCR cho ảnh camera: số ký tự phải gõ (2026-12-30)
Công cụ: `python -m bench.keystrokes` (22 văn bản `thi` + `moi` × 5 kiểu ảnh: sạch, mờ, tối, nhỏ, nghiêng; ảnh dựng từ PDF công khai, KHÔNG phải camera). "Sửa" = khoảng cách sửa giữa giá trị máy điền và đáp án, tối đa bằng số ký tự phải gõ lại. Là cận trên của mức tiết kiệm: không tính phím di chuyển con trỏ trong ô Excel, không tính các cột điền theo dòng trên. Tác giả ~98% phần lớn nhờ mặc định cách viết khớp mục lục (D-036). Mọi lần đo: không giá trị sai nào thiếu ⚠.
- **Cơ sở (trước đợt này):** 19.445 ký tự nếu tự gõ 4 trường; còn phải sửa 2.492 (tiết kiệm 87,2%): số ký hiệu 526/1.305, ngày 486/1.100, tác giả 54/3.310, trích yếu 1.426/13.730. Trích yếu chiếm 70% ký tự; phần còn phải sửa dồn ở ảnh nhỏ (452), nghiêng (462), tối (279); ảnh sạch chỉ 97.
- **A, phóng ảnh (đã áp dụng, D-037).** Phóng cố định không dùng được (trích yếu, ký tự phải sửa): ảnh nhỏ 452 → 270 (1,5×) → 96 (2×) nhưng ảnh mờ 136 → 250 → 372. Chiều cao dòng trung vị theo kiểu ảnh: sạch 29 px (24–32), tối 29, mờ 24 (24–27), nhỏ 20 (16–22), nghiêng 32 (30–38). Quy tắc "dòng cao dưới 23 px thì đọc lại 2×": trích yếu 1.426 → 1.070, tổng 4 trường 2.492 → 2.081 (89,3%); kiểu ảnh khác không đổi; 44/220 lần đọc bị đọc lại (thêm ~1–2 giây). Ngưỡng chọn trên chính các ảnh này, chưa kiểm trên tập mới hay camera thật.
- **B, ảnh nghiêng (CHƯA áp dụng):** tổng ký tự phải sửa ở kiểu nghiêng: không nắn 654; dò trang giấy rồi nắn thành chữ nhật 371 (trích yếu 462 → 201); chỉ xoay theo góc dòng chữ 699 (không giúp). Nắn trang không làm hại ảnh sạch (279 → 284) và ảnh mờ (425 → 425). Ảnh thử là trang trắng trên nền xám đồng nhất, trường hợp dễ nhất của dò trang; trên camera thật (nền bàn lộn xộn, bóng, tay cầm) chưa biết, và dò sai có thể cắt mất đầu trang. Cần khung hình camera thật trước khi áp dụng.
- **C, `tessdata_best` `vie` (KHÔNG dùng):** 12.435.550 byte, Apache-2.0 (đã đọc LICENSE của kho). Tổng ký tự phải sửa 2.523 so với 2.081 của bản đi kèm; tắt phóng 2×: ảnh nhỏ trích yếu 491 (bản đi kèm 452), ảnh mờ 270 (136). Chậm hơn (một trang đo thử 3,7 giây). Không tốt hơn ở trường hợp nào so sánh được, ngoài tác giả ảnh sạch 22/22.
