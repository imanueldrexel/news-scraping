"""Build `newscrawler/core/reference/ticker_collisions.txt` from the corpus (SYS-291, ADR-037 §3.1).

    venv\\Scripts\\python.exe scripts/build_ticker_collisions.py

A collision is an active IDX ticker whose code appears in uppercase in >= MIN_COUNT non-finance-topic
articles of the window that carry no finance context (KONI, CSIS, NATO ...); for those codes a
headline code needs a strong stock anchor. The window and threshold are the ones Arm B' was frozen
with (SYS-287); changing them is a retune and needs a new freeze. Read-only on Postgres.

The list only grows (owner 2026-12-07, SYS-291): a code once counted stays listed, because a later
pass over a changed corpus can fall below the threshold for a code that is still a real collision
(27 codes on 2026-12-05, 19 on 2026-12-07 from the same window). The first build starts from the
27 Arm B' was frozen with (SYS-277's count, 2026-12-05).
"""
import argparse
import collections
import os
from pathlib import Path
import sys
from typing import Iterable, Optional, Sequence, Set, Tuple

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
load_dotenv(REPO_ROOT / ".env")

from newscrawler.core.ticker_reference import COLLISIONS_TXT, load_collisions  # noqa: E402
from newscrawler.core.ticker_tagger import CODE_RE, CTX_RE  # noqa: E402

WINDOW = (20261001, 20261031)
MIN_COUNT = 10
FINANCE_TOPICS = ["markets", "corporate", "macro_policy", "commodities_energy", "consumer"]
BODY_CHARS = 1500
FROZEN_2026_12_05 = frozenset({
    "AKSI", "AMAN", "ASPI", "ASRI", "BALI", "BIMA", "BNBA", "CASA", "CITY",
    "CSIS", "DATA", "JAWA", "JAYA", "KBRI", "KONI", "KOTA", "LIVE", "MICE",
    "NASA", "NATO", "NICE", "NUSA", "PADA", "PSSI", "PTSP", "SATU", "SEMA",
})


def count_collisions(rows: Iterable[Tuple[str, str, str]], valid: Set[str], min_count: int = MIN_COUNT):
    """Tickers in >= `min_count` `(source, headline, body)` rows without finance context, not the row's source."""
    counts: collections.Counter = collections.Counter()
    for src, head, body in rows:
        txt = (head or "") + "\n" + (body or "")
        if CTX_RE.search(txt):
            continue
        for tok in set(CODE_RE.findall(txt)):
            if tok in valid and tok != src:
                counts[tok] += 1
    return frozenset(t for t, c in counts.items() if c >= min_count)


def _corpus_rows():
    import psycopg2

    con = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST"), port=os.getenv("POSTGRES_DB_PORT"),
        user=os.getenv("POSTGRES_DB_USER"), password=os.getenv("POSTGRES_DB_PASS"),
        dbname=os.getenv("POSTGRES_DB_NAME"),
    )
    con.set_session(readonly=True)
    try:
        cur = con.cursor()
        cur.execute("SELECT ticker FROM listed_companies WHERE delisting_date IS NULL")
        valid = {r[0] for r in cur.fetchall()}
        cur.execute(
            """
            SELECT s.sources, s.headline, left(a.extracted_text, %s)
            FROM sitemaps s JOIN articles a USING (sitemap_id)
            WHERE s.posted_at BETWEEN %s AND %s
              AND (a.topic IS NULL OR a.topic <> ALL(%s))
            """,
            (BODY_CHARS, WINDOW[0], WINDOW[1], FINANCE_TOPICS),
        )
        return valid, cur.fetchall()
    finally:
        con.close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=COLLISIONS_TXT)
    args = ap.parse_args(argv)

    valid, rows = _corpus_rows()
    counted = count_collisions(rows, valid)
    old = load_collisions(args.out) if args.out.exists() else FROZEN_2026_12_05
    codes = old | counted
    print(f"added {sorted(counted - old)}; kept below the threshold now {sorted(old - counted)}")
    header = (
        f"# built by scripts/build_ticker_collisions.py: active IDX tickers in uppercase in >= {MIN_COUNT}\n"
        f"# non-finance-topic articles without finance context, posted_at {WINDOW[0]}..{WINDOW[1]}\n"
        f"# ({len(rows)} articles read; the list only grows). Regenerate, never edit by hand.\n"
    )
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(header + "".join(f"{c}\n" for c in sorted(codes)))
    print(f"wrote {len(codes)} collision codes to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
