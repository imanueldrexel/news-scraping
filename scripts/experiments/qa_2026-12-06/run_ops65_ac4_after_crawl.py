#!/usr/bin/env python3
"""QA OPS-65 (#595) AC4: run time_first_query_after_crawl.py right after the 07:00 crawl.

    venv\\Scripts\\python.exe scripts/experiments/qa_2026-12-06/run_ops65_ac4_after_crawl.py

QA-owned one-off (rule 11). Registered as the one-off task "NewsAggregator QA OPS-65 AC4"
for 2026-12-07 06:55 WIB. It:
  1. waits for the scheduled crawl to take `.scheduled_crawl.lock` (until --start-deadline);
  2. waits for the lock to clear (the crawl process has ended);
  3. records the AC4 Given: the web process existed before the crawl started, and the
     run's `crawl_memory` row (read-only SELECT on crawl_log);
  4. runs scripts/experiments/time_first_query_after_crawl.py once (localhost only, $0 LLM).
Everything goes to logs/qa_ops65_ac4_<date>.log. Exit code is the timing script's, or
3 when the crawl never started, 4 when it never ended.
"""
import argparse
import datetime as dt
import os
import subprocess
import sys
import time
from urllib.parse import quote_plus

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(REPO_ROOT, ".env"))

import psutil  # noqa: E402

from newscrawler.tools import run_lock  # noqa: E402
from newscrawler.tools.memory_monitor import web_process_stats  # noqa: E402

TIMING_SCRIPT = os.path.join(REPO_ROOT, "scripts", "experiments", "time_first_query_after_crawl.py")


class Tee:
    def __init__(self, path):
        self.f = open(path, "a", encoding="utf-8")

    def __call__(self, msg):
        line = f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}"
        print(line, flush=True)
        self.f.write(line + "\n")
        self.f.flush()


def _web_procs():
    out = []
    for pid in web_process_stats()["pids"]:
        try:
            out.append((pid, dt.datetime.fromtimestamp(psutil.Process(pid).create_time())))
        except psutil.Error:
            pass
    return out


def _crawl_memory_row(since_utc):
    from sqlalchemy import create_engine, text

    url = "postgresql://{u}:{p}@{h}:{port}/{db}".format(
        u=os.environ.get("POSTGRES_DB_USER", "postgres"), p=quote_plus(os.environ.get("POSTGRES_DB_PASS", "")),
        h=os.environ.get("POSTGRES_DB_HOST", "localhost"), port=os.environ.get("POSTGRES_DB_PORT", "5431"),
        db=os.environ.get("POSTGRES_DB_NAME", "newsaggregator"))
    eng = create_engine(url)
    try:
        with eng.connect() as c:
            return c.execute(text(
                "SELECT log_id, started_at, finished_at, article_count, error_msg FROM crawl_log "
                "WHERE task = 'crawl_memory' AND started_at >= :since ORDER BY log_id DESC LIMIT 1"),
                {"since": since_utc}).fetchone()
    finally:
        eng.dispose()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start-deadline", default="08:00", help="HH:MM local; give up if no crawl lock by then")
    ap.add_argument("--max-wait-h", type=float, default=8.0, help="give up if the lock is still held after this")
    ap.add_argument("--poll-s", type=float, default=15.0)
    args = ap.parse_args(argv)

    today = dt.date.today()
    log = Tee(os.path.join(REPO_ROOT, "logs", f"qa_ops65_ac4_{today.isoformat()}.log"))
    log(f"QA OPS-65 AC4 runner start; pid={os.getpid()}")
    web_at_start = _web_procs()
    log(f"web processes at start: {[(p, t.isoformat(timespec='seconds')) for p, t in web_at_start] or 'NONE'}")

    hh, mm = map(int, args.start_deadline.split(":"))
    deadline = dt.datetime.combine(today, dt.time(hh, mm))
    info = run_lock.holder()
    while info is None:
        if dt.datetime.now() > deadline:
            log(f"UNVERIFIED: no scheduled crawl took the lock by {args.start_deadline}; AC4 not run")
            return 3
        time.sleep(args.poll_s)
        info = run_lock.holder()
    crawl_started = info.get("started_at")
    log(f"crawl lock held: pid={info.get('pid')} started_at={crawl_started}")

    give_up = time.monotonic() + args.max_wait_h * 3600
    while run_lock.holder() is not None:
        if time.monotonic() > give_up:
            log(f"UNVERIFIED: crawl lock still held after {args.max_wait_h} h; AC4 not run")
            return 4
        time.sleep(args.poll_s)
    log("crawl lock cleared (crawl process ended)")

    web_now = _web_procs()
    log(f"web processes now: {[(p, t.isoformat(timespec='seconds')) for p, t in web_now] or 'NONE'}")
    try:
        crawl_start_dt = dt.datetime.fromisoformat(crawl_started).astimezone().replace(tzinfo=None)
    except (TypeError, ValueError):
        crawl_start_dt = None
    if crawl_start_dt and web_now:
        before = all(t < crawl_start_dt for _, t in web_now)
        log(f"GIVEN web process started before crawl ({crawl_start_dt.isoformat(timespec='seconds')}): "
            f"{'YES' if before else 'NO -- a restart after the crawl measures a cold start'}")
    if {p for p, _ in web_now} != {p for p, _ in web_at_start}:
        log("NOTE: web pid set changed while waiting (restart during the crawl)")

    try:
        since = dt.datetime.combine(today, dt.time(0, 0)) - dt.timedelta(hours=7)  # 00:00 WIB in UTC
        row = _crawl_memory_row(since)
        log(f"crawl_memory row: {tuple(row) if row else 'NONE'}")
    except Exception as e:  # evidence only; never blocks the timing run
        log(f"crawl_memory row: query failed: {e!r}")

    log(f"running {os.path.relpath(TIMING_SCRIPT, REPO_ROOT)}")
    r = subprocess.run([sys.executable, TIMING_SCRIPT], cwd=REPO_ROOT, capture_output=True, text=True)
    for line in (r.stdout + r.stderr).splitlines():
        log(f"| {line}")
    log(f"time_first_query_after_crawl.py exit {r.returncode}")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
