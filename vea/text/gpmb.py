"""Ô "trích yếu" kiểu GPMB: một hộ (người bị thu hồi đất) = một ô nhiều dòng, mỗi dòng một mục giấy tờ.

    - Diện tích thu hồi (m²): 432
    - Vị trí xứ đồng: Cửa Đình
    - Thông báo thu hồi đất (633/TB-UBND): 3 bản
    - Quyết định thu hồi đất: 5735/QĐ-UBND - 4 bản
    - Biên bản bàn giao mặt bằng: 9 bản

Cách viết trong hồ sơ thật không thống nhất (số hiệu trong ngoặc hoặc sau dấu hai chấm, "::", khoảng trắng…). Mọi hàm sửa ở đây
GIỮ NGUYÊN cách viết của từng dòng, chỉ thay phần giá trị: không tự "chuẩn hóa" dữ liệu của người dùng.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..excel.textutil import normalize

AREA, PLACE = "dien tich thu hoi", "vi tri xu dong"
_NUM = re.compile(r"(?<![\d/])(\d+)(/[0-9A-Za-zÀ-ỹĐđ&.\-]*[A-Za-zÀ-ỹĐđ][0-9A-Za-zÀ-ỹĐđ&.\-]*)")   # 629/TB-UBND; không nhận ngày 10/06/2024
_EMPTY_NUM = re.compile(r"\(\s*(/[0-9A-Za-zÀ-ỹĐđ&.\-]+)\s*\)")         # "(/TB-UBND)" – mẫu chưa điền số
_COUNT = re.compile(r"(\d+)\s*bản", re.I)
_DATE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b")
_DEFAULT_SUFFIX = {"thong bao": "/TB-UBND", "quyet dinh": "/QĐ-UBND", "cong van": "/UBND", "bao cao": "/BC-UBND"}


def _key(text: str) -> str:
    return normalize(text, tones=False)


def is_gpmb(text: str) -> bool:
    return isinstance(text, str) and AREA in _key(text) and text.count("\n") >= 2


@dataclass
class Line:
    raw: str              # nguyên văn dòng (giữ để ghi lại đúng cách viết)
    label: str            # "Thông báo thu hồi đất"
    key: str              # nhãn bỏ dấu, chữ thường
    number: str = ""      # "633/TB-UBND"
    count: str = ""       # "3"
    value: str = ""       # diện tích / xứ đồng / ghi chú khác sau dấu hai chấm

    @property
    def is_item(self) -> bool:
        return self.raw.lstrip().startswith("-")

    @property
    def empty(self) -> bool:
        return self.is_item and not (self.number or self.count or self.value.strip(" .:-"))


def _own_number(raw: str) -> re.Match | None:
    """Số hiệu CỦA dòng này: sau dấu hai chấm, hoặc trong ngoặc cuối nhãn. Số nằm giữa nhãn ("phúc đáp công văn số 1069/…",
    "Nghị định 64/CP") là văn bản được nhắc tới, không phải số của mục."""
    cut = raw.find(":")
    if cut >= 0:
        m = _NUM.search(raw, cut)
        if m:
            return m
    head = raw[:cut] if cut >= 0 else raw
    tail = re.search(r"\(([^()]*)\)\s*$", head)
    return _NUM.search(head, tail.start(1), tail.end(1)) if tail else None


def _label_of(body: str) -> str:
    head = re.split(r"\s*:", body, maxsplit=1)[0]
    head = re.sub(r"\s*\((?:[^()]*\d[^()]*|\s*/[^()]*)\)\s*$", "", head)   # bỏ "(633/TB-UBND)", "(/TB-UBND)"; giữ "(m²)", "(Kèm theo QĐ)"
    return head.strip()


def parse_line(raw: str) -> Line:
    body = raw.strip().lstrip("-").strip()
    label = _label_of(body)
    n = _own_number(body)
    c = _COUNT.search(body)
    after = body.split(":", 1)[1] if ":" in body else ""
    value = after.lstrip(":").strip()
    if n:
        value = value.replace(n.group(0), "")
    if c:
        value = value.replace(c.group(0), "")
    value = value.strip(" -–")
    return Line(raw, label, _key(label), n.group(0) if n else "", c.group(1) if c else "", value)


def parse(text: str) -> list[Line]:
    return [parse_line(l) for l in text.split("\n") if l.strip()]


def summary(text: str) -> dict:
    lines = parse(text)
    get = lambda key: next((l for l in lines if l.key.startswith(key)), None)
    area, place = get(AREA), get(PLACE)
    return {"area": area.value if area else "", "place": place.value if place else "",
            "numbers": [(l.label, l.number) for l in lines if l.number],
            "empty": [l.label for l in lines if l.empty and not l.key.startswith((AREA, PLACE))],
            "items": sum(1 for l in lines if l.is_item)}


# ------------------------------------------------------------------ tìm mục theo lời nói
_ALIAS = {
    "thong bao thu hoi": "thong bao thu hoi dat", "quyet dinh thu hoi": "quyet dinh thu hoi dat",
    "quyet dinh phe duyet": "quyet dinh phe duyet phuong an", "phe duyet phuong an": "quyet dinh phe duyet phuong an",
    "ban giao": "bien ban ban giao mat bang", "ban giao mat bang": "bien ban ban giao mat bang", "can cuoc": "can cuoc cong dan",
    "du thao": "du thao phuong an", "tu ke khai": "ban tu ke khai", "trich do": "trich do dia chinh", "hop gia dinh": "bien ban hop gia dinh",
    "khai tu": "trich luc khai tu", "don dong y": "don dong y nhan tien", "so do": "giay chung nhan qsd dat",
}

# chữ viết tắt trong nhãn ↔ cách nói: "(Kèm theo QĐ)" ~ "kèm theo quyết định", "UBND" ~ "ủy ban"
_ABBR = {"qd": "quyet dinh", "bb": "bien ban", "tb": "thong bao", "ubnd": "uy ban", "qsd": "quyen su dung", "cv": "cong van",
         "gpmb": "giai phong mat bang", "uy ban nhan dan": "uy ban"}


def _mkey(key: str) -> str:
    k = f" {key} "
    for a, b in _ABBR.items():
        k = k.replace(f" {a} ", f" {b} ")
    return " ".join(k.split())


def distinct_parts(labels: list[str]) -> list[str]:
    """Phần khác nhau của các nhãn giống nhau ở đầu – để hỏi lại ngắn: "kèm theo BB thẩm định", "kèm theo TB"."""
    if len(labels) < 2:
        return labels
    words = [l.split() for l in labels]
    n = 0
    while all(len(w) > n for w in words) and len({_key(w[n]) for w in words}) == 1:
        n += 1
    if n < 3:
        return labels
    head = " ".join(words[0][:n])
    return [(" ".join(w[n:]).strip(" ()") or f"{head} (không ghi thêm)") for w in words]


def find_line(lines: list[Line], spoken: str) -> tuple[int | None, list[str]]:
    """Chỉ số dòng khớp lời nói; (None, [các nhãn gần giống]) nếu không chắc."""
    from rapidfuzz import fuzz
    q = _key(spoken)
    q = _mkey(_ALIAS.get(q, q))
    scored = []
    for i, l in enumerate(lines):
        if not l.is_item:
            continue
        k = _mkey(l.key)
        if q == k:
            s = 102.0
        elif k.startswith(q):
            s = 101.0                                        # khớp phần đầu: luôn hơn khớp rải rác
        else:                                                # "chứa đủ các từ" (token_set) không được bằng khớp phần đầu
            s = max(min(95.0, fuzz.token_set_ratio(q, k)) if len(q.split()) >= 2 else 0, fuzz.ratio(q, k))
        scored.append((s, i))
    if not scored:
        return None, []
    scored.sort(key=lambda x: (-x[0], x[1]))
    best, i = scored[0]
    margin = 0 if best >= 102 else 3                         # trùng hẳn nhãn: chỉ mơ hồ khi có nhãn trùng y hệt
    close = [lines[j].label for s, j in scored[1:4] if s >= best - margin]
    if best >= 85 and not close:                             # hai mục cùng khớp phần đầu ("thông báo …"): hỏi lại, không đoán
        return i, []
    return None, [lines[i].label, *close] if best >= 70 else []


# ------------------------------------------------------------------ sửa một dòng, giữ cách viết
def _suffix(line: Line) -> str:
    m = _own_number(line.raw)
    if m:
        return m.group(2)
    m = _EMPTY_NUM.search(line.raw)
    if m:
        return m.group(1)
    return next((s for k, s in _DEFAULT_SUFFIX.items() if line.key.startswith(k)), "")


def is_document(line: Line) -> bool:
    """Dòng mang số hiệu văn bản (thông báo, quyết định, công văn… hoặc đã có/chờ số hiệu)."""
    return bool(_suffix(line))


def with_number(line: Line, number: str) -> str:
    if "/" not in number and not is_document(line):
        raise ValueError(f"Mục \"{line.label}\" không phải văn bản có số hiệu.")
    full = number if "/" in number else f"{number}{_suffix(line)}"
    raw = line.raw
    m = _own_number(raw)
    if m:
        return raw[:m.start()] + full + raw[m.end():]
    if _EMPTY_NUM.search(raw):
        return _EMPTY_NUM.sub(f"({full})", raw, count=1)
    if ":" in raw:
        head, tail = raw.split(":", 1)
        return f"{head.rstrip()} ({full}):{tail}"
    return f"{raw.rstrip()} ({full}):"


def with_count(line: Line, count: int) -> str:
    raw = line.raw
    if _COUNT.search(raw):
        return _COUNT.sub(f"{count} bản", raw, count=1)
    body = raw.rstrip()
    if ":" not in body:
        return f"{body}: {count} bản"
    head, tail = body.split(":", 1)
    tail = re.sub(r"^\s*:?\s*0?\s*$", "", tail)               # "…: 0", "…:" → điền số bản
    return f"{head}:{tail.rstrip()} {count} bản" if tail.strip() else f"{head}: {count} bản"


def with_value(line: Line, value: str) -> str:
    """Diện tích, xứ đồng: thay toàn bộ phần sau dấu hai chấm."""
    if ":" not in line.raw:
        return f"{line.raw.rstrip()}: {value}"
    head = line.raw.split(":", 1)[0]
    return f"{head}: {value}"


def replace_line(text: str, index: int, new_raw: str | None) -> str:
    """Thay (hoặc bỏ, nếu None) dòng thứ `index` trong danh sách parse(text); giữ nguyên mọi dòng khác, kể cả dòng trống."""
    out, k = [], -1
    for l in text.split("\n"):
        if l.strip():
            k += 1
            if k == index:
                if new_raw is not None:
                    out.append(new_raw)
                continue
        out.append(l)
    return "\n".join(out)


def blank_template(text: str) -> str:
    """Mẫu cho hộ mới từ ô của hộ trước: bỏ diện tích, xứ đồng, số hiệu, ngày; GIỮ danh sách mục và số bản."""
    out = []
    for l in text.split("\n"):
        if not l.strip():
            out.append(l)
            continue
        p = parse_line(l)
        raw = l
        if p.key.startswith((AREA, PLACE)):
            raw = l.split(":", 1)[0] + ":" if ":" in l else l
        else:
            # giữ nhãn (kèm "(/TB-UBND)") và số bản; bỏ mọi giá trị riêng của hộ trước: số hiệu, ngày, ghi chú, ký tự lạc ("K172")
            head = l.split(":", 1)[0] if ":" in l else l
            head = _NUM.sub(lambda m: m.group(2), head)          # "(633/TB-UBND)" → "(/TB-UBND)"
            head = re.sub(r"[ \t]{2,}", " ", head).rstrip()
            raw = f"{head}:" + (f" {p.count} bản" if p.count and p.count != "0" else "")
        out.append(raw)
    return "\n".join(out).rstrip("\n")


def missing(lines: list[Line]) -> list[str]:
    """Mục còn phải điền: dòng trống; diện tích/xứ đồng chưa có; văn bản chưa có số hiệu."""
    out = []
    for l in lines:
        if not l.is_item:
            continue
        if l.key.startswith((AREA, PLACE)):
            if not l.value.strip(" .:-"):
                out.append(l.label)
        elif l.empty or (l.count == "0" and not l.number and not l.value.strip(" .:-")):
            out.append(l.label)
        elif is_document(l) and not l.number:
            out.append(f"{l.label} (chưa có số hiệu)")
    return out
