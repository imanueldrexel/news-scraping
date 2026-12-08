#!/usr/bin/env python3
"""
SYS-116 (#293): propose aliases of the listed companies for the owner's review. Read-only.

For each ticker in core/reference/idx_listed_companies.csv, the organisation names the knowledge base
holds under that ticker today (entities.ticker, '.JK' dropped) with at least --min-mentions mentions,
whose normalised form (core.entity_resolution.normalise_org) is neither the legal name nor the ticker;
and the aliases entity_aliases already folds into such an entity ("BRI" is stored only that way).
The model's ticker is often wrong (EXPERIMENTS.md 2026-11-16), which is why a person reads this list:
the owner fills `keep` with y or n, and the kept rows become the `short` aliases of
core/reference/listed_company_aliases.csv.

Notes written per row:
  completes the cut legal name   IDX cuts names at 30 characters; this name starts with the cut one
  also under <tickers>           the same alias is proposed for another ticker: keep it for one at most
  is another company's ticker    the alias is itself a listed ticker
  stored alias of <entity>       from entity_aliases, no mention count of its own

Usage:
    python scripts/experiments/seed_listed_aliases.py --out .10x/reviews/2026-11-17-listed-alias-seed.csv
"""
import argparse
import csv
import importlib.util
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core.entity_resolution import normalise_org  # noqa: E402

FIELDS = ("ticker", "legal_name", "proposed_alias", "mentions", "entity_names", "note", "keep")
CUT_AT = 30     # IDX's Daftar Saham export cuts Nama Perusahaan here


def _loader():
    spec = importlib.util.spec_from_file_location("load_listed_companies",
                                                  os.path.join(ROOT, "scripts", "load_listed_companies.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def is_cut(legal_name: str) -> bool:
    return len(legal_name) >= CUT_AT - 1 and not legal_name.rstrip(".").endswith("Tbk")


def cut_prefix(legal_name: str) -> str:
    """The cut name's whole words, normalised: its last word may be half a word."""
    return normalise_org(legal_name.rsplit(" ", 1)[0])


def propose(companies: list, entities: list, min_mentions: int, stored_aliases: list = ()) -> list:
    """`entities`: (name, ticker, mention_count) of the organisations that hold a ticker.
    `stored_aliases`: (alias, its entity's ticker, its entity's name) from entity_aliases."""
    legal = {c["ticker"]: c["legal_name"] for c in companies}
    groups = defaultdict(lambda: defaultdict(lambda: [0, []]))      # ticker -> normalised alias -> [mentions, names]
    for name, ticker, mentions in entities:
        ticker = (ticker or "").upper().split(".")[0]
        key = normalise_org(name)
        if ticker in legal and key and key not in (normalise_org(legal[ticker]), ticker.lower(), f"{ticker.lower()} jk"):
            group = groups[ticker][key]
            group[0] += mentions
            group[1].append((mentions, name))
    holders = defaultdict(set)
    for ticker, aliases in groups.items():
        for key, (mentions, _) in aliases.items():
            if mentions >= min_mentions:
                holders[key].add(ticker)
    for alias, ticker, entity in stored_aliases:
        ticker = (ticker or "").upper().split(".")[0]
        key = normalise_org(alias)
        if (ticker in legal and key and key not in groups[ticker]
                and key not in (normalise_org(legal[ticker]), ticker.lower(), f"{ticker.lower()} jk")):
            groups[ticker][key] = [min_mentions, [(0, alias)], f"stored alias of {entity}"]
            holders[key].add(ticker)
    rows = []
    for ticker in sorted(groups):
        for key, (mentions, names, *stored) in sorted(groups[ticker].items(), key=lambda kv: -kv[1][0]):
            if mentions < min_mentions:
                continue
            notes = list(stored)
            if is_cut(legal[ticker]) and key.startswith(cut_prefix(legal[ticker])):
                notes.append("completes the cut legal name")
            if len(holders[key]) > 1:
                notes.append("also under " + " ".join(sorted(holders[key] - {ticker})))
            if key.upper() in legal and key.upper() != ticker:
                notes.append("is another company's ticker")
            names.sort(reverse=True)
            rows.append({"ticker": ticker, "legal_name": legal[ticker], "proposed_alias": names[0][1],
                         "mentions": "" if stored else mentions, "entity_names": " | ".join(n for _, n in names[:4]),
                         "note": "; ".join(notes), "keep": ""})
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True)
    parser.add_argument("--min-mentions", type=int, default=5)
    args = parser.parse_args(argv)

    import psycopg2
    loader = _loader()
    companies = loader.read_companies(loader.COMPANIES_CSV)
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"), port=os.getenv("POSTGRES_DB_PORT", 5431),
        user=os.getenv("POSTGRES_DB_USER", "postgres"), password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"))
    conn.set_session(readonly=True)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT name, ticker, mention_count FROM entities "
                        "WHERE entity_type = 'ORGANIZATION' AND ticker IS NOT NULL AND ticker <> ''")
            entities = cur.fetchall()
            cur.execute("SELECT a.alias_name, e.ticker, e.name FROM entity_aliases a JOIN entities e USING (entity_id) "
                        "WHERE e.entity_type = 'ORGANIZATION' AND e.ticker IS NOT NULL AND e.ticker <> ''")
            stored_aliases = cur.fetchall()
    finally:
        conn.close()
    rows = propose(companies, entities, args.min_mentions, stored_aliases)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    cut = [c["ticker"] for c in companies if is_cut(c["legal_name"])]
    completed = {r["ticker"] for r in rows if "completes the cut legal name" in r["note"]}
    print(f"{len(entities)} tickered organisations read; {len(rows)} proposals for {len({r['ticker'] for r in rows})} "
          f"of {len(companies)} companies -> {args.out}")
    print(f"cut legal names: {len(cut)}; with a proposal that completes one: {len(completed)}")
    print(f"proposed for two tickers: {sum('also under' in r['note'] for r in rows)}; "
          f"is another ticker: {sum('another company' in r['note'] for r in rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
