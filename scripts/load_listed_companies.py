#!/usr/bin/env python3
"""
SYS-116 (#293, ADR-009): load the listed-company anchor -- the IDX company list and its reviewed
aliases -- from the two committed CSVs into listed_companies and listed_company_aliases.

Both files are read and checked before the database is touched: an alias whose normalised form
(core.entity_resolution.normalise_org) belongs to two tickers, or an alias of a ticker the company
file does not have, refuses the whole load. Then one transaction upserts the companies and replaces
the aliases, and the report names what was added, delisted (a delisting date that was not stored
before) and renamed. A company that is stored but absent from the file is left as it is.

Usage:
    python scripts/load_listed_companies.py
    python scripts/load_listed_companies.py --companies <csv> --aliases <csv>
"""
import argparse
import csv
import os
import re
import sys
from typing import List, NamedTuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
except Exception:
    pass

from newscrawler.core.entity_resolution import normalise_org  # noqa: E402

REFERENCE_DIR = os.path.join(ROOT, "newscrawler", "core", "reference")
COMPANIES_CSV = os.path.join(REFERENCE_DIR, "idx_listed_companies.csv")
ALIASES_CSV = os.path.join(REFERENCE_DIR, "listed_company_aliases.csv")

TICKER = re.compile(r"[A-Z]{4}")
KINDS = ("legal", "ticker", "short")
COMPANY_FIELDS = ("ticker", "legal_name", "sector", "listing_date", "delisting_date")
ALIAS_FIELDS = ("alias", "ticker", "kind")


class ListedCompaniesError(ValueError):
    """The CSVs cannot be loaded as they are; nothing was written."""


class Report(NamedTuple):
    added: List[str]        # tickers
    delisted: List[str]     # tickers whose delisting date is new
    renamed: List[tuple]    # (ticker, stored legal name, new legal name)


def _rows(path: str, fields: tuple) -> List[dict]:
    """The CSV's rows; a line starting with '#' is the file's source note. An empty cell is None."""
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(line for line in f if not line.startswith("#"))
        if tuple(reader.fieldnames or ()) != fields:
            raise ListedCompaniesError(f"{path}: columns are {reader.fieldnames}, expected {list(fields)}")
        return [{k: (v or "").strip() or None for k, v in row.items()} for row in reader]


def read_companies(path: str) -> List[dict]:
    return _rows(path, COMPANY_FIELDS)


def read_aliases(path: str) -> List[dict]:
    return _rows(path, ALIAS_FIELDS)


def validate(companies: List[dict], aliases: List[dict]) -> None:
    problems = []
    tickers = set()
    for c in companies:
        if not c["ticker"] or not TICKER.fullmatch(c["ticker"]):
            problems.append(f"ticker {c['ticker']!r} is not four capital letters")
        elif c["ticker"] in tickers:
            problems.append(f"ticker {c['ticker']} is listed twice")
        elif not c["legal_name"]:
            problems.append(f"{c['ticker']} has no legal name")
        tickers.add(c["ticker"])
    owner = {}
    for a in aliases:
        key = normalise_org(a["alias"] or "")
        if not key:
            problems.append(f"alias {a['alias']!r} of {a['ticker']} is empty once normalised")
        elif a["ticker"] not in tickers:
            problems.append(f"alias {a['alias']!r} names ticker {a['ticker']}, which is not in the company file")
        elif a["kind"] not in KINDS:
            problems.append(f"alias {a['alias']!r} has kind {a['kind']!r}, expected one of {KINDS}")
        elif owner.setdefault(key, a["ticker"]) != a["ticker"]:
            problems.append(f"alias {key!r} maps to two tickers: {owner[key]} and {a['ticker']}")
    if problems:
        more = f" (and {len(problems) - 20} more)" if len(problems) > 20 else ""
        raise ListedCompaniesError("; ".join(problems[:20]) + more)


def load(conn, companies_path: str, aliases_path: str) -> Report:
    companies, aliases = read_companies(companies_path), read_aliases(aliases_path)
    validate(companies, aliases)
    report = Report([], [], [])
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT ticker, legal_name, delisting_date FROM listed_companies")
            stored = {ticker: (name, delisted) for ticker, name, delisted in cur.fetchall()}
            for c in companies:
                before = stored.get(c["ticker"])
                if before is None:
                    report.added.append(c["ticker"])
                else:
                    if before[0] != c["legal_name"]:
                        report.renamed.append((c["ticker"], before[0], c["legal_name"]))
                    if c["delisting_date"] and before[1] is None:
                        report.delisted.append(c["ticker"])
                # An empty sector cell keeps the stored one: sectors come from load_listed_sectors.py (SYS-220).
                cur.execute(
                    "INSERT INTO listed_companies (ticker, legal_name, sector, listing_date, delisting_date) "
                    "VALUES (%s, %s, %s, %s, %s) "
                    "ON CONFLICT (ticker) DO UPDATE SET legal_name = EXCLUDED.legal_name, "
                    "sector = COALESCE(EXCLUDED.sector, listed_companies.sector), "
                    "listing_date = EXCLUDED.listing_date, delisting_date = EXCLUDED.delisting_date, "
                    "refreshed_at = now()",
                    [c[k] for k in COMPANY_FIELDS])
            cur.execute("DELETE FROM listed_company_aliases")
            seen = set()
            for a in aliases:       # the same alias twice for one ticker (a legal name that is also the short one) is one row
                key = normalise_org(a["alias"])
                if key not in seen:
                    seen.add(key)
                    cur.execute("INSERT INTO listed_company_aliases (normalized_alias, alias, ticker, kind) "
                                "VALUES (%s, %s, %s, %s)", (key, a["alias"], a["ticker"], a["kind"]))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return report


def report_text(report: Report) -> str:
    lines = [f"added {len(report.added)}: {', '.join(report.added) or '-'}",
             f"delisted {len(report.delisted)}: {', '.join(report.delisted) or '-'}",
             f"renamed {len(report.renamed)}:" + ("" if report.renamed else " -")]
    lines += [f"  {ticker}: {old} -> {new}" for ticker, old, new in report.renamed]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--companies", default=COMPANIES_CSV)
    parser.add_argument("--aliases", default=ALIASES_CSV)
    args = parser.parse_args(argv)

    import psycopg2
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=os.getenv("POSTGRES_DB_PORT", 5431),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )
    try:
        print(report_text(load(conn, args.companies, args.aliases)))
    except ListedCompaniesError as e:
        print(f"refused, nothing written: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
