"""SYS-244 (#528): Modern AI-search UI/UX redesign, two-way /entitas bridge, and smoother UX.

Tests run completely offline with fake stores and processors (no DB, no FAISS, no network).
"""
import re
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import comentions
from newscrawler.core import web_copy as copy
from newscrawler.web import answer as answer_text
from newscrawler.web import entity_pages
from newscrawler.web.query_processor import OK, AnswerResult
from newscrawler.web.session_manager import SessionManager
from newscrawler.web.turn_store import TurnStore
from tests.unit import test_rag_contrast, test_rag_page
from tests.unit.test_sys133_acceptance import EntityRow, FakeStore, World

TODAY = date.today()


class RichFakeStore(FakeStore):
    """Extends SYS-133's FakeStore with trending and per-article entity reads."""

    def __init__(self, world: World, recent_rows=None, top_rows=None, by_article=None):
        super().__init__(world)
        self._recent_rows = list(recent_rows or [])
        self._top_rows = list(top_rows or [])
        self._by_article = dict(by_article or {})

    def recent_top_entities(self, since: date, limit: int):
        return list(self._recent_rows)[:limit]

    def top_entities(self, limit: int):
        return list(self._top_rows)[:limit]

    def entities_for_articles(self, sitemap_ids):
        return {sid: list(self._by_article.get(sid, [])) for sid in sitemap_ids}


class RichFakeProcessor:
    def __init__(self, hits):
        self.hits = hits
        self.result = AnswerResult(
            OK,
            "Bank Indonesia menahan suku bunga acuan [1].",
            answer_text.parse("Bank Indonesia menahan suku bunga acuan [1].", len(hits)),
        )

    def retrieve(self, question, filters=None, today=None, history=()):
        return [dict(h) for h in self.hits]

    def answer(self, question, hits, history, today=None):
        return self.result


@pytest.fixture
def env(monkeypatch):
    w = World()
    w.entity(10, "Bank Indonesia", "ORGANIZATION", count=420)
    w.entity(11, "Sri Mulyani Indrawati", "PERSON", count=310)
    w.entity(12, "Otoritas Jasa Keuangan", "ORGANIZATION", count=260, aliases=["OJK"])
    w.article(101, "BI Tahan Suku Bunga Acuan", TODAY - timedelta(days=1), "Bank Indonesia memutuskan menahan bunga.")
    w.mention(10, 101)

    trending_rows = [
        EntityRow(10, "Bank Indonesia", "ORGANIZATION", 420, None),
        EntityRow(11, "Sri Mulyani Indrawati", "PERSON", 310, None),
    ]
    store = RichFakeStore(w, recent_rows=trending_rows, top_rows=trending_rows)

    hits = [
        {
            "n": 1,
            "sitemap_id": 101,
            "source": "KONTAN",
            "posted_at": 20261005,
            "posted_date": date(2026, 10, 5),
            "title": "BI Tahan Suku Bunga Acuan",
            "link": "https://www.kontan.co.id/news/bi-suku-bunga",
            "topic": "markets",
            "text_content": "Bank Indonesia menahan suku bunga acuan pada level 5,75 persen bulan ini.",
            "entities": [
                {"entity_id": 10, "name": "Bank Indonesia", "entity_type": "ORGANIZATION"},
                {"entity_id": 11, "name": "Sri Mulyani Indrawati", "entity_type": "PERSON"},
                {"entity_id": 12, "name": "Otoritas Jasa Keuangan", "entity_type": "ORGANIZATION"},
                {"entity_id": 13, "name": "KPK", "entity_type": "ORGANIZATION"},
                {"entity_id": 14, "name": "Bappenas", "entity_type": "ORGANIZATION"},
            ],
        },
    ]
    fake_proc = RichFakeProcessor(hits)
    fake_stats = SimpleNamespace(
        articles=95736,
        portals=29,
        updated_wib=datetime(2026, 10, 7, 20, 16),
        portal_options=(("CNBC", "CNBC Indonesia"), ("KONTAN", "Kontan")),
        trending_entities=tuple(trending_rows),
    )

    monkeypatch.setattr(app_mod, "_get_processor", lambda: fake_proc)
    monkeypatch.setattr(app_mod, "_refresh_faiss_if_stale", lambda: None)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: fake_stats))
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store, raising=False)
    monkeypatch.setattr(app_mod, "_turns", TurnStore())
    monkeypatch.setattr(app_mod, "_sessions", SessionManager())
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    return TestClient(app_mod.app), w, store, fake_proc


# ── AC1 ──────────────────────────────────────────────────────────────────────


