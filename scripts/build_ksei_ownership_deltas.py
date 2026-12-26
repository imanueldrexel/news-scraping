#!/usr/bin/env python3
"""SYS-338 (#702, ADR-051): Monthly KSEI longitudinal ownership diff builder (`ksei_ownership_deltas`).

Usage:
    venv\\Scripts\\python.exe scripts/build_ksei_ownership_deltas.py --dry-run --require-min-snapshots 2
    venv\\Scripts\\python.exe scripts/build_ksei_ownership_deltas.py --require-min-snapshots 2

Strictly $0/day LLM cost (100% deterministic SQL + Python, zero network/LLM calls).
In --dry-run mode, enforces PostgreSQL READ ONLY (`transaction_read_only = on`) and performs 0 DB writes.
Refuses a vacuous 0-delta pass (non-zero exit) whenever distinct KSEI `as_of` dates < `--require-min-snapshots`.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, timedelta
import os
from pathlib import Path
import sys
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

import psycopg2  # noqa: E402
from psycopg2.extras import execute_values  # noqa: E402

from newscrawler.core.ksei_ownership_deltas import (  # noqa: E402
    DEFAULT_CONSERVATION_TOLERANCE_PCT,
    DEFAULT_MIN_DELTA_PCT,
    DiffResult,
    ORDERED_DELTA_KINDS,
    SnapshotHolding,
    diff_snapshots,
)


def _db_params() -> dict:
    return dict(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", "5431")),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


def _connect_readonly():
    """Open a strictly read-only PostgreSQL connection (0 writes enforced by server)."""
    conn = psycopg2.connect(**_db_params())
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        row = cur.fetchone()
        if not row or str(row[0]).lower() != "on":
            conn.close()
            raise RuntimeError(f"Refusing to run dry-run: transaction_read_only={row!r}")
        cur.execute("SET statement_timeout = '30s'")
        cur.execute("SET jit = off")
    return conn


def _connect_readwrite():
    conn = psycopg2.connect(**_db_params())
    conn.autocommit = False
    return conn


def _load_snapshot_dates(cur) -> List[date]:
    cur.execute(
        """
        SELECT DISTINCT as_of
        FROM entity_relations
        WHERE source = 'ksei'
          AND relation_type = 'shareholder_of'
          AND as_of IS NOT NULL
        ORDER BY as_of ASC
        """
    )
    return [row[0] for row in cur.fetchall()]


def _load_snapshot_holdings(cur, as_of: date) -> List[SnapshotHolding]:
    cur.execute(
        """
        SELECT r.as_of,
               r.subject_id,
               r.object_id,
               r.stake_pct,
               COALESCE(r.holder_kind, 'holder') AS holder_kind,
               COALESCE(h.name, '') AS holder_name,
               COALESCE(h.normalized_name, '') AS holder_normalized_name,
               COALESCE(t.name, '') AS target_name
        FROM entity_relations r
        JOIN entities h ON h.entity_id = r.subject_id
        JOIN entities t ON t.entity_id = r.object_id
        WHERE r.source = 'ksei'
          AND r.relation_type = 'shareholder_of'
          AND r.as_of = %s
          AND r.stake_pct IS NOT NULL
        """,
        (as_of,),
    )
    return [
        SnapshotHolding(
            as_of=row[0],
            holder_entity_id=int(row[1]),
            target_entity_id=int(row[2]),
            stake_pct=float(row[3]),
            holder_kind=str(row[4] or "holder"),
            holder_name=str(row[5] or ""),
            holder_normalized_name=str(row[6] or ""),
            target_name=str(row[7] or ""),
        )
        for row in cur.fetchall()
    ]


def _load_news_30d_counts(
    cur,
    curr_as_of: date,
    pairs: Sequence[Tuple[int, int]],
) -> Dict[Tuple[int, int], int]:
    """Count distinct articles co-mentioning (holder, target) in [curr_as_of - 30d, curr_as_of]."""
    if not pairs:
        return {}
    window_start = curr_as_of - timedelta(days=30)
    holders = sorted({h for h, _ in pairs})
    targets = sorted({t for _, t in pairs})
    pair_set = set(pairs)

    cur.execute(
        """
        SELECT m1.entity_id AS holder_id,
               m2.entity_id AS target_id,
               COUNT(DISTINCT m1.sitemap_id) AS n_articles
        FROM entity_mentions m1
        JOIN entity_mentions m2
          ON m2.sitemap_id = m1.sitemap_id
        WHERE m1.entity_id = ANY(%s)
          AND m2.entity_id = ANY(%s)
          AND m1.posted_at BETWEEN %s AND %s
          AND m2.posted_at BETWEEN %s AND %s
        GROUP BY m1.entity_id, m2.entity_id
        """,
        (holders, targets, window_start, curr_as_of, window_start, curr_as_of),
    )
    out: Dict[Tuple[int, int], int] = {}
    for hid, tid, cnt in cur.fetchall():
        key = (int(hid), int(tid))
        if key in pair_set:
            out[key] = int(cnt)
    return out


def _upsert_diff_result(cur, result: DiffResult) -> int:
    """Idempotently upsert one (prev_as_of, curr_as_of) diff into ksei_ownership_deltas."""
    current_keys = [(d.holder_entity_id, d.target_entity_id) for d in result.deltas]

    if not current_keys:
        cur.execute(
            """
            DELETE FROM ksei_ownership_deltas
            WHERE prev_as_of = %s AND curr_as_of = %s
            """,
            (result.prev_as_of, result.curr_as_of),
        )
        return 0

    rows = [
        (
            d.prev_as_of,
            d.curr_as_of,
            d.holder_entity_id,
            d.target_entity_id,
            d.prev_pct,
            d.curr_pct,
            d.delta_pct,
            d.delta_kind,
            d.news_30d_count,
            d.is_unreported,
        )
        for d in result.deltas
    ]
    execute_values(
        cur,
        """
        INSERT INTO ksei_ownership_deltas (
            prev_as_of,
            curr_as_of,
            holder_entity_id,
            target_entity_id,
            prev_pct,
            curr_pct,
            delta_pct,
            delta_kind,
            news_30d_count,
            is_unreported
        )
        VALUES %s
        ON CONFLICT (prev_as_of, curr_as_of, holder_entity_id, target_entity_id)
        DO UPDATE SET
            prev_pct       = EXCLUDED.prev_pct,
            curr_pct       = EXCLUDED.curr_pct,
            delta_pct      = EXCLUDED.delta_pct,
            delta_kind     = EXCLUDED.delta_kind,
            news_30d_count = EXCLUDED.news_30d_count,
            is_unreported  = EXCLUDED.is_unreported,
            detected_at    = NOW()
        """,
        rows,
    )

    # Remove any stale rows for this (prev_as_of, curr_as_of) no longer in current_keys
    cur.execute(
        """
        SELECT holder_entity_id, target_entity_id
        FROM ksei_ownership_deltas
        WHERE prev_as_of = %s AND curr_as_of = %s
        """,
        (result.prev_as_of, result.curr_as_of),
    )
    key_set = set(current_keys)
    stale = [(int(h), int(t)) for h, t in cur.fetchall() if (int(h), int(t)) not in key_set]
    for hid, tid in stale:
        cur.execute(
            """
            DELETE FROM ksei_ownership_deltas
            WHERE prev_as_of = %s AND curr_as_of = %s
              AND holder_entity_id = %s AND target_entity_id = %s
            """,
            (result.prev_as_of, result.curr_as_of, hid, tid),
        )
    return len(rows)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read-only mode (transaction_read_only=on); compute and print summary with 0 DB writes.",
    )
    parser.add_argument(
        "--require-min-snapshots",
        type=int,
        default=2,
        help="Minimum distinct KSEI as_of snapshots required (default: 2; refuses vacuous 0-delta pass).",
    )
    parser.add_argument(
        "--min-delta-pct",
        type=float,
        default=DEFAULT_MIN_DELTA_PCT,
        help="Minimum absolute percentage-point delta for accumulation/reduction (default: 1.0).",
    )
    parser.add_argument(
        "--conservation-tolerance-pct",
        type=float,
        default=DEFAULT_CONSERVATION_TOLERANCE_PCT,
        help="Conservation guard tolerance in percentage points for alias re-resolution (default: 0.01).",
    )
    args = parser.parse_args(argv)

    conn = _connect_readonly() if args.dry_run else _connect_readwrite()
    try:
        with conn.cursor() as cur:
            if args.dry_run:
                cur.execute("SHOW transaction_read_only")
                ro = cur.fetchone()
                if not ro or str(ro[0]).lower() != "on":
                    raise RuntimeError(f"Dry-run requires transaction_read_only=on, got {ro!r}")

            dates = _load_snapshot_dates(cur)
            n_snapshots = len(dates)
            date_strs = [d.isoformat() for d in dates]

            if n_snapshots < args.require_min_snapshots:
                print(
                    f"REFUSED: insufficient KSEI snapshots for longitudinal diff "
                    f"(snapshots={n_snapshots}, required_min_snapshots={args.require_min_snapshots}, "
                    f"as_of_dates={date_strs}). Refusing vacuous 0-delta pass."
                )
                return 2

            total_counts: Counter = Counter()
            total_alias_continuities = 0
            total_violations = 0
            results: List[DiffResult] = []

            for prev_d, curr_d in zip(dates[:-1], dates[1:]):
                prev_holdings = _load_snapshot_holdings(cur, prev_d)
                curr_holdings = _load_snapshot_holdings(cur, curr_d)

                # First pass without news counts to identify exact (holder, target) delta pairs
                prelim = diff_snapshots(
                    prev_as_of=prev_d,
                    curr_as_of=curr_d,
                    prev_holdings=prev_holdings,
                    curr_holdings=curr_holdings,
                    min_delta_pct=args.min_delta_pct,
                    conservation_tolerance_pct=args.conservation_tolerance_pct,
                )
                delta_pairs = [(d.holder_entity_id, d.target_entity_id) for d in prelim.deltas]
                news_counts = _load_news_30d_counts(cur, curr_d, delta_pairs)

                final = diff_snapshots(
                    prev_as_of=prev_d,
                    curr_as_of=curr_d,
                    prev_holdings=prev_holdings,
                    curr_holdings=curr_holdings,
                    news_30d_counts=news_counts,
                    min_delta_pct=args.min_delta_pct,
                    conservation_tolerance_pct=args.conservation_tolerance_pct,
                )
                results.append(final)
                total_counts.update(final.counts_by_kind())
                total_alias_continuities += len(final.alias_continuities)
                total_violations += final.conservation_violations

            class_summary = " ".join(f"{k}={total_counts.get(k, 0)}" for k in ORDERED_DELTA_KINDS)
            total_deltas = sum(total_counts.values())
            unreported = sum(1 for r in results for d in r.deltas if d.is_unreported)

            if total_violations > 0:
                if not args.dry_run:
                    conn.rollback()
                print(
                    f"ABORTED: conservation guard violations detected "
                    f"(snapshots={n_snapshots}, conservation_violations={total_violations}, "
                    f"alias_continuities={total_alias_continuities})."
                )
                return 3

            if args.dry_run:
                print(
                    f"DRY-RUN OK: snapshots={n_snapshots} as_of_dates={date_strs} "
                    f"conservation_violations={total_violations} "
                    f"alias_continuities={total_alias_continuities} "
                    f"total_deltas={total_deltas} unreported={unreported} "
                    f"db_writes=0 | {class_summary}"
                )
                return 0

            written = 0
            for r in results:
                written += _upsert_diff_result(cur, r)
            conn.commit()
            print(
                f"APPLY OK: snapshots={n_snapshots} as_of_dates={date_strs} "
                f"conservation_violations={total_violations} "
                f"alias_continuities={total_alias_continuities} "
                f"deltas_upserted={written} unreported={unreported} | {class_summary}"
            )
            return 0
    except Exception:
        if not args.dry_run:
            conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
