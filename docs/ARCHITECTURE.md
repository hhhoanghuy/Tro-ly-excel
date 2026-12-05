# ARCHITECTURE

Trạng thái: **bản phác thảo Phase 1**, chưa có code. Sẽ chốt sau benchmark.

## Luồng chính

```
[Phím giữ-để-nói: Dictation | Command]
            │
      AudioRecorder (sounddevice, 16 kHz mono, chọn thiết bị)
            │  WAV buffer
      SttEngine (interface) ── FasterWhisperStt / VoskStt
            │  text
   ┌────────┴─────────┐
 Dictation          Command
   │                  │
 TextNormalizer     CommandParser (luật)
   │                  │  Intent + tham số
 Xem/sửa trên UI    xác nhận nếu nguy hiểm
   │                  │
   └──────► ExcelController (COM) ◄── UndoJournal
                      │
                 kết quả cần đọc
                      │
               TtsEngine (interface) ── VieNeuTts / PiperTts
                      │
                 AudioPlayer (play/pause/resume/stop)
```

## Lớp giọng nói (Phase 3, đã cài đặt trong `vea/speech/` và `vea/text/`)

```
vea/speech/audio.py       PttRecorder (pre-roll 0,5 s, cắt tiếng phím) + KeyPoller (Ctrl/Shift phải; hủy khi bấm thêm phím/chuột)
vea/speech/stt.py         SttEngine: PhoWhisper-small int8 GPU → tiny CPU; cổng im lặng; chặn chuỗi lặp; gợi ý lệnh chỉ cho small
vea/speech/tts_server.py  (venv .venv_tts) VieNeu v3 Turbo; giao thức khung nhị phân qua ống; huỷ giữa chừng
vea/speech/tts.py         TtsClient + PlaybackBuffer (đệm theo độ dài câu; cạn thì đệm lại); dừng / tạm dừng / tiếp tục
vea/speech/commands.py    phân tích lệnh theo luật + so khớp mờ danh mục lệnh đóng; parse_confirmation (bảo thủ)
vea/speech/assistant.py   điều phối: phím → ghi âm → STT → (Dictation: ITN → bản nháp) | (Command: lệnh → Excel → trả lời bằng giọng)
vea/text/itn.py           ITN: số, tiền, %, ngày, điện thoại, mã, số hiệu văn bản (từ điển CSV), email, địa chỉ ô
vea/app_cli.py            chương trình dòng lệnh nối tất cả (có chế độ --type không cần micro/loa)
```

Luồng: người dùng GIỮ phím → `KeyPoller` → `Assistant.on_ptt` (ngắt tiếng đang đọc, bắt đầu ghi) → thả phím → luồng xử lý riêng
(STT → ITN hoặc phân tích lệnh) → Excel qua `ExcelWorker` (luồng COM riêng) → `TtsClient.speak`. Không luồng nào khóa giao diện.
Dictation chỉ tạo bản nháp; ghi vào Excel cần lệnh "ghi vào ô đang chọn" và xác nhận bằng lời nếu ghi đè (D-002, D-018).
Sự kiện gửi lên giao diện (Phase 4): `ui(kind, **data)` với kind ∈ status, recognized, dictation, reply, error.

## Lớp Excel (Phase 2, đã cài đặt trong `vea/excel/`)

```
vea/excel/
  controller.py  ExcelController: gắn vào Excel đang chạy, đọc/ghi/tìm/điều hướng/lọc/hoàn tác (COM, pywin32)
  search.py      Table + tìm kiếm tiếng Việt (bỏ dấu, so mờ), cột theo tên, ô trống, lọc dòng  (thuần Python)
  journal.py     UndoJournal: trạng thái cũ của từng lần ghi + tệp JSONL khôi phục sau sự cố    (thuần Python)
  textutil.py    chuẩn hóa tiếng Việt, địa chỉ ô, "Excel có tự đổi chuỗi này thành số/ngày không"  (thuần Python)
  worker.py      ExcelWorker: luồng STA riêng + hàng đợi → giao diện/STT/TTS không gọi COM trực tiếp
  errors.py      lỗi có thông điệp tiếng Việt: ExcelNotRunning, ExcelBusy, NotFound, Ambiguous, WriteBlocked,
                 NeedsConfirmation(reason=overwrite|formula), UndoConflict
  cli.py         thử trên Excel thật; mặc định chỉ đọc, ghi cần --allow-write
```

Quy tắc an toàn khi ghi (trong controller, không để giao diện tự quyết): chỉ ô đơn; từ chối khi Excel bận/đang sửa ô,
workbook chỉ đọc, sheet bị khóa; ô có dữ liệu cần `confirm_overwrite`, ô có công thức cần `confirm_formula` riêng;
kiểu `text|number|date` tường minh (không để Excel tự đoán); đọc lại sau khi ghi và khôi phục nếu Excel đã đổi nội dung;
mọi lần ghi vào Journal; không bao giờ Save/đóng file.

## Nguyên tắc
- STT/TTS sau interface đơn giản (`transcribe(audio) -> text`, `synthesize(text) -> audio stream`) để thay model không ảnh hưởng phần khác.
- Xử lý STT/TTS/COM ở luồng nền; UI không bị khóa. COM Excel chạy trên một luồng riêng duy nhất (yêu cầu STA của COM).
- ExcelController ghi lại giá trị cũ trước mỗi lần ghi (UndoJournal) — undo của ứng dụng độc lập với Ctrl+Z của Excel (COM ghi dữ liệu sẽ xóa lịch sử undo của Excel).
- Không backend, không dịch vụ mạng.
