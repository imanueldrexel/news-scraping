"""UI-chrome language for the web pages (SYS-344): `en` (default) or `id`.

Pure-ASGI middleware picks the language per request into a ContextVar:
    valid `?lang=` (en|id)  >  cookie `ns2_lang` (en|id)  >  default `en`
(an invalid `?lang=` falls back to `en`). A valid `?lang=` also sets the cookie.
`copy` is a proxy over the two copy tables (`core.web_copy` = id, `core.web_copy_en` = en); it
is registered as the Jinja global `copy`, so every `copy.X` in a template or builder resolves
in the active language. News content is never routed through here: it is not chrome.
The LLM prompt (`web/answer.py`) imports `core.web_copy` directly and so never changes.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Optional
from urllib.parse import parse_qsl, urlencode

from markupsafe import Markup

from newscrawler.core import web_copy as _copy_id
from newscrawler.core import web_copy_en as _copy_en

DEFAULT_LANG = "en"
LANGS = ("en", "id")
COOKIE_NAME = "ns2_lang"
COOKIE_MAX_AGE = 31536000
_TABLES = {"id": _copy_id, "en": _copy_en}
# Outside a web request (scripts, the JSON API, direct calls to a builder) nothing chose a language, and those
# callers have always been Indonesian; only a request defaults to DEFAULT_LANG (the middleware sets it).
NON_REQUEST_LANG = "id"
_lang: ContextVar[str] = ContextVar("ns2_lang", default=NON_REQUEST_LANG)


def current_lang() -> str:
    return _lang.get()


def set_lang(lang: str):
    """Set the active language (tests, scripts); returns the ContextVar token."""
    return _lang.set(lang if lang in LANGS else DEFAULT_LANG)


def reset_lang(token) -> None:
    _lang.reset(token)


@contextmanager
def pinned(lang: str):
    """Run a block in one language whatever the request asked (the JSON API stays Indonesian)."""
    token = set_lang(lang)
    try:
        yield
    finally:
        reset_lang(token)


class _CopyProxy:
    """`copy.NAME` -> the active table's NAME. Not a module, so nothing is bound at import time."""

    def __getattr__(self, name: str):
        return getattr(_TABLES[_lang.get()], name)

    def __dir__(self):
        return dir(_copy_id)


copy = _CopyProxy()


def other_lang(lang: Optional[str] = None) -> str:
    return "id" if (lang or current_lang()) == "en" else "en"


def lang_href(request, lang: str) -> str:
    """Server-rendered no-JS fallback of the toggle: the current path and query with `lang` replaced."""
    pairs = [(k, v) for k, v in parse_qsl(request.url.query, keep_blank_values=True) if k != "lang"]
    pairs.append(("lang", lang))
    return f"{request.url.path}?{urlencode(pairs)}"


def news_lang() -> Markup:
    """` lang="id"` for a container of news content while the chrome is English; '' otherwise
    (the `<html lang>` is already `id`)."""
    return Markup(' lang="id"') if current_lang() != "id" else Markup("")


def install(env) -> None:
    """Register the Jinja globals: copy, lang_code, lang_href, other_lang, news_lang."""
    env.globals["copy"] = copy
    env.globals["lang_code"] = current_lang
    env.globals["lang_href"] = lang_href
    env.globals["other_lang"] = other_lang
    env.globals["news_lang"] = news_lang


def _cookie_lang(headers) -> Optional[str]:
    for key, value in headers:
        if key == b"cookie":
            for part in value.decode("latin-1").split(";"):
                name, _, val = part.strip().partition("=")
                if name == COOKIE_NAME and val in LANGS:
                    return val
    return None


class LanguageMiddleware:
    """Pure ASGI (no BaseHTTPMiddleware: it would break the ContextVar for streamed responses)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        query = dict(parse_qsl(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True))
        asked = query.get("lang")
        if asked is not None:
            lang = asked if asked in LANGS else DEFAULT_LANG
        else:
            lang = _cookie_lang(scope.get("headers", ())) or DEFAULT_LANG
        set_cookie = asked in LANGS

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", ()))
                headers.append((b"vary", b"Cookie"))
                if set_cookie:
                    headers.append((b"set-cookie",
                                    f"{COOKIE_NAME}={asked}; Max-Age={COOKIE_MAX_AGE}; Path=/; SameSite=Lax".encode()))
                message = {**message, "headers": headers}
            await send(message)

        token = _lang.set(lang)
        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            _lang.reset(token)
