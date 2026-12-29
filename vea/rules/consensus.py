"""Đối chiếu nhiều lần đọc của CÙNG một văn bản (nhiều khung hình).

Trường “strict” (số ký hiệu, ngày): các khung đọc khác nhau thì ĐỂ TRỐNG và đưa các phương án cho người dùng chọn.
Trường chữ dài: lấy giá trị nhiều khung nhất, đánh dấu cần xem.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import replace

from .engine import MISSING, OK, REVIEW, Extraction, FieldValue, RuleSet
from .handwriting import REASON


def combine(reads: list[Extraction], ruleset: RuleSet) -> Extraction:
    """Vùng (quad) của kết quả lấy từ khung `frame_id` của lần đọc được chọn, không trộn giữa các khung."""
    if not reads:
        raise ValueError("Không có lần đọc nào")
    out: dict[str, FieldValue] = {}
    for spec in ruleset.data["fields"]:
        values = [r.fields[spec["id"]] for r in reads]
        found = [v for v in values if v.status != MISSING]
        if not found:
            out[spec["id"]] = replace(values[0], reasons=list(values[0].reasons))
            continue
        counts = Counter(v.value for v in found)
        top, n = counts.most_common(1)[0]
        best = max((v for v in found if v.value == top), key=lambda v: v.confidence)
        result = replace(best, reasons=list(best.reasons), alternatives=sorted(set(counts) - {top}))
        # khung mà hai lần đọc lệch nhau (để trống, có phương án khác) vẫn là bằng chứng chống lại
        doubts = {a for v in values if v.status == MISSING for a in v.alternatives} - {top}
        if doubts and spec.get("strict"):
            result.status = REVIEW
            result.alternatives = sorted({*result.alternatives, *doubts})
            result.reasons.append("có khung đọc ra giá trị khác")
        if len(counts) > 1 and spec.get("strict"):
            result.value, result.status = "", MISSING
            result.alternatives = sorted(counts)
            result.reasons = ["các khung hình đọc khác nhau, không tự chọn"]
        elif len(reads) > 1 and n < 2:
            result.status = REVIEW
            result.reasons.append("chỉ một khung đọc được giá trị này")
        elif len(counts) > 1:
            result.status = REVIEW
            result.reasons.append(f"{n}/{len(found)} khung giống nhau")
        elif result.status == OK and len(found) < len(reads):
            result.status = REVIEW
            result.reasons.append(f"chỉ {len(found)}/{len(reads)} khung đọc được")
        if any(v.handwriting for v in found):               # một khung thấy chữ tay là đủ: không bao giờ “đủ tin”
            result.handwriting = True
            if result.status == OK:
                result.status = REVIEW
            if REASON not in result.reasons:
                result.reasons.append(REASON)
        out[spec["id"]] = result
    return Extraction(out, "", list(dict.fromkeys(note for r in reads for note in r.notes)), reads[0].header_band)
