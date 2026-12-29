"""Bộ quy tắc: kết quả OCR của MỘT khung hình → giá trị từng trường, trạng thái và vùng trên ảnh.

Vị trí tính TƯƠNG ĐỐI theo quốc hiệu/tiêu ngữ (không theo tọa độ khung), nên trang nằm đâu trong khung cũng được.
Trạng thái: ok (đúng định dạng, đủ tin cậy) · review (có giá trị nhưng người dùng phải xem) · missing (để trống).
Độ tin cậy của OCR không đáng tin tuyệt đối: cả “ok” vẫn cần người dùng xác nhận trước khi ghi.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..ocr.types import OcrLine, OcrResult, Quad, bounds, rect_quad
from .lexicon import Lexicon, apply_casing
from .text import abbreviate, contains_like, expand, key, known_types, name_case, sentence_case, squash, starts_like, style_from_known

DEFAULT_RULES = Path(__file__).resolve().parents[2] / "data" / "ocr_rules" / "muc_luc.json"
OK, REVIEW, MISSING = "ok", "review", "missing"
METHODS = ("regex", "keyword", "date", "agency", "title", "official_letter", "label_value", "region", "doc_type")


@dataclass
class FieldValue:
    id: str
    label: str
    value: str = ""
    status: str = MISSING
    confidence: float = 0.0
    quad: Quad | None = None
    reasons: list[str] = field(default_factory=list)
    alternatives: list[str] = field(default_factory=list)
    handwriting: bool = False          # vùng có vẻ viết tay (vea.rules.handwriting): luôn “cần xem”


@dataclass
class Extraction:
    fields: dict[str, FieldValue]
    frame_id: str = ""
    notes: list[str] = field(default_factory=list)
    header_band: Quad | None = None      # dải ngay dưới quốc hiệu nơi thường ghi số và ngày: để người dùng nhìn khi máy không đọc ra

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RuleSet:
    data: dict
    phrases: list[str] = field(default_factory=list)     # cụm từ soạn tay để sửa dấu (data["phrases_files"])
    learned: list[str] = field(default_factory=list)     # cụm máy gom từ văn bản (data["learned_files"])
    _lexicons: dict = field(default_factory=dict, repr=False)

    def lexicon(self, texts: tuple[str, ...]) -> Lexicon:
        if texts not in self._lexicons:                    # dựng một lần cho mỗi bảng: vài chục nghìn cụm
            self._lexicons[texts] = Lexicon(self.phrases, texts, self.learned)
        return self._lexicons[texts]

    def __post_init__(self):
        ids = [f["id"] for f in self.data["fields"]]
        if len(ids) != len(set(ids)):
            raise ValueError("Bộ quy tắc có trường trùng mã")
        for f in self.data["fields"]:
            for r in f["rules"]:
                if r["method"] not in METHODS:
                    raise ValueError(f"Trường {f['id']}: phương pháp lạ “{r['method']}” (có: {', '.join(METHODS)})")
                if "pattern" in r:
                    re.compile(r["pattern"])


def load_rules(path: str | Path | None = None) -> RuleSet:
    path = Path(path or DEFAULT_RULES)
    data = json.loads(path.read_text(encoding="utf-8"))
    def lines(option: str) -> list[str]:
        return [s.strip() for name in data.get(option, []) for s in (path.parent / name).read_text(encoding="utf-8").splitlines()
                if s.strip() and not s.startswith("#")]

    return RuleSet(data, lines("phrases_files"), lines("learned_files"))


# ---------------------------------------------------------------- thư viện trường và trường tùy chỉnh
LIBRARY_PATH = Path(__file__).resolve().parents[2] / "data" / "ocr_rules" / "thu_vien_truong.json"


def load_library(path: str | Path | None = None) -> list[dict]:
    return json.loads(Path(path or LIBRARY_PATH).read_text(encoding="utf-8"))["fields"]


def custom_spec(c: dict) -> dict:
    """Trường do người dùng tự thêm (không sửa mã): c = {id, label, kind: 'label'|'region'|'pattern', labels|rect|pattern, zone, max_lines}.

    Luôn “cần xem”: chưa có số đo độ chính xác cho trường tự thêm."""
    kind = c.get("kind", "label")
    if kind == "label":
        labels = [s.strip() for s in c["labels"] if s.strip()]
        if not labels:
            raise ValueError(f"Trường “{c['label']}”: chưa có cụm nhãn")
        rule = {"method": "label_value", "labels": labels, "zone": c.get("zone", "all"), "max_lines": int(c.get("max_lines", 1))}
    elif kind == "region":
        rect = c["rect"]
        if len(rect) != 4 or not (0 <= rect[0] < rect[2] <= 1.001 and 0 <= rect[1] < rect[3] <= 1.001):
            raise ValueError(f"Trường “{c['label']}”: vùng không hợp lệ {rect}")
        rule = {"method": "region", "rect": rect}
    elif kind == "pattern":
        re.compile(c["pattern"])
        rule = {"method": "regex", "pattern": c["pattern"], "zone": c.get("zone", "all")}
    else:
        raise ValueError(f"Trường “{c['label']}”: kiểu “{kind}” không có")
    return {"id": c["id"], "label": c["label"], "always_review": True, "review_reason": "trường bạn tự thêm, chưa đo độ chính xác", "rules": [rule]}


def build_ruleset(field_ids: list[str], custom: list[dict] | None = None, base: RuleSet | None = None, library: list[dict] | None = None) -> RuleSet:
    """Bộ quy tắc chỉ gồm các trường được chọn, theo thứ tự đã chọn. Mã lạ → ValueError (không bỏ qua im lặng)."""
    base = base or load_rules()
    lib = {f["id"]: f for f in (library or load_library())}
    extra = {c["id"]: custom_spec(c) for c in custom or []}
    clash = set(extra) & set(lib)
    if clash:
        raise ValueError(f"Mã trường tự thêm trùng thư viện: {', '.join(sorted(clash))}")
    fields = []
    for fid in field_ids:
        if fid not in lib and fid not in extra:
            raise ValueError(f"Không có trường “{fid}” trong thư viện hay trường tự thêm")
        spec = extra.get(fid) or {k: v for k, v in lib[fid].items() if k not in ("aliases", "measured", "description")}
        fields.append(spec)
    data = dict(base.data)
    data["fields"] = fields
    return RuleSet(data, base.phrases, base.learned)


# ---------------------------------------------------------------- bố cục
def _center(line: OcrLine) -> tuple[float, float]:
    left, top, right, bottom = bounds(line.quad)
    return (left + right) / 2, (top + bottom) / 2


# “Số” phải có dấu hai chấm, chữ số hoặc gạch chéo theo sau: “SỞ Tài nguyên” không phải dòng số ký hiệu
_NUMBER_LINE = re.compile(r"^\W{0,2}s[ốôồổỗộoóòỏõọ6]\s*(?:[:.;]|\d|/)", re.IGNORECASE)


def _is_heading(line: OcrLine) -> bool:
    """Tên cơ quan viết IN HOA; dòng độ tin thấp hoặc chữ thường ở đó là nhiễu của gạch chân."""
    letters = [c for c in line.text if c.isalpha()]
    return len(letters) >= 4 and line.confidence >= 0.5 and sum(c.isupper() for c in letters) >= 0.7 * len(letters)


def _split_motto(line: OcrLine) -> list[OcrLine]:
    """Hai cột đứng sát nhau bị đọc thành một dòng “<cơ quan> CỘNG HÒA XÃ HỘI …”: tách tại đầu quốc hiệu."""
    words = line.words
    for i in range(1, len(words) - 2):
        if key(" ".join(w.text for w in words[i:i + 3])) == "cong hoa xa":
            parts = []
            for group in (words[:i], words[i:]):
                boxes = [bounds(w.quad) for w in group]
                quad = rect_quad(min(b[0] for b in boxes), min(b[1] for b in boxes),
                                 max(b[2] for b in boxes), max(b[3] for b in boxes))
                confidence = sum(w.confidence for w in group) / len(group)
                parts.append(OcrLine(" ".join(w.text for w in group), quad, confidence, tuple(group)))
            return parts
    return [line]


class Layout:
    style: dict = {}                                        # cách viết tên cơ quan theo bảng của người dùng (extract gán)
    extra_types: tuple = ()                                 # loại tài liệu lấy thêm từ bảng của người dùng

    def __init__(self, result: OcrResult):
        # bỏ rác do gạch chân, viền giấy: độ tin quá thấp hoặc gần như không có chữ số
        self.lines = [l for raw in result.lines for l in _split_motto(raw) if l.confidence >= 0.3 and len(re.findall(r"\w", l.text)) >= 2]
        heights = [bounds(l.quad)[3] - bounds(l.quad)[1] for l in self.lines]
        self.h = statistics.median(heights) if heights else 1.0
        motto = [l for l in self.lines if contains_like(l.text, "cộng hòa xã hội chủ nghĩa", 80)
                 or contains_like(l.text, "độc lập tự do hạnh phúc", 80)]
        self.motto = motto[:2]
        self.band: Quad | None = None
        self.width, self.height = result.width, result.height
        self.zones: dict[str, list[OcrLine]] = {"all": self.lines, "top": self.lines[:15], "number": [], "date": [], "agency": [], "under_number": [], "body": []}
        if not motto:
            self.zones["body"] = self.lines[:12]            # trang không có quốc hiệu: chỉ thử tìm tên loại tài liệu ở đầu trang
            return
        left = min(bounds(l.quad)[0] for l in self.motto)
        top = min(bounds(l.quad)[1] for l in self.motto)
        bottom = max(bounds(l.quad)[3] for l in self.motto)
        near = [l for l in self.lines if top - 4 * self.h <= _center(l)[1] <= bottom + 7 * self.h and l not in self.motto]
        self.band = rect_quad(0, bottom + 0.3 * self.h, result.width, bottom + 4 * self.h)
        left_side = [l for l in near if _center(l)[0] < left]
        number = [l for l in left_side if _NUMBER_LINE.match(l.text)][:1]
        self.zones["number"] = number
        self.zones["date"] = [l for l in near if _center(l)[0] >= left and contains_like(l.text, "ngày", 99)
                              and contains_like(l.text, "năm", 99)][:1]
        row = [bounds(l.quad)[1] for l in number + self.zones["date"]]
        limit = min(row) if row else bottom + 3 * self.h
        self.zones["agency"] = [l for l in left_side if _center(l)[1] < limit and l not in number and _is_heading(l)]
        if number:
            under = bounds(number[0].quad)[3]
            self.zones["under_number"] = [l for l in left_side if under <= _center(l)[1] <= under + 5 * self.h]
        header_end = max((bounds(l.quad)[3] for l in self.zones["number"] + self.zones["date"]), default=bottom)
        self.zones["body"] = [l for l in self.lines if _center(l)[1] > header_end]


def _found(spec: dict, value: str, lines: list[OcrLine], reasons: list[str] | None = None) -> FieldValue:
    boxes = [bounds(l.quad) for l in lines]
    quad = rect_quad(min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    words = [w for l in lines for w in l.words]
    confidence = min((w.confidence for w in words if re.search(r"\w", w.text)), default=min(l.confidence for l in lines))
    return FieldValue(spec["id"], spec["label"], value, REVIEW if reasons else OK, confidence, quad, list(reasons or []))


# ---------------------------------------------------------------- phương pháp
def _regex(spec, rule, layout, ruleset) -> FieldValue | None:
    hits = []
    for line in layout.zones.get(rule.get("zone", "all"), []):
        for m in re.finditer(rule["pattern"], line.text, re.IGNORECASE):
            hits.append((m.group(1) if m.groups() else m.group(), line))
    if not hits:
        return None
    value = re.sub(r"\s*([/-])\s*", r"\1", squash(hits[0][0]))
    out = _found(spec, value, [hits[0][1]])
    others = sorted({squash(v) for v, _ in hits[1:]} - {squash(hits[0][0])})
    if others:
        out.status, out.alternatives = REVIEW, others
        out.reasons.append("có nhiều chỗ khớp")
    return out


def _keyword(spec, rule, layout, ruleset) -> FieldValue | None:
    """Giá trị đứng sau từ khóa trên cùng dòng, hoặc ở dòng kế bên dưới."""
    lines = layout.zones.get(rule.get("zone", "all"), [])
    for i, line in enumerate(lines):
        m = re.search(rf"{rule['keyword']}\s*[:.]?\s*(.*)", line.text, re.IGNORECASE)
        if not m:
            continue
        if squash(m.group(1)):
            return _found(spec, squash(m.group(1)), [line])
        if i + 1 < len(lines):
            return _found(spec, squash(lines[i + 1].text), [lines[i + 1]], ["lấy ở dòng dưới từ khóa"])
    return None


_DATE = re.compile(r"ng[àaảã]y\D{0,3}(\d{1,2})\D{0,3}th[áaà]ng\D{0,3}(\d{1,2})\D{0,3}n[ăaâ]m\D{0,3}(\d{4})", re.IGNORECASE)


def _date(spec, rule, layout, ruleset) -> FieldValue | None:
    for line in layout.zones.get(rule.get("zone", "date"), []):
        m = _DATE.search(line.text)
        if not m:
            continue
        day, month, year = (int(g) for g in m.groups())
        low, high = ruleset.data.get("date_years", [1900, 2100])
        try:
            date = dt.date(year, month, day)
        except ValueError:
            return None
        if not low <= date.year <= high:
            return None
        return _found(spec, date.strftime("%d/%m/%Y"), [line])
    return None


def _agency(spec, rule, layout, ruleset) -> FieldValue | None:
    lines = layout.zones.get(rule.get("zone", "agency"), [])
    if not lines:
        return None
    starts = ruleset.data.get("unit_starts", [])
    groups: list[list[str]] = []
    for line in lines:
        text = unicodedata.normalize("NFC", squash(line.text)).strip(" .,_-|'\"")      # OCR có khi trả dấu rời (NFD): không khớp từ điển
        new_unit = any(text.lower().startswith(s + " ") for s in starts)       # so CÓ dấu: “bàn” không phải “ban”
        if not groups or new_unit:
            groups.append([text])
        else:
            groups[-1].append(text)
    table = ruleset.data.get("abbreviations", {})
    if layout.style.get("abbreviate") is False:             # bảng của người dùng viết đủ “Ủy ban nhân dân …”
        table = {}
    keep = set(table.values())
    case = sentence_case if layout.style.get("case") == "sentence" else name_case
    value = "\n".join(case(abbreviate(" ".join(g), table), keep) for g in groups)
    value = value.replace("uỷ", "ủy").replace("Uỷ", "Ủy").replace("UỶ", "ỦY")        # bảng thật viết “Ủy” (dấu trên chữ y), không có dòng nào viết “Uỷ”
    return _found(spec, value, lines, ["viết hoa tự suy từ chữ in hoa"])


def _title(spec, rule, layout, ruleset) -> FieldValue | None:
    lines = layout.zones.get(rule.get("zone", "body"), [])
    types = sorted({*ruleset.data.get("document_types", []), *layout.extra_types}, key=len, reverse=True)
    for i, line in enumerate(lines[:6]):                    # tên loại văn bản nằm ngay dưới phần đầu trang
        letters = [c for c in line.text if c.isalpha()]
        if not letters or sum(c.isupper() for c in letters) < 0.8 * len(letters):
            continue
        kind = next((t for t in types if starts_like(line.text, t, 75)), None)
        if kind is None:
            continue
        rest_of_head = squash(line.text).split()[len(kind.split()):]
        head = " ".join([kind, *(w.lower() for w in rest_of_head)]).strip(" .,:;")
        body: list[OcrLine] = []
        previous, gaps, head_gap = line, [], 0.0
        for nxt in lines[i + 1:]:
            gap = bounds(nxt.quad)[1] - bounds(previous.quad)[3]
            # giãn dòng tham chiếu: giữa các dòng trích yếu; mới có một dòng thì lấy khoảng tên loại → dòng đó
            usual = max(gaps) if gaps else head_gap
            if (len(body) >= ruleset.data.get("title_max_lines", 5) or gap > 2.0 * layout.h
                    or (body and gap > max(0.7 * layout.h, 2.0 * usual))          # đoạn thân cách xa hơn hẳn
                    or (body and re.search(r"\w{3,}\)?\.$", body[-1].text.strip()))  # trích yếu đã kết thúc bằng dấu chấm
                    or _NUMBER_LINE.match(nxt.text)
                    or any(starts_like(nxt.text, s, 88) for s in ruleset.data.get("title_stops", []))):
                break
            if body:
                gaps.append(max(0.0, gap))
            else:
                head_gap = max(0.0, gap)
            body.append(nxt)
            previous = nxt
        text = squash(" ".join(l.text for l in body)).lstrip(" '\"‘.,_-")
        return _found(spec, f"{head}\n{text}" if text else head, [line, *body])
    return None


def _official_letter(spec, rule, layout, ruleset) -> FieldValue | None:
    """Công văn: không có dòng tên loại, trích yếu là “V/v …” dưới số ký hiệu."""
    lines = layout.zones.get(rule.get("zone", "under_number"), [])
    for i, line in enumerate(lines):
        m = re.match(r"\s*V\s*/\s*v\s*[:.]?\s*(.*)", line.text, re.IGNORECASE)
        if m:
            text = squash(" ".join([m.group(1), *(l.text for l in lines[i + 1:])]))
            return _found(spec, f"Công văn\nVề việc {text}", lines[i:], ["công văn: ghép từ dòng V/v"]) if text else None
    return None


def _strip_label(text: str, label: str) -> str:
    """Bỏ nhãn (số chữ của nhãn) ở đầu dòng, rồi bỏ dấu hai chấm, gạch đầu dòng."""
    words = squash(text).split()
    return " ".join(words[len(label.split()):]).lstrip(" :.-–—_").strip()


def _label_value(spec, rule, layout, ruleset) -> FieldValue | None:
    """Giá trị đứng sau một nhãn (chịu được sai dấu): cùng dòng, hoặc dòng kế bên dưới. `max_lines` > 1 lấy thêm các dòng sau."""
    lines = layout.zones.get(rule.get("zone", "all"), [])
    for i, line in enumerate(lines):
        label = next((lab for lab in rule["labels"] if starts_like(line.text, lab, rule.get("threshold", 85))), None)
        if label is None:
            continue
        rest = _strip_label(line.text, label)
        taken = [line] if rest else []
        parts = [rest] if rest else []
        for nxt in lines[i + 1:i + 1 + max(1, int(rule.get("max_lines", 1))) - (1 if rest else 0)]:
            if bounds(nxt.quad)[1] - bounds(taken[-1].quad if taken else line.quad)[3] > 2.0 * layout.h:
                break
            parts.append(squash(nxt.text))
            taken.append(nxt)
        value = squash(" ".join(p for p in parts if p))
        if value:
            return _found(spec, value, taken, [] if rest else ["lấy ở dòng dưới nhãn"])
    return None


def _content_box(layout: Layout) -> tuple[float, float, float, float] | None:
    boxes = [bounds(l.quad) for l in layout.lines]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def region_rect(layout: Layout, quad: Quad) -> list[float] | None:
    """Vùng người dùng khoanh (quad trên khung) → tỉ lệ so với khung chứa toàn bộ chữ của trang. Dùng cho “dạy bằng ví dụ”."""
    box = _content_box(layout)
    if box is None or box[2] <= box[0] or box[3] <= box[1]:
        return None
    left, top, right, bottom = bounds(quad)
    w, h = box[2] - box[0], box[3] - box[1]
    return [round((left - box[0]) / w, 4), round((top - box[1]) / h, 4), round((right - box[0]) / w, 4), round((bottom - box[1]) / h, 4)]


def _region(spec, rule, layout, ruleset) -> FieldValue | None:
    """Vùng cố định tính theo khung chứa toàn bộ chữ của trang (không theo khung camera): dùng cho biểu mẫu có bố cục cố định."""
    box = _content_box(layout)
    if box is None:
        return None
    l, t, r, b = rule["rect"]
    w, h = box[2] - box[0], box[3] - box[1]
    x0, y0, x1, y1 = box[0] + l * w, box[1] + t * h, box[0] + r * w, box[1] + b * h
    chosen = [ln for ln in layout.lines if x0 <= _center(ln)[0] <= x1 and y0 <= _center(ln)[1] <= y1]
    chosen.sort(key=lambda ln: (round(bounds(ln.quad)[1] / max(layout.h, 1)), bounds(ln.quad)[0]))
    value = squash(" ".join(ln.text for ln in chosen))
    return _found(spec, value, chosen, ["vùng do bạn chỉ định"]) if value else None


def _doc_type(spec, rule, layout, ruleset) -> FieldValue | None:
    """Tên loại văn bản (dòng đầu của trích yếu): Quyết định, Tờ trình, Công văn…"""
    found = _title(spec, {"zone": rule.get("zone", "body")}, layout, ruleset) or _official_letter(spec, {"zone": "under_number"}, layout, ruleset)
    if found is None:
        return None
    found.value = found.value.split("\n")[0]
    return found


_RUN = {"regex": _regex, "keyword": _keyword, "date": _date, "agency": _agency, "title": _title, "official_letter": _official_letter,
        "label_value": _label_value, "region": _region, "doc_type": _doc_type}


# ---------------------------------------------------------------- đối chiếu với giá trị đã có
def _match_known(value: FieldValue, known: list[str], table: dict[str, str] | None = None) -> bool:
    """Sửa dấu/viết hoa theo cách đã viết trong bảng, từng dòng. Chỉ khi khóa bỏ dấu TRÙNG KHÍT và duy nhất.

    Khóa so khớp đã đổi viết tắt thành viết đủ: “UBND Huyện X” và “Ủy ban nhân dân huyện X” là cùng một cơ quan."""
    table = table or {}
    forms: dict[str, set[str]] = {}
    for entry in known:
        for part in [entry, *entry.split("\n")]:
            if part.strip():
                forms.setdefault(key(expand(part, table)), set()).add(part.strip())
    changed, unknown, out = False, False, []
    for part in value.value.split("\n"):
        found = forms.get(key(expand(part, table)), set())
        if len(found) == 1:
            new = next(iter(found))
            changed |= new.casefold() != part.casefold()
            out.append(new)
        else:
            unknown = True
            out.append(part)
    value.value = "\n".join(out)
    value_from_table = not unknown
    if value_from_table:
        value.reasons = [r for r in value.reasons if not r.startswith("viết hoa tự suy")]
        if changed:
            value.reasons.append("đã sửa dấu theo giá trị có sẵn trong bảng")
        value.status = REVIEW if value.reasons else OK
    return value_from_table


def _fix_marks(value: FieldValue, lexicon: Lexicon) -> None:
    """Chỉ đổi dấu. Đã đổi thì luôn “cần xem” và giữ bản OCR đọc làm phương án khác."""
    fixed = lexicon.fix(value.value)
    if fixed != value.value:
        value.alternatives.append(value.value)
        value.value, value.status = fixed, REVIEW
        value.reasons.append("đã sửa dấu theo từ điển cụm từ")


def extract(result: OcrResult, ruleset: RuleSet, known: dict[str, list[str]] | None = None, style: dict | None = None) -> Extraction:
    """`known`: {mã trường: các giá trị đã có trong bảng} để viết đúng tên cơ quan và làm từ điển sửa dấu.
    `style`: cách viết người dùng chọn rõ trong hồ sơ ({"abbreviate": bool, "case": …}); ghi đè điều suy ra từ `known`."""
    layout = Layout(result)
    layout.style = {**style_from_known((known or {}).get("tac_gia", [])), **(style or {})}
    layout.extra_types = tuple(known_types((known or {}).get("trich_yeu", [])))
    notes = [] if layout.motto else ["không thấy quốc hiệu/tiêu ngữ: không xác định được vị trí các trường đầu trang"]
    out: dict[str, FieldValue] = {}
    for spec in ruleset.data["fields"]:
        value = None
        for rule in spec["rules"]:                          # thứ tự trong file = ưu tiên
            if rule.get("only_without_motto") and layout.motto:      # quy tắc dự phòng cho văn bản không có quốc hiệu
                continue
            value = _RUN[rule["method"]](spec, rule, layout, ruleset)
            if value is not None:
                break
        if value is None:
            value = FieldValue(spec["id"], spec["label"], reasons=["không tìm thấy"])
        else:
            from_table = bool(known and known.get(spec["id"])) and _match_known(value, known[spec["id"]], ruleset.data.get("abbreviations", {}))
            if not from_table:                              # bảng của người dùng đã khớp trọn thì không sửa thêm
                if spec.get("fix_marks"):                  # chỉ dùng giá trị của chính cột này: “Đông Nam Á” ở cột tác giả từng sửa “năm” thành “nam” trong trích yếu
                    _fix_marks(value, ruleset.lexicon(tuple((known or {}).get(spec["id"], ()))))
                if spec.get("fix_case") and layout.style.get("case") != "sentence":
                    value.value = apply_casing(value.value, ruleset.phrases)
            if spec.get("always_review"):
                value.status = REVIEW
                value.reasons.append(spec.get("review_reason", "nội dung dài, cần soát dấu"))
            threshold = spec.get("min_confidence", ruleset.data.get("min_confidence", 0.8))
            if value.confidence < threshold:
                value.status = REVIEW
                value.reasons.append(f"độ tin cậy thấp ({value.confidence:.2f})")
        out[spec["id"]] = value
    return Extraction(out, result.frame_id, notes, layout.band)
