"""SYS-361 (#742): the web log holds no question and no address, and is deleted after 30 days.

AC1 a distinctive text sent to every route that takes text appears in no log output, on success or on error.
AC2 one line per request: time, method, route template, status, ms; uvicorn's access log is off.
AC3 Referrer-Policy: same-origin on every response; SQLAlchemy hides bound parameters.
AC4 files older than 30 days are deleted while the server runs; a log written before this change is never deleted.

No DB, no network, temporary files only.
"""
import importlib.util
import logging
import re
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core.summarizer import Reply
from newscrawler.web.query_processor import QueryProcessor
from newscrawler.web.session_manager import SessionManager
from newscrawler.web.turn_store import TurnStore

ROOT = Path(__file__).resolve().parents[2]
SECRET = "zzqrahasia"                       # in every question, query string and error message below
REQUEST_LOGGER = "newscrawler.web.request"


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        if not record.name.startswith(("httpx", "httpcore")):       # the test client's own lines
            self.lines.append(logging.Formatter("%(name)s %(message)s").format(record))   # includes any traceback

    @property
    def text(self):
        return "\n".join(self.lines)


@pytest.fixture
def logs():
    handler, root, req = _Capture(), logging.getLogger(), logging.getLogger(REQUEST_LOGGER)
    held = root.level
    root.setLevel(logging.DEBUG)
    root.addHandler(handler)
    req.addHandler(handler)
    yield handler
    root.removeHandler(handler)
    req.removeHandler(handler)
    root.setLevel(held)


def _boom(*args, **kwargs):
    raise RuntimeError("invalid input syntax: \"%s\"" % SECRET)


class _Broken:
    """Every method raises an error whose message quotes the text."""

    def __getattr__(self, name):
        return _boom


class _Rewriter:
    name, priced = "fake", False

    def __init__(self, fail):
        self.fail = fail

    def complete(self, prompt):
        if self.fail:
            _boom()
        return Reply("Bagaimana nasib %s sekarang?" % SECRET, 1, 1)


class _Reader:
    def search_l2(self, *a, **k):
        return []

    def __getattr__(self, name):
        return lambda *a, **k: []


def _processor(fail_rewrite=False):
    usage = SimpleNamespace(get_today_api_usage=_boom, increment_api_call_count=_boom)
    return QueryProcessor(_Reader(), _Broken(), summarizer=_Rewriter(True), usage=usage,
                          rewriter=_Rewriter(fail_rewrite), hippo_graph=None)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(app_mod, "_turns", TurnStore())
    monkeypatch.setattr(app_mod, "_sessions", SessionManager())
    return TestClient(app_mod.app)


# ------------------------------------------------------------------------------------------------ AC1
GETS = ["/?q=%s", "/entitas?q=%s", "/api/omni?q=%s", "/api/jaringan/entities?q=%s", "/entitas/1/linimasa?before_date=%s",
        "/jaringan?a=%s", "/tidak-ada/%s", "/entitas/%s", "/static/%s.js"]


@pytest.mark.parametrize("path", GETS)
def test_ac1_a_failing_get_logs_no_text(client, logs, monkeypatch, path):
    for name in ("_get_site_stats", "_get_entity_store", "_get_jaringan_service", "_get_newsletter_store"):
        monkeypatch.setattr(app_mod, name, lambda: _Broken())
    r = client.get(path % SECRET)
    assert r.status_code < 600 and SECRET not in logs.text, logs.text


def test_ac1_an_unhandled_error_is_a_500_that_logs_the_type_and_place_only(client, logs, monkeypatch):
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: _Broken())
    r = client.get("/entitas?q=" + SECRET)
    assert r.status_code == 500 and SECRET not in r.text and SECRET not in logs.text, logs.text
    assert "RuntimeError" in logs.text and re.search(r"\w+\.py:\d+", logs.text)


