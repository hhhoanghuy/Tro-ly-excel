"""Kiểm tra mục lục từ chỉ mục kho. Bản trùng (cùng số hồ sơ và tên) chỉ tính file nhiều văn bản nhất."""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from ..excel.textutil import normalize
from ..text import gpmb

DUP_STT, GAP_STT, BAD_DATE, NO_DATE, NO_SUMMARY = ("Số thứ tự trùng", "Thiếu số thứ tự", "Ngày tháng không hợp lệ",
                                                  "Thiếu ngày tháng", "Thiếu trích yếu")
GPMB_MISSING = "Hộ GPMB còn thiếu mục"             # ô danh mục của một hộ (text/gpmb.py): thay cho kiểm tra ngày/trích yếu
DUP_DOC = "Số ký hiệu lặp lại (cần xem)"         # cùng số ký hiệu và ngày: có thể nhập trùng, có thể là bản sao có chủ ý
_FULL = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_MONTH = re.compile(r"^(\d{1,2})/(\d{4})$")
_YEAR = re.compile(r"^(\d{4})$")


@dataclass
class Issue:
    dossier: str
    title: str
    path: str
    row: int | None
    stt: str
    kind: str
    detail: str


@dataclass
class DossierSummary:
    dossier: str
    title: str
    path: str
    documents: int
    first_year: int | None
    last_year: int | None
    copies: int
    issues: int = 0


@dataclass
class CheckResult:
    dossiers: list[DossierSummary] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    years: Counter = field(default_factory=Counter)

    def counts(self) -> Counter:
        return Counter(i.kind for i in self.issues)


def parse_date(text: str, today: dt.date | None = None) -> tuple[bool, int | None]:
    """(hợp lệ, năm). Chấp nhận dd/mm/yyyy, mm/yyyy, yyyy; năm từ 1945 tới năm sau."""
    today = today or dt.date.today()
    t = text.strip().split()[0] if text.strip() else ""
    try:
        if m := _FULL.match(t):
            dt.date(int(m[3]), int(m[2]), int(m[1])); year = int(m[3])
        elif m := _MONTH.match(t):
            if not 1 <= int(m[1]) <= 12:
                return False, None
            year = int(m[2])
        elif m := _YEAR.match(t):
            year = int(m[1])
        else:
            return False, None
    except ValueError:
        return False, None
    return (True, year) if 1945 <= year <= today.year + 1 else (False, None)


def _selected_files(db, number: str | None) -> list[tuple]:
    rows = db.execute("SELECT f.id, f.path, f.number, f.title, count(d.id) n FROM files f LEFT JOIN docs d ON d.file_id=f.id "
                      "WHERE f.kind='docs' GROUP BY f.id ORDER BY n DESC, f.path").fetchall()
    groups: dict[tuple, list] = {}
    for r in rows:
        if number is not None and r["number"].lstrip("0") != str(number).lstrip("0"):
            continue
        groups.setdefault((r["number"], normalize(r["title"])), []).append(r)
    out = [(files[0], len(files)) for files in groups.values()]
    out.sort(key=lambda x: (not x[0]["number"], int(x[0]["number"] or 0), x[0]["title"]))
    return out


def check_archive(index, number: str | None = None) -> CheckResult:
    result = CheckResult()
    with closing(index._db()) as db:
        for f, copies in _selected_files(db, number):
            docs = db.execute("SELECT row, stt, so_kh, ngay, tac_gia, trich_yeu FROM docs WHERE file_id=? ORDER BY row", (f["id"],)).fetchall()
            found: list[Issue] = []
            add = lambda row, stt, kind, detail: found.append(Issue(f["number"], f["title"], f["path"], row, stt, kind, detail))
            numbers: dict[int, list] = {}
            same: dict[tuple, list] = {}
            years = []
            for d in docs:
                stt = d["stt"].rstrip(".")
                if stt.isdigit():
                    numbers.setdefault(int(stt), []).append(d["row"])
                label = " ".join((d["so_kh"] or d["trich_yeu"]).split())[:80]
                if normalize(d["so_kh"], tones=False) == "khuyet":
                    continue
                if gpmb.is_gpmb(d["trich_yeu"]):           # một hộ GPMB: không có ngày/số riêng; xem danh mục còn thiếu gì
                    miss = gpmb.missing(gpmb.parse(d["trich_yeu"]))
                    if miss:
                        who = " ".join((d["tac_gia"] or "").split()) or f"dòng {d['row']}"
                        add(d["row"], d["stt"], GPMB_MISSING, f"{who}: " + "; ".join(miss))
                    continue
                if d["so_kh"].strip():
                    same.setdefault(("".join(d["so_kh"].lower().split()), d["ngay"].strip()), []).append((d["row"], d["stt"]))
                if not d["ngay"].strip():
                    add(d["row"], d["stt"], NO_DATE, label)
                else:
                    ok, year = parse_date(d["ngay"])
                    if ok:
                        years.append(year)
                        result.years[year] += 1
                    else:
                        add(d["row"], d["stt"], BAD_DATE, f"“{d['ngay']}” – {label}")
                if not d["trich_yeu"].strip():
                    add(d["row"], d["stt"], NO_SUMMARY, label)
            for n, rows in sorted(numbers.items()):
                if len(rows) > 1:
                    add(rows[1], str(n), DUP_STT, f"số {n} ở các dòng {', '.join(map(str, rows))}")
            for (code, day), hits in same.items():
                if len(hits) > 1:
                    add(hits[1][0], hits[1][1], DUP_DOC, f"{code} {day} ở các dòng {', '.join(str(r) for r, _ in hits)}".strip())
            if numbers:
                missing = [n for n in range(1, max(numbers) + 1) if n not in numbers]
                if missing:
                    shown = ", ".join(map(str, missing[:15])) + ("…" if len(missing) > 15 else "")
                    add(None, "", GAP_STT, f"không có văn bản cho số: {shown} ({len(missing)} số)")
            result.dossiers.append(DossierSummary(f["number"], f["title"], f["path"], len(docs), min(years, default=None),
                                                  max(years, default=None), copies, len(found)))
            result.issues.extend(found)
    return result


