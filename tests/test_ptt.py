"""Phím giữ-để-nói: logic nhấn/thả/hủy với trạng thái phím giả lập (không cần bàn phím thật)."""
from vea.speech.audio import KeyPoller, PttEvent, VK


class Sim:
    def __init__(self):
        self.down: set[int] = set()
        self.t = 0.0
        self.events: list[PttEvent] = []
        self.poller = KeyPoller(self.events.append, state_fn=lambda vk: vk in self.down, clock=lambda: self.t)

    def step(self, dt=0.05):
        self.t += dt
        self.poller.tick()

    def hold(self, keys, seconds):
        self.down |= set(keys)
        for _ in range(int(seconds / 0.05)):
            self.step()

    def release(self, keys):
        self.down -= set(keys)
        self.step()


def kinds(sim):
    return [(e.kind, e.mode) for e in sim.events]


def test_hold_dictation_key_then_release():
    s = Sim()
    s.hold({VK["rctrl"], 0x11}, 1.0)                 # Windows báo cả Ctrl chung (0x11) và Ctrl phải (0xA3)
    s.release({VK["rctrl"], 0x11})
    assert kinds(s) == [("press", "dictation"), ("release", "dictation")]
    assert s.events[-1].held_s >= 0.9


def test_command_key():
    s = Sim()
    s.hold({VK["rshift"], 0x10}, 0.6)
    s.release({VK["rshift"], 0x10})
    assert kinds(s) == [("press", "command"), ("release", "command")]


def test_tap_too_short_is_cancelled_not_sent():
    s = Sim()
    s.hold({VK["rctrl"], 0x11}, 0.1)
    s.release({VK["rctrl"], 0x11})
    assert kinds(s) == [("press", "dictation"), ("cancel", "dictation")]
    assert "ngắn" in s.events[-1].reason


def test_other_key_while_holding_cancels_ctrl_c_is_not_speech():
    s = Sim()
    s.hold({VK["rctrl"], 0x11}, 0.3)
    s.down.add(ord("C"))                              # người dùng bấm Ctrl+C
    s.step()
    assert kinds(s) == [("press", "dictation"), ("cancel", "dictation")]
    s.release({VK["rctrl"], 0x11, ord("C")})
    assert not any(k == "release" for k, _ in kinds(s))   # không bao giờ gửi đi như một lần nói


def test_mouse_click_while_holding_cancels():
    s = Sim()
    s.hold({VK["rctrl"], 0x11}, 0.3)
    s.down.add(0x01)                                  # VK_LBUTTON: Ctrl+click chọn nhiều ô
    s.step()
    assert kinds(s)[-1] == ("cancel", "dictation")


def test_starting_with_another_key_already_down_never_starts():
    s = Sim()
    s.down.add(ord("A"))
    s.hold({VK["rctrl"], 0x11}, 0.5)
    assert s.events == []


def test_both_ptt_keys_at_once_is_ignored():
    s = Sim()
    s.hold({VK["rctrl"], 0x11, VK["rshift"], 0x10}, 0.5)
    assert s.events == []