@pytest.mark.parametrize("fail_rewrite", [False, True])
def test_ac1_questions_and_follow_ups_leave_no_text(client, logs, monkeypatch, fail_rewrite):
    fake = _processor(fail_rewrite)
    monkeypatch.setattr(app_mod, "_get_processor", lambda: fake)
    first = client.post("/api/query", json={"query": "Apa kabar %s?" % SECRET, "date_from": SECRET,
                                            "topic": SECRET, "source": SECRET, "rentang": SECRET})
    assert first.status_code == 200
    again = client.post("/api/query", json={"query": "Bagaimana %s itu?" % SECRET,
                                            "session_id": first.json()["session_id"]})
    assert again.status_code == 200
    form = client.post("/api/query/form", data={"query": "Lalu %s-nya?" % SECRET,
                                                "session_id": first.json()["session_id"]})
    assert form.status_code == 200
    assert "rag follow-up" in logs.text and SECRET not in logs.text.lower(), logs.text


def test_ac1_the_web_process_withholds_text_outside_a_request_too(logs, monkeypatch):
    monkeypatch.setattr(app_mod, "RAG_WARM_AT_STARTUP", False)      # no encoder load in a unit test
    with TestClient(app_mod.app):                     # the server's lifespan
        _processor().resolve("Bagaimana %s-nya?" % SECRET, [{"question": "Apa kabar?", "answer": "-"}])
    assert "rag follow-up" in logs.text and SECRET not in logs.text.lower(), logs.text


def test_ac1_a_database_error_in_a_request_logs_no_message(logs):
    from newscrawler.core import safe_log
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    db = SQLAlchemyClient.__new__(SQLAlchemyClient)
    db.Session = lambda: SimpleNamespace(rollback=lambda: None, close=lambda: None)
    token = safe_log.in_web_request.set(True)
    try:
        with pytest.raises(RuntimeError):
            with db.get_session():
                _boom()
    finally:
        safe_log.in_web_request.reset(token)
    assert "RuntimeError" in logs.text and SECRET not in logs.text


# ------------------------------------------------------------------------------------------------ AC2
@pytest.mark.parametrize("method,path,template,status", [
    ("GET", "/robots.txt?q=" + SECRET, "/robots.txt", 200),
    ("GET", "/entitas/77/linimasa?before_id=5", "/entitas/{entity_id}/linimasa", 400),
    ("GET", "/static/style.css", "/static", 200),
    ("GET", "/tidak-ada/" + SECRET, "-", 404),
    ("PUT", "/robots.txt", "/robots.txt", 405),
])
def test_ac2_one_line_per_request_with_the_route_template(client, logs, method, path, template, status):
    client.request(method, path)
    lines = [l for l in logs.lines if l.startswith(REQUEST_LOGGER)]
    assert len(lines) == 1, lines
    assert re.fullmatch(r"%s \d{4}-\d\d-\d\d \d\d:\d\d:\d\d %s %s %d \d+ms"
                        % (re.escape(REQUEST_LOGGER), method, re.escape(template), status), lines[0]), lines[0]


