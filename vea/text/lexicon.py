"""Từ điển văn thư: nạp mọi *.csv trong data/lexicon/ (không hard-code tên phòng ban/ký hiệu văn bản).

Cột: term, aliases (phân tách |), abbreviation, notes.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from ..excel.textutil import normalize

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "data" / "lexicon"


@dataclass
class Lexicon:
    abbreviations: dict[str, str] = field(default_factory=dict)      # dạng nói đã chuẩn hóa → viết tắt
    terms: dict[str, str] = field(default_factory=dict)              # dạng nói đã chuẩn hóa → dạng chuẩn

    @classmethod
    def load(cls, folder: Path | None = None) -> "Lexicon":
        lex = cls()
        for path in sorted((folder or DEFAULT_DIR).glob("*.csv")):
            with path.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    term = (row.get("term") or "").strip()
                    if not term:
                        continue
                    forms = [term] + [a.strip() for a in (row.get("aliases") or "").split("|") if a.strip()]
                    abbr = (row.get("abbreviation") or "").strip()
                    for form in forms:
                        key = normalize(form)
                        lex.terms.setdefault(key, term)
                        if abbr:
                            lex.abbreviations.setdefault(key, abbr)
                            for pre in ("phòng ", "ban ", "sở "):          # "phòng kế toán" nói tắt "kế toán"
                                if key.startswith(pre):
                                    lex.abbreviations.setdefault(key[len(pre):], abbr)
        return lex

    def abbreviation(self, phrase: str) -> str | None:
        return self.abbreviations.get(normalize(phrase))
