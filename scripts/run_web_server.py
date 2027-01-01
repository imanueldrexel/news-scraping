#!/usr/bin/env python3
r"""
OPS-61 (#530): auto-start launcher for the RAG Search Web UI (`newscrawler/web/app.py`).

Waits for PostgreSQL to answer `SELECT 1` (cold-boot guard while Docker Desktop starts),
writes rotating logs to `<WEB_LOG_DIR>/web_server.log` (SYS-361: a new file each day, deleted after 30 days), and launches single-worker
`uvicorn` bound to `127.0.0.1:8000` with `RAG_WARM_AT_STARTUP=1`.

    venv\Scripts\python.exe scripts\run_web_server.py

Exit codes:
  0  uvicorn exited cleanly
  1  Postgres stayed unreachable past WEB_DB_WAIT_TIMEOUT_S (or uvicorn exited 1)
  N  uvicorn's own non-zero exit code

Windows Task Scheduler registration (on logon; see OPERATIONS.md):
    $a = New-ScheduledTaskAction -Execute "<repo>\venv\Scripts\python.exe" `
            -Argument "<repo>\scripts\run_web_server.py" -WorkingDirectory "<repo>"
    $t = New-ScheduledTaskTrigger -AtLogOn
    $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -MultipleInstances IgnoreNew -RestartCount 3 `
            -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Seconds 0)
    Register-ScheduledTask -TaskName "NewsAggregator Web Server" -Action $a -Trigger $t -Settings $s
"""
import logging
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from typing import Optional, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(REPO_ROOT, ".env"))

from newscrawler.tools.aged_log import AgedRotatingFileHandler  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"
DEFAULT_LOG_DIR = os.path.join(REPO_ROOT, "logs")
LOG_FILENAME = "web_server.log"
LOG_MAX_BYTES = 5 * 1024 * 1024
LOG_BACKUP_COUNT = 200                   # a disk guard only; age is what deletes
LOG_RETENTION_DAYS = 30
LOG_MAINTENANCE_INTERVAL_S = 3600.0

DEFAULT_DB_WAIT_TIMEOUT_S = 120.0
DB_POLL_INTERVAL_S = 2.0
DB_PROBE_TIMEOUT_S = 5.0

HOST = "127.0.0.1"
PORT = 8000
APP_TARGET = "newscrawler.web.app:app"

logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
logger = logging.getLogger("run_web_server")
logger.setLevel(logging.INFO)


def configure_logging(log_dir: Optional[str] = None, clock=None) -> AgedRotatingFileHandler:
    """Ensure the log directory exists and attach the daily, age-deleting handler for web_server.log."""
    target_dir = log_dir if log_dir is not None else os.getenv("WEB_LOG_DIR", DEFAULT_LOG_DIR)
    os.makedirs(target_dir, exist_ok=True)
    log_path = os.path.join(target_dir, LOG_FILENAME)
    handler = AgedRotatingFileHandler(
        log_path,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        retention_days=LOG_RETENTION_DAYS,
        clock=clock or datetime.now,
    )
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logger.addHandler(handler)
    return handler


def keep_log_young(handler: AgedRotatingFileHandler, stop: threading.Event) -> None:
    """Delete old log files at start and then every LOG_MAINTENANCE_INTERVAL_S, with or without traffic."""
    while True:
        try:
            for problem in handler.maintain():
                logger.error("log retention: %s", problem)
        except Exception as e:  # noqa: BLE001 -- reported; the next pass tries again
            logger.error("log retention failed: %s: %s", type(e).__name__, e)
        if stop.wait(LOG_MAINTENANCE_INTERVAL_S):
            return


def _select_one(result: dict, timeout_s: float) -> None:
    try:
        import psycopg2

        conn = psycopg2.connect(
            host=os.getenv("POSTGRES_DB_HOST", "localhost"),
            port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
            user=os.getenv("POSTGRES_DB_USER", "postgres"),
            password=os.getenv("POSTGRES_DB_PASS", "postgres"),
            dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
            connect_timeout=max(1, int(timeout_s)),
            options="-c statement_timeout=%d" % max(1000, int(timeout_s * 1000)),
        )
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                result["ok"] = cur.fetchone() == (1,)
        finally:
            conn.close()
    except Exception as e:  # noqa: BLE001 -- readiness probe reports failure, never raises
        result["error"] = f"{type(e).__name__}: {str(e).strip()[:200]}"


