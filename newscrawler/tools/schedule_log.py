"""OPS-79 (#642): the run log of a scheduled job. Task Scheduler drops stderr, so without a file
there is no record of what a run logged or sent.

One <prefix>_<YYYY-MM-DD_HHMM>.log per run (local time) under SCHEDULE_LOG_DIR, the newest
SCHEDULE_LOG_KEEP kept per prefix. Both are read when the job runs, not when this is imported.
"""
import glob
import logging
import os
from datetime import datetime
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"
DEFAULT_KEEP = 28

logger = logging.getLogger(__name__)


def log_dir() -> Path:
    """SCHEDULE_LOG_DIR, else the repo's logs/. A blank value is unset."""
    raw = (os.getenv("SCHEDULE_LOG_DIR") or "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parents[2] / "logs"


_default_dir = log_dir  # open_job_log's log_dir argument shadows the function


def log_keep() -> int:
    """SCHEDULE_LOG_KEEP, else 28. A bad value must not stop an alarm job."""
    raw = os.getenv("SCHEDULE_LOG_KEEP", str(DEFAULT_KEEP))
    try:
        return int(raw)
    except ValueError:
        logger.warning("SCHEDULE_LOG_KEEP=%r is not a whole number; using %d", raw, DEFAULT_KEEP)
        return DEFAULT_KEEP


def open_job_log(prefix, warn_logger, now=None, log_dir=None, keep=None):
    """Attach a file handler for this run to the root logger, so every logger's lines reach it
    (notify_telegram's included), and prune this prefix's old logs (keep <= 0 keeps all).
    Returns (path, handler); (None, None) when the log cannot be opened: the run goes on with
    stderr only and says so."""
    directory = os.fspath(log_dir or _default_dir())
    path = os.path.join(directory, "%s_%s.log" % (prefix, (now or datetime.now()).strftime("%Y-%m-%d_%H%M")))
    try:
        os.makedirs(directory, exist_ok=True)
        handler = logging.FileHandler(path, mode="a", encoding="utf-8")
    except OSError as e:
        warn_logger.warning("run log %s could not be opened (%s); logging to stderr only", path, e)
        return None, None
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logging.getLogger().addHandler(handler)
    keep = log_keep() if keep is None else keep
    logs = sorted(glob.glob(os.path.join(glob.escape(directory), "%s_*.log" % prefix)))
    for old in (logs[:-keep] if keep > 0 else []):
        if os.path.abspath(old) != os.path.abspath(path):
            try:
                os.remove(old)
            except OSError:
                pass
    warn_logger.info("run log: %s", path)
    return path, handler


def close_job_log(handler) -> None:
    """Detach and close open_job_log's handler; None is fine."""
    if handler is not None:
        logging.getLogger().removeHandler(handler)
        try:
            handler.close()
        except OSError:
            pass  # a full disk can fail the last flush; the job's exit code stands