def _launcher():
    spec = importlib.util.spec_from_file_location("run_web_server", str(ROOT / "scripts" / "run_web_server.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ac2_uvicorn_access_log_is_off():
    assert "--no-access-log" in _launcher().build_uvicorn_cmd()
    assert logging.getLogger("uvicorn.access").disabled is True


# ------------------------------------------------------------------------------------------------ AC3
def test_ac3_every_response_carries_the_referrer_policy(client, monkeypatch):
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: _Broken())
    for path in ("/robots.txt", "/static/style.css", "/tidak-ada", "/entitas?q=x"):
        r = client.get(path)
        assert r.headers["referrer-policy"] == "same-origin", path
        assert "default-src 'self'" in r.headers["content-security-policy-report-only"], path


def test_ac3_the_engine_hides_bound_parameters(monkeypatch):
    from newscrawler.infrastructure.network.clients import sqlalchemy_client
    seen = {}
    monkeypatch.setattr(sqlalchemy_client, "create_engine", lambda uri, **kw: seen.update(kw))
    sqlalchemy_client.SQLAlchemyClient()
    assert seen["hide_parameters"] is True


# ------------------------------------------------------------------------------------------------ AC4
class _Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def _files(folder):
    return sorted(p.name for p in folder.iterdir())


def _text(folder):
    return "".join(p.read_text(encoding="utf-8") for p in folder.iterdir())


def test_ac4_lines_older_than_30_days_go_while_nothing_is_logged(tmp_path):
    mod, clock = _launcher(), _Clock(datetime(2027, 1, 1, 8, 0))
    handler = mod.configure_logging(str(tmp_path), clock=clock)
    try:
        for day in ("hari-satu", "hari-dua"):
            mod.logger.info(day)
            clock.now += timedelta(days=1)
        clock.now = datetime(2027, 1, 30, 8, 0)
        assert handler.maintain() == []
        assert "hari-satu" in _text(tmp_path) and "hari-dua" in _text(tmp_path)      # 29 days old: kept
        clock.now = datetime(2027, 1, 31, 9, 0)
        handler.maintain()
        assert "hari-satu" not in _text(tmp_path) and "hari-dua" in _text(tmp_path)  # only the one past 30 days
        clock.now = datetime(2027, 3, 1, 0, 0)
        handler.maintain()
        assert "hari-" not in _text(tmp_path)
        assert _files(tmp_path) == ["web_server.log"]
    finally:
        mod.logger.removeHandler(handler)
        handler.close()


def test_ac4_the_active_file_rolls_by_day_and_by_size(tmp_path):
    mod, clock = _launcher(), _Clock(datetime(2027, 1, 1, 23, 59))
    handler = mod.configure_logging(str(tmp_path), clock=clock)
    try:
        mod.logger.info("malam")
        clock.now = datetime(2027, 1, 2, 0, 1)
        mod.logger.info("pagi")
        assert "malam" not in (tmp_path / "web_server.log").read_text(encoding="utf-8")
        assert len(_files(tmp_path)) == 2
        handler.maxBytes = 200
        for i in range(6):
            mod.logger.info("baris-%d %s", i, "x" * 80)
        assert len(_files(tmp_path)) > 3 and all("baris-%d" % i in _text(tmp_path) for i in range(6))   # none lost
    finally:
        mod.logger.removeHandler(handler)
        handler.close()


def test_ac4_a_log_from_before_this_change_is_renamed_and_never_deleted(tmp_path):
    old = tmp_path / "web_server.log"
    old.write_text("2026-11-26 10:00:00,000 INFO lama\n", encoding="utf-8")
    (tmp_path / "web_server.log.1").write_text("lebih lama\n", encoding="utf-8")
    mod, clock = _launcher(), _Clock(datetime(2027, 1, 1))
    handler = mod.configure_logging(str(tmp_path), clock=clock)
    try:
        mod.logger.info("baru")
        clock.now = datetime(2028, 1, 1)
        handler.maintain()
        [kept] = tmp_path.glob("web_server.log.legacy-*")
        assert kept.read_text(encoding="utf-8") == "2026-11-26 10:00:00,000 INFO lama\n"
        assert (tmp_path / "web_server.log.1").read_text(encoding="utf-8") == "lebih lama\n"
        assert "baru" not in _text(tmp_path)
    finally:
        mod.logger.removeHandler(handler)
        handler.close()


def test_ac4_the_launcher_deletes_old_files_while_uvicorn_is_quiet(tmp_path, monkeypatch):
    mod = _launcher()
    stale = tmp_path / ("web_server.log." + (datetime.now() - timedelta(days=40)).strftime("%Y%m%d-%H%M%S"))
    fresh = tmp_path / ("web_server.log." + (datetime.now() - timedelta(days=5)).strftime("%Y%m%d-%H%M%S"))

    def silent_output():
        stale.write_text("tua\n", encoding="utf-8")          # appears while the server is already running
        fresh.write_text("muda\n", encoding="utf-8")
        deadline = time.monotonic() + 10
        while stale.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        return
        yield

    monkeypatch.setenv("WEB_LOG_DIR", str(tmp_path))
    monkeypatch.setattr(mod, "LOG_MAINTENANCE_INTERVAL_S", 0.05)
    monkeypatch.setattr(mod, "probe_postgres", lambda timeout_s=5.0: (True, None))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: SimpleNamespace(stdout=silent_output(), wait=lambda: 0))
    assert mod.main([]) == 0
    assert not stale.exists() and fresh.exists()
