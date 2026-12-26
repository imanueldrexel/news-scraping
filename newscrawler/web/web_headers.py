"""SYS-360 (#739), SYS-361: response headers for every page, and no API docs pages in public-safe mode.

A pure-ASGI wrapper. The Content-Security-Policy is report-only: a browser reports what it would block and blocks
nothing. The one inline script (the theme, in base.html) is allowed by its hash, computed from the template.
"""
import base64
import hashlib
import re
from pathlib import Path

from starlette.datastructures import MutableHeaders
from starlette.responses import PlainTextResponse

from newscrawler.core import public_safe

_BASE_TEMPLATE = Path(__file__).parent / "templates" / "base.html"
DOCS_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"})
FONT_PREFIX = "/static/fonts/"
FONT_CACHE = "public, max-age=31536000, immutable"       # a font's name carries its content hash


def _script_hashes() -> str:
    scripts = re.findall(r"<script>(.*?)</script>", _BASE_TEMPLATE.read_text(encoding="utf-8"), re.S)
    return " ".join("'sha256-%s'" % base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode()
                    for s in scripts)


CSP = "; ".join((
    "default-src 'self'",
    "script-src 'self' " + _script_hashes(),
    "style-src 'self' 'unsafe-inline'",        # bar widths are style attributes; htmx adds its indicator style
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "worker-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
))
HEADERS = {"Content-Security-Policy-Report-Only": CSP,
           "Referrer-Policy": "same-origin"}          # SYS-361: a search URL is not sent to another site


class HeadersMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")

        async def with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, text in HEADERS.items():
                    headers[name] = text
                if path.startswith(FONT_PREFIX) and path.endswith(".woff2") and message["status"] == 200:
                    headers["Cache-Control"] = FONT_CACHE
            await send(message)

        if path in DOCS_PATHS and public_safe.is_public_safe():
            return await PlainTextResponse("Not Found", status_code=404)(scope, receive, with_headers)
        await self.app(scope, receive, with_headers)