def probe_postgres(timeout_s: float = DB_PROBE_TIMEOUT_S) -> Tuple[bool, Optional[str]]:
    """Run `SELECT 1` with a hard client-side deadline so a stalled engine cannot hang startup."""
    result = {}
    worker = threading.Thread(target=_select_one, args=(result, timeout_s), daemon=True)
    worker.start()
    worker.join(timeout_s)
    if worker.is_alive():
        return False, f"no answer to SELECT 1 within {timeout_s:.1f}s"
    if result.get("ok"):
        return True, None
    return False, result.get("error") or "SELECT 1 returned no row"


def wait_for_postgres(
    timeout_s: Optional[float] = None,
    poll_interval_s: float = DB_POLL_INTERVAL_S,
    probe_fn=None,
    sleep_fn=None,
    monotonic_fn=None,
) -> bool:
    """Poll Postgres until it answers SELECT 1 or `timeout_s` elapses."""
    if timeout_s is None:
        timeout_s = float(os.getenv("WEB_DB_WAIT_TIMEOUT_S", str(DEFAULT_DB_WAIT_TIMEOUT_S)))
    probe = probe_fn or probe_postgres
    sleep = sleep_fn or time.sleep
    monotonic = monotonic_fn or time.monotonic

    start = monotonic()
    deadline = start + timeout_s
    attempt = 0
    last_reason = None

    while True:
        attempt += 1
        remaining = max(0.0, deadline - monotonic())
        probe_budget = min(DB_PROBE_TIMEOUT_S, remaining) if remaining > 0 else DB_PROBE_TIMEOUT_S
        ok, reason = probe(timeout_s=probe_budget)
        if ok:
            logger.info("Postgres ready after %d attempt(s) (%.1fs)", attempt, monotonic() - start)
            return True
        last_reason = reason
        remaining = deadline - monotonic()
        if remaining <= 0:
            logger.error(
                "Timed out waiting for Postgres after %.1fs (%d attempt(s)): %s",
                timeout_s,
                attempt,
                last_reason,
            )
            return False
        delay = min(poll_interval_s, remaining)
        logger.info("Postgres not ready (attempt %d): %s; retrying in %.1fs", attempt, last_reason, delay)
        sleep(delay)


def build_uvicorn_cmd() -> list:
    """Single-worker uvicorn bound to loopback (ADR-005: sessions live in process memory)."""
    return [
        sys.executable,
        "-m",
        "uvicorn",
        APP_TARGET,
        "--no-access-log",       # SYS-361: it writes the address and the query string; the app logs its own line
        "--ws",                  # SYS-361: no route uses websockets, and the handshake line writes both too
        "none",
        "--host",
        HOST,
        "--port",
        str(PORT),
    ]


def main(argv=None) -> int:
    del argv
    handler = configure_logging()
    stop = threading.Event()
    threading.Thread(target=keep_log_young, args=(handler, stop), name="log-retention", daemon=True).start()
    try:
        if not wait_for_postgres():
            return 1
        cmd = build_uvicorn_cmd()
        env = os.environ.copy()
        env["RAG_WARM_AT_STARTUP"] = "1"
        env.setdefault("PYTHONUNBUFFERED", "1")
        logger.info("Starting web server: %s", " ".join(cmd))
        proc = subprocess.Popen(
            cmd,
            cwd=REPO_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            if proc.stdout is not None:
                for line in proc.stdout:
                    line = line.rstrip("\r\n")
                    if line:
                        logger.info("[uvicorn] %s", line)
            rc = proc.wait()
        except KeyboardInterrupt:
            logger.info("Interrupted; stopping uvicorn")
            proc.terminate()
            rc = proc.wait()
        logger.info("Web server exited with code %d", rc)
        return rc
    finally:
        stop.set()
        logger.removeHandler(handler)
        handler.close()


if __name__ == "__main__":
    sys.exit(main())
