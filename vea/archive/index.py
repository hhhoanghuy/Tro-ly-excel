"""Chỉ mục SQLite (FTS5) cho kho hồ sơ Excel.

Nhận hai loại file:
- Mục lục văn bản: STT | Số, ký hiệu | Ngày tháng | Tác giả | Trích yếu | Số lượng bản | Hộp số | Ghi chú
- Danh mục hồ sơ: … | Số chính thức | TIÊU ĐỀ HỒ SƠ | … | HỘP SỐ | Hồ sơ từ | Hồ sơ đến
Chỉ mục nằm trong thư mục dự án; file của người dùng chỉ được mở để đọc. Mỗi lần gọi mở kết nối riêng (an toàn đa luồng).
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
import warnings
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..excel.textutil import normalize, to_text

SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "$recycle.bin", "appdata", "dist", "build"}
EXTENSIONS = {".xlsx", ".xlsm"}
DOC_FIELDS = ("stt", "so_kh", "ngay", "tac_gia", "trich_yeu", "so_luong", "hop", "ghi_chu")
_HEADERS = {"stt": ("stt",), "so_kh": ("so ky hieu", "so, ky hieu"), "ngay": ("ngay thang", "ngay"), "tac_gia": ("tac gia",),
            "trich_yeu": ("trich yeu",), "so_luong": ("so luong",), "hop": ("hop so",), "ghi_chu": ("ghi chu",)}
# từ không giúp phân biệt kết quả khi người dùng nói câu hỏi
_FILLER = ["tim kiem", "tim", "tra cuu", "trong kho", "toan kho", "van ban", "ho so", "du an", "o hop nao", "o hop so may",
           "hop nao", "nam o dau", "o dau", "cho toi", "giup toi", "ve viec", "lien quan den", "cua", "so"]


def _plain(s: str) -> str:
    return normalize(s, tones=False)


@dataclass
class Hit:
    path: str
    row: int
    dossier: str            # số hồ sơ ("" nếu không rõ)
    title: str              # tên hồ sơ / dự án
    stt: str
    so_kh: str
    ngay: str
    tac_gia: str
    trich_yeu: str
    hop: str
    copies: int = 1         # số file chứa cùng văn bản (bản trùng)


@dataclass
class Box:
    title: str
    number: str             # số chính thức
    boxes: list[str]
    source: str             # file danh mục dùng để trả lời


@dataclass
class ScanReport:
    scanned: int = 0
    updated: int = 0
    removed: int = 0
    failed: list[str] = field(default_factory=list)
    documents: int = 0
    dossiers: int = 0
    catalogs: int = 0


class ArchiveIndex:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._scan_lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._db()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, path TEXT UNIQUE, mtime REAL, size INTEGER, kind TEXT,
                                                 number TEXT, title TEXT);
                CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, file_id INTEGER, row INTEGER, stt TEXT, so_kh TEXT, ngay TEXT,
                                                tac_gia TEXT, trich_yeu TEXT, so_luong TEXT, hop TEXT, ghi_chu TEXT);
                CREATE TABLE IF NOT EXISTS catalog(file_id INTEGER, number TEXT, title TEXT, box TEXT);
                CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(body);
                CREATE INDEX IF NOT EXISTS docs_file ON docs(file_id);
            """)

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.db_path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    # ------------------------------------------------------------------ quét
    @staticmethod
    def _walk(root: Path):
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            for name in files:
                if Path(name).suffix.lower() in EXTENSIONS and not name.startswith("~$"):
                    yield Path(folder) / name

    def scan(self, root: Path, progress: Callable[[int, int], None] | None = None) -> ScanReport:
        """Quét thư mục kho (một kho duy nhất): đọc file mới/đã đổi; bỏ mọi file không còn trong thư mục này."""
        with self._scan_lock:
            return self._scan(root, progress)

    def _scan(self, root: Path, progress: Callable[[int, int], None] | None = None) -> ScanReport:
        root = Path(root)
        if not root.is_dir():
            raise FileNotFoundError(f"Không thấy thư mục kho: {root}")
        paths = list(self._walk(root))
        report = ScanReport(scanned=len(paths))
        with closing(self._db()) as db:
            known = {r["path"]: (r["id"], r["mtime"], r["size"]) for r in db.execute("SELECT id, path, mtime, size FROM files")}
            for n, path in enumerate(paths, 1):
                key = str(path)
                try:
                    st = path.stat()
                except OSError:
                    continue
                old = known.pop(key, None)
                if old and abs(old[1] - st.st_mtime) < 1e-6 and old[2] == st.st_size:
                    continue
                try:
                    kind, number, title, docs, boxes = self._parse(path)
                except Exception:  # noqa: BLE001 – file hỏng/khóa: ghi nhận, không làm hỏng cả lượt quét
                    report.failed.append(key)          # giữ bản chỉ mục cũ, lượt sau đọc lại
                    continue
                if old:
                    self._remove(db, old[0])
                cur = db.execute("INSERT INTO files(path, mtime, size, kind, number, title) VALUES(?,?,?,?,?,?)",
                                 (key, st.st_mtime, st.st_size, kind, number, title))
                fid = cur.lastrowid
                for d in docs:
                    cur = db.execute(f"INSERT INTO docs(file_id, row, {', '.join(DOC_FIELDS)}) VALUES(?,?,{','.join('?' * len(DOC_FIELDS))})",
                                     (fid, d["row"], *(d[f] for f in DOC_FIELDS)))
                    body = _plain(" ".join([d["so_kh"], d["ngay"], d["tac_gia"], d["trich_yeu"], d["ghi_chu"], title]))
                    db.execute("INSERT INTO docs_fts(rowid, body) VALUES(?,?)", (cur.lastrowid, body))
                db.executemany("INSERT INTO catalog(file_id, number, title, box) VALUES(?,?,?,?)", [(fid, *b) for b in boxes])
                report.updated += 1
                db.commit()
                if progress and (n % 20 == 0 or n == len(paths)):
                    progress(n, len(paths))
            for fid, _, _ in known.values():           # đã xóa, hoặc thuộc thư mục kho cũ
                self._remove(db, fid)
                report.removed += 1
            db.commit()
        stats = self.stats()
        report.documents, report.dossiers, report.catalogs = stats["documents"], stats["dossiers"], stats["catalogs"]
        return report

    @staticmethod
    def _remove(db: sqlite3.Connection, file_id: int) -> None:
        db.execute("DELETE FROM docs_fts WHERE rowid IN (SELECT id FROM docs WHERE file_id=?)", (file_id,))
        for table in ("docs", "catalog"):
            db.execute(f"DELETE FROM {table} WHERE file_id=?", (file_id,))
        db.execute("DELETE FROM files WHERE id=?", (file_id,))

    def _parse(self, path: Path):
        import openpyxl
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb.worksheets[0]
            rows = [[to_text(v) for v in r] for r in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
        number = (re.search(r"[Hh]ồ sơ số\s*(\d+)", path.stem) or [None, ""])[1]
        title = path.stem
        for i, row in enumerate(rows[:15]):
            plain = [_plain(c) for c in row]
            if "stt" in plain and any("trich yeu" in c for c in plain):
                columns = {}
                for name, keys in _HEADERS.items():
                    hit = next((j for j, c in enumerate(plain) if any(c == k or c.startswith(_plain(k)) for k in keys)), None)
                    if hit is not None:
                        columns[name] = hit
                head = "\n".join(c for r in rows[:i] for c in r if c)
                m = re.search(r"(?i)hồ sơ số\s*:?\s*(\d+)", head)
                number = m[1] if m else number
                m = re.search(r"(?is)dự án\s*:\s*(.+)", head)
                title = " ".join(m[1].split()) if m else title
                return "docs", number, title, self._documents(rows[i + 1:], i + 2, columns), []
            if any("tieu de ho so" in c for c in plain) and any("hop so" in c for c in plain):
                col = lambda key: next((j for j, c in enumerate(plain) if key in c), None)
                t, n, b = col("tieu de ho so"), col("so chinh thuc"), col("hop so")
                get = lambda r, j: r[j].strip() if j is not None and j < len(r) else ""
                boxes = [(get(r, n), get(r, t), get(r, b)) for r in rows[i + 1:] if get(r, t) and get(r, b)]
                return "catalog", number, path.stem, [], boxes
        return "other", number, path.stem, [], []

    @staticmethod
    def _documents(rows, first_row: int, columns: dict) -> list[dict]:
        out = []
        for k, row in enumerate(rows):
            get = lambda name: row[columns[name]].strip() if name in columns and columns[name] < len(row) else ""
            doc = {f: get(f) for f in DOC_FIELDS}
            if doc["so_kh"] or doc["trich_yeu"]:          # bỏ dòng tiêu đề mục và dòng chỉ điền sẵn STT
                if _plain(doc["so_kh"]) != "khuyet" or doc["trich_yeu"]:
                    doc["row"] = first_row + k
                    out.append(doc)
        return out

    # ------------------------------------------------------------------ tìm
    @staticmethod
    def terms(query: str) -> list[str]:
        q = f" {_plain(query)} "
        for phrase in _FILLER:
            q = q.replace(f" {phrase} ", " ")
        return q.split()

    def search_documents(self, query: str, limit: int = 50) -> list[Hit]:
        words = self.terms(query)
        if not words:
            return []
        with closing(self._db()) as db:
            sql = ("SELECT d.*, f.path, f.number, f.title, bm25(docs_fts) AS score FROM docs_fts JOIN docs d ON d.id = docs_fts.rowid "
                   "JOIN files f ON f.id = d.file_id WHERE docs_fts MATCH ? ORDER BY score LIMIT 600")
            quoted = [f'"{w}"' for w in words]
            rows = db.execute(sql, (" AND ".join(quoted),)).fetchall()
            if not rows and len(words) > 2:                # nghe sai một từ: chấp nhận thiếu, nhưng phải khớp đa số
                candidates = db.execute(sql, (" OR ".join(quoted),)).fetchall()
                need = max(2, round(len(words) * 0.7))
                rows = [r for r in candidates if sum(w in self._body(r).split() for w in words) >= need]
        tones = normalize(query)
        numbers = [w for w in words if w.isdigit()]

        def rank(r) -> tuple:
            code = _plain(r["so_kh"]).split()
            by_number = any(code[:1] == [n] for n in numbers)           # "225" → 225/QĐ-UBND trước ngày 22/5
            text = normalize(f"{r['trich_yeu']} {r['tac_gia']} {r['title']}")
            return (not by_number, -sum(w in text.split() for w in tones.split()), r["score"])

        hits: dict[tuple, Hit] = {}
        for r in sorted(rows, key=rank):
            key = (_plain(r["so_kh"]), r["ngay"], _plain(r["trich_yeu"]), _plain(r["title"]))
            if key in hits:
                hits[key].copies += 1
            elif len(hits) < limit:
                hits[key] = Hit(r["path"], r["row"], r["number"], r["title"], r["stt"], " ".join(r["so_kh"].split()), r["ngay"],
                                " ".join(r["tac_gia"].split()), " ".join(r["trich_yeu"].split()), r["hop"])
        return list(hits.values())

    @staticmethod
    def _body(r) -> str:
        return _plain(" ".join([r["so_kh"], r["ngay"], r["tac_gia"], r["trich_yeu"], r["ghi_chu"], r["title"]]))

    def search_dossiers(self, query: str, limit: int = 50) -> list[Hit]:
        """Tìm theo TÊN hồ sơ/dự án. Mỗi hồ sơ một kết quả (bản trùng được gộp); trich_yeu ghi số văn bản."""
        words = self.terms(query)
        if not words:
            return []
        with closing(self._db()) as db:
            rows = db.execute("SELECT f.path, f.number, f.title, count(d.id) AS n, min(d.row) AS row FROM files f "
                              "JOIN docs d ON d.file_id = f.id WHERE f.kind='docs' GROUP BY f.id").fetchall()
        need = len(words) if len(words) <= 3 else round(len(words) * 0.75)
        hits: dict[tuple, Hit] = {}
        for r in sorted(rows, key=lambda r: (not r["number"], int(r["number"] or 0), r["path"])):
            haystack = _plain(f"{r['title']} {r['number']}").split()
            if sum(w in haystack for w in words) < need:
                continue
            key = (r["number"], _plain(r["title"]))
            if key in hits:
                hits[key].copies += 1
            else:
                hits[key] = Hit(r["path"], r["row"], r["number"], r["title"], "", "", "", "", f"{r['title']} ({r['n']} văn bản)", "")
        return list(hits.values())[:limit]

    def dossier_documents(self, number: str, limit: int = 200) -> dict:
        """Văn bản của hồ sơ có số `number`. Nhiều file cùng số (bản trùng/khác dự án): lấy file nhiều văn bản nhất của mỗi tên."""
        number = str(number).strip().lstrip("0") or "0"
        with closing(self._db()) as db:
            files = db.execute("SELECT f.id, f.title, f.number, count(d.id) n FROM files f JOIN docs d ON d.file_id=f.id "
                               "WHERE f.kind='docs' AND ltrim(f.number, '0')=? GROUP BY f.id ORDER BY n DESC", (number,)).fetchall()
            best: dict[str, object] = {}
            for f in files:
                best.setdefault(_plain(f["title"]), f)
            out = []
            for f in list(best.values())[:3]:
                rows = db.execute("SELECT stt, so_kh, ngay, tac_gia, trich_yeu, hop, ghi_chu FROM docs WHERE file_id=? ORDER BY row LIMIT ?",
                                  (f["id"], limit)).fetchall()
                out.append({"ten": f["title"], "so_van_ban": f["n"], "van_ban": [{k: r[k] for k in r.keys() if r[k]} for r in rows]})
        return {"so_ho_so": number, "ho_so": out}

    def find_boxes(self, query: str, limit: int = 5) -> list[Box]:
        """Hộp chứa hồ sơ, theo file danh mục MỚI NHẤT (nhiều phiên bản danh mục có thể ghi khác nhau)."""
        words = self.terms(query)
        if not words:
            return []
        with closing(self._db()) as db:
            latest = db.execute("SELECT id, path FROM files WHERE kind='catalog' ORDER BY mtime DESC LIMIT 1").fetchone()
            if latest is None:
                return []
            rows = db.execute("SELECT number, title, box FROM catalog WHERE file_id=?", (latest["id"],)).fetchall()
        found: dict[tuple, Box] = {}
        need = len(words) if len(words) <= 3 else round(len(words) * 0.75)
        for r in rows:
            title_words = _plain(r["title"]).split()
            if sum(w in title_words for w in words) >= need:
                box = found.setdefault((r["number"], r["title"]),
                                       Box(" ".join(r["title"].split()), r["number"], [], Path(latest["path"]).name))
                if r["box"] not in box.boxes:
                    box.boxes.append(r["box"])
        return list(found.values())[:limit]

    def stats(self) -> dict:
        with closing(self._db()) as db:
            one = lambda sql: db.execute(sql).fetchone()[0]
            return {"documents": one("SELECT count(*) FROM docs"), "dossiers": one("SELECT count(*) FROM files WHERE kind='docs'"),
                    "catalogs": one("SELECT count(*) FROM files WHERE kind='catalog'"), "files": one("SELECT count(*) FROM files")}
