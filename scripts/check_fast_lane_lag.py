#!/usr/bin/env python3
"""OPS-86 (#691) AC3 checker: measure fast-lane listing lag p90, HTTP 403/429 blocks, and lock collisions."""
import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sys
from typing import Dict, List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
except Exception:
    pass

from newscrawler.core.fast_lane import (
    LAG_P90_LIMIT_MINUTES,
    WIB,
    LagReport,
    compute_active_lag_report,
    compute_lag_report,
    to_wib,
)

DEFAULT_LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "fast_lane_poller.jsonl"


def _connect_db():
    import psycopg2

    return psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=os.getenv("POSTGRES_DB_PORT", 5431),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


def query_lag_items(conn, hours: int = 24) -> List[Dict[str, object]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT source, published_at, first_seen_at
            FROM fast_lane_items
            WHERE first_seen_at >= NOW() - (%s * INTERVAL '1 hour')
              AND published_at IS NOT NULL
            ORDER BY first_seen_at DESC
            """,
            (int(hours),),
        )
        return [
            {"source": row[0], "published_at": row[1], "first_seen_at": row[2]}
            for row in cur.fetchall()
        ]


def load_poll_events(log_path: Path, hours: int = 24, now: Optional[datetime] = None) -> List[Dict[str, object]]:
    if not log_path.exists():
        return []
    cutoff = to_wib(now or datetime.now(WIB)) - timedelta(hours=hours)
    events: List[Dict[str, object]] = []
    with open(log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            ts_raw = ev.get("ts")
            if ts_raw:
                try:
                    ev_ts = to_wib(datetime.fromisoformat(str(ts_raw)))
                    if ev_ts < cutoff:
                        continue
                except ValueError:
                    pass
            events.append(ev)
    return events


def count_lock_collisions(events: Sequence[Dict[str, object]]) -> int:
    return sum(1 for ev in events if ev.get("lock_collision"))


def count_failed_fetches(events: Sequence[Dict[str, object]]) -> Dict[str, Dict[str, int]]:
    """OPS-94: {source: {status_code: count}} over every failed fetch event: non-200, or a 200 that is no feed."""
    failed: Dict[str, Dict[str, int]] = {}
    for ev in events:
        code = ev.get("status_code", 200)
        if code != 200 or ev.get("bad_body"):
            by_code = failed.setdefault(str(ev.get("source")), {})
            by_code[str(code)] = by_code.get(str(code), 0) + 1
    return failed


def format_report(
    report: LagReport,
    hours: int,
    raw_report: Optional[LagReport] = None,
    failed_fetches: Optional[Dict[str, Dict[str, int]]] = None,
) -> str:
    status = "PASS" if report.passed else "FAIL"
    lines = [
        f"OPS-86 Fast-Lane Lag Report (window={hours}h): {status}",
        "  Measure           : active-window lag = first_seen_at - max(published_at, active window start 06:30 WIB)",
        f"  Timestamped items : {report.sample_count}",
        f"  Listing lag p50   : {report.p50_minutes} min",
        f"  Listing lag p90   : {report.p90_minutes} min (gate <= {LAG_P90_LIMIT_MINUTES:.1f} min)",
        f"  Listing lag p95   : {report.p95_minutes} min",
        f"  HTTP 403/429 count: {report.block_count} (gate == 0)",
        f"  Lock collisions   : {report.lock_collisions} (gate == 0)",
    ]
    if raw_report is not None:
        lines.append(
            f"  Raw lag (informational, not gated; counts overnight pause): n={raw_report.sample_count}"
            f"  p50={raw_report.p50_minutes} min  p90={raw_report.p90_minutes} min  p95={raw_report.p95_minutes} min"
        )
    if failed_fetches is not None:
        parts = [
            f"{src}={sum(codes.values())} (status "
            + ", ".join(f"{code}: {n}" for code, n in sorted(codes.items()))
            + ")"
            for src, codes in sorted(failed_fetches.items())
        ]
        lines.append(f"  Failed fetches (informational, not gated): {'; '.join(parts) or 'none'}")
    lines.append("  Per-source breakdown:")
    for src, stats in report.per_source.items():
        lines.append(
            f"    - {src:16s}: n={int(stats['count'] or 0):4d}  p50={stats['p50_minutes']} min  p90={stats['p90_minutes']} min"
        )
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check OPS-86 fast-lane lag, blocks, and lock collisions")
    parser.add_argument("--hours", type=int, default=24, help="Lookback window in hours (default 24)")
    parser.add_argument("--log-path", type=str, default=str(DEFAULT_LOG_PATH), help="JSONL telemetry log path")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = parser.parse_args(argv)

    conn = _connect_db()
    try:
        items = query_lag_items(conn, hours=args.hours)
    finally:
        conn.close()

    events = load_poll_events(Path(args.log_path), hours=args.hours)
    collisions = count_lock_collisions(events)
    report = compute_active_lag_report(items, poll_events=events, lock_collisions=collisions)
    raw_report = compute_lag_report(items, poll_events=events, lock_collisions=collisions)

    failed_fetches = count_failed_fetches(events)

    if args.json:
        print(json.dumps({
            "window_hours": args.hours,
            "sample_count": report.sample_count,
            "p50_minutes": report.p50_minutes,
            "p90_minutes": report.p90_minutes,
            "p95_minutes": report.p95_minutes,
            "block_count": report.block_count,
            "lock_collisions": report.lock_collisions,
            "per_source": report.per_source,
            "failed_fetches": failed_fetches,
            "raw_informational": {
                "sample_count": raw_report.sample_count,
                "p50_minutes": raw_report.p50_minutes,
                "p90_minutes": raw_report.p90_minutes,
                "p95_minutes": raw_report.p95_minutes,
            },
            "passed": report.passed,
        }, indent=2))
    else:
        print(format_report(report, args.hours, raw_report=raw_report, failed_fetches=failed_fetches))
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
