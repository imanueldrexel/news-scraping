"""SYS-375 (#775): calm phone home, shared spacing tokens and scripts/check_web_ux.py (AC1-AC3 offline).

AC1  one "Filter" button over the inline filters; only phones with scripting may hide them.
AC2  the /sidik form is named; the edition card says "Latest edition" unless the edition is today's (WIB).
AC3  the top bar is opaque where backdrop-filter is missing; the spacing tokens exist and are used.
AC4/AC5 are live checks: scripts/check_web_ux.py home | spacing.

No Postgres, no model, no network. Frozen at the red commit (.claude/qa-rules.md): add, never edit.
"""
import importlib.util
import json
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy, web_copy_en
from newscrawler.web.newsletter_pages import NewsletterStore
from newscrawler.web.site_stats import SiteStats
from tests.unit import test_sys245_acceptance

ROOT = Path(__file__).resolve().parents[2]
STYLE_CSS = ROOT / "newscrawler" / "web" / "static" / "style.css"
PAGE_JS = ROOT / "newscrawler" / "web" / "static" / "page.js"
CHECK_SCRIPT = ROOT / "scripts" / "check_web_ux.py"

LANGS = ["en", "id"]
COPY = {"en": web_copy_en, "id": web_copy}
WIB = timezone(timedelta(hours=7))
PHONE_MEDIA = ("max-width: 640px", "scripting: enabled")
FILTERS = {"filter-topic": "topic", "filter-source": "source", "filter-from": "date_from", "filter-to": "date_to"}
LATEST = {"en": "Latest edition", "id": "Edisi terbaru"}
TODAYS = {"en": "Today's Edition", "id": "Edisi Hari Ini"}


# ── a small DOM ──────────────────────────────────────────────────────────────

VOID = {"input", "br", "img", "meta", "link", "hr", "source", "path", "circle", "rect", "line"}


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = {"tag": "#root", "attrs": {}, "children": [], "text": []}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "attrs": {k: (v or "") for k, v in attrs}, "children": [], "text": []}
        self.stack[-1]["children"].append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1]["children"].append({"tag": tag, "attrs": dict(attrs), "children": [], "text": []})

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1]["text"].append(data)


def _tree(html):
    parser = _Tree()
    parser.feed(html)
    return parser.root


def _walk(node):
    yield node
    for child in node["children"]:
        yield from _walk(child)


def _text(node):
    return " ".join(" ".join(t for n in _walk(node) for t in n["text"]).split())


def _by_id(root, ident):
    found = [n for n in _walk(root) if n["attrs"].get("id") == ident]
    assert len(found) == 1, f"expected one #{ident}, got {len(found)}"
    return found[0]


# ── the app, offline ─────────────────────────────────────────────────────────

def _edition(iso_date):
    return {"date": iso_date, "dateline": "Senin", "title": "t", "market_strip": [], "lead_stories": [],
            "quick_hits": [], "article_count": 10, "outlet_count": 3, "format": "v2", "schema_version": "2.0"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    stats = SiteStats(articles=1000, portals=3, updated_wib=datetime(2026, 12, 16, 20, 16),
                      portal_options=(("KONTAN", "Kontan"),), rising_entities=(), active_portals=3,
                      total_portals=3)
    store = NewsletterStore(db_client=None, digests_dir=tmp_path)

    def _forbid(*_a, **_kw):
        raise AssertionError("no model on a GET")

    monkeypatch.setattr(app_mod, "_get_processor", _forbid)
    monkeypatch.setattr(app_mod, "_get_dense_repo", _forbid)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: store)

    def _get(lang, edition_date=None):
        for old in tmp_path.glob("*-edition.json"):
            old.unlink()
        iso = edition_date or (datetime.now(WIB).date() - timedelta(days=1)).isoformat()
        (tmp_path / f"{iso}-edition.json").write_text(json.dumps(_edition(iso)), encoding="utf-8")
        response = TestClient(app_mod.app, cookies={"ns2_lang": lang}).get("/")
        assert response.status_code == 200
        return response.text

    return _get


# ── CSS with its at-rule context (@supports is skipped by the SYS-245 parser) ─

