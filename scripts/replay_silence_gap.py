#!/usr/bin/env python3
"""SYS-336 (#700, ADR-049 AC3): Strictly read-only forward shadow replay for SILENCE_GAP.

Usage:
    venv\\Scripts\\python.exe scripts/replay_silence_gap.py --shadow --min-role-days 14

Connects strictly read-only (`transaction_read_only = on`) to production `newsaggregator`
(zero writes, $0.0000 LLM spend). Checks actual distinct days of non-null `entity_mentions.role_text`
accumulation post-SYS-319; fails closed cleanly without running historical replays on pre-SYS-319
`NULL` rows whenever `< --min-role-days` exist.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core.silence_gap import (  # noqa: E402
    DEFAULT_MIN_ROLE_DAYS,
    RoleTextPreflightResult,
    evaluate_role_text_preflight,
)
from scripts.detect_silence_gaps import evaluate_silence_gaps  # noqa: E402


def _connect_readonly(dbname: Optional[str] = None):
    import psycopg2

    target_db = dbname or os.getenv("POSTGRES_DB_NAME", "newsaggregator")
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=target_db,
    )
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        ro = str(cur.fetchone()[0]).lower()
        if ro != "on":
            raise RuntimeError(f"replay_silence_gap requires transaction_read_only = on, got {ro!r}")
        cur.execute("SELECT current_database()")
        actual_db = str(cur.fetchone()[0])
    return conn, actual_db


def inspect_role_text_accumulation(cur) -> Tuple[bool, int, int, Optional[str], Optional[str]]:
    """Inspect `entity_mentions.role_text` availability and non-null day coverage (read-only)."""
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'entity_mentions' AND column_name = 'role_text'
        )
        """
    )
    has_col = bool(cur.fetchone()[0])
    if not has_col:
        return False, 0, 0, None, None

    cur.execute(
        """
        SELECT
            COUNT(*) AS non_null_rows,
            COUNT(DISTINCT posted_at) AS distinct_days,
            MIN(posted_at)::text,
            MAX(posted_at)::text
        FROM entity_mentions
        WHERE role_text IS NOT NULL AND btrim(role_text) <> ''
        """
    )
    non_null_rows, distinct_days, min_dt, max_dt = cur.fetchone()
    return True, int(distinct_days or 0), int(non_null_rows or 0), min_dt, max_dt


def _has_required_tables(cur) -> Tuple[bool, List[str]]:
    required = ("watch_specs", "article_quotes", "person_org_affiliations")
    cur.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_name = ANY(%s)",
        (list(required),),
    )
    present = {row[0] for row in cur.fetchall()}
    missing = [t for t in required if t not in present]
    return len(missing) == 0, missing


def run_shadow_replay(
    conn,
    *,
    dbname: str,
    min_role_days: int = DEFAULT_MIN_ROLE_DAYS,
    as_of: Optional[datetime] = None,
) -> dict:
    """Run AC3 pre-flight check and (only when >= min_role_days exist) read-only forward shadow replay."""
    with conn.cursor() as cur:
        has_col, distinct_days, non_null_rows, min_dt, max_dt = inspect_role_text_accumulation(cur)
        preflight: RoleTextPreflightResult = evaluate_role_text_preflight(
            has_role_text=has_col,
            distinct_role_days=distinct_days,
            non_null_rows=non_null_rows,
            min_role_days=min_role_days,
        )
        tables_ok, missing_tables = _has_required_tables(cur)

    report = {
        "ticket": "SYS-336",
        "database": dbname,
        "transaction_read_only": "on",
        "mode": "shadow",
        "status": preflight.status,
        "preflight_ready": preflight.ready,
        "has_role_text": preflight.has_role_text,
        "role_text_distinct_days": preflight.distinct_role_days,
        "role_text_non_null_rows": preflight.non_null_rows,
        "role_text_min_date": min_dt,
        "role_text_max_date": max_dt,
        "min_role_days": preflight.min_role_days,
        "earliest_eligible_date": (
            preflight.earliest_eligible_date.isoformat() if preflight.earliest_eligible_date else None
        ),
        "missing_tables": missing_tables,
        "reason": preflight.reason,
        "events_evaluated": 0,
        "shadow_alerts": 0,
        "suppressed_self_count": 0,
        "writes": 0,
        "llm_cost_usd": 0.0,
    }

    if not preflight.ready:
        return report

    if not tables_ok:
        report["status"] = "HELD"
        report["preflight_ready"] = False
        report["reason"] = f"missing required tables in {dbname}: {', '.join(missing_tables)}"
        return report

    records = evaluate_silence_gaps(
        conn,
        as_of=as_of or datetime.now(timezone.utc),
        lookback_days=max(min_role_days, 14),
        only_post_role_text=True,
    )
    report["status"] = "SHADOW_COMPLETE"
    report["events_evaluated"] = len(records)
    report["shadow_alerts"] = sum(1 for r in records if r.silence_gap_triggered)
    report["suppressed_self_count"] = sum(1 for r in records if r.self_quote_count > 0)
    return report


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="SYS-336 read-only forward shadow replay for SILENCE_GAP (AC3, $0.0000 LLM)."
    )
    parser.add_argument("--shadow", action="store_true", help="Run in read-only shadow mode (required)")
    parser.add_argument(
        "--min-role-days",
        type=int,
        default=DEFAULT_MIN_ROLE_DAYS,
        help=f"Minimum distinct days of post-SYS-319 non-null role_text required (default: {DEFAULT_MIN_ROLE_DAYS})",
    )
    parser.add_argument("--dbname", type=str, default=None, help="Optional database name override")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if not args.shadow:
        print("ERROR: replay_silence_gap.py runs strictly in --shadow read-only mode.", file=sys.stderr)
        return 2

    conn, actual_db = _connect_readonly(dbname=args.dbname)
    try:
        report = run_shadow_replay(conn, dbname=actual_db, min_role_days=args.min_role_days)
    finally:
        conn.close()

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"SYS-336 replay_silence_gap [shadow] status={report['status']} db={report['database']} "
            f"read_only={report['transaction_read_only']} has_role_text={report['has_role_text']} "
            f"role_days={report['role_text_distinct_days']}/{report['min_role_days']} "
            f"role_rows={report['role_text_non_null_rows']} "
            f"earliest_eligible={report['earliest_eligible_date']} "
            f"evaluated={report['events_evaluated']} shadow_alerts={report['shadow_alerts']} "
            f"writes={report['writes']} llm_cost=${report['llm_cost_usd']:.4f}"
        )
        print(f"Reason: {report['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