def test_ac1_shared_header_theme_toggle_and_wcag_tokens(env):
    client, _, _, _ = env

    for path, active_href in (("/", "/"), ("/entitas", "/entitas"), ("/entitas/10", "/entitas")):
        html = client.get(path).text
        nav_match = re.search(r"<nav\b[^>]*>.*?</nav>", html, re.S)
        assert nav_match, f"{path}: missing persistent <nav> header"
        nav = nav_match.group(0)
        assert 'href="/"' in nav and 'href="/entitas"' in nav, f"{path}: nav must link both / and /entitas"

        active_links = re.findall(r'<a\b[^>]*aria-current="page"[^>]*>', nav)
        assert len(active_links) == 1, f"{path}: expected exactly one active nav link, got {active_links}"
        assert f'href="{active_href}"' in active_links[0], f"{path}: expected {active_href} to be active"

        assert "data-theme-toggle" in html, f"{path}: missing light/dark theme toggle button"
        assert '/static/page.js' in html, f"{path}: must load /static/page.js for theme toggle"

    # Verify WCAG 2.2 AA contrast & token invariants in style.css
    test_rag_contrast.test_both_dark_blocks_agree_and_define_every_light_token()
    test_rag_contrast.test_no_literal_colour_outside_the_token_blocks()
    test_rag_contrast.test_focus_is_visible_on_every_control()
    test_rag_contrast.test_the_search_indicator_is_hidden_at_rest()
    for theme in ("light", "dark"):
        for fg, bg in test_rag_contrast.TEXT_PAIRS:
            test_rag_contrast.test_text_contrast(theme, fg, bg)
        for fg, bg in test_rag_contrast.NON_TEXT_PAIRS:
            test_rag_contrast.test_non_text_contrast(theme, fg, bg)


# ── AC2 ──────────────────────────────────────────────────────────────────────


def test_ac2_trending_entities_strip_directory_and_htmx_live_search(env):
    client, _, _, _ = env

    # Main page `/` shows trending entity chips + browse link to /entitas
    home_html = client.get("/").text
    assert 'href="/entitas/10"' in home_html and "Bank Indonesia" in home_html
    assert 'href="/entitas/11"' in home_html and "Sri Mulyani Indrawati" in home_html
    assert 'href="/entitas"' in home_html

    # `/entitas` with empty q shows the popular entities directory
    dir_html = client.get("/entitas").text
    assert 'href="/entitas/10"' in dir_html and 'href="/entitas/11"' in dir_html

    # `/entitas?q=bank` with HX-Request: true returns ONLY the results fragment (no full document shell)
    frag = client.get("/entitas", params={"q": "bank"}, headers={"HX-Request": "true"}).text
    assert "<!DOCTYPE html>" not in frag and "<html" not in frag
    assert 'href="/entitas/10"' in frag
    assert 'href="/entitas/11"' not in frag

    # Full page `/entitas?q=bank` still returns full HTML with only matching entity links
    full = client.get("/entitas", params={"q": "bank"}).text
    assert "<!DOCTYPE html>" in full
    assert re.findall(r'href="/entitas/(\d+)"', full) == ["10"]


# ── AC3 ──────────────────────────────────────────────────────────────────────


def test_ac3_source_card_entity_chips_and_reverse_bridge_prefill(env):
    client, _, _, _ = env

    # Source cards show up to 4 clickable entity chips linking to /entitas/{id}
    turn_html = client.post(
        "/api/query/form",
        data={"query": "Bagaimana suku bunga BI?"},
        headers={"HX-Request": "true"},
    ).text
    for eid in (10, 11, 12, 13):
        assert f'href="/entitas/{eid}"' in turn_html, f"missing entity chip /entitas/{eid}"
    assert 'href="/entitas/14"' not in turn_html, "source card entity chips must be capped at 4"

    # Entity detail page includes a reverse bridge link `/?q=...` that prefills `#query-input` on `/`
    entity_html = client.get("/entitas/10").text
    bridge_match = re.search(r'href="(/\?q=[^"]+)"', entity_html)
    assert bridge_match, "entity detail page must include a reverse bridge link to /?q=..."
    bridge_href = bridge_match.group(1)
    q_values = parse_qs(urlparse(bridge_href).query).get("q", [])
    assert q_values and "Bank Indonesia" in q_values[0]

    prefilled_home = client.get(bridge_href).text
    input_match = re.search(r'<input\b[^>]*id="query-input"[^>]*>', prefilled_home)
    assert input_match and "Bank Indonesia" in input_match.group(0)


# ── AC4 ──────────────────────────────────────────────────────────────────────