# ------------------------------------------------------------------ xuất Excel
def _book():
    import openpyxl
    return openpyxl.Workbook(write_only=True)


def _sheet(wb, name: str, headers: list[str], widths: list[int], rows):
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font
    ws = wb.create_sheet(name)
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w
    ws.freeze_panes = "A2"
    head = []
    for h in headers:
        c = WriteOnlyCell(ws, value=h)
        c.font = Font(bold=True)
        head.append(c)
    ws.append(head)
    for row in rows:
        cells = []
        for v in row:
            c = WriteOnlyCell(ws, value=v)
            if isinstance(v, str):
                c.data_type = "s"                 # nội dung hồ sơ bắt đầu bằng "=" không được thành công thức
                c.alignment = Alignment(vertical="top", wrap_text=True)
            cells.append(c)
        ws.append(cells)
    return ws


def _new_path(folder: Path, stem: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    base = f"{stem}_{dt.datetime.now():%Y%m%d_%H%M%S}"
    path, n = folder / f"{base}.xlsx", 2
    while path.exists():
        path, n = folder / f"{base}_{n}.xlsx", n + 1
    return path


def export_report(result: CheckResult, folder: Path) -> Path:
    wb = _book()
    _sheet(wb, "Lỗi cần xem", ["Hồ sơ số", "Tên hồ sơ", "Dòng", "STT", "Loại", "Chi tiết", "File"], [9, 45, 7, 6, 24, 60, 60],
           ([i.dossier, i.title, i.row, i.stt, i.kind, i.detail, i.path] for i in result.issues))
    _sheet(wb, "Thống kê hồ sơ", ["Hồ sơ số", "Tên hồ sơ", "Số văn bản", "Năm đầu", "Năm cuối", "Số lỗi", "Số bản trùng", "File"],
           [9, 60, 11, 9, 9, 8, 12, 60],
           ([d.dossier, d.title, d.documents, d.first_year, d.last_year, d.issues, d.copies - 1, d.path] for d in result.dossiers))
    _sheet(wb, "Theo năm", ["Năm", "Số văn bản"], [8, 12], sorted(result.years.items()))
    _sheet(wb, "Tổng hợp lỗi", ["Loại", "Số lượng"], [28, 10], result.counts().most_common())
    path = _new_path(Path(folder), "BaoCao_KiemTra")
    wb.save(path)
    return path


def export_catalogue(index, folder: Path, number: str | None = None) -> tuple[Path, int]:
    """Mục lục tổng hợp: mọi văn bản của các hồ sơ (mỗi hồ sơ một bản)."""
    total = 0

    def rows(db):
        nonlocal total
        for f, _ in _selected_files(db, number):
            for d in db.execute("SELECT stt, so_kh, ngay, tac_gia, trich_yeu, so_luong, hop, ghi_chu FROM docs WHERE file_id=? ORDER BY row",
                                (f["id"],)):
                total += 1
                yield [f["number"], f["title"], *tuple(d)]

    wb = _book()
    with closing(index._db()) as db:
        _sheet(wb, "Mục lục tổng hợp", ["Hồ sơ số", "Tên hồ sơ", "STT", "Số, ký hiệu văn bản", "Ngày tháng", "Tác giả",
                                        "Trích yếu nội dung", "Số lượng bản", "Hộp số", "Ghi chú"], [9, 40, 6, 22, 13, 28, 70, 9, 8, 14], rows(db))
    path = _new_path(Path(folder), "MucLuc_TongHop")
    wb.save(path)
    return path, total
