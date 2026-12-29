"""Đo G1 (học mẫu từ mục lục) và G2 (điền sẵn) trên các mục lục .xlsx THẬT. Chỉ in số tổng hợp, không in nội dung ô.

python -m bench.catalog_learn <thư mục chứa các file .xlsx>

- G1: tìm được dòng tiêu đề; số cột nhận ra theo thư viện trường; kiểu từng cột.
- G2 (phát lại): học mẫu trên NỬA ĐẦU các dòng, rồi với NỬA SAU tính bao nhiêu ký tự đã được điền đúng sẵn
  (“như dòng trên” / mặc định / số thứ tự), bao nhiêu ô điền sai (người dùng phải sửa), chưa tính phần quét văn bản.
- Soát lỗi: số vấn đề từng loại máy báo trên chính các mục lục (là vấn đề dữ liệu thật hay báo nhầm, cần người xem).
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from vea.catalog import build_row, check_rows, find_header, learn_schema
from vea.catalog.learn import clean_header
from vea.catalog.xlsxio import read_grid

LIB = Path(__file__).resolve().parents[1] / "data" / "ocr_rules" / "thu_vien_truong.json"


def is_section(row: list[str]) -> bool:
    return sum(bool(c.strip()) for c in row) <= 2


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    a = p.parse_args()
    library = json.loads(LIB.read_text(encoding="utf-8"))["fields"]
    files = sorted(f for f in a.folder.rglob("*.xlsx") if not f.name.startswith("~$"))
    found = ok_header = 0
    recognised, cols_total, types = Counter(), 0, Counter()
    free = wrong = total = free_cells = 0
    free_by, wrong_by, total_by = Counter(), Counter(), Counter()
    issues: Counter = Counter()
    rows_checked = 0
    for f in files:
        try:
            grid = read_grid(f)
        except Exception:                                   # file hỏng hoặc đang bị khóa: bỏ qua, không dừng
            continue
        found += 1
        head = find_header(grid)
        if head is None:
            continue
        ok_header += 1
        headers = [clean_header(c) for c in grid[head]]
        data = [r + [""] * (len(headers) - len(r)) for r in grid[head + 1:] if any(c.strip() for c in r) and not is_section(r)]
        schema, _notes = learn_schema(headers, data, library, f.stem)
        cols_total += len(schema.columns)
        recognised.update(c.field_id for c in schema.columns if c.field_id)
        types.update(c.type for c in schema.columns)
        # phát lại: học nửa đầu, thử nửa sau
        half = len(data) // 2
        if half < 5:
            continue
        learned, _ = learn_schema(headers, data[:half], library, f.stem)
        idx = {c.id: i for c, i in zip(learned.columns, [k for k, h in enumerate(headers) if h])}
        prev = {c.id: data[half - 1][idx[c.id]].strip() for c in learned.columns}
        for r in data[half:]:
            actual = {c.id: r[idx[c.id]].strip() for c in learned.columns}
            draft = build_row(learned, None, prev).cells
            for c in learned.columns:
                if c.type == "serial":
                    continue
                n = len(actual[c.id])
                total += n
                total_by[c.id if not c.field_id else c.field_id] += n
                d = draft[c.id].value
                if d and d == actual[c.id]:
                    free += n
                    free_cells += 1
                    free_by[c.field_id or c.type] += n
                elif d:
                    wrong += 1
                    wrong_by[c.field_id or c.type] += 1
            prev = actual
        rows = [{c.id: r[idx[c.id]].strip() for c in schema.columns} for r in data]
        for i in check_rows(schema, rows):
            issues[i.kind] += 1
        rows_checked += len(rows)
    print(f"file đọc được: {found} | tìm thấy dòng tiêu đề: {ok_header}/{found}")
    print(f"cột trong mẫu: {cols_total}; nhận ra là trường quét: {dict(recognised)}")
    print(f"kiểu cột: {dict(types)}")
    if total:
        print(f"PHÁT LẠI (nửa sau, mẫu học từ nửa đầu): {total} ký tự phải gõ; điền sẵn đúng {free} ({free / total:.1%}); ô điền đúng: {free_cells}, ô điền sai phải sửa: {wrong} ({wrong / max(wrong + free_cells, 1):.1%} số ô đã điền)")
        print("  điền sẵn đúng theo loại cột (ký tự):", dict(free_by))
        print("  ô điền sai theo loại cột:", dict(wrong_by))
    print(f"SOÁT LỖI trên {rows_checked} dòng: {dict(issues)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