def test_ac4_unified_command_box_skeleton_copy_button_and_template_invariants(env):
    client, _, _, _ = env

    # Unified command box keeps filter controls inline (not hidden in <details class="filters">)
    home_html = client.get("/").text
    form_match = re.search(r'<form\b[^>]*id="search-form"[^>]*>.*?</form>', home_html, re.S)
    assert form_match, "missing #search-form"
    form_html = form_match.group(0)
    assert '<details class="filters"' not in form_html, "filters should be inline in the command box, not <details>"
    for control in ('id="filter-topic"', 'id="filter-source"', 'name="rentang"', 'id="filter-from"', 'id="filter-to"'):
        assert control in form_html

    # Pending answer renders a structured skeleton loader with aria-busy="true"
    turn_html = client.post(
        "/api/query/form",
        data={"query": "Bagaimana suku bunga BI?"},
        headers={"HX-Request": "true"},
    ).text
    assert 'aria-busy="true"' in turn_html and "skeleton" in turn_html

    # Completed ok answer renders a labelled copy button
    turn_id = re.search(r'hx-post="/api/answer/([0-9a-f]+)"', turn_html).group(1)
    answer_html = client.post(f"/api/answer/{turn_id}", headers={"HX-Request": "true"}).text
    assert "data-copy-answer" in answer_html

    # Existing template, copy, and accessibility invariants still hold across all pages and fragments
    checks = test_rag_page.TestTemplates()
    checks.test_no_template_turns_off_escaping()
    checks.test_no_literal_reader_text_in_templates()
    test_rag_page.TestCopyFormatters().test_every_copy_string_is_indonesian()
    for html in (home_html, client.get("/entitas").text, client.get("/entitas/10").text, turn_html, answer_html):
        test_rag_page._assert_labelled(html)
        assert test_rag_page._reader_leaks(html) == []


# ── AC5 ──────────────────────────────────────────────────────────────────────


def test_ac5_trending_and_article_entity_filtering_and_no_faiss_on_entitas(monkeypatch):
    assert hasattr(entity_pages, "trending"), "entity_pages.trending must exist"
    assert hasattr(entity_pages, "article_entities"), "entity_pages.article_entities must exist"

    credited_id = next(iter(comentions.load_credited_source_ids()), 9999)
    monkeypatch.setattr(comentions, "load_credited_source_ids", lambda: frozenset({credited_id}))

    w = World()
    mixed_recent = [
        EntityRow(credited_id, "Antara", "ORGANIZATION", 900, None),
        EntityRow(201, "Jakarta", "LOCATION", 800, None),
        EntityRow(202, "MF", "PERSON", 700, None),
        EntityRow(203, "Bank Indonesia", "ORGANIZATION", 500, None),
        EntityRow(204, "Sri Mulyani", "PERSON", 400, None),
    ]
    fallback_top = [
        EntityRow(credited_id, "Antara", "ORGANIZATION", 9000, None),
        EntityRow(205, "OJK", "ORGANIZATION", 600, None),
        EntityRow(206, "S.", "PERSON", 550, None),
    ]
    by_article = {
        500: [
            EntityRow(credited_id, "Antara", "ORGANIZATION", 900, None),
            EntityRow(201, "Jakarta", "LOCATION", 800, None),
            EntityRow(202, "MF", "PERSON", 700, None),
            EntityRow(203, "Bank Indonesia", "ORGANIZATION", 500, None),
            EntityRow(204, "Sri Mulyani", "PERSON", 400, None),
            EntityRow(205, "OJK", "ORGANIZATION", 300, None),
            EntityRow(207, "KPK", "ORGANIZATION", 200, None),
            EntityRow(208, "Bappenas", "ORGANIZATION", 100, None),
        ]
    }

    # Recent trending excludes credited sources, locations, and initials-only persons
    store_recent = RichFakeStore(w, recent_rows=mixed_recent, top_rows=fallback_top, by_article=by_article)
    got_recent = entity_pages.trending(store_recent, TODAY, limit=10)
    assert [r.entity_id for r in got_recent] == [203, 204]

    # Empty recent mentions falls back to top_entities (still filtered)
    store_empty_recent = RichFakeStore(w, recent_rows=[], top_rows=fallback_top, by_article=by_article)
    got_fallback = entity_pages.trending(store_empty_recent, TODAY, limit=10)
    assert [r.entity_id for r in got_fallback] == [205]

    # Per-article entity mapping filters and caps at limit_per_article
    got_by_article = entity_pages.article_entities(store_recent, [500], limit_per_article=4)
    assert [e["entity_id"] for e in got_by_article[500]] == [203, 204, 205, 207]

    # /entitas routes must never touch FAISS (_get_processor)
    w.entity(203, "Bank Indonesia", "ORGANIZATION", count=500)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store_recent, raising=False)

    def _forbid_faiss():
        raise AssertionError("FAISS processor must not be loaded by /entitas routes")

    monkeypatch.setattr(app_mod, "_get_processor", _forbid_faiss)
    client = TestClient(app_mod.app)
    assert client.get("/entitas").status_code == 200
    assert client.get("/entitas", params={"q": "bank"}, headers={"HX-Request": "true"}).status_code == 200
    assert client.get("/entitas/203").status_code == 200
