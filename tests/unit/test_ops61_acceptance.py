"""OPS-61 (#530): Auto-start web server launcher (wait for Postgres, rotating logs)
and Tailscale remote-access runbook.

All tests run offline without a live Postgres, uvicorn server, or Tailscale daemon.
"""
import importlib.util
import logging
import os
import re
import subprocess
from logging.handlers import RotatingFileHandler
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "run_web_server.py"
OPERATIONS_MD = REPO_ROOT / "OPERATIONS.md"


def _load_launcher():
    assert SCRIPT_PATH.exists(), f"{SCRIPT_PATH.relative_to(REPO_ROOT)} is not implemented yet"
    spec = importlib.util.spec_from_file_location("run_web_server", str(SCRIPT_PATH))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_fake_popen(recorded, returncode):
    class _FakeProc:
        def __init__(self, cmd, **kwargs):
            recorded.append((list(cmd), dict(kwargs)))
            self.stdout = iter(["INFO:     Uvicorn running on http://127.0.0.1:8000\n"])
            self.returncode = returncode

        def wait(self):
            return self.returncode

        def terminate(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    return _FakeProc


# ── AC1 ──────────────────────────────────────────────────────────────────────


def test_ac1_wait_for_postgres_retries_and_launches_single_worker_uvicorn(monkeypatch, tmp_path):
    mod = _load_launcher()
    assert hasattr(mod, "wait_for_postgres"), "run_web_server must define wait_for_postgres()"
    assert hasattr(mod, "main"), "run_web_server must define main()"

    # Part 1: wait_for_postgres fails twice, succeeds on 3rd probe before timeout.
    now = [0.0]
    sleeps = []
    outcomes = iter([
        (False, "OperationalError: connection refused"),
        (False, "OperationalError: database system is starting up"),
        (True, None),
    ])

    def fake_sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    ok = mod.wait_for_postgres(
        timeout_s=30.0,
        poll_interval_s=2.0,
        probe_fn=lambda timeout_s=5.0: next(outcomes),
        sleep_fn=fake_sleep,
        monotonic_fn=lambda: now[0],
    )
    assert ok is True, "wait_for_postgres must return True when the 3rd probe succeeds before timeout"
    assert len(sleeps) == 2, f"expected 2 retry sleeps before 3rd probe succeeded, got {sleeps}"

    # Part 2: main() waits for Postgres (2 failures then success), then invokes
    # single-worker uvicorn on 127.0.0.1:8000 with RAG_WARM_AT_STARTUP=1 and returns its exit code.
    monkeypatch.setenv("WEB_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("WEB_DB_WAIT_TIMEOUT_S", "30")

    for expected_rc in (0, 42):
        probe_calls = []
        probe_seq = iter([
            (False, "connection refused"),
            (False, "starting up"),
            (True, None),
        ])

        def fake_probe(timeout_s=5.0):
            probe_calls.append(timeout_s)
            return next(probe_seq)

        launched = []
        monkeypatch.setattr(mod, "probe_postgres", fake_probe)
        monkeypatch.setattr(mod.time, "sleep", lambda _s: None)
        monkeypatch.setattr(subprocess, "Popen", _make_fake_popen(launched, expected_rc))

        rc = mod.main([])
        assert rc == expected_rc, f"main() must return uvicorn's exit code {expected_rc}, got {rc}"
        assert len(probe_calls) == 3, f"expected 3 readiness probes, got {len(probe_calls)}"
        assert len(launched) == 1, f"expected exactly 1 uvicorn launch, got {len(launched)}"

        cmd, kwargs = launched[0]
        assert "uvicorn" in cmd, f"expected uvicorn invocation, got {cmd}"
        assert "newscrawler.web.app:app" in cmd, f"expected newscrawler.web.app:app target, got {cmd}"
        assert "--host" in cmd and cmd[cmd.index("--host") + 1] == "127.0.0.1", f"must bind 127.0.0.1: {cmd}"
        assert "--port" in cmd and str(cmd[cmd.index("--port") + 1]) == "8000", f"must bind port 8000: {cmd}"
        assert "--reload" not in cmd, f"launcher must not pass --reload: {cmd}"
        if "--workers" in cmd:
            assert str(cmd[cmd.index("--workers") + 1]) == "1", f"must be single-worker: {cmd}"
        assert kwargs.get("env", {}).get("RAG_WARM_AT_STARTUP") == "1", "must set RAG_WARM_AT_STARTUP=1"
        assert os.path.abspath(kwargs.get("cwd", "")) == os.path.abspath(str(REPO_ROOT))


# ── AC2 ──────────────────────────────────────────────────────────────────────


def test_ac2_postgres_timeout_logs_error_skips_uvicorn_and_returns_1(monkeypatch, tmp_path, caplog):
    mod = _load_launcher()

    monkeypatch.setenv("WEB_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("WEB_DB_WAIT_TIMEOUT_S", "5")

    now = [100.0]

    def fake_sleep(seconds):
        now[0] += seconds

    launched = []

    def forbid_launch(*args, **kwargs):
        launched.append((args, kwargs))
        raise AssertionError("uvicorn must never be launched when Postgres times out")

    monkeypatch.setattr(mod, "probe_postgres", lambda timeout_s=5.0: (False, "OperationalError: connection refused"))
    monkeypatch.setattr(mod.time, "sleep", fake_sleep)
    monkeypatch.setattr(mod.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(subprocess, "Popen", forbid_launch)
    monkeypatch.setattr(subprocess, "run", forbid_launch)

    with caplog.at_level(logging.ERROR):
        rc = mod.main([])

    assert rc == 1, f"expected exit code 1 on Postgres timeout, got {rc}"
    assert launched == [], "uvicorn must not be launched on Postgres timeout"
    assert now[0] >= 105.0, f"launcher should wait until WEB_DB_WAIT_TIMEOUT_S elapsed, stopped at {now[0] - 100.0}s"
    error_messages = [r.getMessage().lower() for r in caplog.records if r.levelno >= logging.ERROR]
    assert any(
        ("timeout" in msg or "timed out" in msg) and "postgres" in msg for msg in error_messages
    ), f"expected an ERROR log naming the Postgres timeout, got {error_messages}"


# ── AC3 ──────────────────────────────────────────────────────────────────────


def test_ac3_configure_logging_creates_dir_and_attaches_rotating_handler(monkeypatch, tmp_path):
    mod = _load_launcher()
    assert hasattr(mod, "configure_logging"), "run_web_server must define configure_logging()"

    log_dir = tmp_path / "missing_parent" / "web_logs"
    assert not log_dir.exists()
    monkeypatch.setenv("WEB_LOG_DIR", str(log_dir))

    handler = mod.configure_logging()
    try:
        assert log_dir.is_dir(), f"configure_logging must create missing WEB_LOG_DIR {log_dir}"
        assert isinstance(handler, RotatingFileHandler), (
            f"expected RotatingFileHandler, got {type(handler).__name__}"
        )
        attached = [h for h in mod.logger.handlers if isinstance(h, RotatingFileHandler)]
        assert handler in attached, "RotatingFileHandler must be attached to the launcher logger"
        expected_file = os.path.abspath(str(log_dir / "web_server.log"))
        assert os.path.abspath(handler.baseFilename) == expected_file, (
            f"expected log path {expected_file}, got {handler.baseFilename}"
        )
        assert handler.maxBytes > 0, f"maxBytes must be positive, got {handler.maxBytes}"
        assert handler.backupCount >= 1, f"backupCount must be >= 1, got {handler.backupCount}"

        mod.logger.info("ops61 rotating log smoke check")
        handler.flush()
        log_path = log_dir / "web_server.log"
        assert log_path.exists(), "web_server.log must be created on write"
        assert "ops61 rotating log smoke check" in log_path.read_text(encoding="utf-8")
    finally:
        mod.logger.removeHandler(handler)
        handler.close()


# ── AC4 ──────────────────────────────────────────────────────────────────────


def test_ac4_operations_md_documents_launcher_task_scheduler_and_tailscale():
    text = OPERATIONS_MD.read_text(encoding="utf-8")

    # Locate the RAG Search Web UI section so matches cannot come from unrelated crawl jobs.
    match = re.search(
        r"^### RAG Search Web UI.*?(?=^### |\Z)",
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert match is not None, "OPERATIONS.md must contain the '### RAG Search Web UI' section"
    section = match.group(0)

    assert "scripts/run_web_server.py" in section or r"scripts\run_web_server.py" in section, (
        "Web UI runbook must document scripts/run_web_server.py"
    )
    assert re.search(r"(-AtLogOn|\bONLOGON\b)", section, re.IGNORECASE), (
        "Web UI runbook must document Task Scheduler on-login registration (-AtLogOn / ONLOGON)"
    )
    assert re.search(r"MultipleInstances\s*[= ]\s*IgnoreNew", section), (
        "Web UI runbook must document MultipleInstances=IgnoreNew (or -MultipleInstances IgnoreNew)"
    )
    assert "RestartCount" in section and "RestartInterval" in section, (
        "Web UI runbook must document Task Scheduler restart-on-failure settings (RestartCount/RestartInterval)"
    )
    assert "AllowStartIfOnBatteries" in section and "DontStopIfGoingOnBatteries" in section, (
        "Web UI runbook must document Task Scheduler battery flags"
    )
    assert "tailscale serve --bg 8000" in section, (
        "Web UI runbook must document 'tailscale serve --bg 8000'"
    )
    assert "127.0.0.1" in section, (
        "Web UI runbook must specify binding/serving over 127.0.0.1"
    )