def _rules(css, context=()):
    out, i = [], 0
    while True:
        open_idx = css.find("{", i)
        if open_idx == -1:
            return out
        header = " ".join(css[i:open_idx].split())
        depth, j = 1, open_idx + 1
        while j < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[j], 0)
            j += 1
        body, i = css[open_idx + 1:j - 1], j
        if header.startswith(("@media", "@supports")):
            out.extend(_rules(body, context + (header,)))
        elif not header.startswith("@"):
            out.append((context, header, test_sys245_acceptance._parse_declarations(body)))


def _css():
    return _rules(test_sys245_acceptance._strip_comments(STYLE_CSS.read_text(encoding="utf-8")))


def _subject(selector):
    """The last compound of a selector: the element the rule styles."""
    return re.split(r"[\s>+~]+", selector.strip())[-1]


def _styles(rule_selector, names):
    return any(re.search(re.escape(n) + r"(?![\w-])", _subject(s)) for s in rule_selector.split(",") for n in names)


# ── AC1 ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("lang", LANGS)
def test_ac1_one_filter_button_controls_the_inline_filters(home, lang):
    form = _by_id(_tree(home(lang)), "search-form")
    buttons = [n for n in _walk(form) if n["tag"] == "button" and "aria-expanded" in n["attrs"]]
    assert len(buttons) == 1, "one Filter button in #search-form"
    button = buttons[0]
    assert button["attrs"]["aria-expanded"] == "false"
    assert button["attrs"].get("type") == "button", "a tap must not submit the question"
    # "Filters" in English: SYS-344 forbids the two copy tables from holding the same string.
    assert _text(button) == {"en": "Filters", "id": "Filter"}[lang] == COPY[lang].FILTER_TOGGLE

    panel = _by_id(form, button["attrs"]["aria-controls"])
    assert button not in list(_walk(panel)), "the button must stay when the filters fold"
    inside = list(_walk(panel))
    for ident, name in FILTERS.items():
        assert _by_id(panel, ident)["attrs"]["name"] == name
    radios = [n for n in inside if n["tag"] == "input" and n["attrs"].get("name") == "rentang"]
    assert [r["attrs"]["value"] for r in radios] == ["", "7", "30", "custom"]
    chips = _by_id(form, "active-filters")
    assert chips not in inside, "a chosen filter stays named after folding"
    assert not [n for n in _walk(form) if n["tag"] == "details"]


def test_ac1_only_phones_with_scripting_hide_the_filters():
    names = (".filter-bar", "#filter-panel", ".filter-controls", ".field-inline", ".rentang-group", ".chips")
    hiding = [(ctx, sel) for ctx, sel, decls in _css() if _styles(sel, names)
              and any((p == "display" and v.startswith("none")) or (p == "visibility" and v.startswith("hidden"))
                      for p, v in decls) and "::-webkit-scrollbar" not in sel]
    assert hiding, "phones must fold the filters"
    for ctx, sel in hiding:
        media = " ".join(ctx)
        assert all(part in media for part in PHONE_MEDIA), f"{sel} hides the filters under {ctx!r}"


def test_ac1_the_button_shows_only_where_the_filters_fold():
    rules = [(ctx, decls) for ctx, sel, decls in _css() if _styles(sel, (".filter-toggle",))]
    assert any(not ctx and dict(decls).get("display") == "none" for ctx, decls in rules), "hidden by default"
    shown = [ctx for ctx, decls in rules if dict(decls).get("display", "none") != "none"]
    assert shown
    for ctx in shown:
        assert all(part in " ".join(ctx) for part in PHONE_MEDIA), ctx


def test_ac1_page_js_flips_aria_expanded():
    js = PAGE_JS.read_text(encoding="utf-8")
    assert "data-filter-toggle" in js
    assert re.search(r"""setAttribute\(\s*["']aria-expanded["']""", js)


# ── AC2 ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("lang", LANGS)
def test_ac2_the_fingerprint_form_is_named(home, lang):
    root = _tree(home(lang))
    forms = [n for n in _walk(root) if n["tag"] == "form" and n["attrs"].get("action") == "/sidik"]
    assert len(forms) == 1
    form = forms[0]
    assert form["attrs"].get("method", "get").lower() == "get"
    assert not [k for n in _walk(form) for k in n["attrs"] if k.startswith("hx-")]
    field = [n for n in _walk(form) if n["tag"] == "input" and n["attrs"].get("name") == "url"][0]
    assert field["attrs"].get("placeholder") == "https://…"
    labels = [n for n in _walk(form) if n["tag"] == "label" and n["attrs"].get("for") == field["attrs"]["id"]]
    assert len(labels) == 1 and COPY[lang].SIDIK_HEADING in _text(labels[0])
    assert "visually-hidden" not in labels[0]["attrs"].get("class", "")


