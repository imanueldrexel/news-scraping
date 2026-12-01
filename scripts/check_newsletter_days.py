#!/usr/bin/env python3
r"""
OPS-38 (#212): is the scheduled newsletter producing a digest every day?

Checks the job and the last N consecutive digest days (default 3, ending at the
newest `newsletter_digests` row), one line per check, exit 1 on any FAIL:

- the Task Scheduler job "NewsAggregator Newsletter" exists and is enabled;
- OPERATIONS.md documents it ("Scheduled newsletter (OPS-38)");
- the newest digest is no older than two days (the job is still running);
- per day D: a `newsletter_digests` row with articles and its file on disk; a
  `completed` `crawl_log` row (`task='newsletter'`) started on D+1 WIB; a run log
  with "SUMMARY: D:" and no failed Telegram send (the summary line arrived); and
  no headline-only fallback from the provider: `_summaries.stopped` is empty and
  the log has no "quota exhausted" / "Summarization failed" line. The
  summarizer's calls that day are printed against its daily cap (Gemini's
  GEMINI_DAILY_CALL_LIMIT; DeepSeek has none).

Reads only: Postgres, logs/, digests/, `schtasks /Query`.

    venv\Scripts\python.exe scripts/check_newsletter_days.py
    venv\Scripts\python.exe scripts/check_newsletter_days.py --days 5
"""
import argparse
import glob
import os
import subprocess
import sys
from datetime import date, datetime, timedelta

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
from dotenv import load_dotenv

load_dotenv(os.path.join(REPO_ROOT, ".env"))

TASK_NAME = "NewsAggregator Newsletter"
LOG_DIR = os.getenv("SCHEDULE_LOG_DIR", os.path.join(REPO_ROOT, "logs"))
WIB = timedelta(hours=7)          # crawl_log.started_at is stored in UTC
SEND_FAILURES = ("Failed to send Telegram notification", "Telegram notification failed",
                 "Telegram notifier unavailable")
FALLBACKS = ("Summarizer quota exhausted", "Summarization failed")


def check_job():
    try:
        out = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST", "/V"],
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return False, "schtasks unavailable: %s" % e
    if out.returncode != 0:
        return False, "task %r not registered (%s)" % (TASK_NAME, out.stderr.strip())
    fields = {}
    for line in out.stdout.splitlines():
        key, _, value = line.partition(":")
        fields.setdefault(key.strip(), value.strip())
    state = fields.get("Scheduled Task State", "?")
    detail = "state %s, next run %s, last result %s" % (state, fields.get("Next Run Time", "?"),
                                                         fields.get("Last Result", "?"))
    return state == "Enabled", detail


def check_doc():
    with open(os.path.join(REPO_ROOT, "OPERATIONS.md"), encoding="utf-8") as f:
        ok = "### Scheduled newsletter (OPS-38)" in f.read()
    return ok, "OPERATIONS.md section 'Scheduled newsletter (OPS-38)' %s" % ("present" if ok else "missing")


def run_log_for(day):
    """The newest scheduled run log whose SUMMARY line is for `day`, and its text."""
    marker = "SUMMARY: %s:" % day.isoformat()
    for path in sorted(glob.glob(os.path.join(LOG_DIR, "scheduled_newsletter_*.log")), reverse=True):
        with open(path, encoding="utf-8", errors="replace") as f:
            body = f.read()
        if marker in body:
            return path, body
    return None, ""


def check_day(session, day):
    from sqlalchemy import text
    from newscrawler.core.constants import GEMINI_DAILY_CALL_LIMIT

    results = []
    row = session.execute(text(
        "SELECT file_path, article_count, categories FROM newsletter_digests WHERE digest_date = :d"),
        {"d": day}).fetchone()
    if row is None:
        return [(False, "no newsletter_digests row")]
    on_disk = bool(row.file_path) and os.path.exists(os.path.join(REPO_ROOT, row.file_path))
    results.append((bool(row.article_count) and on_disk,
                    "digest row: %s articles, %s %s" % (row.article_count, row.file_path,
                                                        "on disk" if on_disk else "MISSING on disk")))

    start = datetime.combine(day + timedelta(days=1), datetime.min.time()) - WIB
    log = session.execute(text(
        "SELECT log_id, status, started_at FROM crawl_log WHERE task = 'newsletter' "
        "AND started_at >= :a AND started_at < :b ORDER BY started_at DESC"),
        {"a": start, "b": start + timedelta(days=1)}).fetchall()
    done = [r for r in log if r.status == "completed"]
    results.append((bool(done), "crawl_log: %s" % (
        ", ".join("#%s %s %s UTC" % (r.log_id, r.status, r.started_at.strftime("%Y-%m-%d %H:%M")) for r in log)
        or "no newsletter row started on %s WIB" % (day + timedelta(days=1)))))

    path, body = run_log_for(day)
    failed_sends = [s for s in SEND_FAILURES if s in body]
    results.append((path is not None and not failed_sends,
                    "summary line: %s" % ("no run log with 'SUMMARY: %s:'" % day if path is None else
                                          "%s%s" % (os.path.basename(path),
                                                    ", send failed: %s" % failed_sends if failed_sends
                                                    else ", sent (no send failure logged)"))))

    categories = row.categories if isinstance(row.categories, dict) else {}
    summaries = categories.get("_summaries") or {}
    provider = summaries.get("provider") or "?"
    stopped = summaries.get("stopped")
    fallbacks = [s for s in FALLBACKS if s in body]
    calls = session.execute(text(
        "SELECT COALESCE(SUM(call_count), 0) FROM api_usage_log WHERE log_date = :d AND api_name = :m"),
        {"d": day + timedelta(days=1), "m": provider}).scalar()
    cap = GEMINI_DAILY_CALL_LIMIT if provider.startswith("gemini") else None
    within = cap is None or calls <= cap
    results.append((not stopped and not fallbacks and within,
                    "summarizer %s: %s/%s summarized, stopped=%s, %s calls on %s (cap %s)%s" % (
                        provider, summaries.get("summarized", "?"), summaries.get("total", "?"), stopped,
                        calls, day + timedelta(days=1), cap if cap is not None else "none",
                        ", fallback lines: %s" % fallbacks if fallbacks else "")))
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=3, help="consecutive digest days to check (default 3)")
    args = ap.parse_args(argv)

    from sqlalchemy import text
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    ok_all = True

    def report(ok, label, detail):
        nonlocal ok_all
        ok_all = ok_all and ok
        print("%-4s %-12s %s" % ("OK" if ok else "FAIL", label, detail))

    job_ok, job_detail = check_job()
    report(job_ok, "job", job_detail)
    doc_ok, doc_detail = check_doc()
    report(doc_ok, "runbook", doc_detail)

    with SQLAlchemyClient().get_session() as session:
        newest = session.execute(text("SELECT MAX(digest_date) FROM newsletter_digests")).scalar()
        if newest is None:
            report(False, "newest", "no newsletter_digests rows")
            return 1
        fresh = newest >= date.today() - timedelta(days=2)
        report(fresh, "newest", "newest digest %s (today %s)" % (newest, date.today()))
        for k in range(args.days - 1, -1, -1):
            day = newest - timedelta(days=k)
            for ok, detail in check_day(session, day):
                report(ok, str(day), detail)

    print("RESULT: %s -- %d consecutive digest days ending %s" % ("PASS" if ok_all else "FAIL", args.days, newest))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
