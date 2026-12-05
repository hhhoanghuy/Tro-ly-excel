"""Liệt kê và chọn thiết bị ghi âm.

Chỉ số (index) thiết bị của PortAudio thay đổi khi cắm/rút thiết bị hoặc khởi động lại,
nên lựa chọn được lưu bằng (tên, host API) chứ không lưu index.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import sounddevice as sd

from .config import SETTINGS_FILE, TARGET_SR

VIRTUAL_MARKERS = ("voicemeeter", "vb-audio", "vaio", "cable", "virtual", "fxsound", "stereo mix", "sound mapper", "primary sound")
BLUETOOTH_MARKERS = ("bthhfenum", "hands-free", "bluetooth")
HOSTAPI_PREFERENCE = ("Windows WASAPI", "MME", "Windows DirectSound", "Windows WDM-KS")


@dataclass
class InputDevice:
    index: int
    name: str
    hostapi: str
    channels: int
    default_sr: int
    is_default: bool
    is_virtual: bool
    is_bluetooth: bool

    @property
    def warnings(self) -> list[str]:
        w = []
        if self.is_virtual:
            w.append("thiết bị ảo/định tuyến, không phải micro vật lý")
        if self.is_bluetooth:
            w.append("Bluetooth hands-free, chất lượng thoại thấp")
        if self.default_sr < TARGET_SR:
            w.append(f"tần số mẫu {self.default_sr} Hz < {TARGET_SR} Hz")
        if self.hostapi == "Windows WDM-KS":
            w.append("WDM-KS: đã thử trên máy này, không trả về dữ liệu – không dùng")
        return w

    @property
    def label(self) -> str:
        return f"[{self.index}] {self.name} ({self.hostapi})"


def _clean(name: str) -> str:
    return " ".join(name.split())


def list_input_devices() -> list[InputDevice]:
    hostapis = sd.query_hostapis()
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] <= 0:
            continue
        api = hostapis[d["hostapi"]]
        name = _clean(d["name"])
        low = name.lower()
        out.append(InputDevice(
            index=i,
            name=name,
            hostapi=api["name"],
            channels=int(d["max_input_channels"]),
            default_sr=int(d["default_samplerate"]),
            is_default=(api["default_input_device"] == i),
            is_virtual=any(m in low for m in VIRTUAL_MARKERS),
            is_bluetooth=any(m in low for m in BLUETOOTH_MARKERS),
        ))
    return out


def find_device(query: str, hostapi: str | None = None) -> InputDevice:
    """Tìm theo index (số) hoặc chuỗi con của tên; ưu tiên host API theo HOSTAPI_PREFERENCE."""
    devices = list_input_devices()
    if query.isdigit():
        for d in devices:
            if d.index == int(query):
                return d
        raise LookupError(f"Không có thiết bị ghi âm index {query}")
    q = query.lower()
    matches = [d for d in devices if q in d.name.lower()]
    if hostapi:
        matches = [d for d in matches if hostapi.lower() in d.hostapi.lower()]
    if not matches:
        raise LookupError(f"Không tìm thấy thiết bị chứa '{query}'" + (f" trên {hostapi}" if hostapi else ""))
    rank = {h: n for n, h in enumerate(HOSTAPI_PREFERENCE)}
    matches.sort(key=lambda d: rank.get(d.hostapi, 99))
    return matches[0]


def default_physical_device() -> InputDevice | None:
    """Micro mặc định của WASAPI nếu là thiết bị vật lý; nếu không, micro vật lý đầu tiên."""
    devices = list_input_devices()
    rank = {h: n for n, h in enumerate(HOSTAPI_PREFERENCE)}
    physical = [d for d in devices if not d.is_virtual and not d.is_bluetooth and d.default_sr >= TARGET_SR
                and d.hostapi != "Windows WDM-KS"]
    physical.sort(key=lambda d: (not d.is_default, rank.get(d.hostapi, 99)))
    return physical[0] if physical else None


def save_selected(dev: InputDevice) -> None:
    data = _load_settings()
    data["input_device"] = {"name": dev.name, "hostapi": dev.hostapi}
    SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_selected() -> InputDevice | None:
    sel = _load_settings().get("input_device")
    if not sel:
        return None
    for d in list_input_devices():
        if d.name == sel["name"] and d.hostapi == sel["hostapi"]:
            return d
    return None  # thiết bị đã lưu hiện không có mặt


def resolve(query: str | None, hostapi: str | None = None) -> InputDevice:
    """Thứ tự: tham số dòng lệnh → thiết bị đã lưu → micro vật lý mặc định."""
    if query:
        return find_device(query, hostapi)
    dev = load_selected() or default_physical_device()
    if dev is None:
        raise LookupError("Không tìm thấy micro vật lý. Dùng 'python -m bench.mic_test list' để chọn.")
    return dev


def _load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def as_dict(dev: InputDevice) -> dict:
    return asdict(dev)
