"""Bảng dữ liệu chụp từ Excel và tìm kiếm/lọc tiếng Việt (chuẩn hóa dấu, so mờ). Thuần Python."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

from .errors import Ambiguous, NotFound
from .textutil import cell_address, normalize, strip_tones, to_text


@dataclass
class Match:
    row_index: int          # chỉ số dòng dữ liệu trong Table.rows (từ 0)
    excel_row: int
    col_index: int          # chỉ số cột trong bảng (từ 0)
    address: str
    cell_text: str
    score: float
    reason: str             # "bằng" | "chứa từ" | "gần giống"


@dataclass
class Table:
    sheet: str
    headers: list[str]
    rows: list[list[Any]]               # giá trị thô (datetime, float, str, None)
    first_row: int                      # số dòng Excel của rows[0]
    first_col: int                      # số cột Excel (từ 1) của cột đầu
    header_row: int | None              # số dòng Excel của tiêu đề (None: không có tiêu đề)
    hidden_rows: set[int] = field(default_factory=set)   # số dòng Excel đang ẩn/bị lọc

    # ---- truy cập ----
    def text(self, r: int, c: int) -> str:
        return to_text(self.rows[r][c]) if c < len(self.rows[r]) else ""

    def row_text(self, r: int) -> list[str]:
        return [self.text(r, c) for c in range(len(self.headers))]

    def excel_row(self, r: int) -> int:
        return self.first_row + r

    def address(self, r: int, c: int) -> str:
        return cell_address(self.first_row + r, self.first_col + c)

    def record(self, r: int) -> dict[str, str]:
        """Một dòng thành {tiêu đề: giá trị}; ô trống bị bỏ khi đọc cho người dùng nên giữ nguyên ở đây."""
        return {h or f"Cột {self.first_col + i}": self.text(r, i) for i, h in enumerate(self.headers)}

    # ---- cột ----
    def find_column(self, name: str, threshold: float = 75.0) -> int:
        """Tìm cột theo tên người dùng nói ('ngày sinh', 'phòng ban'). Có thể ném NotFound/Ambiguous."""
        q = normalize(name)
        qt = strip_tones(q)
        scored: list[tuple[float, int]] = []
        for i, h in enumerate(self.headers):
            hn = normalize(h)
            if not hn:
                continue
            if hn == q:
                scored.append((100.0, i)); continue
            if strip_tones(hn) == qt:
                scored.append((98.0, i)); continue
            if q and (f" {q} " in f" {hn} " or f" {hn} " in f" {q} "):
                scored.append((92.0, i)); continue
            sc = max(fuzz.ratio(hn, q), fuzz.ratio(strip_tones(hn), qt))
            if sc >= threshold:
                scored.append((float(sc), i))
        if not scored:
            raise NotFound(f"Không thấy cột '{name}'. Các cột hiện có: {', '.join(h for h in self.headers if h)}")
        scored.sort(key=lambda x: -x[0])
        top = [s for s in scored if s[0] >= scored[0][0] - 1.0]
        if len(top) > 1 and top[0][0] < 100:
            raise Ambiguous(f"Có nhiều cột giống '{name}'", [self.headers[i] for _, i in top])
        return scored[0][1]

    # ---- tìm kiếm ----
    def search(self, query: str, columns: list[int] | None = None, limit: int = 20,
               threshold: float = 82.0, include_hidden: bool = True) -> list[Match]:
        """Tìm ô khớp với query. Điểm: bằng 100 · bằng khi bỏ dấu 95 · chứa đủ các từ 90 · gần giống (rapidfuzz)."""
        q = normalize(query)
        if not q:
            return []
        qt = strip_tones(q)
        q_words = q.split()
        cols = columns if columns is not None else range(len(self.headers))
        out: list[Match] = []
        for r in range(len(self.rows)):
            if not include_hidden and self.excel_row(r) in self.hidden_rows:
                continue
            for c in cols:
                t = self.text(r, c)
                if not t:
                    continue
                n = normalize(t)
                if not n:
                    continue
                if n == q:
                    sc, why = 100.0, "bằng"
                elif strip_tones(n) == qt:
                    sc, why = 95.0, "bằng khi bỏ dấu"
                elif q_words and all(w in n.split() for w in q_words):
                    sc, why = 90.0, "chứa đủ các từ"
                else:
                    sc = max(fuzz.ratio(n, q), fuzz.ratio(strip_tones(n), qt))
                    if len(n) > len(q) * 1.6:   # ô dài (ghi chú): so phần khớp nhất, tránh dương tính giả
                        sc = max(sc, fuzz.partial_ratio(strip_tones(n), qt) * 0.9)
                    why = "gần giống"
                    if sc < threshold:
                        continue
                out.append(Match(r, self.excel_row(r), c, self.address(r, c), t, round(float(sc), 1), why))
        out.sort(key=lambda m: (-m.score, m.excel_row, m.col_index))
        return out[:limit]

    def find_empty(self, column: int, include_hidden: bool = True) -> list[int]:
        """Chỉ số các dòng dữ liệu có ô trống ở cột này, bỏ qua dòng hoàn toàn trống."""
        res = []
        for r in range(len(self.rows)):
            if not include_hidden and self.excel_row(r) in self.hidden_rows:
                continue
            if all(self.text(r, c) == "" for c in range(len(self.headers))):
                continue
            if self.text(r, column) == "":
                res.append(r)
        return res

    def rows_where(self, column: int, value: str, threshold: float = 90.0) -> list[int]:
        """Các dòng mà cột có giá trị bằng `value` (bỏ dấu/hoa thường; hoặc gần giống ≥ threshold)."""
        q = normalize(value)
        qt = strip_tones(q)
        res = []
        for r in range(len(self.rows)):
            n = normalize(self.text(r, column))
            if not n:
                continue
            if n == q or strip_tones(n) == qt or max(fuzz.ratio(n, q), fuzz.ratio(strip_tones(n), qt)) >= threshold:
                res.append(r)
        return res
