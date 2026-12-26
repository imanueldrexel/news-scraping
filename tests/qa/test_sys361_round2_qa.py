"""QA guards for SYS-361 (#742), round 2: one mark per place a visitor can send text, digit-only values, and
a held pre-change log. All pass at c30363a. No database, no network, temporary files only."""
import logging
import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.tools.aged_log import AgedRotatingFileHandler
from newscrawler.web.request_log import RequestLogMiddleware
from newscrawler.web.svg_surfaces import SvgSurfaceStore

log = logging.getLogger("newscrawler.some.module_added_later")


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


def _app(say):
    app = FastAPI()

    @app.get("/x/{name}")
    def route(name: str, request: Request):
        say(name, request)
        return {}

    app.add_middleware(RequestLogMiddleware)
    return TestClient(app)


@pytest.mark.parametrize("url,headers,read", [
    ("/x/zzqjalur", {}, lambda name, r: name),
    ("/x/a?q=zzqkueri", {}, lambda name, r: r.query_params["q"]),
    ("/x/a", {"x-note": "zzqheader"}, lambda name, r: r.headers["x-note"]),
])
def test_ac1_each_place_a_visitor_sends_text_is_cut_on_its_own(lines, url, headers, read):
    sent = []
    _app(lambda name, r: (sent.append(read(name, r)), log.warning("got %s", read(name, r)))).get(url, headers=headers)
    assert sent[0].startswith("zzq")
    assert lines and sent[0] not in "\n".join(lines), lines


@pytest.mark.parametrize("make", [
    lambda e: log.warning("failed: %s", e),
    lambda e: log.warning(e),
])
def test_ac1_an_exception_logged_inside_a_request_is_reduced_to_its_type(lines, make):
    """The message is the database's or provider's, not a word the visitor sent in this request."""
    _app(lambda name, r: make(ValueError("Key (email)=(zzqlain) already exists"))).get("/x/a")
    text = "\n".join(lines)
    assert "ValueError" in text and "zzqlain" not in text, text


def test_ac1_a_digit_only_path_value_is_not_logged_by_the_media_inspector(lines, monkeypatch):
    """The guard does not cut digits, so the outlet-name line must withhold the value itself."""
    result = SimpleNamespace(fetchall=lambda: [], scalar=lambda: None)

    @contextmanager
    def session():
        yield SimpleNamespace(execute=lambda *a, **k: result)

    store = SvgSurfaceStore(SimpleNamespace(get_session=session))
    monkeypatch.setattr(app_mod, "_get_svg_surface_store", lambda: store)
    TestClient(app_mod.app).get("/media/081298765432/inspector")
    text = "\n".join(lines)
    assert "No outlet display name" in text and "081298765432" not in text, text


def test_ac4_while_the_old_file_stays_held_old_segments_are_still_deleted(tmp_path, monkeypatch):
    old, now = tmp_path / "web_server.log", [datetime(2027, 1, 1, 8, 0)]
    old.write_text("lama\n", encoding="utf-8")
    real = os.rename

    def held(src, dst):
        if os.path.abspath(src) == str(old):
            raise PermissionError("held by another process")
        return real(src, dst)

    monkeypatch.setattr(os, "rename", held)
    handler = AgedRotatingFileHandler(str(old), 10_000, 200, 30, clock=lambda: now[0])
    handler.emit(logging.makeLogRecord({"msg": "baru-satu"}))
    now[0] += timedelta(days=1)
    handler.emit(logging.makeLogRecord({"msg": "baru-dua"}))
    now[0] += timedelta(days=45)
    handler.maintain()
    handler.close()
    assert old.read_text(encoding="utf-8") == "lama\n"
    assert "baru-" not in "".join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())
