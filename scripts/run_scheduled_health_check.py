#!/usr/bin/env python3
r"""
OPS-01: the scheduled entry point. Runs check_crawlers.py, and if it reports any
unhealthy source (exit code 1), sends a Telegram notification with the summary so
breakage is caught within a day instead of by a human noticing missing articles
weeks later.

Registered as a daily 05:30 WIB Windows Task Scheduler job (see OPERATIONS.md):
    schtasks /Create /TN "NewsAggregator Crawler Health Check" /SC DAILY /ST 05:30 ^
        /TR "<repo>\venv\Scripts\python.exe <repo>\scripts\run_scheduled_health_check.py" ^
        /RU "<user>"
    $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    Set-ScheduledTask -TaskName "NewsAggregator Crawler Health Check" -Settings $s

-StartWhenAvailable runs the job late on next boot/logon if 05:30 was missed
(machine off or asleep) instead of skipping that day outright; -WakeToRun covers
the asleep case specifically. Without these two settings a missed window produces
no alert, no exit code, no crawl_log row and no JSON report -- indistinguishable
from a healthy run (OPS-01, #9, reopened 2026-09-17).

-AllowStartIfOnBatteries and -DontStopIfGoingOnBatteries override Task Scheduler's
defaults (DisallowStartIfOnBatteries=True, StopIfGoingOnBatteries=True), which
neither of the two settings above touch. This machine is a laptop -- without these,
the 05:30 trigger fires but the AC-power condition fails and the run is silently
skipped (not "missed", so -StartWhenAvailable never queues a catch-up run), or a
run in progress is killed mid-way if unplugged (OPS-01, #9, reopened a second time
2026-09-17).

Exits with check_crawlers.py's own exit code, so Task Scheduler's own history
("Last Run Result") also reflects success/failure independent of the notification.

OPS-13 (#76): check_crawlers.py is run with --json --log-db, and the message is
its `summary` -- which leads with what changed since each outlet's previous
crawl_log row (NEW / CHANGED / RECOVERED) rather than re-listing the same 17
known-broken outlets every morning. A notification is sent when the exit code is
non-zero (unchanged semantics) OR when the delta has any movement, so a recovery
on an otherwise all-green day is visible without opening crawl_log. Whether a
no-change day should notify at all is the operator's call, not the code's:
HEALTH_ALERT_ON_NO_CHANGE (default true) in .env.

OPS-77 (ADR-040): the dense index alarms in one message naming every cause: the
oldest chunk_index_queue row older than INDEX_QUEUE_MAX_AGE_HOURS (default 26),
Qdrant health() not ok, `backup_qdrant.py --check` failing, or the latest
`index_upkeep` crawl_log row missing, not completed, unreadable or with drift.
With none of them, `dense=ok queue=<n> oldest=<h>h` is printed, logged and
carried next to the ADR-040 trigger line.

OPS-78: when the drive holding the repo has less free space than
HOST_MIN_FREE_GB (default 20), a message of its own says so. It is not a dense
cause and does not change the exit code.

OPS-79: each run writes logs/scheduled_health_check_<YYYY-MM-DD_HHMM>.log (SCHEDULE_LOG_DIR; the
newest SCHEDULE_LOG_KEEP are kept), because Task Scheduler drops stderr. It holds every line the
run logs, notify_telegram's included, and the text of each message before it is sent.
"""
import json
import logging
import os
import subprocess
import sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPTS_DIR)
sys.path.insert(0, SCRIPTS_DIR)
sys.path.insert(0, REPO_ROOT)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(REPO_ROOT, ".env"))
except Exception:
    pass

from newscrawler.tools import schedule_log

# The summary now carries emoji; under Task Scheduler (and any cp1252 console) the
# default stderr encoding would make logging it a UnicodeEncodeError traceback.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# OPS-13: set HEALTH_ALERT_ON_NO_CHANGE=false in .env to stay silent on a day whose
# per-outlet statuses all match the previous run (the exit code still reflects the
# unhealthy outlets; only the Telegram send is skipped). Default on: a red run that
# says "no change" is still a red run until the operator decides otherwise.
HEALTH_ALERT_ON_NO_CHANGE = os.getenv("HEALTH_ALERT_ON_NO_CHANGE", "true").strip().lower() not in ("0", "false", "no")

