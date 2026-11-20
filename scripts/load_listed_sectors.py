#!/usr/bin/env python3
"""
SYS-216 (#485, ADR-009): load one IDX-IC sector per listed company into listed_companies.sector, from
the committed sector file (newscrawler/core/reference/idx_listed_sectors.csv, built from the owner's
sources in data/idx_ic/ by scripts/experiments/build_listed_sectors.py).

The file needs a `ticker` and a `sector` column (others, such as the sub-industry code it was derived
from, are carried for the reader and not loaded). It is checked whole before the database is written:
a missing column, a blank cell, a ticker named twice or a ticker listed_companies does not have refuses
the load. Then one transaction sets each named company's sector; a row whose sector is already that
value is not touched, so a second load changes nothing, and a company the file does not name keeps its own.

Usage:
    python scripts/load_listed_sectors.py
    python scripts/load_listed_sectors.py --sectors <csv>
"""
import argparse
import csv
import os
import sys
from typing import List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
except Exception:
    pass

SECTORS_CSV = os.path.join(ROOT, "newscrawler", "core", "reference", "idx_listed_sectors.csv")
REQUIRED = ("ticker", "sector")


class ListedSectorsError(ValueError):
    """The sector file cannot be loaded as it is; nothing was written."""


def read_sectors(path: str) -> List[dict]:
    """The file's rows; a line starting with '#' is the file's source note."""
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(line for line in f if not line.startswith("#"))
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or ())]
        if missing:
            raise ListedSectorsError(f"{path}: no {' or '.join(missing)} column (columns are {reader.fieldnames})")
        return [{c: (row[c] or "").strip() for c in REQUIRED} for row in reader]


def validate(rows: List[dict], listed: set) -> None:
    problems, seen = [], set()
    for r in rows:
        if not r["ticker"] or not r["sector"]:
            problems.append(f"row {r} has a blank ticker or sector")
        elif r["ticker"] in seen:
            problems.append(f"ticker {r['ticker']} is named twice")
        elif r["ticker"] not in listed:
            problems.append(f"ticker {r['ticker']} is not in listed_companies")
        seen.add(r["ticker"])
    if problems:
        more = f" (and {len(problems) - 20} more)" if len(problems) > 20 else ""
        raise ListedSectorsError("; ".join(problems[:20]) + more)


def load(conn, path: str) -> List[str]:
    """Set the file's sectors; returns the tickers whose sector changed."""
    rows = read_sectors(path)
    changed = []
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT ticker FROM listed_companies")
            validate(rows, {t for (t,) in cur.fetchall()})
            for r in rows:
                cur.execute("UPDATE listed_companies SET sector = %s, refreshed_at = now() "
                            "WHERE ticker = %s AND sector IS DISTINCT FROM %s RETURNING ticker",
                            (r["sector"], r["ticker"], r["sector"]))
                changed += [t for (t,) in cur.fetchall()]
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return changed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sectors", default=SECTORS_CSV)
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
        changed = load(conn, args.sectors)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*), count(*) FILTER (WHERE sector IS NULL) FROM listed_companies")
            total, empty = cur.fetchone()
        print(f"sector changed for {len(changed)} companies; {empty} of {total} listed companies have no sector")
    except ListedSectorsError as e:
        print(f"refused, nothing written: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
