"""Từ điển văn thư: nạp mọi file CSV trong data/lexicon/, không hard-code danh mục.

  python -m bench.lexicon validate
  python -m bench.lexicon list [--category departments]
  python -m bench.lexicon lookup "ủy ban nhân dân"
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .config import LEXICON_DIR, setup_console
from .textnorm import normalize


@dataclass
class Entry:
    category: str
    term: str
    aliases: list[str] = field(default_factory=list)
    abbreviation: str = ""
    notes: str = ""
    source: str = ""

    def surface_forms(self) -> list[str]:
        return [self.term, *self.aliases]


def load(folder: Path = LEXICON_DIR) -> list[Entry]:
    entries = []
    for path in sorted(folder.glob("*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames or "term" not in reader.fieldnames:
                raise ValueError(f"{path.name}: thiếu cột 'term'")
            for n, row in enumerate(reader, start=2):
                term = (row.get("term") or "").strip()
                if not term:
                    continue
                entries.append(Entry(
                    category=path.stem,
                    term=term,
                    aliases=[a.strip() for a in (row.get("aliases") or "").split("|") if a.strip()],
                    abbreviation=(row.get("abbreviation") or "").strip(),
                    notes=(row.get("notes") or "").strip(),
                    source=f"{path.name}:{n}",
                ))
    return entries


def validate(entries: list[Entry]) -> list[str]:
    problems = []
    seen_term: dict[tuple[str, str], str] = {}
    form_owner: dict[str, list[Entry]] = defaultdict(list)
    abbr_owner: dict[str, set[str]] = defaultdict(set)
    for e in entries:
        key = (e.category, normalize(e.term))
        if key in seen_term:
            problems.append(f"Trùng term '{e.term}' trong {e.category} ({seen_term[key]} và {e.source})")
        seen_term[key] = e.source
        for form in e.surface_forms():
            form_owner[normalize(form)].append(e)
        if e.abbreviation:
            abbr_owner[e.abbreviation].add(normalize(e.term))
    for form, owners in form_owner.items():
        terms = {normalize(o.term) for o in owners}
        if len(terms) > 1:
            problems.append(f"Cách nói '{form}' trỏ tới nhiều term: " + ", ".join(f"{o.term} ({o.source})" for o in owners))
    for abbr, terms in abbr_owner.items():
        if len(terms) > 1:
            problems.append(f"Viết tắt '{abbr}' dùng cho nhiều term: {', '.join(sorted(terms))}")
    return problems


def hotwords(entries: list[Entry]) -> list[str]:
    """Danh sách từ để gợi ý cho STT (dùng từ B1)."""
    return sorted({e.term for e in entries})


def lookup(entries: list[Entry], text: str) -> list[Entry]:
    q = normalize(text)
    return [e for e in entries if any(normalize(f) == q for f in e.surface_forms()) or e.abbreviation.lower() == q]


def main() -> None:
    setup_console()
    p = argparse.ArgumentParser(description="Từ điển văn thư")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    s = sub.add_parser("list"); s.add_argument("--category")
    s = sub.add_parser("lookup"); s.add_argument("text")
    args = p.parse_args()
    entries = load()
    if args.cmd == "validate":
        cats = defaultdict(int)
        for e in entries:
            cats[e.category] += 1
        print("Số mục theo nhóm: " + ", ".join(f"{k}={v}" for k, v in sorted(cats.items())))
        problems = validate(entries)
        for pr in problems:
            print(f"  CHÚ Ý: {pr}")
        print("OK" if not problems else f"{len(problems)} điểm cần xem lại (không chặn, nhưng nên xử lý)")
    elif args.cmd == "list":
        for e in entries:
            if args.category in (None, e.category):
                print(f"{e.category:<12} {e.term:<40} {e.abbreviation:<8} {' | '.join(e.aliases)}")
    else:
        for e in lookup(entries, args.text) or []:
            print(f"{e.category}: {e.term} [{e.abbreviation}] ({e.source})")


if __name__ == "__main__":
    main()
