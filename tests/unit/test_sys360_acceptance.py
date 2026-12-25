"""SYS-360 (#739): no page loads anything from another host, and no docs pages in public.

AC1 no template, stylesheet or page script loads from another host; the font files and both OFL licences are hosted.
AC2 /docs, /redoc, /openapi.json and /docs/oauth2-redirect answer 404 when public-safe, 200 in the private view.
AC3 every response carries a report-only policy limited to this host; the inline theme script is hashed; no inline handler.

No DB, no network. The unit conftest runs private mode, so public-safe tests remove the flag themselves.
"""
import base64
import hashlib
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod

WEB = Path(app_mod.__file__).parent
TEMPLATES = sorted((WEB / "templates").glob("*.html"))
STATIC = WEB / "static"
FONTS = STATIC / "fonts"
DOCS_PATHS = ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"]


def _client():
    return TestClient(app_mod.app)


# ------------------------------------------------------------------------------------------------ AC1
def test_ac1_templates_load_nothing_from_another_host():
    for t in TEMPLATES:
        text = t.read_text(encoding="utf-8")
        for tag in re.findall(r"<(?:link|script|img|iframe|source|video|audio)\b[^>]*>", text):
            assert not re.search(r"""(?:src|href|srcset)\s*=\s*["'](?:https?:)?//""", tag), (t.name, tag)
        assert "fonts.googleapis" not in text and "fonts.gstatic" not in text, t.name


def test_ac1_stylesheets_and_page_scripts_load_nothing_from_another_host():
    for css in list(STATIC.glob("*.css")) + list(FONTS.glob("*.css")):
        text = css.read_text(encoding="utf-8")
        assert not re.search(r"""(?:url\(|@import)\s*["']?(?:https?:)?//""", text), css.name
    for name in ("page.js", "jaringan.js", "jaringan3d_page.js"):
        text = (STATIC / name).read_text(encoding="utf-8")
        assert not re.search(r"""(?:\.src\s*=\s*|fetch\(\s*|import\(\s*)["'](?:https?:)?//""", text), name


def test_ac1_every_font_the_stylesheet_names_is_hosted_with_its_licence():
    css = (FONTS / "fonts.css").read_text(encoding="utf-8")
    urls = set(re.findall(r"url\(([^)]+)\)", css))
    assert urls and all(u.startswith("/static/fonts/") and u.endswith(".woff2") for u in urls)
    for u in urls:
        data = (FONTS / u.rsplit("/", 1)[1]).read_bytes()
        assert data[:4] == b"wOF2", u
        assert u.endswith(hashlib.sha256(data).hexdigest()[:8] + ".woff2"), u      # the name is the content
    faces = set(re.findall(r"font-family: '([^']+)';[^}]*?font-weight: (\d+)", css))
    assert {("IBM Plex Sans", w) for w in ("400", "500", "600", "700")} <= faces
    assert {("Source Serif 4", w) for w in ("500", "600")} <= faces
    for name in ("OFL-IBMPlexSans.txt", "OFL-SourceSerif4.txt"):
        assert "SIL OPEN FONT LICENSE Version 1.1" in (FONTS / name).read_text(encoding="utf-8")
    assert '/static/fonts/fonts.css' in (WEB / "templates" / "base.html").read_text(encoding="utf-8")


def test_ac1_font_files_are_served_cacheable():
    name = next(FONTS.glob("ibm-plex-sans-latin-*.woff2")).name
    r = _client().get("/static/fonts/" + name)
    assert r.status_code == 200 and "max-age=31536000" in r.headers["cache-control"]


# ------------------------------------------------------------------------------------------------ AC2
@pytest.mark.parametrize("flag", [None, "1", "", "false"])
@pytest.mark.parametrize("path", DOCS_PATHS + ["/docs/"])
def test_ac2_docs_are_404_when_public_safe(monkeypatch, flag, path):
    if flag is None:
        monkeypatch.delenv("NUSARADAR_PUBLIC_SAFE", raising=False)
    else:
        monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", flag)
    assert _client().get(path).status_code == 404


@pytest.mark.parametrize("path", DOCS_PATHS)
def test_ac2_private_view_keeps_the_docs(monkeypatch, path):
    monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    assert _client().get(path).status_code == 200


# ------------------------------------------------------------------------------------------------ AC3
@pytest.mark.parametrize("path", ["/robots.txt", "/static/style.css", "/favicon.ico", "/tidak-ada"])
def test_ac3_every_response_carries_the_report_only_policy(path):
    headers = _client().get(path).headers
    policy = headers["content-security-policy-report-only"]
    assert "content-security-policy" not in headers                                  # report-only, nothing enforced
    directives = dict(d.strip().split(" ", 1) for d in policy.split(";") if d.strip())
    assert directives["default-src"] == "'self'"
    assert not re.search(r"https?:|//|\*", policy), policy
    assert "'unsafe-inline'" not in directives["script-src"] and "'unsafe-eval'" not in directives["script-src"]


def test_ac3_the_inline_theme_script_is_allowed_by_its_hash():
    base = (WEB / "templates" / "base.html").read_text(encoding="utf-8")
    [script] = re.findall(r"<script>(.*?)</script>", base, re.S)
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode()
    assert "'sha256-%s'" % digest in _client().get("/robots.txt").headers["content-security-policy-report-only"]


def test_ac3_no_template_has_an_inline_event_handler():
    for t in TEMPLATES:
        assert not re.search(r"<[a-zA-Z][^>]*\son[a-z]+\s*=", t.read_text(encoding="utf-8")), t.name
    assert re.search(r"""jaringan-controls[\s\S]{0,300}?["']submit["'][\s\S]{0,120}?preventDefault""",
                     (STATIC / "jaringan.js").read_text(encoding="utf-8"))
