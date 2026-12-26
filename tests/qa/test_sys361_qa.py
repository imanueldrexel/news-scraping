"""QA reproductions for SYS-361 (#742), round 1. Loopback only; no database."""
import logging
import socket
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import uvicorn
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.web.svg_surfaces import SvgSurfaceStore

SECRET = "zzqrahasia"
ADDRESS = "203.0.113.77"


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        if not record.name.startswith(("httpx", "httpcore")):
            self.lines.append("%s %s" % (record.name, record.getMessage()))


@contextmanager
def _capture(*names):
    handler = _Capture()
    loggers = [logging.getLogger(n) for n in names]
    levels = [lg.level for lg in loggers]
    for lg in loggers:
        lg.setLevel(logging.DEBUG)
        lg.addHandler(handler)
    try:
        yield handler
    finally:
        for lg, level in zip(loggers, levels):
            lg.removeHandler(handler)
            lg.setLevel(level)


def test_ac1_a_path_value_is_not_logged_by_the_media_inspector(monkeypatch):
    """/media/{source}/inspector logs the path value through newsletter_copy.outlet()."""
    result = SimpleNamespace(fetchall=lambda: [], scalar=lambda: None)

    @contextmanager
    def session():
        yield SimpleNamespace(execute=lambda *a, **k: result)

    store = SvgSurfaceStore(SimpleNamespace(get_session=session))
    monkeypatch.setattr(app_mod, "_get_svg_surface_store", lambda: store)
    with _capture("") as logs:
        TestClient(app_mod.app).get("/media/%s/inspector" % SECRET)
    text = "\n".join(logs.lines)
    assert SECRET not in text.lower(), text


def test_ac2_a_websocket_upgrade_logs_no_address_and_no_query_string():
    """uvicorn's own websocket line (logger uvicorn.error) is not covered by --no-access-log."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app_mod.app, lifespan="off", access_log=False, log_config=None))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    with _capture("uvicorn.error") as logs:
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and time.monotonic() < deadline:
                time.sleep(0.02)
            client = socket.create_connection(sock.getsockname(), timeout=10)
            client.sendall(("GET /entitas?q=%s HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
                            "X-Forwarded-For: %s\r\nSec-WebSocket-Version: 13\r\n"
                            "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n" % (SECRET, ADDRESS)).encode())
            client.recv(200)
            client.close()
            time.sleep(0.2)
        finally:
            server.should_exit = True
            thread.join(10)
    text = "\n".join(logs.lines)
    assert SECRET not in text and ADDRESS not in text, text


def test_ac1_a_provider_error_that_quotes_the_prompt_is_not_logged(monkeypatch):
    """Guard (passes at e9eb05d): the SummarizerError branch of QueryProcessor.answer had no test."""
    from newscrawler.core import safe_log
    from newscrawler.core.summarizer import SummarizerError
    from newscrawler.web.query_processor import QueryProcessor

    class Failing:
        name, priced = "fake", False

        def complete(self, prompt):
            raise SummarizerError("provider rejected prompt: %s" % SECRET)

    proc = QueryProcessor(SimpleNamespace(), SimpleNamespace(), summarizer=Failing(), usage=SimpleNamespace(),
                          rewriter=Failing(), hippo_graph=None)
    hit = {"n": 1, "source": "KONTAN", "title": "Judul", "posted_date": None, "text_content": "isi"}
    token = safe_log.in_web_request.set(True)
    try:
        with _capture("newscrawler.web.query_processor") as logs:
            proc.answer("apa %s?" % SECRET, [hit], [])
    finally:
        safe_log.in_web_request.reset(token)
    text = "\n".join(logs.lines)
    assert "rag answer failed" in text and SECRET not in text, text
