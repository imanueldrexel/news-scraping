#!/usr/bin/env python3
"""
SYS-328 (#689, ADR-043): nightly beat-stratified first-mover, directed follower echo graph,
and empirical 38-portal authority scorecard builder.

Slotted in the 22:20-01:00 WIB nightly batch window (after 21:00-22:16 extraction/timeline).
Zero LLM calls ($0/day).

Usage:
    venv\\Scripts\\python.exe scripts/build_outlet_intelligence_stats.py --dry-run
    venv\\Scripts\\python.exe scripts/build_outlet_intelligence_stats.py [--as-of YYYY-MM-DD] [--window-days 30]
"""
import argparse
import logging
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv

load_dotenv(os.path.join(ROOT, ".env"))

import psycopg2  # noqa: E402

from newscrawler.core.outlet_authority import (  # noqa: E402
    DEFAULT_WINDOW_DAYS,
    run_outlet_intelligence_build,
)

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("build_outlet_intelligence_stats")


def _connect():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=os.getenv("POSTGRES_DB_PORT", 5431),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Build nightly beat-stratified outlet intelligence scorecard (SYS-328)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Hard read-only audit (readonly=True, asserts transaction_read_only='on'); write nothing",
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="Reference date for trailing window (default: latest sitemaps.posted_at)",
    )
    parser.add_argument(
        "--window-days",
        type=int,
        default=DEFAULT_WINDOW_DAYS,
        help=f"Trailing window in days (default: {DEFAULT_WINDOW_DAYS})",
    )
    args = parser.parse_args(argv)

    conn = _connect()
    try:
        if args.dry_run:
            conn.set_session(readonly=True, autocommit=True)
        else:
            conn.autocommit = False

        summary = run_outlet_intelligence_build(
            conn,
            as_of=args.as_of,
            window_days=args.window_days,
            dry_run=args.dry_run,
        )
    except Exception:
        if not args.dry_run:
            conn.rollback()
        logger.exception("outlet intelligence stats build failed")
        return 1
    finally:
        conn.close()

    mode = "dry-run" if summary.dry_run else "applied"
    excluded_str = ",".join(summary.excluded_portals) if summary.excluded_portals else "none"
    print(
        f"outlet_intelligence_stats [{mode}] as_of={summary.as_of} window_days={summary.window_days} "
        f"active_portals={summary.active_portals} excluded={len(summary.excluded_portals)}({excluded_str}) "
        f"rows_computed={summary.rows_computed} rows_written={summary.rows_written} "
        f"runtime={summary.runtime_s:.2f}s peak_rss={summary.peak_rss_mb:.1f}MB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