# OPS-01 (#9): even with -StartWhenAvailable/-WakeToRun, the job can still stop
# firing entirely (task deleted, credentials expired, machine off longer than any
# catch-up window) -- and in that case nothing produces an alert, an exit code, or
# a crawl_log row, so nothing else would ever notice. A gap this large since the
# last logged run is itself the alert -- a channel-independent second signal that
# doesn't depend on *this* run having fired on schedule, only on it eventually
# firing at all.
MISSED_RUN_GAP_HOURS = 36

# OPS-18 (#123): the weekly filter-drift audit rides on this daily job, on this
# weekday (0 = Monday; -1 disables it). It alerts on its own; its failure never
# changes this job's exit code, which is about the crawlers.
FILTER_AUDIT_WEEKDAY = int(os.getenv("FILTER_AUDIT_WEEKDAY", 0))
# OPS-37 (#210): the audit makes up to FILTER_AUDIT_MAX_CALLS LLM calls; a hung
# one must not hang the health-check job.
FILTER_AUDIT_TIMEOUT_S = int(os.getenv("FILTER_AUDIT_TIMEOUT_S", 1800))
INDEX_QUEUE_MAX_AGE_HOURS = float(os.getenv("INDEX_QUEUE_MAX_AGE_HOURS", "26"))


def _send(text):
    """Log the message, then send it: a send that hangs or fails still leaves the text in the run log."""
    logger.info("telegram: %s", text)
    from notify_telegram import send
    return send(text)


def filter_audit_due(today) -> bool:
    return FILTER_AUDIT_WEEKDAY >= 0 and today.weekday() == FILTER_AUDIT_WEEKDAY


def run_filter_audit() -> int:
    """Run the audit; a failed one (non-zero exit, or no exit within
    FILTER_AUDIT_TIMEOUT_S) is an ERROR and, since OPS-37 (#210), one Telegram
    alert through the outbox. The audit alerts on drift itself; this is the
    alert that it could not measure, which used to look like a quiet week."""
    try:
        result = subprocess.run([sys.executable, os.path.join(SCRIPTS_DIR, "audit_filter_drift.py")],
                                cwd=REPO_ROOT, capture_output=True, encoding="utf-8", errors="replace",
                                timeout=FILTER_AUDIT_TIMEOUT_S)
        returncode, output = result.returncode, (result.stdout or "") + (result.stderr or "")
    except subprocess.TimeoutExpired:
        returncode, output = -1, f"no exit within FILTER_AUDIT_TIMEOUT_S={FILTER_AUDIT_TIMEOUT_S}s"
    tail = " | ".join(output.strip().splitlines()[-5:])
    if returncode == 0:
        logger.info(f"filter drift audit exit 0: {tail}")
        return 0
    logger.error(f"filter drift audit exit {returncode}: {tail}")
    _send(f"🔎 Filter drift audit (OPS-18) FAILED, exit {returncode}: nothing was measured this week. "
          f"{tail[-600:]}")
    return returncode


def _hours_since_last_health_check():
    """Hours since the most recent task='health_check' crawl_log row, or None if
    the query fails (DB unreachable) or no such row exists yet. Must be read
    before this run's own check_crawlers.py --log-db call writes new rows, so it
    reflects the gap since the *previous* run. Never raises -- a monitoring check
    must not be able to crash the health check it's attached to."""
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(REPO_ROOT, ".env"))
        from sqlalchemy import text
        from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
        client = SQLAlchemyClient()
        with client.get_session() as session:
            gap = session.execute(text(
                "SELECT EXTRACT(EPOCH FROM (NOW() - MAX(finished_at))) / 3600 "
                "FROM crawl_log WHERE task = 'health_check'"
            )).scalar()
        return float(gap) if gap is not None else None
    except Exception as e:
        logger.warning(f"Could not check for missed health-check runs: {e}")
        return None


