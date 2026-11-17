#!/usr/bin/env python3
"""
SYS-116 (#293): write core/reference/listed_company_aliases.csv from the company file and the
owner's reviewed alias seed (seed_listed_aliases.py's CSV with `keep` filled).

Per company: its legal name (kind `legal`), its ticker and `<ticker>.JK` (kind `ticker`), then the
seed rows the owner kept (kind `short`). A kept alias that normalises to one the company already has
is left out; the loader's own check refuses an alias that would belong to two tickers. No DB.

Usage:
    python scripts/experiments/build_listed_aliases.py --reviewed .10x/reviews/2026-11-17-listed-alias-seed.csv
"""
import argparse
import csv
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from newscrawler.core.entity_resolution import normalise_org  # noqa: E402


def _loader():
    spec = importlib.util.spec_from_file_location("load_listed_companies",
                                                  os.path.join(ROOT, "scripts", "load_listed_companies.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build(companies: list, reviewed: list) -> list:
    """`reviewed`: the seed's rows; only `keep` = y counts, anything else is dropped."""
    kept = {}
    for row in reviewed:
        if (row["keep"] or "").strip().lower() == "y":
            kept.setdefault(row["ticker"], []).append(row["proposed_alias"])
    aliases = []
    for c in companies:
        ticker = c["ticker"]
        rows = [(c["legal_name"], "legal"), (ticker, "ticker"), (f"{ticker}.JK", "ticker")]
        rows += [(alias, "short") for alias in kept.get(ticker, [])]
        seen = set()
        for alias, kind in rows:
            key = normalise_org(alias)
            if key and key not in seen:
                seen.add(key)
                aliases.append({"alias": alias, "ticker": ticker, "kind": kind})
    return aliases


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reviewed", required=True)
    args = parser.parse_args(argv)
    loader = _loader()
    companies = loader.read_companies(loader.COMPANIES_CSV)
    with open(args.reviewed, encoding="utf-8", newline="") as f:
        reviewed = list(csv.DictReader(f))
    unfilled = [r["proposed_alias"] for r in reviewed if (r["keep"] or "").strip().lower() not in ("y", "n")]
    if unfilled:
        print(f"refused: {len(unfilled)} row(s) have no y/n in `keep`, e.g. {unfilled[:3]}", file=sys.stderr)
        return 1
    aliases = build(companies, reviewed)
    loader.validate(companies, aliases)
    with open(loader.ALIASES_CSV, "w", encoding="utf-8", newline="") as f:
        f.write(f"# built by scripts/experiments/build_listed_aliases.py from idx_listed_companies.csv and the owner's "
                f"review {os.path.basename(args.reviewed)}: legal and ticker aliases per company, kept rows as short.\n")
        writer = csv.DictWriter(f, fieldnames=loader.ALIAS_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(aliases)
    kinds = {k: sum(a["kind"] == k for a in aliases) for k in loader.KINDS}
    print(f"{len(aliases)} aliases for {len(companies)} companies -> {loader.ALIASES_CSV} {kinds}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
