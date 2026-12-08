#!/usr/bin/env python3
"""
SYS-216 (#485): build newscrawler/core/reference/idx_listed_sectors.csv from the owner's IDX-IC sources in
data/idx_ic/ by the owner's rule (EXPERIMENTS.md 2026-11-20):

- Route 1 (IDX stock screener, official codes) for every listed company;
- Route 3 (company profiles, name-matched codes) instead for ARGO, HRUM, PACK, MGNA (IDX 2026
  reclassifications) and BANK, ETWA, FWCT (implausible Route 1 codes);
- Route 3 for the six companies Route 1 has no code for: KETR, VICI, INCF, INRU, ITMA, KIAS.

Every code must be a sub-industry of the taxonomy (IDX-IC.md) and every company of
idx_listed_companies.csv must get one, or the build refuses. The sector is the code's letter
(the backtest's "same sector", ADR-009). No database, no network.

Usage:
    venv\\Scripts\\python.exe scripts/experiments/build_listed_sectors.py
"""
import collections
import csv
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "data", "idx_ic")
REFERENCE = os.path.join(ROOT, "newscrawler", "core", "reference")
OUT = os.path.join(REFERENCE, "idx_listed_sectors.csv")

ROUTE3_OVERRIDES = ("ARGO", "HRUM", "PACK", "MGNA", "BANK", "ETWA", "FWCT")
ROUTE3_FILLS = ("KETR", "VICI", "INCF", "INRU", "ITMA", "KIAS")
CODE = re.compile(r"[A-Z]\d{3}")


def _table(path, heading, header_first):
    """The rows (lists of cells) of the markdown table under `heading` whose header starts with `header_first`."""
    rows, inside, in_table = [], False, False
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                inside = line.strip() == heading
                continue
            if not inside or not line.startswith("|"):
                in_table = in_table and inside and line.strip() == ""
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells[0] == header_first:
                in_table = True
            elif in_table and not set(cells[0]) <= {"-"}:
                rows.append(cells)
    return rows


def main() -> int:
    with open(os.path.join(REFERENCE, "idx_listed_companies.csv"), encoding="utf-8", newline="") as f:
        listed = [r["ticker"] for r in csv.DictReader(line for line in f if not line.startswith("#"))]
    taxonomy = set()
    with open(os.path.join(SRC, "IDX-IC.md"), encoding="utf-8") as f:
        for line in f:
            m = re.match(r"\| ([A-Z]\d{3}) \|", line)
            if m:
                taxonomy.add(m.group(1))
    route1 = {r[0]: r[2] for r in _table(os.path.join(SRC, "IDX-companies-route1-screener.md"),
                                         "## Stocks table", "Ticker")}
    route3 = {r[0]: r[7] for r in _table(os.path.join(SRC, "IDX-companies-route3-profiles.md"),
                                         "## Companies table", "Ticker")}

    out, problems = [], []
    for ticker in listed:
        if ticker in ROUTE3_OVERRIDES or ticker in ROUTE3_FILLS:
            code, route = route3.get(ticker, ""), "route3"
        else:
            code, route = route1.get(ticker, ""), "route1"
        if not CODE.fullmatch(code) or code not in taxonomy:
            problems.append(f"{ticker}: {route} code {code!r} is not an IDX-IC sub-industry")
            continue
        out.append((ticker, code[0], code, route))
    for ticker in ROUTE3_FILLS:     # a fill is only for a gap: a Route 1 code appearing means the rule is stale
        if CODE.fullmatch(route1.get(ticker, "")):
            problems.append(f"{ticker}: listed as a Route 3 fill but Route 1 has {route1[ticker]}")
    if len(taxonomy) != 130:
        problems.append(f"taxonomy has {len(taxonomy)} sub-industries, expected 130")
    if problems:
        print("refused, nothing written:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1

    with open(OUT, "w", encoding="utf-8", newline="") as f:
        f.write("# source: data/idx_ic/ (owner 2026-11-20), built by scripts/experiments/build_listed_sectors.py: "
                "Route 1 code; Route 3 for ARGO HRUM PACK MGNA BANK ETWA FWCT and the gaps KETR VICI INCF INRU ITMA KIAS. "
                "sector = the IDX-IC code's letter.\n")
        w = csv.writer(f, lineterminator="\n")
        w.writerow(("ticker", "sector", "idx_ic", "route"))
        w.writerows(out)
    by_sector = collections.Counter(s for _, s, _, _ in out)
    by_route = collections.Counter(r for *_, r in out)
    print(f"wrote {OUT}: {len(out)}/{len(listed)} companies; routes {dict(by_route)}; "
          f"sectors {' '.join(f'{k} {v}' for k, v in sorted(by_sector.items()))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