def _stale_backup_message():
    """OPS-23 (#164): a message when the newest verified pg_dump is missing or older
    than DB_BACKUP_MAX_AGE_HOURS, else None. The backup job cannot report its own
    failure to fire, so this job does it. Never raises."""
    try:
        import backup_db
        age = backup_db.newest_dump_age_hours()
        limit = backup_db.MAX_AGE_HOURS
    except Exception as e:
        logger.warning(f"Could not check the database backup's age: {e}")
        return None
    if age is None:
        return "no verified dump in backups/pg_dump -- run scripts/backup_db.py"
    if age > limit:
        return (f"the newest dump is {age:.1f}h old (limit {limit:.0f}h) -- the backup job may not be "
                f'firing. Check `schtasks /Query /TN "NewsAggregator DB Backup" /FO LIST /V`.')
    return None


def _orphaned_crawl_log_message():
    """OPS-39 (#232): a message when crawl_log has a row still 'started' past its
    job's time limit (a run that was killed or crashed; crawl_log_orphans), else
    None. Never raises: a monitoring check must not crash the health check."""
    try:
        from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
        from newscrawler.tools import crawl_log_orphans
        with SQLAlchemyClient().get_session() as session:
            rows = crawl_log_orphans.find_orphans(session)
    except Exception as e:
        logger.warning(f"Could not check crawl_log for orphaned rows: {e}")
        return None
    if not rows:
        return None
    return (f"{len(rows)} row(s) still 'started' past their job's time limit, so no run owns them: "
            f"{crawl_log_orphans.describe(rows)}. Close them with scripts/close_abandoned_crawl_log.py.")


def _low_disk_message():
    """OPS-78 (#641): a message when the repo's drive has less than HOST_MIN_FREE_GB free, else
    None. Never raises: a monitoring check must not crash the health check."""
    try:
        from newscrawler.tools import disk_space
        drive = disk_space.drive_of(REPO_ROOT)
        limit_gb = disk_space.min_free_gb(warn=logger.warning)
        free = disk_space.free_bytes(REPO_ROOT)
        limit = disk_space.limit_bytes(limit_gb)
    except Exception as e:
        logger.warning(f"Could not check free disk space: {e}")
        return None
    if free >= limit:
        return None
    return (f"drive {drive} has {disk_space.fmt_gb(free)} GB free, under the limit of "
            f"HOST_MIN_FREE_GB={limit_gb:g} GB. Free space before the next crawl or backup.")


def _adr040_trigger_line() -> str:
    """OPS-65: ADR-040 memory trigger line from the newest 07:00 crawl_memory row. Never raises."""
    from newscrawler.tools.memory_monitor import adr040_trigger_line, latest_crawl_peak_gb
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(REPO_ROOT, ".env"))
        from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
        with SQLAlchemyClient().get_session() as session:
            peak_gb = latest_crawl_peak_gb(session)
        return adr040_trigger_line(peak_gb)
    except Exception as e:  # noqa: BLE001 -- monitoring check must not crash health check
        logger.warning(f"Could not read ADR-040 memory trigger: {e}")
        return adr040_trigger_line(None)


def _dense_status():
    """OPS-77: (causes, dense line) for the Qdrant index. Never raises: a failure is a cause."""
    try:
        import backup_qdrant
        from newscrawler.tools import index_upkeep
        return index_upkeep.dense_status(
            lambda: backup_qdrant.check(backup_qdrant.DEFAULT_COLLECTIONS, backup_qdrant.BACKUP_DIR,
                                        backup_qdrant.MAX_AGE_HOURS),
            INDEX_QUEUE_MAX_AGE_HOURS)
    except Exception as e:
        return [f"the dense index check itself failed: {type(e).__name__}: {e}"], ""


def main() -> int:
    _, handler = schedule_log.open_job_log("scheduled_health_check", logger)
    try:
        return _main()
    except Exception:
        logger.exception("scheduled health check crashed")  # the run log gets the traceback; stderr is dropped
        raise
    finally:
        schedule_log.close_job_log(handler)


