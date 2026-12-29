"""Đo bộ quy tắc trên bộ ảnh có đáp án (testdata/ocr/web/eval hoặc tương tự).

python -m bench.rules_eval --images testdata/ocr/web/eval [--tessdata models/tessdata_best]

Mỗi (ảnh, trường) rơi vào một ô:
  dung_ok      đánh dấu đủ tin và đúng
  SAI_OK       đánh dấu đủ tin nhưng SAI  (nguy hiểm nhất)
  dung_xem     cần xem, giá trị đúng
  sai_xem      cần xem, giá trị sai
  bo_sot       đáp án có mà để trống
  trong_dung   đáp án trống và để trống
  BIA          đáp án trống mà đưa ra giá trị
So giá trị: không phân biệt hoa thường, gộp xuống dòng; tên cơ quan viết tắt như quy tắc.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from vea.ocr import create_engine, load_image
from vea.rules import extract, load_rules
from vea.rules.engine import build_ruleset
from vea.rules.verify import verify
from vea.rules.known import known_from_xlsx
from vea.rules.text import expand

from .ocr_bench import norm

NAMES = {"so_hieu": "so_ky_hieu", "ngay": "ngay", "tac_gia": "tac_gia", "tieu_de": "trich_yeu"}


def same(field: str, value: str, truth: str, table: dict[str, str]) -> bool:
    if field == "ngay":
        day, month, year = (int(x) for x in re.findall(r"\d+", truth))
        return value == f"{day:02d}/{month:02d}/{year}"
    if field == "tac_gia":                      # không phân biệt viết tắt/viết đủ: kiểu viết là do bảng của người dùng quyết định
        value, truth = expand(value, table), expand(truth, table)
    clean = lambda s: norm(s).casefold().replace("uỷ", "ủy").strip(" .")
    return clean(value) == clean(truth)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--images", type=Path, default=Path("testdata/ocr/web/eval"))
    p.add_argument("--tessdata", default="")
    p.add_argument("--show", action="store_true", help="in các trường hợp sai")
    p.add_argument("--known", type=Path, help="mục lục .xlsx (chỉ đọc) làm bảng giá trị có sẵn")
    p.add_argument("--no-verify", action="store_true", help="không đọc lại số/ngày (để so sánh)")
    a = p.parse_args()
    rules = build_ruleset(["so_ky_hieu", "ngay", "tac_gia", "trich_yeu"])           # qua thư viện trường (kết quả phải khớp bộ quy tắc gốc)
    table = rules.data["abbreviations"]
    engine = create_engine("tesseract", tessdata=a.tessdata)
    known = known_from_xlsx(a.known, rules) if a.known else None
    totals: dict[str, Counter] = {f: Counter() for f in NAMES.values()}
    seconds, bad = [], []
    for path in sorted(a.images.glob("*.png")):
        truth = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))["fields"]
        result = engine.read(load_image(path))
        seconds.append(result.seconds)
        extraction = extract(result, rules, known)
        if not a.no_verify:
            verify(load_image(path), extraction, rules, engine.read_line)
        got = extraction.fields
        for name, field in NAMES.items():
            value, expected = got[field], truth.get(name, {}).get("value")
            if expected is None:
                cell = "trong_dung" if value.status == "missing" else "BIA"
            elif value.status == "missing":
                cell = "bo_sot"
            else:
                right = same(field, value.value, expected, table)
                cell = ("dung_ok" if right else "SAI_OK") if value.status == "ok" else ("dung_xem" if right else "sai_xem")
            totals[field][cell] += 1
            if cell in ("SAI_OK", "BIA", "bo_sot", "sai_xem"):
                bad.append(f"{path.stem} {field} {cell}: {value.value!r}")
    cells = ["dung_ok", "dung_xem", "SAI_OK", "sai_xem", "bo_sot", "trong_dung", "BIA"]
    print("truong      " + " ".join(f"{c:>10s}" for c in cells))
    for field, counter in totals.items():
        print(f"{field:11s} " + " ".join(f"{counter[c]:10d}" for c in cells))
    print(f"anh={len(seconds)} ocr_tb={sum(seconds) / max(1, len(seconds)):.2f}s")
    if a.show:
        print("\n".join(bad))


if __name__ == "__main__":
    main()
