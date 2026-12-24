"""SYS-354 (#728, ADR-057): gzip for the /jaringan JSON and its static script, and for nothing else.

A pure-ASGI wrapper: for `/api/jaringan/*` and `/static/jaringan.js` a client that accepts gzip gets a gzipped body
(Starlette's `GZipMiddleware`), anyone else the plain one; both carry `Vary: Accept-Encoding`, so a cache never
serves one to the other. Every other route passes through untouched.
"""
from starlette.datastructures import MutableHeaders
from starlette.middleware.gzip import GZipMiddleware

PREFIXES = ("/api/jaringan/",)
EXACT = frozenset({"/static/jaringan.js"})
MIN_SIZE = 500
LEVEL = 4                          # 9 (the default) costs ~90 ms on a 2,000-node ego graph (628 KB) for 8% fewer bytes


class JaringanGzipMiddleware:
    def __init__(self, app, minimum_size: int = MIN_SIZE):
        self.app = app
        self._gzip = GZipMiddleware(app, minimum_size=minimum_size, compresslevel=LEVEL)

    @staticmethod
    def _wanted(path: str) -> bool:
        return path in EXACT or path.startswith(PREFIXES)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self._wanted(scope.get("path", "")):
            return await self.app(scope, receive, send)
        accepts = dict(scope.get("headers") or []).get(b"accept-encoding", b"").decode("latin-1").lower()
        if "gzip" in accepts:
            return await self._gzip(scope, receive, send)

        async def plain(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).add_vary_header("Accept-Encoding")
            await send(message)

        return await self.app(scope, receive, plain)