def _main() -> int:
    gap_hours = _hours_since_last_health_check()
    if gap_hours is not None and gap_hours > MISSED_RUN_GAP_HOURS:
        _send(
            f"⏰ NewsAggregator health check gap: the last recorded run was "
            f"{gap_hours:.1f}h ago (expected ~daily) -- the scheduled job may not "
            f'be firing. Check `schtasks /Query /TN "NewsAggregator Crawler '
            f'Health Check" /FO LIST /V`.'
        )
        logger.warning(f"Missed-run gap detected: {gap_hours:.1f}h since last health_check row")

    stale_backup = _stale_backup_message()
    if stale_backup:
        _send(f"💾 NewsAggregator DB backup: {stale_backup}")
        logger.warning(stale_backup)

    orphaned = _orphaned_crawl_log_message()
    if orphaned:
        _send(f"📋 NewsAggregator crawl_log: {orphaned}")
        logger.warning(orphaned)

    low_disk = _low_disk_message()
    if low_disk:
        _send(f"💽 NewsAggregator disk: {low_disk}")
        logger.warning(low_disk)

    trigger_line = _adr040_trigger_line()
    print(trigger_line)
    logger.info(trigger_line)

    dense_causes, dense_line = _dense_status()
    if dense_causes:
        _send("🧭 NewsAggregator dense index (ADR-040):\n- " + "\n- ".join(dense_causes))
        logger.warning("dense index: %s", "; ".join(dense_causes))
    else:
        print(dense_line)
        logger.info(dense_line)

    python = sys.executable
    check_script = os.path.join(REPO_ROOT, "scripts", "check_crawlers.py")

    # --json rather than --quiet so the delta block is machine-readable here; the
    # summary text inside it is what --quiet would have printed. Decode as UTF-8
    # explicitly: the summary carries emoji and Windows' locale default (cp1252)
    # would mangle them or raise.
    result = subprocess.run(
        [python, check_script, "--json", "--log-db"],
        cwd=REPO_ROOT,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    output = (result.stdout or "").strip()
    report = _parse_report(output)
    summary = report.get("summary") if report else output
    logger.info(summary or "(no output)")
    if result.stderr:
        logger.warning(result.stderr.strip())

    decision = decide_notification(result.returncode, report, HEALTH_ALERT_ON_NO_CHANGE)
    if decision["send"]:
        body = summary or "check_crawlers.py reported unhealthy source(s) but produced no output."
        _send(f"{decision['headline']}\n\n{body}\n{trigger_line}" + (f"\n{dense_line}" if dense_line else ""))
    else:
        logger.info(f"No notification sent: {decision['reason']}")

    from datetime import date
    if filter_audit_due(date.today()):
        run_filter_audit()

    return result.returncode


def _parse_report(stdout: str):
    """The --json payload as a dict, or None if stdout isn't that (a crash trace,
    an empty run) -- in which case the raw text is what gets sent, as before."""
    try:
        report = json.loads(stdout)
        return report if isinstance(report, dict) else None
    except ValueError:
        return None


def decide_notification(returncode: int, report, alert_on_no_change: bool) -> dict:
    """Pure: whether to send, with which headline, and why not.

    Sends when the check exited non-zero (an UNHEALTHY outlet, unchanged OPS-01
    semantics) or when the OPS-13 delta shows movement -- so an all-green run that
    just recovered an outlet still tells the operator. Stays silent only on a
    no-change red day when the operator has set HEALTH_ALERT_ON_NO_CHANGE=false, or
    on an all-green, all-unchanged day (nothing to say)."""
    delta = (report or {}).get("delta") or {}
    moved = any(delta.get(k) for k in ("new", "changed", "recovered", "baseline"))
    no_change = bool(delta.get("no_change"))

    if returncode != 0:
        if no_change and not alert_on_no_change:
            return {"send": False, "headline": "",
                    "reason": "unhealthy outlets unchanged since the previous run and HEALTH_ALERT_ON_NO_CHANGE=false"}
        return {"send": True, "headline": "⚠️ NewsAggregator crawler health check found a problem:", "reason": ""}
    if moved:
        return {"send": True, "headline": "✅ NewsAggregator crawler health check: all sources healthy (with changes):", "reason": ""}
    return {"send": False, "headline": "", "reason": "all sources healthy, nothing changed"}


if __name__ == "__main__":
    sys.exit(main())
