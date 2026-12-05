"""Đầu-cuối bằng ÂM THANH: giọng Quốc Tuấn (TTS, đã tạo sẵn) → STT thật (GPU nếu có) → trợ lý → Excel thật.
Bỏ qua nếu thiếu file âm thanh tổng hợp hoặc model STT. Không dùng micro, không đụng Excel của người dùng."""
from pathlib import Path

import pytest
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
HO = ROOT / "recordings" / "synth_ho_quoctuan"
DICT = ROOT / "recordings" / "synth_quoctuan"
pytestmark = pytest.mark.skipif(not (HO / "HO009.wav").exists() or not (DICT / "SO008.wav").exists(),
                                reason="chưa tạo âm thanh tổng hợp (bench.synth_dataset)")

pytest.importorskip("win32com.client")
from vea.excel import ExcelWorker, UndoJournal
from vea.speech.assistant import Assistant
from vea.speech.audio import resample
from vea.speech.stt import SttEngine

from test_assistant import FakeTts, build_excel   # noqa: E402  (cùng thư mục tests)


@pytest.fixture(scope="module")
def stt():
    try:
        return SttEngine().load()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"không nạp được STT: {e}")


@pytest.fixture(scope="module")
def worker(tmp_path_factory):
    w = ExcelWorker(journal=UndoJournal(tmp_path_factory.mktemp("e2e") / "j.jsonl"), app_factory=build_excel)
    w.submit(lambda c: c.state()).result(timeout=90)
    yield w
    try:
        w.submit(lambda c: c.app.Quit()).result(timeout=30)
    finally:
        w.close()


def audio(path: Path):
    a, sr = sf.read(str(path), dtype="float32")
    return resample(a, sr) if sr != 16000 else a


@pytest.fixture
def bot(stt, worker):
    worker.submit(lambda c: c.goto("A1", sheet="DS")).result(timeout=30)
    tts = FakeTts()
    a = Assistant(stt, tts, worker)
    a.tts_fake = tts
    yield a
    a.close()


def test_spoken_find_reaches_excel_and_speaks_the_answer(bot, worker):
    r = bot.process_audio(audio(HO / "HO009.wav"), "command")           # "Tìm Phạm Thị Giang."
    assert r.intent == "FIND" and "Phạm Thị Giang" in r.speak and "dòng 6" in r.speak
    assert worker.submit(lambda c: c.state().active_cell).result(timeout=30) == "B6"


def test_spoken_move_and_read(bot):
    assert bot.process_audio(audio(HO / "HO001.wav"), "command").speak.startswith("A2")     # "Xuống dòng."
    r = bot.process_audio(audio(HO / "HO014.wav"), "command")                                # "Đọc hàng hiện tại."
    assert r.intent == "READ_ROW" and "Mã NV: NV001" in r.speak


def test_garbled_birthdate_column_is_resolved_against_the_real_header(bot):
    """STT nghe 'ngày sinh' thành 'nghề sinh' (đã đo ở Phase 3); đối chiếu mờ với tiêu đề thật vẫn ra đúng cột."""
    r = bot.process_audio(audio(HO / "HO017.wav"), "command")
    assert r.intent == "FIND_EMPTY" and "Ngày sinh" in r.speak and "2 dòng" in r.speak


def test_spoken_dictation_goes_through_itn_and_stays_a_draft(bot, worker):
    r = bot.process_audio(audio(DICT / "SO008.wav"), "dictation")       # "Số điện thoại liên hệ là không chín một hai …"
    assert r.kind == "dictation" and "0912345678" in r.display
    assert bot.pending is not None and bot.results is None
    assert bot.tts_fake.said == ["Đã nhận."]                              # đọc chính tả chỉ được đáp đã nhận


def test_dictation_audio_that_sounds_like_a_command_is_still_only_text(bot, worker):
    before = worker.submit(lambda c: c.state().active_cell).result(timeout=30)
    r = bot.process_audio(audio(HO / "HO001.wav"), "dictation")           # cùng file "Xuống dòng." nhưng bấm phím ĐỌC CHÍNH TẢ
    assert r.kind == "dictation"
    assert worker.submit(lambda c: c.state().active_cell).result(timeout=30) == before
