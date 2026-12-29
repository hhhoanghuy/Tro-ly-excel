"""Sửa DẤU tiếng Việt theo cụm từ đã biết. Không thêm bớt chữ, không đụng chữ số.

Chỉ sửa khi: cụm ít nhất 2 chữ liền nhau, bỏ dấu thì trùng khít, và từ điển chỉ có MỘT cách viết.
Chữ đang thuộc một cụm có trong từ điển thì coi là đúng, không sửa.
"""
from __future__ import annotations

import re
import unicodedata

from .text import key

_WORD = re.compile(r"\w+")
_SIZES = (3, 2)
# hai kiểu đặt dấu cùng đúng (hoà/hòa, uỷ/ủy): quy về một khi so sánh
_TONE_PLACE = {unicodedata.normalize("NFC", a): unicodedata.normalize("NFC", b) for a, b in [
    ("oà", "òa"), ("oá", "óa"), ("oả", "ỏa"), ("oã", "õa"), ("oạ", "ọa"), ("oè", "òe"), ("oé", "óe"), ("oẻ", "ỏe"),
    ("oẽ", "õe"), ("oẹ", "ọe"), ("uỳ", "ùy"), ("uý", "úy"), ("uỷ", "ủy"), ("uỹ", "ũy"), ("uỵ", "ụy")]}


def _plain(word: str) -> str:
    word = unicodedata.normalize("NFC", word).lower()
    for old, new in _TONE_PLACE.items():
        if word.endswith(old):
            return word[:-len(old)] + new
    return word


def _runs(text: str) -> list[list[re.Match]]:
    """Các đoạn chữ liền nhau chỉ cách bằng khoảng trắng; chữ có chữ số làm ngắt đoạn."""
    runs: list[list[re.Match]] = [[]]
    end = None
    for m in _WORD.finditer(text):
        if any(c.isdigit() for c in m.group()):
            runs.append([])
            end = None
            continue
        if end is not None and text[end:m.start()].strip(" "):
            runs.append([])
        runs[-1].append(m)
        end = m.end()
    return [r for r in runs if len(r) > 1]


class Lexicon:
    """`phrases` + `texts` (danh sách soạn tay, bảng của người dùng) được phép thay chữ.

    `learned` (cụm máy tự gom từ văn bản): chỉ cụm 3 chữ được thay; cụm 2 chữ chỉ dùng để nhận ra chữ đang đúng
    hoặc nhập nhằng. Đo 2026-12-05: cho cụm 2 chữ học được thay chữ thì làm hỏng “quận”, “năm”, “trồng”.
    """

    def __init__(self, phrases: list[str], texts: list[str] = (), learned: list[str] = ()):
        self.forms: dict[tuple[str, ...], set[tuple[str, ...]]] = {}
        self.trusted: set[tuple[str, ...]] = set()
        for source, trusted in ((phrases, True), (texts, True), (learned, False)):
            for text in source:
                text = unicodedata.normalize("NFC", text)
                for run in (r for line in text.splitlines() for r in _runs(line)):
                    words = [_plain(m.group()) for m in run]
                    for size in _SIZES:
                        for i in range(len(words) - size + 1):
                            gram = tuple(words[i:i + size])
                            self.forms.setdefault(tuple(key(w) for w in gram), set()).add(gram)
                            if trusted or size == 3:
                                self.trusted.add(gram)

    def fix(self, text: str) -> str:
        text = unicodedata.normalize("NFC", text)
        out = list(text)
        for run in _runs(text):
            words = [_plain(m.group()) for m in run]
            keys = [key(w) for w in words]
            locked = set()
            cur = list(words)                               # dạng hiện tại của từng chữ (sau các lần sửa)
            for size in _SIZES:
                for i in range(len(words) - size + 1):
                    if tuple(words[i:i + size]) in self.forms.get(tuple(keys[i:i + size]), ()):
                        locked.update(range(i, i + size))
            for size in _SIZES:
                for i in range(len(words) - size + 1):
                    forms = self.forms.get(tuple(keys[i:i + size]), set())
                    if len(forms) != 1 or not forms <= self.trusted:
                        continue
                    target = next(iter(forms))
                    if any(j in locked and target[j - i] != cur[j] for j in range(i, i + size)):
                        continue                    # cụm đòi đổi một chữ đã được xác nhận đúng: bỏ cả cụm, không sửa một nửa
                                                    # (“nhân dân phường” trùng “Đan Phượng” không được đổi “phường” thành “phượng”)
                    for j, new in enumerate(target, i):
                        old = run[j].group()
                        if j in locked or new == words[j] or len(new) != len(old):
                            continue
                        out[run[j].start():run[j].end()] = [n.upper() if o.isupper() else n for o, n in zip(old, new)]
                        locked.add(j)
                        cur[j] = new
        return "".join(out)


def apply_casing(text: str, phrases: list[str]) -> str:
    """Viết hoa đúng như từ điển (“Thành phố”, “Bộ Xây dựng”) cho cụm trùng cả dấu. Chỉ dùng cho tên cơ quan."""
    for phrase in sorted((p for p in phrases if p[:1].isupper()), key=len):
        text = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w)", lambda m: phrase, text, flags=re.IGNORECASE)
    return text
