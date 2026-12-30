"""Đo SỐ KÝ TỰ PHẢI GÕ khi có máy quét, theo trường và theo kiểu ảnh xấu (sạch, mờ, tối, nhỏ, nghiêng).

python -m bench.keystrokes [--sets thi moi] [--variants clean blur dim small perspective]
                           [--small-text 23] [--tessdata models/tessdata_best]

Với mỗi (ảnh, trường có đáp án): "gõ" = số ký tự của đáp án (tự gõ từ đầu); "sửa" = khoảng cách sửa
(Levenshtein) giữa giá trị máy điền và đáp án, tối đa bằng "gõ" (sửa tệ hơn gõ lại thì xóa gõ lại).
Cột "sai không ⚠" là giá trị sai mà máy KHÔNG đánh dấu cần xem: phải luôn bằng 0.

Giới hạn (phải nêu khi báo số): ảnh dựng từ PDF công khai, không phải camera; ký tự sửa không tính phím di chuyển
con trỏ trong ô Excel nên số tiết kiệm là cận trên; không tính các cột điền theo dòng trên (số lượng, hộp số, ghi chú).
Bộ ảnh nằm trong testdata/ (không đưa lên Git); dựng bằng bench.ocr_web / bench.ocr_synth.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

from PIL import Image

from vea.rules.engine import OK
from vea.scan import default_profile
from vea.scan.pipeline import Scanner

ROOT = Path(__file__).resolve().parent.parent
VARIANTS = ("clean", "blur", "dim", "small", "perspective")
FIELDS = {"so": ("so_hieu", "so_ky_hieu"), "ngay": ("ngay", "ngay"), "tg": ("tac_gia", "tac_gia"), "ty": ("tieu_de", "trich_yeu")}


def date_to_slash(text: str) -> str:
    m = re.search(r"(\d{1,2}) tháng (\d{1,2}) năm (\d{4})", text or "")
    return f"{int(m[1]):02d}/{int(m[2]):02d}/{m[3]}" if m else (text or "")


def squash(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def run(sets: list[str], variants: list[str], profile, engine=None) -> dict:
    scanner = Scanner(profile, engine)
    rows: dict[tuple[str, str], list[int]] = {}      # (kiểu, trường) → [n, gõ, sửa, đúng, trống, sai, sai không ⚠]
    for variant in variants:
        files = sorted(f for s in sets for f in (ROOT / "testdata" / "ocr" / s / "eval").glob(f"*_{variant}.png"))
        for path in files:
            truth = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))["fields"]
            image = Image.open(path).convert("RGB")
            result = scanner.scan([image, image])
            for key, (truth_key, field_id) in FIELDS.items():
                want = squash(date_to_slash((truth.get(truth_key) or {}).get("value")))
                if not want:
                    continue
                found = result.fields.get(field_id)
                got = squash(date_to_slash(found.value)) if found else ""
                r = rows.setdefault((variant, key), [0, 0, 0, 0, 0, 0, 0])
                r[0] += 1
                r[1] += len(want)
                r[2] += min(edit_distance(got, want), len(want)) if got else len(want)
                if not got:
                    r[4] += 1
                elif got == want:
                    r[3] += 1
                else:
                    r[5] += 1
                    r[6] += found.status == OK
        print("xong", variant, flush=True)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sets", nargs="+", default=["thi", "moi"])
    ap.add_argument("--variants", nargs="+", default=list(VARIANTS), choices=VARIANTS)
    ap.add_argument("--small-text", type=float, default=None, help="ngưỡng cao dòng (px) để đọc lại phóng 2×; 0 = tắt; bỏ trống = theo hồ sơ")
    ap.add_argument("--tessdata", default="", help="thư mục chứa vie.traineddata khác (ví dụ models/tessdata_best)")
    args = ap.parse_args()
    if args.tessdata:
        os.environ["VEA_TESSDATA"] = str(Path(args.tessdata).resolve())
    profile = default_profile()
    if args.small_text is not None:
        profile.options["small_text"] = args.small_text
    rows = run(args.sets, args.variants, profile)
    print("\nkiểu         trường  n   gõ    sửa   tiết kiệm  đúng/trống/sai  sai không ⚠")
    total: dict[str, list[int]] = {}
    for (variant, key), r in rows.items():
        print(f"{variant:12s} {key:5s} {r[0]:3d} {r[1]:5d} {r[2]:5d}   {1 - r[2] / r[1]:6.0%}     {r[3]}/{r[4]}/{r[5]}        {r[6]}")
        t = total.setdefault(key, [0, 0, 0])
        t[0] += r[1]
        t[1] += r[2]
        t[2] += r[6]
    print("\nTỔNG theo trường:")
    for key, (typed, fix, unflagged) in total.items():
        print(f"  {key:5s} tiết kiệm {1 - fix / typed:4.0%}  ({typed} → {fix} ký tự)  sai không ⚠: {unflagged}")
    if any(t[2] for t in total.values()):
        raise SystemExit("CÓ giá trị sai mà không đánh dấu cần xem")


if __name__ == "__main__":
    main()
