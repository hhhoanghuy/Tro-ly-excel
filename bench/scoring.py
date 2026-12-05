"""Chấm điểm STT: WER, CER, độ chính xác thực thể, tách theo nhóm.

  python -m bench.scoring --manifest recordings/spk01_quiet/manifest.jsonl --hyp results/S1.jsonl

File hyp: mỗi dòng {"id": "...", "hyp": "văn bản nhận diện", "latency_s": 0.8}
Độ chính xác lệnh (intent) sẽ tính khi có Command Parser (Phase 3); ở đây chỉ kiểm tra tham số lệnh có trong văn bản.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import jiwer

from .config import setup_console
from .textnorm import compact, normalize


_DATE = re.compile(r"^\d{1,2}/\d{1,2}(/\d{2,4})?$")
_DATE_ANY = re.compile(r"(?<![\d/])\d{1,2}/\d{1,2}(?:/\d{2,4})?(?![\d/])")


def entity_hit(hyp: str, entity: str) -> bool:
    """Số/mã: so dạng bỏ khoảng trắng và dấu phân cách. Chữ: so theo ranh giới từ (An ≠ Anh)."""
    if _DATE.match(entity.strip()):                      # ngày: so theo giá trị, 30/6/2026 ≡ 30/06/2026
        want = tuple(int(x) for x in entity.strip().split("/"))
        return any(tuple(int(x) for x in m.group(0).split("/")) == want for m in _DATE_ANY.finditer(hyp))
    if any(ch.isdigit() for ch in entity):
        return compact(entity) in compact(hyp)
    return f" {normalize(entity)} " in f" {normalize(hyp)} "


def needs_itn(entity: str) -> bool:
    """Thực thể có chữ số (ngày, tiền, mã, ô B12...) chỉ so được sau khi chuyển lời nói → chữ viết (ITN, chưa có)."""
    return any(ch.isdigit() for ch in entity)


def score(refs: list[dict], hyps: dict[str, dict], ref_field: str = "spoken") -> dict:
    """ref_field='spoken': so với LỜI ĐÃ ĐỌC – đo STT nghe đúng không.
    ref_field='text': so với DẠNG VIẾT – chỉ có nghĩa khi đã có bước chuyển lời nói → chữ viết (ITN).
    Thực thể có chữ số được tách riêng (entities_pending_itn) khi chấm theo lời đọc, không tính vào entity_acc."""
    by_group = defaultdict(lambda: {"ref": [], "hyp": [], "ent_total": 0, "ent_hit": 0, "ent_pending": 0, "lat": [], "missing": 0})
    for r in refs:
        g = by_group[r["group"]]
        h = hyps.get(r["id"])
        if h is None:
            g["missing"] += 1
            continue
        g["ref"].append(normalize(r.get(ref_field) or r["text"]))
        g["hyp"].append(normalize(h["hyp"]))
        for e in r["entities"]:
            if ref_field == "spoken" and needs_itn(e):
                g["ent_pending"] += 1
                continue
            g["ent_total"] += 1
            g["ent_hit"] += entity_hit(h["hyp"], e)
        if "latency_s" in h:
            g["lat"].append(float(h["latency_s"]))

    def summarize(ref, hyp, et, eh, lat, missing, pending=0):
        return {
            "n": len(ref), "missing": missing, "ref": ref_field,
            "wer": round(jiwer.wer(ref, hyp) * 100, 2) if ref else None,
            "cer": round(jiwer.cer(ref, hyp) * 100, 2) if ref else None,
            "entity_acc": round(eh / et * 100, 2) if et else None, "entities": et, "entities_pending_itn": pending,
            "latency_avg_s": round(sum(lat) / len(lat), 3) if lat else None,
            "latency_max_s": round(max(lat), 3) if lat else None,
        }

    out = {g: summarize(v["ref"], v["hyp"], v["ent_total"], v["ent_hit"], v["lat"], v["missing"], v["ent_pending"])
           for g, v in by_group.items()}
    dict_groups = [g for g in by_group if g != "LENH"]  # WER Dictation không tính câu lệnh
    agg = lambda key: [x for g in dict_groups for x in by_group[g][key]]
    out["DICTATION"] = summarize(agg("ref"), agg("hyp"), sum(by_group[g]["ent_total"] for g in dict_groups),
                                 sum(by_group[g]["ent_hit"] for g in dict_groups), agg("lat"),
                                 sum(by_group[g]["missing"] for g in dict_groups),
                                 sum(by_group[g]["ent_pending"] for g in dict_groups))
    return out


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser(description="Chấm điểm STT")
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--hyp", required=True, type=Path)
    p.add_argument("--ref", default="spoken", choices=["spoken", "text"], help="so với lời đã đọc (mặc định) hoặc dạng viết")
    args = p.parse_args()
    refs = [json.loads(l) for l in args.manifest.read_text(encoding="utf-8").splitlines() if l.strip()]
    hyps = {d["id"]: d for d in (json.loads(l) for l in args.hyp.read_text(encoding="utf-8").splitlines() if l.strip())}
    print(json.dumps(score(refs, hyps, args.ref), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
