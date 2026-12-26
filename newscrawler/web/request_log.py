"""SYS-361 (#742): the web server's own request line: time, method, route template, status and milliseconds.

No client address, no query string and no path value; uvicorn's access log is switched off. An unhandled error is
logged here (type and frames) and answered with a plain 500, so no server layer prints its message.

Guard for every other log call, present or future, made while a request is handled: the words the visitor sent (path,
query, form or JSON body, header values) are cut out of the message, and an exception is reduced to type and frames.
Jobs never import this module, so their messages stay whole.
"""
import contextvars
import json
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl

from starlette.responses import PlainTextResponse
from starlette.routing import Match

from newscrawler.core import safe_log

logger = logging.getLogger("newscrawler.web.request")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    logger.addHandler(logging.StreamHandler(sys.stdout))
logging.getLogger("uvicorn.access").disabled = True      # it writes the address and the query string
# A websocket handshake writes both as well (uvicorn's line, and at DEBUG the websockets library's header dump), to
# uvicorn.error. No route here uses websockets and the launcher says --ws none; for any other start of this app, drop
# every record written from a websockets package.
logging.getLogger("uvicorn.error").addFilter(lambda record: "websockets" not in Path(record.pathname).parts)

BODY_LIMIT = 65536
_request = contextvars.ContextVar("web_log_request", default=None)      # (scope, the body read so far)


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, (dict, list)):
        for child in node.values() if isinstance(node, dict) else node:
            yield from _strings(child)


def _sent_words(scope, body) -> set:
    """What a log line must not repeat. Words of 4 or more characters that are not only digits, and whole header
    values. The route's own literal parts are not the visitor's."""
    text = bytes(body).decode("utf-8", "replace")
    try:
        sent = list(_strings(json.loads(text)))
    except (ValueError, RecursionError):
        sent = [v for _, v in parse_qsl(text)] or [text]
    sent += [v for _, v in parse_qsl(scope.get("query_string", b"").decode("latin-1"))]
    literal = set(re.sub(r"\{[^}]*\}", " ", route_template(scope)).split("/"))
    sent += [part for part in scope.get("path", "").split("/") if part not in literal]
    words = {w for value in sent for w in re.findall(r"\w{4,}", value) if not w.isdigit()}
    return words | {v.decode("latin-1") for _, v in scope.get("headers", ()) if len(v) >= 4}


def _withhold(record, scope, body):
    if isinstance(record.args, tuple):
        record.args = tuple(safe_log.error_type(a) if isinstance(a, BaseException) else a for a in record.args)
    if isinstance(record.msg, BaseException):
        record.msg = safe_log.error_type(record.msg)
    trace = ""
    if record.exc_info and record.exc_info[1] is not None:
        trace = "\n%s\n%s" % (safe_log.error_type(record.exc_info[1]), safe_log.frames(record.exc_info[1]))
        record.exc_info = None
    try:
        text = record.getMessage()
    except Exception:  # noqa: BLE001 -- a bad format string would make logging print the raw arguments
        record.msg, record.args = str(record.msg), ()
        text = record.msg
    words = sorted(_sent_words(scope, body), key=len, reverse=True)
    clean = re.sub("|".join(map(re.escape, words)), "(withheld)", text, flags=re.I) if words else text
    if trace or clean != text:
        record.msg, record.args = clean + trace, ()


_make_record = logging.getLogRecordFactory()


def _guarded_record(*args, **kwargs):
    record = _make_record(*args, **kwargs)
    held = _request.get()
    if held is not None and record.name != logger.name:      # the request line holds no sent value by construction
        _withhold(record, *held)
    return record


logging.setLogRecordFactory(_guarded_record)

METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


def route_template(scope) -> str:
    """The matching route's path pattern, or "-": never the path the visitor sent."""
    partial = "-"                                        # the path exists, for another method
    for route in getattr(scope.get("app"), "routes", ()):
        match, _ = route.matches(dict(scope))
        if match == Match.FULL:
            return route.path
        if match == Match.PARTIAL and partial == "-":
            partial = route.path
    return partial


class RequestLogMiddleware:
    def __init__(self, app, error_headers=None):
        self.app = app
        self.error_headers = dict(error_headers or {})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start = time.perf_counter()
        method = scope["method"] if scope["method"] in METHODS else "OTHER"
        route = route_template(scope)
        sent = {"status": None}
        body = bytearray()

        async def read():
            message = await receive()
            if len(body) < BODY_LIMIT:
                body.extend(message.get("body", b""))
            return message

        async def watch(message):
            if message["type"] == "http.response.start":
                sent["status"] = message["status"]
            await send(message)

        token = safe_log.in_web_request.set(True)
        held = _request.set((scope, body))
        try:
            await self.app(scope, read, watch)
        except Exception as e:  # noqa: BLE001 -- the last layer that may see the message
            logger.error("request failed: %s\n%s", safe_log.error_type(e), safe_log.frames(e))
            if sent["status"] is not None:
                raise RuntimeError("response aborted after %s" % safe_log.error_type(e)) from None
            await PlainTextResponse("Internal Server Error", 500, headers=self.error_headers)(scope, receive, watch)
        finally:
            logger.info("%s %s %s %d %.0fms", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), method, route,
                        sent["status"] or 500, (time.perf_counter() - start) * 1000)
            _request.reset(held)
            safe_log.in_web_request.reset(token)
