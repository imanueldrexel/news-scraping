"""OPS-79 (#642): a hung pg_dump, a silent 05:30/01:30 job and a full disk in the crawl all reach the operator.

AC1: every docker call in backup_db.py has a finite timeout. AC2: the health check and the index upkeep
write their own run logs under SCHEDULE_LOG_DIR. AC3: the crawl sends one more message naming Qdrant down
and disk full. Docker, the database, Qdrant and Telegram's HTTP call are replaced; nothing here touches
backups/pg_dump or logs/.
"""
import functools
import importlib
import importlib.util
import io
import json
import logging
import os
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from . import test_ops77_acceptance as ops77
from . import test_run_scheduled_crawl as crawl
from .test_run_scheduled_crawl import harness  # noqa: F401  -- the crawl's fixture

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

STAMP = r"\d{4}-\d{2}-\d{2}_\d{4}"
HEALTH = "scheduled_health_check"
UPKEEP = "scheduled_index_upkeep"
JOBS = (HEALTH, UPKEEP)


def _load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_ops79", SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = [f"{name}.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


def _schedule_log():
    try:
        return importlib.import_module("newscrawler.tools.schedule_log")
    except ImportError:
        pytest.fail("newscrawler/tools/schedule_log.py does not exist")


@pytest.fixture
def logdir(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.mktemp("ops79_logs")
    monkeypatch.setenv("SCHEDULE_LOG_DIR", str(path))
    monkeypatch.delenv("SCHEDULE_LOG_KEEP", raising=False)
    return path


def _logs(directory, prefix):
    return sorted(p.name for p in Path(directory).glob(f"{prefix}_*.log"))


def _only_log(directory, prefix):
    names = _logs(directory, prefix)
    assert len(names) == 1, f"expected one {prefix} log in {directory}, got {names}"
    assert re.fullmatch(rf"{prefix}_{STAMP}\.log", names[0]), names[0]
    return (Path(directory) / names[0]).read_text(encoding="utf-8")


# ---------------------------------------------------------------- AC1: backup_db.py


def _load_backup(monkeypatch, timeout_env=None):
    monkeypatch.delenv("DB_CONTAINER", raising=False)
    if timeout_env is None:
        monkeypatch.delenv("DB_BACKUP_TIMEOUT_S", raising=False)
    else:
        monkeypatch.setenv("DB_BACKUP_TIMEOUT_S", timeout_env)
    return _load("backup_db")


def _call_name(cmd):
    return "ps" if cmd[:2] == ["docker", "ps"] else "pg_dump" if "pg_dump" in cmd else "pg_restore"


class _Docker:
    """A good run unless `hang` names a call; that call raises TimeoutExpired with the timeout it was given."""

    def __init__(self, bk, hang=None):
        self.bk, self.hang, self.timeouts = bk, hang, {}

    def __call__(self, cmd, **kw):
        name = _call_name(cmd)
        self.timeouts[name] = kw.get("timeout")
        if name == "pg_dump":
            kw["stdout"].write(b"PGDMP half an archive")
        if name == self.hang:
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        if name == "ps":
            return SimpleNamespace(returncode=0, stdout="pg-prod\n", stderr="")
        if name == "pg_dump":
            return SimpleNamespace(returncode=0, stderr=b"")
        toc = "\n".join(f"30{i:02d}; 0 16390 TABLE DATA public {t} postgres"
                        for i, t in enumerate(self.bk.REQUIRED_TABLES))
        return SimpleNamespace(returncode=0, stdout=toc.encode(), stderr=b"")


def test_ac1_every_docker_call_gets_a_finite_timeout(monkeypatch, tmp_path):
    bk = _load_backup(monkeypatch)
    docker = _Docker(bk)

    bk.backup(backup_dir=str(tmp_path), run=docker)

    assert docker.timeouts == {"ps": 60, "pg_dump": 1500, "pg_restore": 1500}
    assert sum(docker.timeouts.values()) < 3600, "the three calls must fit inside the 1 h task limit"


@pytest.mark.parametrize("hang", ["ps", "pg_dump", "pg_restore"])
def test_ac1_timeout_on_each_call_notifies_once_exits_1_keeps_dumps(monkeypatch, tmp_path, hang):
    bk = _load_backup(monkeypatch)
    old = [f"{bk.DB_NAME}_20260901T00000{i}Z.dump" for i in range(3)]
    for name in old:
        (tmp_path / name).write_bytes(b"old")
    # backup()'s defaults are bound at def time: without this wrapper main() would use backups/pg_dump.
    monkeypatch.setattr(bk, "backup", functools.partial(bk.backup, backup_dir=str(tmp_path),
                                                        run=_Docker(bk, hang=hang)))

    with patch("notify_telegram.send") as send:
        rc = bk.main(["--keep", "1"])

    assert rc == 1
    assert send.call_count == 1, send.call_args_list
    assert "FAILED: TimeoutExpired" in send.call_args[0][0]
    assert sorted(p.name for p in tmp_path.iterdir()) == old, "no .partial left and no dump pruned"


def test_ac1_timeout_knob_reaches_the_dump_and_the_verify(monkeypatch, tmp_path):
    bk = _load_backup(monkeypatch, "900")
    docker = _Docker(bk)

    bk.backup(backup_dir=str(tmp_path), run=docker)

    assert docker.timeouts == {"ps": 60, "pg_dump": 900, "pg_restore": 900}


@pytest.mark.parametrize("raw", ["abc", "nan", "inf", "0", "-5"])
def test_ac1_bad_timeout_value_warns_and_keeps_the_module_importable(monkeypatch, caplog, raw):
    """The health check imports backup_db for the stale-dump alarm, so the import must never raise."""
    bk = _load_backup(monkeypatch, raw)

    assert getattr(bk, "DB_BACKUP_TIMEOUT_S", None) == 1500
    assert any(r.levelno == logging.WARNING and "DB_BACKUP_TIMEOUT_S" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- AC2: the two job logs


def _notifier(monkeypatch, tmp_path, token="", chat_id=""):
    """The real notify_telegram, pointed at a tmp outbox; returns (module, texts handed to send())."""
    nt = importlib.import_module("notify_telegram")
    monkeypatch.setattr(nt, "TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setattr(nt, "TELEGRAM_CHAT_ID", chat_id)
    monkeypatch.setattr(nt, "OUTBOX_PATH", str(tmp_path / "ops79_outbox.jsonl"))
    sent, real = [], nt.send

    def record(message, *a, **kw):
        sent.append(message)
        return real(message, *a, **kw)

    monkeypatch.setattr(nt, "send", record)
    return nt, sent


def _health(monkeypatch, *, rc=0, causes=(), alarms=False, audit=False):
    """A loaded health check with every step mocked. `alarms` turns on the four pre-checks."""
    hc = _load("run_" + HEALTH)
    monkeypatch.setattr(hc, "FILTER_AUDIT_WEEKDAY", date.today().weekday() if audit else -1)
    monkeypatch.setattr(hc, "_hours_since_last_health_check", lambda: 40.0 if alarms else None)
    monkeypatch.setattr(hc, "_stale_backup_message", lambda: "the newest dump is 99.0h old" if alarms else None)
    monkeypatch.setattr(hc, "_orphaned_crawl_log_message", lambda: "2 row(s) still 'started'" if alarms else None)
    monkeypatch.setattr(hc, "_low_disk_message", lambda: "drive C: has 1.00 GB free" if alarms else None)
    monkeypatch.setattr(hc, "_adr040_trigger_line", lambda: "adr040_trigger=below")
    line = "" if causes else "dense=ok queue=0 oldest=0h"
    monkeypatch.setattr(hc, "_dense_status", lambda: (list(causes), line))
    report = json.dumps({"summary": "KOMPAS is BROKEN", "delta": {"new": [{"website": "KOMPAS"}]}})

    def run(cmd, **kw):
        if "audit_filter_drift.py" in cmd[1]:
            return MagicMock(returncode=3, stdout="audit could not measure", stderr="")
        return MagicMock(returncode=rc, stdout=report, stderr="")

    monkeypatch.setattr(hc.subprocess, "run", run)
    return hc


def test_ac2_health_check_log_has_every_send_text_dense_ok_and_notify_lines(monkeypatch, tmp_path, logdir):
    _, sent = _notifier(monkeypatch, tmp_path)
    hc = _health(monkeypatch, rc=1, alarms=True, audit=True)

    assert hc.main() == 1

    text = _only_log(logdir, HEALTH)
    assert len(sent) == 6, sent  # gap, stale backup, orphans, low disk, crawler summary, drift audit
    for message in sent:
        assert f"telegram: {message}" in text, message
    assert "dense=ok queue=0 oldest=0h" in text
    assert "adr040_trigger=below" in text
    assert "queued for the first send" in text, "notify_telegram's queued line is missing"


def test_ac2_health_check_log_has_the_dense_cause_message(monkeypatch, tmp_path, logdir):
    _, sent = _notifier(monkeypatch, tmp_path)
    hc = _health(monkeypatch, causes=["Qdrant health() is 'unavailable'"])

    hc.main()

    text = _only_log(logdir, HEALTH)
    dense = [m for m in sent if "ADR-040" in m]
    assert len(dense) == 1 and f"telegram: {dense[0]}" in text


def test_ac2_message_is_logged_even_when_send_raises(monkeypatch, tmp_path, logdir):
    nt, _ = _notifier(monkeypatch, tmp_path)
    monkeypatch.setattr(nt, "send", MagicMock(side_effect=RuntimeError("notifier broke")))
    hc = _health(monkeypatch, rc=1)

    with pytest.raises(RuntimeError, match="notifier broke"):
        hc.main()

    assert "telegram: ⚠️ NewsAggregator crawler health check" in _only_log(logdir, HEALTH)


def test_ac2_notify_failure_line_lands_in_the_log(monkeypatch, tmp_path, logdir):
    nt, _ = _notifier(monkeypatch, tmp_path, token="1:dummy", chat_id="2")
    monkeypatch.setattr(nt, "_post", lambda text: (False, False, "Telegram API returned 400: bad"))
    hc = _health(monkeypatch, rc=1)

    hc.main()

    assert "Failed to send Telegram notification: Telegram API returned 400" in _only_log(logdir, HEALTH)


def test_ac2_upkeep_log_has_the_note_line(monkeypatch, logdir):
    job, _, _ = ops77._upkeep(monkeypatch)

    assert job.main(["--wait-for-crawl", "1"]) == 0

    note = [line for line in _only_log(logdir, UPKEEP).splitlines() if "index_upkeep: completed" in line]
    assert len(note) == 1 and "swept=512" in note[0] and "backup=ok" in note[0], note


def test_ac2_upkeep_log_has_the_lock_still_held_line(monkeypatch, logdir):
    job, _, _ = ops77._upkeep(monkeypatch, sleeps=lambda s: None)
    ops77._hold(ops77._foreign_pid())

    assert job.main(["--wait-for-crawl", "1"]) == 2

    assert "still held" in _only_log(logdir, UPKEEP)


def test_ac2_upkeep_log_has_the_bad_argument_line(monkeypatch, logdir):
    job, _, _ = ops77._upkeep(monkeypatch)

    assert job.main(["--max-minutes", "0"]) == 2

    assert "--max-minutes must be a finite positive number" in _only_log(logdir, UPKEEP)


def _run_job(monkeypatch, name, rc=0):
    """One mocked run of either job that exits with `rc`; returns (exit code, a line it logs)."""
    if name == HEALTH:
        return _health(monkeypatch, rc=rc).main(), "dense=ok queue=0 oldest=0h"
    if rc == 2:
        job, _, _ = ops77._upkeep(monkeypatch)
        return job.main(["--max-minutes", "0"]), "must be a finite positive number"
    job, _, _ = ops77._upkeep(monkeypatch, backup=rc)
    return job.main(["--wait-for-crawl", "1"]), "index_upkeep:"


def _seed(directory, prefix, count, month="01"):
    names = [f"{prefix}_2020-{month}-{day:02d}_0530.log" for day in range(1, count + 1)]
    for name in names:
        (directory / name).write_text("old\n", encoding="utf-8")
    return names


@pytest.mark.parametrize("name", JOBS)
def test_ac2_only_the_newest_28_logs_of_the_job_are_kept(monkeypatch, tmp_path, logdir, name):
    _notifier(monkeypatch, tmp_path)
    old = _seed(logdir, name, 30)
    others = _seed(logdir, UPKEEP if name == HEALTH else HEALTH, 3) + _seed(logdir, "scheduled_crawl", 3)

    _run_job(monkeypatch, name)

    left = _logs(logdir, name)
    assert len(left) == 28, left
    new = [n for n in left if n not in old]
    assert len(new) == 1 and left == old[3:] + new
    assert all((logdir / n).exists() for n in others), "another job's logs were pruned"


@pytest.mark.parametrize("name", JOBS)
@pytest.mark.parametrize("keep,expected", [("3", 3), ("abc", 28), ("0", 31), ("-1", 31)])
def test_ac2_schedule_log_keep(monkeypatch, tmp_path, logdir, caplog, name, keep, expected):
    _notifier(monkeypatch, tmp_path)
    monkeypatch.setenv("SCHEDULE_LOG_KEEP", keep)
    _seed(logdir, name, 30)

    _run_job(monkeypatch, name)

    assert len(_logs(logdir, name)) == expected
    if keep == "abc":
        assert any(r.levelno == logging.WARNING and "SCHEDULE_LOG_KEEP" in r.getMessage() for r in caplog.records)


def test_ac2_prune_never_removes_the_current_log(logdir):
    sl = _schedule_log()
    future = logdir / f"{HEALTH}_2099-01-01_0530.log"
    future.write_text("later\n", encoding="utf-8")

    path, handler = sl.open_job_log(HEALTH, logging.getLogger("ops79"), now=datetime(2026, 12, 13, 5, 30), keep=1)
    sl.close_job_log(handler)

    assert Path(path).exists() and future.exists()


def test_ac2_same_minute_runs_append(logdir):
    sl = _schedule_log()
    log = logging.getLogger("ops79")
    now = datetime(2026, 12, 13, 5, 30)
    for line in ("first run line", "second run line"):
        _, handler = sl.open_job_log(HEALTH, log, now=now)
        log.warning(line)
        sl.close_job_log(handler)

    assert _logs(logdir, HEALTH) == [f"{HEALTH}_2026-12-13_0530.log"]
    text = (logdir / f"{HEALTH}_2026-12-13_0530.log").read_text(encoding="utf-8")
    assert "WARNING first run line" in text and "WARNING second run line" in text


@pytest.mark.parametrize("name", JOBS)
@pytest.mark.parametrize("rc", [0, 1, 2])
def test_ac2_unopenable_log_dir_keeps_stderr_and_exit_code(monkeypatch, tmp_path, logdir, name, rc):
    _notifier(monkeypatch, tmp_path)
    assert _run_job(monkeypatch, name, rc)[0] == rc
    not_a_dir = tmp_path / "a_regular_file"
    not_a_dir.write_text("x", encoding="utf-8")
    monkeypatch.setenv("SCHEDULE_LOG_DIR", str(not_a_dir))
    stderr = io.StringIO()  # stands for the job's stderr handler
    stream = logging.StreamHandler(stderr)
    logging.getLogger().addHandler(stream)
    try:
        code, line = _run_job(monkeypatch, name, rc)
    finally:
        logging.getLogger().removeHandler(stream)

    assert code == rc
    assert "could not be opened" in stderr.getvalue()
    assert line in stderr.getvalue()


def _handlers_under(directory):
    base = os.path.abspath(str(directory)).lower()
    return [h for h in logging.getLogger().handlers
            if str(getattr(h, "baseFilename", "")).lower().startswith(base)]


@pytest.mark.parametrize("name", JOBS)
def test_ac2_handler_is_detached_after_the_run(monkeypatch, tmp_path, logdir, name):
    _notifier(monkeypatch, tmp_path)

    _run_job(monkeypatch, name)

    assert _logs(logdir, name)
    assert _handlers_under(logdir) == []


def test_ac2_health_check_handler_is_detached_when_a_step_raises(monkeypatch, logdir):
    hc = _health(monkeypatch)
    monkeypatch.setattr(hc, "_dense_status", MagicMock(side_effect=RuntimeError("step blew up")))

    with pytest.raises(RuntimeError, match="step blew up"):
        hc.main()

    assert _logs(logdir, HEALTH)
    assert _handlers_under(logdir) == []


def test_ac2_upkeep_handler_is_detached_when_the_run_raises(monkeypatch, logdir):
    job, _, _ = ops77._upkeep(monkeypatch)
    monkeypatch.setattr(job, "wait_for_lock", MagicMock(side_effect=RuntimeError("lock probe blew up")))

    with pytest.raises(RuntimeError, match="lock probe blew up"):
        job.main(["--wait-for-crawl", "1"])

    assert _logs(logdir, UPKEEP)
    assert _handlers_under(logdir) == []


def _real_logs():
    return {p.name: p.stat().st_mtime_ns for name in JOBS for p in (ROOT / "logs").glob(f"{name}_*.log")}


def test_ac2_unit_runs_never_touch_the_real_logs(monkeypatch, tmp_path):
    """No `logdir` here: the suite's own conftest must already point SCHEDULE_LOG_DIR away from logs/."""
    _notifier(monkeypatch, tmp_path)
    isolated = os.environ.get("SCHEDULE_LOG_DIR")
    assert isolated, "tests/unit/conftest.py must set SCHEDULE_LOG_DIR"
    assert Path(isolated).resolve() != (ROOT / "logs").resolve()
    before = _real_logs()

    for name in JOBS:
        _run_job(monkeypatch, name)

    assert _real_logs() == before
    assert _logs(isolated, HEALTH) and _logs(isolated, UPKEEP)


@pytest.mark.parametrize("name", JOBS)
def test_ac2_log_dir_is_read_when_the_job_runs_not_when_it_loads(monkeypatch, tmp_path_factory, tmp_path,
                                                                 logdir, name):
    _notifier(monkeypatch, tmp_path)
    if name == HEALTH:
        job, argv = _health(monkeypatch), ()
    else:
        job, argv = ops77._upkeep(monkeypatch)[0], (["--wait-for-crawl", "1"],)
    later = tmp_path_factory.mktemp("ops79_later")
    monkeypatch.setenv("SCHEDULE_LOG_DIR", str(later))

    job.main(*argv)

    assert _logs(later, name) and not _logs(logdir, name)


def test_ac2_default_log_dir_is_the_repos_logs(monkeypatch):
    monkeypatch.delenv("SCHEDULE_LOG_DIR", raising=False)

    assert Path(_schedule_log().log_dir()).resolve() == (ROOT / "logs").resolve()


# ---------------------------------------------------------------- AC3: the crawl's extra message


rc = crawl.rc
ALL = ("--phase", "sitemap", "--website", "KOMPAS,TRIBUN,CNBC")


@pytest.fixture(autouse=True)
def _no_default_exclusions(monkeypatch):
    monkeypatch.setattr(rc, "DEFAULT_EXCLUDED", {})


def _drain_returns(monkeypatch, note):
    monkeypatch.setattr(rc, "_drain_index_queue", lambda client: note)


def _failed(detail, *sources, phase="sitemap", status="failed"):
    return {(s, phase): (status, detail) for s in sources}


ENOSPC = [
    "OSError: [Errno 28] No space left on device",
    "OperationalError: (psycopg2.errors.DiskFull) could not extend file \"base/1/2\": No space left on device",
    "OSError: [WinError 112] There is not enough space on the disk: 'NEWS_L1'",
]


@pytest.mark.parametrize("count", [46135, 0])
def test_ac3_qdrant_down_sends_one_more_message(monkeypatch, harness, count):
    note = f"Qdrant reconcile failed ({count} queued): ChunkSearchUnavailable: down"
    _drain_returns(monkeypatch, note)

    seen = harness(argv=ALL)

    assert len(seen["notified"]) == 2, seen["notified"]
    assert note in seen["notified"][0]
    assert seen["notified"][1] == f"Qdrant down: {count} queued"


@pytest.mark.parametrize("detail", ENOSPC, ids=["errno28", "postgres-diskfull", "winerror112"])
def test_ac3_disk_full_names_each_source(harness, detail):
    seen = harness(_failed(detail, "KOMPAS", "CNBC"), argv=ALL)

    assert len(seen["notified"]) == 2, seen["notified"]
    assert seen["notified"][1] == "disk full: CNBC, KOMPAS"


@pytest.mark.parametrize("status", ["timeout", "failed"])
def test_ac3_disk_full_counts_any_status_and_both_phases_once(monkeypatch, harness, status):
    monkeypatch.delenv("SCHEDULE_FULL_TEXT_WEBSITES", raising=False)
    outcomes = _failed(ENOSPC[0], "TRIBUN", phase="full_text", status=status)
    outcomes.update(_failed(ENOSPC[0], "KOMPAS", phase="sitemap"))
    outcomes.update(_failed(ENOSPC[0], "KOMPAS", phase="full_text"))

    seen = harness(outcomes, argv=("--phase", "both", "--website", "KOMPAS,TRIBUN,CNBC"))

    assert seen["notified"][1:] == ["disk full: KOMPAS, TRIBUN"], seen["notified"]


def test_ac3_both_causes_one_message_qdrant_first(monkeypatch, harness):
    _drain_returns(monkeypatch, "Qdrant reconcile failed (7 queued): boom")

    seen = harness(_failed(ENOSPC[0], "KOMPAS"), argv=ALL)

    assert seen["notified"][1:] == ["Qdrant down: 7 queued · disk full: KOMPAS"], seen["notified"]


def test_ac3_summary_and_exit_code_unchanged(monkeypatch, harness):
    _drain_returns(monkeypatch, "Qdrant reconcile failed (7 queued): boom")
    outcomes = _failed(ENOSPC[0], "KOMPAS")

    def once():
        seen = harness(outcomes, argv=ALL)
        summary = re.sub(STAMP, "<stamp>", seen["notified"][0])
        code, count = seen["rc"], len(seen["notified"])
        seen["notified"].clear()
        return summary, code, count

    with_alert = once()
    monkeypatch.setattr(rc, "alert_causes", lambda *a, **kw: [])
    without = once()

    assert with_alert[:2] == without[:2]
    assert (with_alert[2], without[2]) == (2, 1)


@pytest.mark.parametrize("note", [None, "", "index queue: 5 remaining, oldest 1.0h (budget 15m)",
                                  "Qdrant reconcile failed: AttributeError"],
                         ids=["harness-default", "drained", "remaining", "no-count"])
def test_ac3_neither_cause_sends_only_the_summary(monkeypatch, harness, note):
    if note is not None:
        _drain_returns(monkeypatch, note)

    seen = harness(_failed("RuntimeError: boom", "TRIBUN"), argv=ALL)

    assert len(seen["notified"]) == 1 and seen["notified"][0].startswith("3 sources"), seen["notified"]


def test_ac3_dry_run_still_sends_nothing(monkeypatch, harness):
    _drain_returns(monkeypatch, "Qdrant reconcile failed (7 queued): boom")

    assert harness(argv=("--dry-run",))["notified"] == []
