"""Bộ đệm phát: không phát khi chưa đủ đệm, đệm lại khi cạn, tạm dừng/tiếp tục/dừng, báo kết thúc đúng một lần."""
import numpy as np

from vea.speech.tts import PlaybackBuffer, estimate_prebuffer

SR = 1000


def chunk(sec, v=0.5):
    return np.full(int(sec * SR), v, dtype=np.float32)


def test_waits_for_prebuffer_then_plays():
    b = PlaybackBuffer(SR)
    b.begin(need_s=1.0)
    b.push(chunk(0.5))
    assert np.all(b.read(100) == 0)                      # chưa đủ 1 s → im lặng, không phát lẻ
    b.push(chunk(0.6))
    assert np.all(b.read(100) == 0.5)


def test_short_utterance_plays_when_generation_ended_even_below_prebuffer():
    b = PlaybackBuffer(SR)
    b.begin(need_s=2.0)
    b.push(chunk(0.3))
    b.finish()
    assert np.all(b.read(100) == 0.5)


def test_underrun_rebuffers_instead_of_stuttering():
    b = PlaybackBuffer(SR)
    b.begin(need_s=0.2)
    b.push(chunk(0.3))
    b.read(300)                                           # phát hết phần có
    out = b.read(100)                                     # cạn khi còn đang tạo
    assert np.all(out == 0) and b.underruns == 1
    b.push(chunk(0.3))
    assert np.all(b.read(100) == 0)                       # 0,3 s < 0,6 s đệm lại → vẫn chờ
    b.push(chunk(0.5))
    assert np.all(b.read(100) == 0.5)


def test_pause_resume_keeps_audio():
    b = PlaybackBuffer(SR)
    b.begin(0.1); b.push(chunk(1.0)); b.finish()
    b.read(100)
    b.pause()
    assert np.all(b.read(100) == 0) and abs(b.buffered_s - 0.9) < 1e-6   # tạm dừng không mất âm thanh
    b.resume()
    assert np.all(b.read(100) == 0.5)


def test_clear_stops_immediately():
    b = PlaybackBuffer(SR)
    b.begin(0.1); b.push(chunk(2.0))
    b.read(100)
    b.clear()
    assert np.all(b.read(100) == 0) and not b.active


def test_on_finished_fires_once():
    b = PlaybackBuffer(SR)
    calls = []
    b.on_finished = lambda: calls.append(1)
    b.begin(0.0); b.push(chunk(0.2)); b.finish()
    b.on_finished = lambda: calls.append(1)
    for _ in range(10):
        b.read(100)
    assert calls == [1]


def test_read_always_returns_requested_frames():
    b = PlaybackBuffer(SR)
    b.begin(0.0); b.push(chunk(0.05)); b.finish()
    assert len(b.read(200)) == 200 and len(b.read(200)) == 200


def test_prebuffer_grows_with_text_length_but_has_floor():
    assert estimate_prebuffer("") >= 0.3                                  # luôn có mức an toàn tối thiểu
    assert estimate_prebuffer("a" * 200) > estimate_prebuffer("a" * 50) > estimate_prebuffer("Xong.") >= 0.3
    # Vật lý của TTS chậm hơn thời gian thực (RTF 1,4): câu ~6 s phải đệm ~2,8 s (=> ~4 s chờ tiếng đầu). Đây là GIỚI HẠN thật,
    # không phải lỗi: câu trả lời phải ngắn. Test này khóa con số để ai đổi GEN_RTF/SEC_PER_CHAR phải cân nhắc.
    assert 2.0 < estimate_prebuffer("a" * 115) < 3.5
    assert estimate_prebuffer("Đã hoàn tác.") < 1.0                      # câu trả lời ngắn thì chờ ít
