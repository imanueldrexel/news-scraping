#!/usr/bin/env python3
"""SYS-293 (#606, ADR-040 P1-c): drain chunk_index_queue into Qdrant under .scheduled_crawl.lock.

Refuses with exit 2 when another live process holds .scheduled_crawl.lock so only
one reconciler writes to Qdrant at a time.

    venv\\Scripts\\python.exe scripts\\reconcile_index.py
    venv\\Scripts\\python.exe scripts\\reconcile_index.py --batch-size 256
    venv\\Scripts\\python.exe scripts\\reconcile_index.py --max-minutes 30

OPS-77: --max-minutes starts no batch after the budget; the rest stays queued and the
summary says `stopped=budget`. Exit 0 unless Qdrant failed.
"""
import argparse
import logging
import math
import os
import sys
from datetime import datetime, timezone
from typing import Optional

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dotenv import load_dotenv

load_dotenv(os.path.join(REPO_ROOT, ".env"))

from newscrawler.tools.index_reconciler import DEFAULT_BATCH_SIZE, build_reconciler
from newscrawler.tools.run_lock import RunLock, RunLockHeld

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("reconcile_index")
logger.setLevel(logging.INFO)


def _build_reconciler(batch_size: int = DEFAULT_BATCH_SIZE):
    return build_reconciler(batch_size=batch_size)


def _format_age(oldest: Optional[datetime]) -> str:
    if oldest is None:
        return "none"
    if oldest.tzinfo is None:
        oldest = oldest.replace(tzinfo=timezone.utc)
    age_s = max(0.0, (datetime.now(timezone.utc) - oldest).total_seconds())
    return f"{age_s:.0f}s ({age_s / 3600:.2f}h)"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Drain chunk_index_queue into Qdrant under RunLock.")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="Rows per reconcile batch")
    ap.add_argument("--max-minutes", type=float, default=None,
                    help="Start no batch after this many minutes (default: drain the whole queue)")
    args = ap.parse_args(argv)
    if args.max_minutes is not None and (not math.isfinite(args.max_minutes) or args.max_minutes <= 0):
        logger.error("--max-minutes must be a finite positive number, got %g", args.max_minutes)
        return 2

    try:
        with RunLock(purpose="reconcile_index"):
            reconciler = _build_reconciler(batch_size=args.batch_size)
            if args.max_minutes is None:
                res = reconciler.reconcile(batch_size=args.batch_size)
            else:
                res = reconciler.reconcile(batch_size=args.batch_size, max_seconds=args.max_minutes * 60.0)
    except RunLockHeld as exc:
        logger.error("refusing to reconcile: %s", exc)
        return 2

    age_str = _format_age(res.oldest_enqueued_at)
    summary = (
        f"reconcile_index: upserted={res.upserted} payload_updated={res.payload_updated} "
        f"deleted={res.deleted} drained={res.drained} batches={res.batches} remaining={res.remaining} "
        f"oldest_age={age_str}"
    )
    if res.budget_exhausted:
        summary += " stopped=budget"
    if res.error:
        summary += f" error={res.error}"
    print(summary)
    logger.info(summary)
    return 1 if res.error else 0


if __name__ == "__main__":
    sys.exit(main())
