"""List the mentions Jev settled or removed (data/curated/jev_mentions.json), for re-review.

Usage: python jev_report.py [--by entry|book] [--entry ID] [--book CODE] [--none]
  --by entry (default): one line per entry, then its units; --by book: by book, then unit and choice.
  --none lists the removals ("none") instead of the settled marks.
Prints ids, units, probabilities and groups only (never text). Overrule a decision with a curated unit
(data/mentions/nvbse_curated.json) or an attestation or removal (data/curated/entries.json, unattested.json).
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JEV = ROOT / "data/curated/jev_mentions.json"


def rows(doc: dict, none: bool = False) -> list[dict]:
    out = []
    for unit, ds in doc.get("units", {}).items():
        for d in ds:
            if (d.get("choice") is None) == none:
                out.append({"unit": unit, **d})
    return out


def book(unit: str) -> str:
    return unit.split("@")[0][4:].split(".")[0]


def report(doc: dict, by: str = "entry", entry: str | None = None, code: str | None = None, none: bool = False) -> str:
    rs = [r for r in rows(doc, none) if (entry is None or r.get("choice") == entry) and (code is None or book(r["unit"]) == code)]
    key = (lambda r: book(r["unit"])) if by == "book" or none else (lambda r: r["choice"])
    groups: dict[str, list[dict]] = collections.defaultdict(list)
    for r in rs:
        groups[key(r)].append(r)
    lines = []
    for k in sorted(groups, key=lambda k: (-len(groups[k]), k)):
        lines.append(f"{k}\t{len(groups[k])}")
        for r in sorted(groups[k], key=lambda r: (r["unit"], r["start"])):
            what = r["choice"] if by == "book" and not none else ""
            lines.append(f"  {r['unit']}\t{r['start']}-{r['end']}\t{r['p']:.2f}\t{r['group']}\t{what}".rstrip())
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--by", choices=("entry", "book"), default="entry")
    ap.add_argument("--entry")
    ap.add_argument("--book")
    ap.add_argument("--none", action="store_true")
    a = ap.parse_args(argv)
    doc = json.loads(JEV.read_text(encoding="utf-8")) if JEV.exists() else {"units": {}}
    print(report(doc, a.by, a.entry, a.book, a.none))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
