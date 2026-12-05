"""Kiểm tra lỗi trong mục lục hồ sơ, dựa trên chỉ mục kho (vea/archive). Không mở, không sửa file gốc.

Nhiều file cùng số hồ sơ và cùng tên dự án là các bản sao của MỘT hồ sơ: chỉ kiểm bản nhiều văn bản nhất, để mỗi lỗi
được báo một lần.

Giới hạn: chỉ mục không giữ dòng "Khuyết" và dòng chỉ điền sẵn STT, nên số thứ tự của các dòng đó nằm giữa hai văn bản
sẽ bị liệt kê là "thiếu số thứ tự" – người dùng cần xem lại, ứng dụng không tự sửa.
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field

from ..excel.textutil import normalize
from ..text import gpmb

BAD_DATE = "Ngày không hợp lệ"
NO_DATE = "Thiếu ngày tháng"
NO_SUMMARY = "Thiếu trích yếu"
DUP_STT = "Trùng số thứ tự"
GAP_STT = "Thiếu số thứ tự"
DUP_DOC = "Số ký hiệu lặp lại (cần xem)"
GPMB_MISSING = "Hộ GPMB còn thiếu mục"

_DATE = re.compile(r"(?:(?:(\d{1,2})/)?(\d{1,2})/)?(\d{4})")
MIN_YEAR = 1900


@dataclass
class DossierInfo:
    dossier: str                  # số hồ sơ ("" nếu không rõ)
    title: str
    path: str                     # bản được kiểm
    copies: int
    rows: list[dict] = field(default_factory=list, repr=False)
    first_year: int | None = None
    last_year: int | None = None

    @property
    def documents(self) -> int:
        return len(self.rows)


@dataclass
class Issue:
    dossier: str
    title: str
    path: str
    row: int                      # dòng Excel (0 = lỗi của cả hồ sơ)
    kind: str
    detail: str


@dataclass
class CheckResult:
    dossiers: list[DossierInfo]
    issues: list[Issue]

    def counts(self) -> Counter:
        return Counter(i.kind for i in self.issues)


def parse_date(text: str, today: dt.date | None = None) -> tuple[bool, int | None]:
    """'dd/mm/yyyy', 'mm/yyyy' hoặc 'yyyy' → (hợp lệ, năm). Ngày không có thật hoặc ở tương lai là không hợp lệ."""
    today = today or dt.date.today()
    m = _DATE.fullmatch(text.strip())
    if not m:
        return False, None
    day, month, year = (int(x) if x else None for x in m.groups())
    if year < MIN_YEAR:
        return False, None
    try:
        first = dt.date(year, 1 if month is None else month, 1 if day is None else day)
    except ValueError:
        return False, None
    return (True, year) if first <= today else (False, None)


def _number_key(number: str) -> str:
    return str(number).strip().lstrip("0") or "0"


def load_dossiers(index, number: str | None = None) -> list[DossierInfo]:
    """Các hồ sơ trong chỉ mục, đã gộp bản sao. number: chỉ lấy hồ sơ có số này ("8" khớp "08")."""
    with closing(index._db()) as db:          # chỉ đọc; ArchiveIndex mở kết nối riêng cho mỗi lần gọi
        files = db.execute("SELECT f.id, f.path, f.number, f.title, count(d.id) AS n FROM files f "
                           "LEFT JOIN docs d ON d.file_id = f.id WHERE f.kind='docs' GROUP BY f.id ORDER BY n DESC, f.path").fetchall()
        groups: dict[tuple, list] = {}
        for f in files:
            if number is not None and (not f["number"] or _number_key(f["number"]) != _number_key(number)):
                continue
            # không rõ số hồ sơ thì tên file chưa đủ để coi là cùng một hồ sơ
            key = (_number_key(f["number"]), normalize(f["title"])) if f["number"] else ("", f["path"])
            groups.setdefault(key, []).append(f)
        out = []
        for copies in groups.values():
            best = copies[0]
            rows = [dict(r) for r in db.execute("SELECT * FROM docs WHERE file_id=? ORDER BY row", (best["id"],))]
            out.append(DossierInfo(best["number"] or "", best["title"], best["path"], len(copies), rows))
    out.sort(key=lambda d: (not d.dossier, int(d.dossier or 0), d.title))
    return out


def _label(r: dict) -> str:
    text = " ".join((r["so_kh"] or r["trich_yeu"]).split())
    return text[:80] or f"STT {r['stt']}"


def _check_dossier(d: DossierInfo, today: dt.date) -> list[Issue]:
    issues: list[Issue] = []

    def add(row: int, kind: str, detail: str) -> None:
        issues.append(Issue(d.dossier, d.title, d.path, row, kind, detail))

    years: list[int] = []
    numbers: dict[int, list[int]] = {}
    same_doc: dict[tuple, list[int]] = {}
    codes: dict[tuple, str] = {}
    for r in d.rows:
        stt = r["stt"].strip().rstrip(".")
        if stt.isdigit():
            numbers.setdefault(int(stt), []).append(r["row"])
        household = gpmb.is_gpmb(r["trich_yeu"])        # một hộ GPMB không phải một văn bản: không đòi ngày tháng
        date = r["ngay"].strip()
        if date:
            ok, year = parse_date(date, today)
            if ok:
                years.append(year)
            else:
                add(r["row"], BAD_DATE, f"{_label(r)}: “{date}”")
        elif not household:
            add(r["row"], NO_DATE, _label(r))
        if not r["trich_yeu"].strip():
            add(r["row"], NO_SUMMARY, _label(r))
        if household:
            missing = gpmb.missing(gpmb.parse(r["trich_yeu"]))
            if missing:
                name = " ".join(r["tac_gia"].split()) or f"dòng {r['row']}"
                add(r["row"], GPMB_MISSING, f"{name}: {'; '.join(missing)}")
        code = normalize(r["so_kh"])
        if any(ch.isdigit() for ch in code):
            key = (code, date)
            same_doc.setdefault(key, []).append(r["row"])
            codes[key] = " ".join(r["so_kh"].split())

    for n, rows in sorted(numbers.items()):
        if len(rows) > 1:
            add(rows[1], DUP_STT, f"Số {n} ở dòng {', '.join(map(str, rows))}")
    if numbers:
        gaps = [n for n in range(min(numbers), max(numbers) + 1) if n not in numbers]
        if gaps:
            listed = ", ".join(map(str, gaps[:20])) + ("…" if len(gaps) > 20 else "")
            add(0, GAP_STT, f"Không thấy văn bản số {listed}")
    for key, rows in same_doc.items():
        if len(rows) > 1:
            add(rows[1], DUP_DOC, f"{codes[key]} ở dòng {', '.join(map(str, rows))}")

    d.first_year, d.last_year = (min(years), max(years)) if years else (None, None)
    return issues


def check_archive(index, number: str | None = None, today: dt.date | None = None) -> CheckResult:
    today = today or dt.date.today()
    dossiers = load_dossiers(index, number)
    return CheckResult(dossiers, [i for d in dossiers for i in _check_dossier(d, today)])
