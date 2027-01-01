"""SYS-361 (#742) round 2: the whole class behind #743 and #744, and a legacy log that is held at first start.

No DB, no network, temporary files only.
"""
import logging
import os
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from newscrawler.core import newsletter_copy
from newscrawler.tools.aged_log import AgedRotatingFileHandler
from newscrawler.web.request_log import RequestLogMiddleware

SECRET = "zzqrahasia"
log = logging.getLogger("newscrawler.some.module_added_later")


def _careless_app():
    """Log calls a later change could add: each prints something the visitor sent."""
    app = FastAPI()

    @app.get("/x/{name}")
    def by_get(name: str, request: Request):              # a worker thread, like the app's sync routes
        log.warning(f"f-string {name.upper()}")
        log.warning("query %s header %r", request.query_params.get("q"), request.headers.get("x-note"))
        try:
            raise KeyError(request.query_params.get("q"))
        except KeyError as e:
            log.warning("raw error %s", e)
            log.exception("with traceback")
        return {}

    @app.post("/x")
    async def by_post(request: Request):
        log.warning("body %s", (await request.body()).decode())
        return {}

    app.add_middleware(RequestLogMiddleware)
    return app


@pytest.fixture
def lines():
    seen = []

    class Keep(logging.Handler):
        def emit(self, record):
            if not record.name.startswith(("httpx", "httpcore")):
                seen.append(logging.Formatter("%(message)s").format(record))

    handler, root = Keep(), logging.getLogger()
    root.addHandler(handler)
    yield seen
    root.removeHandler(handler)


@pytest.mark.parametrize("send", [
    lambda c: c.get("/x/%s?q=%s+kata" % (SECRET, SECRET), headers={"x-note": "catatan " + SECRET}),
    lambda c: c.post("/x", json={"query": "apa %s?" % SECRET}),
    lambda c: c.post("/x", data={"query": "apa %s?" % SECRET}),
    lambda c: c.post("/x", content="bukan json %s" % SECRET),
])
def test_ac1_no_log_call_inside_a_request_prints_what_the_visitor_sent(lines, send):
    assert send(TestClient(_careless_app())).status_code == 200
    text = "\n".join(lines)
    assert lines and SECRET not in text.lower(), text


def test_ac1_outside_a_request_a_job_keeps_the_full_message(lines):
    log.warning("raw error %s", KeyError(SECRET))
    newsletter_copy.outlet(SECRET)
    assert "\n".join(lines).count(SECRET) == 2, lines


def test_ac2_the_launcher_turns_websocket_support_off():
    from tests.unit.test_sys361_acceptance import _launcher
    cmd = _launcher().build_uvicorn_cmd()
    assert cmd[cmd.index("--ws") + 1] == "none"


def test_ac4_a_held_legacy_file_gets_no_new_line_and_later_files_still_age_out(tmp_path, monkeypatch):
    old, now = tmp_path / "web_server.log", [datetime(2027, 1, 1, 8, 0)]
    old.write_text("lama\n", encoding="utf-8")
    real = os.rename

    def held(src, dst):
        if os.path.abspath(src) == str(old):
            raise PermissionError("held by another process")
        return real(src, dst)

    def build():
        return AgedRotatingFileHandler(str(old), 10_000, 200, 30, clock=lambda: now[0])

    def say(handler, text):
        handler.emit(logging.makeLogRecord({"msg": text}))

    monkeypatch.setattr(os, "rename", held)
    handler = build()
    say(handler, "baru-satu")
    now[0] += timedelta(days=1)
    say(handler, "baru-dua")
    handler.close()
    assert old.read_text(encoding="utf-8") == "lama\n"

    monkeypatch.setattr(os, "rename", real)          # the holder is gone at the next start
    now[0] += timedelta(days=60)
    handler = build()
    handler.maintain()
    handler.close()
    assert "baru-" not in "".join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())
    [kept] = tmp_path.glob("web_server.log.legacy-*")
    assert kept.read_text(encoding="utf-8") == "lama\n"
