"""Sửa họ tên sau STT bằng cách đối chiếu mờ với danh sách họ tên (sẽ lấy từ bảng Excel của người dùng).

Ý tưởng: STT hay nghe sai tên hiếm ("tả quàng huy"); nếu tên đúng có trong bảng thì chọn tên gần nhất.
Thuật toán: trượt cửa sổ k từ (k = số từ của tên) trên văn bản STT, so mờ (bỏ dấu + có dấu), thay nếu điểm ≥ ngưỡng.
Kiểm tra thử:  python -m bench.name_fix --hyp results/SYN_small_gpu_b5.jsonl --manifest recordings/synth_quoctuan/manifest.jsonl
CẢNH BÁO: danh sách tên trong thử nghiệm lấy từ chính bộ câu (có tên đúng lẫn trong danh sách) – mô phỏng "tên có trong bảng";
tên NGOÀI bảng sẽ không được sửa và có nguy cơ bị sửa nhầm thành tên gần giống – chỉ đo được khi có dữ liệu thật.
"""
from __future__ import annotations

import argparse
import json
import unicodedata
from pathlib import Path

from rapidfuzz import fuzz

from .config import setup_console
from .scoring import entity_hit
from .textnorm import normalize


def strip_tones(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if not unicodedata.combining(c))


def similarity(a: str, b: str) -> float:
    return 0.5 * fuzz.ratio(strip_tones(a), strip_tones(b)) + 0.5 * fuzz.ratio(a, b)


def fix_names(text: str, roster: list[str], threshold: float = 80.0) -> tuple[str, list[tuple[str, str, float]]]:
    words = normalize(text).split()
    changes = []
    for name in sorted(roster, key=lambda n: -len(n.split())):
        k = len(name.split())
        target = normalize(name)
        best = None
        for i in range(0, max(0, len(words) - k) + 1):
            window = " ".join(words[i:i + k])
            sc = similarity(window, target)
            if best is None or sc > best[0]:
                best = (sc, i, window)
        if best and best[0] >= threshold and best[2] != target:
            _, i, window = best
            words[i:i + k] = target.split()
            changes.append((window, name, round(best[0], 1)))
    return " ".join(words), changes


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser()
    p.add_argument("--hyp", required=True, type=Path)
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--threshold", type=float, default=80.0)
    args = p.parse_args()
    refs = [json.loads(l) for l in args.manifest.read_text(encoding="utf-8").splitlines() if l.strip()]
    hyps = {d["id"]: d["hyp"] for d in (json.loads(l) for l in args.hyp.read_text(encoding="utf-8").splitlines() if l.strip())}
    roster = sorted({e for r in refs if r["group"] == "TEN" for e in r["entities"]})
    names = set(roster)
    tot = before = after = 0
    broken, spurious = [], []
    for r in refs:
        h = hyps[r["id"]]
        fixed, ch = fix_names(h, roster, args.threshold)
        name_ents = [e for e in r["entities"] if e in names]
        if not name_ents:
            if ch:
                spurious.append((r["id"], ch))
            continue
        for e in name_ents:
            tot += 1
            b, a = entity_hit(h, e), entity_hit(fixed, e)
            before += b
            after += a
            if b and not a:
                broken.append((r["id"], e, h, fixed))
        for c in ch:
            if c[1] not in r["entities"]:
                spurious.append((r["id"], [c]))
    print(f"Họ tên trong câu: {tot} | đúng trước sửa: {before} ({before/tot*100:.1f}%) | sau sửa: {after} ({after/tot*100:.1f}%)")
    print(f"Sửa nhầm sang tên khác / sửa ở câu không có tên: {len(spurious)}")
    for x in spurious[:8]:
        print("  ", x)
    for x in broken[:5]:
        print("  làm hỏng:", x)


if __name__ == "__main__":
    main()
