"""OPS-82 (#646): the 01:30 upkeep's run log says why the backup step failed.

AC1: an upkeep run whose backup_qdrant.snapshot raises QdrantBackupError or OSError leaves that error's text
in scheduled_index_upkeep_<stamp>.log and exits 1. AC2: backup_qdrant.py run by hand with a failing
snapshot still prints one `backup_qdrant: <error>` line on stderr and exits 1, in-process and as a real
process (where no test harness logging handler hides logging's lastResort echo).
backup_qdrant.QDRANT_URL is hard-coded to the live :6333 and ignores the env: every test here patches
snapshot (the only path that calls Qdrant) and points QDRANT_URL at a dead port as well.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from . import test_ops77_acceptance as ops77
from . import test_ops79_acceptance as ops79
from .test_ops79_acceptance import logdir  # noqa: F401  -- OPS-79's SCHEDULE_LOG_DIR fixture

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
DEAD = "http://127.0.0.1:1"
REASON = "qa-reason-only 3.1 GB free"
MULTILINE = "qa-multi first line\n  second\tline"  # _one_line must keep the log and stderr to one line
RAW = {"qdrant": REASON, "multiline": MULTILINE}
FAILURES = [
    pytest.param("qdrant", REASON, id="QdrantBackupError"),
    pytest.param("oserror", "[Errno 28] No space left on device", id="OSError"),
    pytest.param("multiline", "qa-multi first line second line", id="MultilineQdrantBackupError"),
]


def _error(bq, kind):
    if kind == "oserror":
        return OSError(28, "No space left on device")
    return bq.QdrantBackupError(RAW[kind])


def _fail_snapshot(monkeypatch, bq, kind):
    def snapshot(*a, **kw):
        raise _error(bq, kind)
    monkeypatch.setattr(bq, "QDRANT_URL", DEAD)
    monkeypatch.setattr(bq, "_http", lambda: object())  # no requests.Session either
    monkeypatch.setattr(bq, "snapshot", snapshot)


# ---------------------------------------------------------------- AC1


@pytest.mark.parametrize("kind,text", FAILURES)
def test_ac1_upkeep_run_log_holds_the_backup_error_and_exits_1(monkeypatch, logdir, kind, text):  # noqa: F811
    job, _, calls = ops77._upkeep(monkeypatch)
    # the OPS-77 harness stubs _backup out; put the real one back so backup_qdrant.main runs
    monkeypatch.setattr(job, "_backup", ops77._load_script("run_scheduled_index_upkeep")._backup)
    import backup_qdrant  # the module the real _backup imports
    _fail_snapshot(monkeypatch, backup_qdrant, kind)

    assert job.main(["--wait-for-crawl", "1"]) == 1

    log = ops79._only_log(logdir, ops79.UPKEEP)
    assert f"backup_qdrant: {text}" in log, log
    assert "backup=failed" in log


# ---------------------------------------------------------------- AC2


@pytest.mark.parametrize("kind,text", FAILURES)
def test_ac2_by_hand_prints_one_stderr_line_and_exits_1(monkeypatch, capsys, kind, text):
    bq = ops79._load("backup_qdrant")
    _fail_snapshot(monkeypatch, bq, kind)

    assert bq.main([]) == 1

    assert capsys.readouterr().err.splitlines() == [f"backup_qdrant: {text}"]


PROCESS = r"""
import sys
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/scripts"]
import backup_qdrant as bq
bq.QDRANT_URL = "http://127.0.0.1:1"
bq._http = lambda: object()
def snapshot(*a, **kw):
    raise OSError(28, "No space left on device") if sys.argv[2] == "oserror" else bq.QdrantBackupError(sys.argv[3])
bq.snapshot = snapshot
sys.exit(bq.main([]))
"""


@pytest.mark.parametrize("kind,text", FAILURES)
def test_ac2_as_a_real_process_stderr_is_one_line_and_exit_1(tmp_path, kind, text):
    """No pytest handler on the root logger here: a module logger without a handler of its own would
    reach logging.lastResort and print the reason a second time."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", QDRANT_URL=DEAD)
    done = subprocess.run([sys.executable, "-c", PROCESS, str(ROOT), kind, RAW.get(kind, "")], cwd=str(tmp_path),
                          env=env, capture_output=True, text=True, timeout=60)

    assert done.returncode == 1, done.stderr
    assert done.stderr.splitlines() == [f"backup_qdrant: {text}"], done.stderr


# ---------------------------------------------------------------- Out of scope


def test_out_of_scope_url_and_telegram_untouched():
    bq_src = (SCRIPTS / "backup_qdrant.py").read_text(encoding="utf-8")
    assert re.search(r'^QDRANT_URL = "http://127\.0\.0\.1:6333"$', bq_src, re.M)
    upkeep_src = (SCRIPTS / "run_scheduled_index_upkeep.py").read_text(encoding="utf-8")
    assert "telegram" not in upkeep_src.lower()
