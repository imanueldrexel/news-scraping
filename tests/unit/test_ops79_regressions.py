"""OPS-79 (#642): the Interrogate findings F1-F6 on the first fix.

F1 a full disk hidden by the marker's case or by the 200/300 character cut; F2 a crash that escapes a job
is missing from its run log; F3 a blank SCHEDULE_LOG_DIR; F4 a log that cannot be closed; F5 the crawl's
alert missing from its log; F6 a huge DB_BACKUP_TIMEOUT_S.
"""
import logging
from unittest.mock import MagicMock

import pytest

from newscrawler.tools import source_worker as sw

from . import test_ops79_acceptance as acc
from .test_ops79_acceptance import logdir  # noqa: F401  -- fixture
from .test_run_scheduled_crawl import harness  # noqa: F401  -- the crawl's fixture

rc = acc.rc

# The marker comes after character 200 of each of these.
FAISS_ENOSPC = ("Error in __cdecl faiss::FileIOWriter::FileIOWriter(const char *) at "
                "D:\\a\\faiss-wheels\\faiss-wheels\\faiss\\faiss\\impl\\io.cpp:98: Error: 'f' failed: could not open "
                "C:\\Users\\crawler\\news\\NEWS_L2\\generation-000123\\index.faiss.tmp for writing: "
                "No space left on device")
PG_DISKFULL = ("(sqlalchemy.exc.OperationalError) " + "while writing the batch of chunks; " * 7
               + "raised as psycopg2.errors.DiskFull")
LONG = {"faiss": FAISS_ENOSPC, "postgres": PG_DISKFULL}


def _alert(detail):
    return rc.alert_causes({"sitemap": {"KOMPAS": ("failed", detail)}}, None)


def _worker_replies(monkeypatch, factory, jobs=()):
    """The child's loop in this process, over a fake pipe; returns what it sent."""
    monkeypatch.setattr(sw, "_watch_parent", lambda: None)  # it exits a process that has no parent
    monkeypatch.setattr(sw, "_configure_child_output", lambda path: None)
    conn = MagicMock()
    conn.recv.side_effect = [*jobs, None]
    sw._worker_loop(conn, factory)
    return [call.args[0] for call in conn.send.call_args_list]


def _raising(message, error=RuntimeError):
    return MagicMock(side_effect=error(message))


# ---------------------------------------------------------------- F1


@pytest.mark.parametrize("detail", ["OSError: [errno 28] write failed", "RuntimeError: no space left on device"])
def test_f1_a_lowercase_marker_is_a_full_disk(detail):
    assert _alert(detail) == ["disk full: KOMPAS"]


@pytest.mark.parametrize("message", list(LONG.values()), ids=list(LONG))
def test_f1_a_source_failure_keeps_a_marker_past_the_cut(monkeypatch, message):
    api = MagicMock()
    api.crawl_website.side_effect = RuntimeError(message)

    replies = _worker_replies(monkeypatch, lambda: api, [("KOMPAS", "sitemap", None)])

    status, detail = replies[-1]
    assert status == "failed" and detail.startswith("RuntimeError: " + message[:200])
    assert _alert(detail) == ["disk full: KOMPAS"]


def test_f1_a_build_failure_keeps_a_marker_past_the_cut(monkeypatch):
    message = "x" * 320 + " [Errno 28] No space left on device"

    replies = _worker_replies(monkeypatch, _raising(message, OSError))

    status, detail = replies[-1]
    assert status == "init_failed"
    assert _alert(detail) == ["disk full: KOMPAS"]


@pytest.mark.parametrize("message", list(LONG.values()), ids=list(LONG))
def test_f1_run_one_keeps_a_marker_past_the_cut(message):
    worker = MagicMock()
    worker.run.side_effect = RuntimeError(message)

    status, detail = rc.run_one(worker, "KOMPAS", "sitemap")

    assert status == "failed"
    assert _alert(detail) == ["disk full: KOMPAS"]


@pytest.mark.parametrize("message", ["boom", "[Errno 28] No space left on device", "y" * 500])
def test_f1_guard_other_details_are_cut_as_before(message):
    """A guard: it holds before the fix too."""
    worker = MagicMock()
    worker.run.side_effect = RuntimeError(message)

    assert rc.run_one(worker, "KOMPAS", "sitemap") == ("failed", "RuntimeError: " + message[:200])


# ---------------------------------------------------------------- F2


def test_f2_health_check_crash_is_in_the_run_log(monkeypatch, logdir):
    hc = acc._health(monkeypatch)
    monkeypatch.setattr(hc, "_dense_status", _raising("step blew up"))

    with pytest.raises(RuntimeError, match="step blew up"):
        hc.main()

    text = acc._only_log(logdir, acc.HEALTH)
    assert "scheduled health check crashed" in text
    assert "Traceback (most recent call last)" in text and "RuntimeError: step blew up" in text


def test_f2_upkeep_crash_is_in_the_run_log(monkeypatch, logdir):
    job, _, _ = acc.ops77._upkeep(monkeypatch)
    monkeypatch.setattr(job, "wait_for_lock", _raising("lock probe blew up"))

    with pytest.raises(RuntimeError, match="lock probe blew up"):
        job.main(["--wait-for-crawl", "1"])

    text = acc._only_log(logdir, acc.UPKEEP)
    assert "scheduled index upkeep crashed" in text
    assert "Traceback (most recent call last)" in text and "RuntimeError: lock probe blew up" in text


# ---------------------------------------------------------------- F3, F4


def test_f3_a_blank_log_dir_is_the_repos_logs(monkeypatch):
    monkeypatch.setenv("SCHEDULE_LOG_DIR", "   ")

    assert acc._schedule_log().log_dir() == acc.ROOT / "logs"


@pytest.mark.parametrize("name", acc.JOBS)
def test_f4_a_log_that_cannot_be_closed_keeps_the_exit_code(monkeypatch, tmp_path, logdir, name):
    acc._notifier(monkeypatch, tmp_path)

    class FullDisk(logging.FileHandler):
        def close(self):
            super().close()
            raise OSError(28, "No space left on device")

    monkeypatch.setattr(acc._schedule_log().logging, "FileHandler", FullDisk)

    assert acc._run_job(monkeypatch, name)[0] == 0
    assert acc._handlers_under(logdir) == []


# ---------------------------------------------------------------- F5


def test_f5_the_alert_is_logged_before_it_is_sent(monkeypatch, harness, caplog):
    acc._drain_returns(monkeypatch, "Qdrant reconcile failed (7 queued): boom")
    logged_at_send = []

    def notify(text):
        logged_at_send.append((text, [r.getMessage() for r in caplog.records]))

    monkeypatch.setattr(rc, "_notify", notify)

    harness(argv=acc.ALL)

    text, logged = logged_at_send[-1]
    assert text == "Qdrant down: 7 queued"
    assert "ALERT: Qdrant down: 7 queued" in logged


# ---------------------------------------------------------------- F6


@pytest.mark.parametrize("raw", ["5000000", "1e300", "86401"])
def test_f6_a_huge_timeout_warns_and_counts_as_the_default(monkeypatch, caplog, raw):
    bk = acc._load_backup(monkeypatch, raw)

    assert bk.DB_BACKUP_TIMEOUT_S == 1500.0
    assert any(r.levelno == logging.WARNING and "DB_BACKUP_TIMEOUT_S" in r.getMessage() for r in caplog.records)


def test_f6_guard_a_day_is_still_accepted(monkeypatch):
    """A guard: it holds before the fix too."""
    assert acc._load_backup(monkeypatch, "86400").DB_BACKUP_TIMEOUT_S == 86400.0
