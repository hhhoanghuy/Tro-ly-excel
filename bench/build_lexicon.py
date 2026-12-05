"""Học cụm 2–3 chữ từ LỚP CHỮ của văn bản công khai (không phải huấn luyện mô hình). Chạy bằng .venv_ocr.

python -m bench.build_lexicon

Đọc testdata/ocr/{web,held,moi}/pdf và testdata/ocr/kho/hoc; KHÔNG đọc kho/thi (dành để chấm).
Chỉ giữ cụm có ở ≥ 3 văn bản thuộc ≥ 2 trang nguồn: loại chi tiết riêng của một vụ việc; họ tên người (Họ + chữ viết hoa) bị bỏ ngay từ đầu.
Ghi data/ocr_rules/cum_tu_hoc.txt.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

import pypdfium2 as pdfium

ROOT = Path("testdata/ocr")
OUT = Path("data/ocr_rules/cum_tu_hoc.txt")
FOLDERS = [("web", "web/pdf"), ("held", "held/pdf"), ("moi", "moi/pdf"), ("kho", "kho/hoc")]
MIN_DOCS, MIN_HOSTS, PAGES = 3, 2, 15
SURNAMES = set("nguyễn trần lê phạm hoàng huỳnh phan vũ võ đặng bùi đỗ hồ ngô dương lý đinh đào đoàn lương trịnh trương lâm mai "
               "cao hà tạ vi nông lưu phùng vương quách".split())


def names(run: list[str]) -> set[int]:
    """Vị trí các chữ thuộc một họ tên: Họ viết hoa, theo sau là các chữ cũng viết hoa (“Nguyễn Văn …”)."""
    out: set[int] = set()
    for i, word in enumerate(run[:-1]):
        if word.lower() in SURNAMES and word.istitle() and run[i + 1].istitle():
            j = i
            while j < len(run) and run[j].istitle():
                out.add(j)
                j += 1
    return out


def hosts(folder: str) -> dict[str, str]:
    """{khóa văn bản: tên máy chủ} theo nguon.txt (dòng “khóa url” hoặc chỉ “url”)."""
    out = {}
    path = ROOT / folder / "nguon.txt"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            parts = line.split(" ", 1)
            if len(parts) == 2 and not parts[0].startswith("http"):
                out[parts[0]] = urlparse(parts[1]).netloc
    return out


def grams(text: str) -> set[str]:
    found = set()
    for line in unicodedata.normalize("NFC", text).splitlines():
        for run in re.split(r"[^\w ]+|\w*\d\w*|_", line):
            original = run.split()
            words, skip = [w.lower() for w in original], names(original)
            for size in (2, 3):
                for i in range(len(words) - size + 1):
                    gram = words[i:i + size]
                    if not skip.intersection(range(i, i + size)) and all(1 < len(w) <= 7 or w in ("ở", "ý") for w in gram):      # chữ Việt không dài hơn 7
                        found.add(" ".join(gram))
    return found


def main() -> None:
    seen: dict[str, list] = {}
    documents = 0
    for name, folder in FOLDERS:
        where = hosts(name)
        for path in sorted((ROOT / folder).glob("*.pdf")):
            try:
                pdf = pdfium.PdfDocument(path)
                text = "\n".join(pdf[i].get_textpage().get_text_range() for i in range(min(PAGES, len(pdf))))
            except Exception as e:
                print(f"bỏ {path.name}: {type(e).__name__}")
                continue
            documents += 1
            host = where.get(path.stem, name)
            for gram in grams(text):
                entry = seen.setdefault(gram, [0, set()])
                entry[0] += 1
                entry[1].add(host)
    kept = sorted(g for g, (n, h) in seen.items() if n >= MIN_DOCS and len(h) >= MIN_HOSTS)
    OUT.write_text(f"# Sinh bởi bench.build_lexicon từ {documents} văn bản công khai. Không sửa tay.\n" + "\n".join(kept) + "\n",
                   encoding="utf-8")
    print(f"{documents} văn bản, {len(kept)} cụm → {OUT}")


if __name__ == "__main__":
    main()
