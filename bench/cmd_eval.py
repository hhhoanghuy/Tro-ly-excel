"""Độ chính xác lệnh Excel: STT → ITN → bộ phân tích lệnh, so với intent/tham số mong đợi của nhóm LENH.

  python -m bench.cmd_eval --hyp results/SYN_small_gpu_b5.jsonl
Đúng = đúng intent VÀ đúng tham số (hướng, địa chỉ ô, họ tên/cột/giá trị).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from vea.excel.textutil import normalize
from vea.speech.commands import parse

from .config import TESTSET_CSV, setup_console
from .dataset import load_sentences

INTENT_MAP = {"MOVE_DOWN": ("MOVE", {"direction": "down"}), "MOVE_UP": ("MOVE", {"direction": "up"}),
              "MOVE_LEFT": ("MOVE", {"direction": "left"}), "MOVE_RIGHT": ("MOVE", {"direction": "right"}),
              "WRITE_CELL": ("WRITE_PENDING", {})}


def expected(entities: list[str]) -> tuple[str, dict]:
    intent, params = "", {}
    for e in entities:
        k, _, v = e.partition(":")
        if k == "intent":
            intent = v.strip()
        else:
            params[k.strip()] = v.strip()
    if intent in INTENT_MAP:
        intent, extra = INTENT_MAP[intent]
        params.update(extra)
    return intent, params


TOLERANT = False


def same(key: str, got, want: str) -> bool:
    if key in ("query", "column", "value"):
        a, b = normalize(str(got or ""), tones=False), normalize(want, tones=False)
        if TOLERANT:        # như hệ thống thật: cột/họ tên được so mờ với bảng Excel (ngưỡng 80 như Table.find_column)
            from rapidfuzz import fuzz
            return fuzz.ratio(a, b) >= 80
        return a == b
    if key == "cell":
        return str(got or "").upper() == want.upper()
    return str(got) == want


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser()
    p.add_argument("--hyp", required=True, type=Path)
    p.add_argument("--sentences", type=Path, default=TESTSET_CSV)
    p.add_argument("--tolerant", action="store_true", help="cột/họ tên so mờ ≥ 80 như khi đối chiếu với bảng Excel thật")
    a = p.parse_args()
    global TOLERANT
    TOLERANT = a.tolerant
    hyps = {d["id"]: d["hyp"] for d in (json.loads(l) for l in a.hyp.read_text(encoding="utf-8").splitlines() if l.strip())}
    ok = n = asked = 0
    tally: dict[str, int] = {}
    for s in load_sentences(a.sentences):
        if s.group != "LENH" or s.id not in hyps:
            continue
        name, params = expected(s.entities)
        it = parse(hyps[s.id])
        want_params = {("address" if k == "cell" else "rest" if k == "value" and name == "FILTER" else k): v for k, v in params.items()}
        good = it.name == name and all(
            (normalize(str(it.params.get(k, "")), tones=False).endswith(normalize(v, tones=False)) if k == "rest"
             else same("cell" if k == "address" else k, it.params.get(k), v)) for k, v in want_params.items())
        n += 1; ok += good
        ask = " [HỎI LẠI]" if it.needs_confirmation else ""
        asked += bool(good and it.needs_confirmation)
        outcome = ("unknown" if not it.known else "confirm_ok" if (good and it.needs_confirmation)
                   else "confirm_wrong" if it.needs_confirmation else "auto_ok" if good else "auto_WRONG")
        tally[outcome] = tally.get(outcome, 0) + 1
        print(f"{'OK  ' if good else 'SAI '} {s.id} {name:<13} ← {hyps[s.id]!r}{ask}" + ("" if good else f"\n       hiểu là {it.name} {it.params}  (cần {params})"))
    print(f"\nĐộ chính xác lệnh: {ok}/{n} = {ok / n * 100:.1f}%   (trong đó {asked} câu đúng nhưng phải hỏi lại người dùng)"
          + ("  [so mờ cột/họ tên]" if TOLERANT else "  [khớp chính xác tham số]"))
    auto = tally.get("auto_ok", 0) + tally.get("auto_WRONG", 0)
    print("Kết cục: " + ", ".join(f"{k}={v}" for k, v in sorted(tally.items())) +
          f"\n  → chạy thẳng không hỏi: {auto} câu, SAI IM LẶNG: {tally.get('auto_WRONG', 0)}"
          f"{' (' + format(tally.get('auto_WRONG', 0) / auto * 100, '.1f') + '% số câu chạy thẳng)' if auto else ''}"
          f" · không hiểu (người dùng nói lại): {tally.get('unknown', 0)} · hỏi lại: {tally.get('confirm_ok', 0) + tally.get('confirm_wrong', 0)}")


if __name__ == "__main__":
    main()
