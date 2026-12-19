#!/usr/bin/env python3
r"""OPS-77 (#635, ADR-040): the nightly upkeep of the Qdrant dense index, under .scheduled_crawl.lock.

Waits for a running crawl to release the lock (--wait-for-crawl, as the 21:00 extraction
does), takes it, then in this order and always all three:
1. the bounded sweep: drains chunk_index_queue into Qdrant for up to --max-minutes;
2. the consistency check: Postgres against Qdrant per level (check_store_consistency.py --qdrant);
3. the snapshot: backup_qdrant.py (one snapshot per collection, newest 7 kept), also when 1 or 2 failed.
One crawl_log row (task='index_upkeep') carries the counts; the 05:30 health check reads it.

    venv\Scripts\python.exe scripts\run_scheduled_index_upkeep.py --wait-for-crawl 90 --max-minutes 120

Exit 0: every step ran clean with 0 drift. Exit 1: a step failed or the check found drift.
Exit 2: the lock was still held after --wait-for-crawl, or a bad argument.

Run log: logs/scheduled_index_upkeep_<YYYY-MM-DD_HHMM>.log (OPS-79; SCHEDULE_LOG_DIR, the newest
SCHEDULE_LOG_KEEP are kept), because Task Scheduler drops stderr.

Task Scheduler, 01:30 WIB daily, 3 h ExecutionTimeLimit -- not registered yet (owner's go):
    schtasks /Create /TN "NewsAggregator Index Upkeep" /SC DAILY /ST 01:30 ^
        /TR "<repo>\venv\Scripts\python.exe <repo>\scripts\run_scheduled_index_upkeep.py --wait-for-crawl 90 --max-minutes 120" ^
        /RU "<user>"
    $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 3)
    Set-ScheduledTask -TaskName "NewsAggregator Index Upkeep" -Settings $s
"""
import argparse
import logging
import math
import os
import sys
import time

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPTS_DIR)
for _path in (REPO_ROOT, SCRIPTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from dotenv import load_dotenv

load_dotenv(os.path.join(REPO_ROOT, ".env"))

from newscrawler.tools import index_upkeep, schedule_log
from newscrawler.tools.index_reconciler import DEFAULT_BATCH_SIZE, build_reconciler
from newscrawler.tools.run_lock import RunLock, RunLockHeld, refused_by_run_lock

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("run_scheduled_index_upkeep")
logger.setLevel(logging.INFO)

LOCK_POLL_S = 60


def wait_for_lock(refused, minutes, sleep=time.sleep, poll_s=LOCK_POLL_S) -> bool:
    waited = 0.0
    while refused():
        if waited >= minutes * 60:
            return False
        sleep(poll_s)
        waited += poll_s
    return True


def _build_reconciler(batch_size):
    return build_reconciler(batch_size=batch_size or DEFAULT_BATCH_SIZE)


def _sweep(reconciler, max_seconds, batch_size):
    return reconciler.reconcile(batch_size=batch_size, max_seconds=max_seconds)


def _check(reconciler):
    from newscrawler.tools.index_consistency import gather_qdrant_counts
    diffs, _, _ = gather_qdrant_counts(reconciler.sql_alchemy_client, reconciler.chunk_search)
    return diffs


def _backup():
    import backup_qdrant
    return backup_qdrant.main([])


def _step(name, fn, *args):
    try:
        return fn(*args)
    except Exception:
        logger.exception("index upkeep: %s failed", name)
        return None


def _run(args) -> int:
    reconciler = _build_reconciler(args.batch_size)
    sql = reconciler.sql_alchemy_client
    log_id = index_upkeep.start_row(sql)
    sweep = diffs = None
    backup_ok = False
    status = "failed"
    try:
        sweep = _step("sweep", _sweep, reconciler, args.max_minutes * 60.0, args.batch_size)
        diffs = _step("check", _check, reconciler)
        backup_ok = _step("backup", _backup) == 0
        clean = (sweep is not None and sweep.error is None and diffs is not None
                 and not any(d.drift for d in diffs) and backup_ok)
        status = "completed" if clean else "failed"
    finally:
        note = index_upkeep.format_note(sweep, diffs, backup_ok)
        index_upkeep.finish_row(sql, log_id, status, sweep.drained if sweep is not None else 0, note)
    print(f"index_upkeep: {status} {note}")
    (logger.info if clean else logger.error)("index_upkeep: %s %s", status, note)
    return 0 if clean else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wait-for-crawl", type=float, default=90, metavar="MINUTES",
                    help="Poll the run lock for up to this long before giving up with exit 2")
    ap.add_argument("--max-minutes", type=float, default=120, metavar="MINUTES",
                    help="Sweep budget: start no reconcile batch after this long")
    ap.add_argument("--batch-size", type=int, default=None, help="Rows per reconcile batch")
    args = ap.parse_args(argv)
    _, handler = schedule_log.open_job_log("scheduled_index_upkeep", logger)
    try:
        return _main(args)
    except Exception:
        logger.exception("scheduled index upkeep crashed")  # the run log gets the traceback; stderr is dropped
        raise
    finally:
        schedule_log.close_job_log(handler)


def _main(args) -> int:
    for flag, value in (("--wait-for-crawl", args.wait_for_crawl), ("--max-minutes", args.max_minutes),
                        ("--batch-size", args.batch_size)):
        if value is not None and (not math.isfinite(value) or value <= 0):
            logger.error("%s must be a finite positive number, got %g", flag, value)
            return 2

    if not wait_for_lock(lambda: refused_by_run_lock(logger), args.wait_for_crawl, sleep=lambda s: time.sleep(s)):
        logger.error("index upkeep: .scheduled_crawl.lock still held after %g min; nothing ran", args.wait_for_crawl)
        return 2
    try:
        with RunLock(purpose=index_upkeep.UPKEEP_TASK):
            return _run(args)
    except RunLockHeld as exc:
        logger.error("refusing to run index upkeep: %s", exc)
        return 2
    except Exception:
        logger.exception("index upkeep failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