def _card_text(html):
    return _text(_by_id(_tree(html), "home-edition-card"))


@pytest.mark.parametrize("lang", LANGS)
def test_ac2_an_older_edition_is_the_latest_not_todays(home, lang):
    card = _card_text(home(lang))
    assert LATEST[lang] in card and TODAYS[lang] not in card


@pytest.mark.parametrize("lang", LANGS)
def test_ac2_todays_edition_says_today(home, lang):
    card = _card_text(home(lang, datetime.now(WIB).date().isoformat()))
    assert TODAYS[lang] in card and LATEST[lang] not in card


@pytest.mark.parametrize("edition_date, expected", [("2026-12-16", "Today's Edition"), ("2026-12-15", "Latest edition")])
def test_ac2_today_is_the_wib_day_not_the_utc_day(home, monkeypatch, edition_date, expected):
    instant = datetime(2026, 12, 15, 17, 30, tzinfo=timezone.utc)      # 16 December, 00:30 WIB

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(app_mod, "datetime", _Clock, raising=False)
    assert expected in _card_text(home("en", edition_date))


def test_ac2_the_side_rail_keeps_todays_edition():
    assert web_copy_en.RAIL_EDISI_TODAY == "Today's Edition"
    assert web_copy.RAIL_EDISI_TODAY == "Edisi Hari Ini"


# ── AC3 (and the rail border of AC5) ─────────────────────────────────────────

def test_ac3_topbar_is_opaque_without_backdrop_filter():
    backgrounds = [(ctx, value) for ctx, sel, decls in _css() if sel == ".topbar"
                   for prop, value in decls if prop in ("background", "background-color")]
    outside = [v for ctx, v in backgrounds if not any(c.startswith("@supports") for c in ctx)]
    assert outside == ["var(--bg)"]
    inside = [(ctx, v) for ctx, v in backgrounds if any(c.startswith("@supports") for c in ctx)]
    assert inside and all("transparent" in v and any("backdrop-filter" in c for c in ctx) for ctx, v in inside)


@pytest.mark.parametrize("token", ["--gap-section", "--gap-block", "--page-top"])
def test_ac3_spacing_token_is_defined_and_used(token):
    rules = _css()
    assert any(sel == ":root" and not ctx and token in dict(decls) for ctx, sel, decls in rules)
    assert any(f"var({token})" in value for _ctx, _sel, decls in rules for _prop, value in decls)


def test_ac5_the_desktop_rail_counts_the_header_border():
    for selector in (".workbench-rail", ".context-inspector"):
        heights = [v for _ctx, sel, decls in _css() if sel == selector for p, v in decls if p == "min-height"]
        assert heights == ["calc(100vh - var(--topbar-h) - 1px)"], f"{selector}: {heights}"


# ── the live checker: its command line and its safety rails ──────────────────

def _checker():
    spec = importlib.util.spec_from_file_location("check_web_ux", CHECK_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("command", ["home", "spacing"])
def test_checker_has_both_subcommands(command):
    assert _checker().build_parser().parse_args([command]).command == command


def test_checker_server_env_has_no_ai_key_and_a_read_only_session():
    env = _checker().server_env({"DEEPSEEK_API_KEY": "k", "GEMINI_API_KEY": "k", "OPENAI_API_KEY": "k",
                                 "TELEGRAM_BOT_TOKEN": "t", "SUMOPOD_API_KEY": "k", "SOME_SECRET": "s",
                                 "POSTGRES_DB_PASS": "p", "PATH": "x", "PGOPTIONS": "-c jit=off"})
    assert not [k for k in env if re.search(r"KEY|TOKEN|SECRET", k)]
    assert env["POSTGRES_DB_PASS"] == "p" and env["PATH"] == "x"
    assert "default_transaction_read_only=on" in env["PGOPTIONS"]
    assert env["RAG_WARM_AT_STARTUP"] == "0"


def test_checker_never_takes_port_8000():
    with pytest.raises(SystemExit):
        _checker().build_parser().parse_args(["home", "--port", "8000"])
