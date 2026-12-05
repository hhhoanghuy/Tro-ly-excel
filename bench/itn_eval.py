"""Đo ITN trên bộ câu mẫu: lời đọc (`spoken`) → dạng viết; thực thể có chữ số phải xuất hiện đúng.

  python -m bench.itn_eval                       # ITN trên lời đọc chuẩn (trần của ITN, không có lỗi STT)
  python -m bench.itn_eval --hyp results/SYN_small_gpu_b5.jsonl --session synth_quoctuan   # ITN trên đầu ra STT thật
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from vea.text.itn import Itn

from .config import setup_console
from .dataset import load_sentences
from .scoring import entity_hit, needs_itn


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser()
    p.add_argument("--hyp", type=Path, help="đầu ra STT (jsonl); bỏ qua để dùng lời đọc chuẩn")
    p.add_argument("--show-all", action="store_true")
    args = p.parse_args()
    itn = Itn()
    hyps = {}
    if args.hyp:
        hyps = {d["id"]: d["hyp"] for d in (json.loads(l) for l in args.hyp.read_text(encoding="utf-8").splitlines() if l.strip())}
    total = hit = 0
    by_group: dict[str, list[int]] = {}
    fails = []
    for s in load_sentences():
        ents = [e for e in s.entity_values if needs_itn(e)]
        if not ents:
            continue
        src = hyps.get(s.id) if args.hyp else s.read_aloud
        if src is None:
            continue
        out = itn(src).text
        for e in ents:
            ok = entity_hit(out, e)
            total += 1; hit += ok
            by_group.setdefault(s.group, [0, 0])
            by_group[s.group][0] += ok; by_group[s.group][1] += 1
            if not ok:
                fails.append((s.id, e, src, out))
            elif args.show_all:
                print(f"OK   {s.id} {e!r:<24} ← {out}")
    print(f"Thực thể có chữ số đúng: {hit}/{total} = {hit / total * 100:.1f}%   " +
          "  ".join(f"{g} {a}/{b}" for g, (a, b) in sorted(by_group.items())))
    for f in fails:
        print(f"SAI  {f[0]} cần {f[1]!r}\n       vào : {f[2]}\n       ra  : {f[3]}")


if __name__ == "__main__":
    main()
