"""Trợ lý AI với client GIẢ (không gọi mạng): vòng lặp công cụ, giới hạn, an toàn, định tuyến trong Assistant."""
from types import SimpleNamespace as NS

import pytest

from test_assistant import FakeTts
from vea.ai import AiAssistant, AiError, AiTool, delete_key, has_key, load_key, save_key
from vea.ai.agent import MAX_ROUNDS
from vea.speech.assistant import Assistant


def text(t, reason="end_turn"):
    return NS(stop_reason=reason, content=[NS(type="text", text=t)])


def call(name, **args):
    return NS(stop_reason="tool_use", content=[NS(type="thinking", thinking="", signature="s"),
                                               NS(type="tool_use", id="t1", name=name, input=args)])


class FakeClient:
    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []
        self.messages = self

    def create(self, **kw):
        self.requests.append({**kw, "messages": list(kw["messages"])})
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


def tool(fn):
    return AiTool("tim", "tìm", {"q": {"type": "string"}}, ["q"], fn)


def test_tool_loop_passes_results_and_keeps_thinking_blocks():
    client = FakeClient(call("tim", q="225"), text("Tìm thấy một văn bản.\n---\n225/QĐ-UBND"))
    a = AiAssistant([tool(lambda q: [{"so_kh": q}])], lambda: "k", client=client)
    r = a.ask("quyết định 225")
    assert r.spoken == "Tìm thấy một văn bản." and r.detail == "225/QĐ-UBND" and r.tools_used == ["tim"]
    second = client.requests[1]["messages"]
    assert second[1]["content"][0].type == "thinking"                  # trả lại nguyên khối suy nghĩ
    assert second[2]["content"][0] == {"type": "tool_result", "tool_use_id": "t1", "content": '[{"so_kh": "225"}]', "is_error": False}
    assert not {"temperature", "top_p", "top_k", "thinking"} & set(client.requests[0])
    assert client.requests[0]["model"] == "claude-opus-5-5"


def test_tool_errors_are_reported_and_loop_is_bounded():
    def boom(q):
        raise ValueError("hỏng")
    client = FakeClient(call("tim", q="x"))
    with pytest.raises(AiError, match="quá phức tạp"):
        AiAssistant([tool(boom)], lambda: "k", client=client).ask("x")
    assert len(client.requests) == MAX_ROUNDS and client.requests[1]["messages"][2]["content"][0]["is_error"] is True


def test_missing_key_and_refusal():
    with pytest.raises(AiError, match="API key"):
        AiAssistant([], lambda: None).ask("chào")
    with pytest.raises(AiError, match="từ chối"):
        AiAssistant([], lambda: "k", client=FakeClient(text("", "refusal"))).ask("x")


def test_key_roundtrip_in_credential_manager():
    target = "VoiceExcelAssistant/test-only"
    delete_key(target)
    assert not has_key(target) and load_key(target) is None
    save_key("  sk-ant-thu-nghiem  ", target)
    try:
        assert load_key(target) == "sk-ant-thu-nghiem"
    finally:
        delete_key(target)
    assert not has_key(target)


class FakeAi:
    def __init__(self, bot, spoken="Xong.", propose=None):
        self.bot, self.spoken, self.propose, self.questions = bot, spoken, propose, []

    def ask(self, q):
        from vea.ai import AiAnswer
        self.questions.append(q)
        if self.propose:
            self.bot.propose_command(self.propose)
        return AiAnswer(self.spoken)


def test_ai_off_by_default_and_dictation_never_goes_to_ai():
    a = Assistant(None, FakeTts(), None)
    assert a.ai is None and "đang tắt" in a.handle_text("hỏi dự án này còn thiếu gì", "command").speak
    assert "chưa hiểu" in a.handle_text("dự án này còn thiếu gì", "command").speak
    a.ai = FakeAi(a)
    a.handle_text("hỏi xem có bao nhiêu hồ sơ", "dictation")
    assert a.ai.questions == []
    a.close()


def test_free_speech_goes_to_ai_only_when_enabled_and_known_commands_do_not():
    a = Assistant(None, FakeTts(), None)
    a.ai = FakeAi(a, "Hồ sơ có 12 văn bản.")
    r = a.handle_text("dự án chiếu sáng còn thiếu văn bản gì", "command")
    assert r.speak == "Hồ sơ có 12 văn bản." and a.ai.questions == ["dự án chiếu sáng còn thiếu văn bản gì"]
    a.handle_text("dừng đọc", "command")
    assert len(a.ai.questions) == 1                                      # lệnh quen thuộc không gửi AI
    a.close()


def test_ai_proposal_that_changes_data_needs_confirmation():
    ran = []
    a = Assistant(None, FakeTts(), None)
    a._execute = lambda it: ran.append(it.name) or __import__("vea.speech.assistant", fromlist=["Reply"]).Reply("command", speak="ok")
    a.ai = FakeAi(a, "Tôi sẽ hoàn tác.", propose="hoàn tác")
    # _execute của lệnh ASK_AI cũng bị thay, nên gọi thẳng đường hỏi AI
    r = a._ask_ai("đổi chỗ giúp tôi")
    assert r.kind == "confirm" and "hoàn tác" in r.speak and ran == []
    a.handle_text("đồng ý", "command")
    assert ran == ["UNDO"]
    assert "Không hiểu" in a.propose_command("xóa toàn bộ dữ liệu")      # AI không đề xuất được thao tác ngoài danh mục
    a.close()


@pytest.mark.parametrize("sentence", ["hội nghị được tổ chức vào ngày mai", "hội đồng thi đua họp", "hơi muộn rồi nhé các bạn"])
def test_words_that_only_look_like_hoi_without_tones_are_not_ai_questions(sentence):
    from vea.speech.commands import parse
    assert parse(sentence).name != "ASK_AI"
