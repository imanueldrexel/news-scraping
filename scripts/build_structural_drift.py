#!/usr/bin/env python3
"""
SYS-325 (#686, ADR-042): nightly structural-vs-media gap detector (E_KSEI triangle E_media)
and 14-day-vs-76-day clean structural drift bridge engine.

Slotted in the 22:20-01:00 WIB nightly batch window (after 21:00-22:16 extraction/comentions).

Usage:
    venv\\Scripts\\python.exe scripts/build_structural_drift.py --dry-run
    venv\\Scripts\\python.exe scripts/build_structural_drift.py [--as-of YYYY-MM-DD]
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

from newscrawler.core.structural_drift import run_structural_drift  # noqa: E402

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("build_structural_drift")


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
        description="Build structural-vs-media gaps and 14-day structural drift bridges (SYS-325)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read-only audit (transaction_read_only = on); write nothing",
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="Reference date for 14d-vs-76d window (default: latest entity_mentions.posted_at)",
    )
    args = parser.parse_args(argv)

    conn = _connect()
    try:
        if args.dry_run:
            conn.set_session(readonly=True, autocommit=True)
        else:
            conn.autocommit = False

        summary = run_structural_drift(
            conn,
            as_of=args.as_of,
            dry_run=args.dry_run,
        )
    except Exception:
        if not args.dry_run:
            conn.rollback()
        logger.exception("structural drift build failed")
        return 1
    finally:
        conn.close()

    mode = "dry-run" if summary.dry_run else "applied"
    eff_src = "table" if summary.used_effective_ownership_table else "in-memory-leontief"
    print(
        f"structural_drift [{mode}] as_of={summary.as_of} ksei_as_of={summary.ksei_as_of} "
        f"w_eff_source={eff_src} ksei_links={summary.n_ksei_links} comentions={summary.n_comention_pairs} "
        f"blind_spots={summary.n_blind_spots} emergent_cliques={summary.n_emergent_cliques} "
        f"drift_bridges={summary.n_drift_bridges} "
        f"(idx_idx={summary.n_idx_idx} idx_regulator={summary.n_idx_regulator} person_org={summary.n_person_org}) "
        f"hygiene(location={summary.n_location_bridges} credited={summary.n_credited_source_bridges} "
        f"initials={summary.n_initials_only_bridges} collision={summary.n_collision_ticker_bridges}) "
        f"runtime={summary.runtime_s:.2f}s peak_rss={summary.peak_rss_mb:.1f}MB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
