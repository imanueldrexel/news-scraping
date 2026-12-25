"""SYS-361 (#742): the web server's own request line: time, method, route template, status and milliseconds.

No client address, no query string and no path value; uvicorn's access log is switched off. An unhandled error is
logged here (type and frames) and answered with a plain 500, so no server layer prints its message.
"""
import logging
import sys
import time
from datetime import datetime

from starlette.responses import PlainTextResponse
from starlette.routing import Match

from newscrawler.core import safe_log

logger = logging.getLogger("newscrawler.web.request")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    logger.addHandler(logging.StreamHandler(sys.stdout))
logging.getLogger("uvicorn.access").disabled = True      # it writes the address and the query string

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

        async def watch(message):
            if message["type"] == "http.response.start":
                sent["status"] = message["status"]
            await send(message)

        token = safe_log.in_web_request.set(True)
        try:
            await self.app(scope, receive, watch)
        except Exception as e:  # noqa: BLE001 -- the last layer that may see the message
            logger.error("request failed: %s\n%s", safe_log.error_type(e), safe_log.frames(e))
            if sent["status"] is not None:
                raise RuntimeError("response aborted after %s" % safe_log.error_type(e)) from None
            await PlainTextResponse("Internal Server Error", 500, headers=self.error_headers)(scope, receive, watch)
        finally:
            logger.info("%s %s %s %d %.0fms", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), method, route,
                        sent["status"] or 500, (time.perf_counter() - start) * 1000)
            safe_log.in_web_request.reset(token)
