"""SYS-280 (#589): /entitas/{id} 2-column editorial dossier shell and upgraded entity masthead.

Offline: SYS-262's fake timeline store, no DB, no FAISS, no network.
"""
import re
from datetime import date, timedelta
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy
from newscrawler.web import entity_pages
from tests.unit import test_rag_contrast, test_rag_page
from tests.unit.test_sys262_acceptance import AngleRow, TimelineFakeStore, TimelineWorld

TODAY = date.today()
LISTED, PERSON = 1, 2
MAIN_IDS = ("linimasa-section", "berita-section")
RAIL_IDS = ("aktivitas-section", "rail-section", "ksei-section")
JUMPS = MAIN_IDS + RAIL_IDS


class CountingStore:
    """Forwards to the fake store and records every method called, in order."""

    def __init__(self, inner):
        self._inner = inner
        self.calls = []

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if not callable(attr):
            return attr

        def wrapped(*args, **kwargs):
            self.calls.append(name)
            return attr(*args, **kwargs)
        return wrapped


@pytest.fixture
def env(monkeypatch, tmp_path):
    w = TimelineWorld()
    w.entity(LISTED, "Bank Central Asia", count=2316, ticker="BBCA")
    w.listed[LISTED] = ("BBCA", "Keuangan")
    w.entity(PERSON, "Sri Mulyani", "PERSON", count=300)
    w.article(10, "Bank Central Asia Bagikan Dividen", TODAY - timedelta(days=1), "Bank Central Asia membagikan dividen.")
    w.article(11, "Sri Mulyani Paparkan APBN", TODAY - timedelta(days=2), "Sri Mulyani memaparkan APBN.")
    w.mention(LISTED, 10)
    w.mention(PERSON, 11)
    for eid, sid in ((LISTED, 10), (PERSON, 11)):
        a = w.articles[sid]
        w.moment(eid, 500 + eid, a.posted_at, label=f"Momen {a.headline}",
                 angles=[AngleRow(f"atom-{sid}", sid, a.headline, a.link, a.source, a.posted_at)])
    store = CountingStore(TimelineFakeStore(w))

    def _forbid_faiss():
        raise AssertionError("/entitas/{id} must never load the FAISS processor")

    monkeypatch.setattr(app_mod, "_get_processor", _forbid_faiss)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store, raising=False)
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"}), w, store, tmp_path


class _Tree(HTMLParser):
    """For every element with an id: the classes of its ancestors, and the order ids open in."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self, html):
        super().__init__()
        self.stack, self.ancestors, self.order = [], {}, []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ancestors[a["id"]] = {c for _, cls in self.stack for c in cls}
            self.order.append(a["id"])
        if tag not in self.VOID:
            self.stack.append((tag, set((a.get("class") or "").split())))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return


def _masthead(html):
    m = re.search(r'<section\b[^>]*class="entity-head\b[^"]*"[^>]*>.*?</section>', html, re.S)
    assert m, "no entity masthead"
    return m.group(0)


def _pill(text, accent=False):
    cls = "badge-pill badge-accent" if accent else "badge-pill"
    return re.compile(rf'<span class="{cls}">\s*{re.escape(text)}\s*</span>')


# ── AC1 ──────────────────────────────────────────────────────────────────────


def test_ac1_masthead_breadcrumb_pills_cta_and_jump_links(env):
    client, _, _, _ = env
    html = client.get(f"/entitas/{LISTED}").text
    head = _masthead(html)

    assert 'href="/entitas"' in head, "no breadcrumb back to /entitas in the masthead"
    assert _pill(copy.ENTITY_KINDS["ORGANIZATION"]).search(head)
    assert _pill("BBCA", accent=True).search(head)
    assert _pill("Keuangan").search(head), "no sector pill"
    assert copy.ENTITY_ASK_ABOUT.format(name="Bank Central Asia") in head
    assert re.search(r'<a\b[^>]*href="/\?q=[^"]+"', head), "the ask CTA must link to /?q="
    for target in JUMPS:
        assert f'href="#{target}"' in head, f"no jump link to #{target}"
        assert f'id="{target}"' in html, f"jump target #{target} missing from the page"


# ── AC2 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("eid, listed", [(LISTED, True), (PERSON, False)])
def test_ac2_dossier_main_and_rail_columns(env, eid, listed):
    client, _, _, _ = env
    tree = _Tree(client.get(f"/entitas/{eid}").text)

    for target in MAIN_IDS:
        assert {"entity-dossier", "entity-main"} <= tree.ancestors.get(target, set()), f"#{target} not in .entity-main"
        assert "entity-rail" not in tree.ancestors[target]
    assert tree.order.index("linimasa-section") < tree.order.index("berita-section")
    rail_ids = RAIL_IDS if listed else RAIL_IDS[:2]
    for target in rail_ids:
        assert {"entity-dossier", "entity-rail"} <= tree.ancestors.get(target, set()), f"#{target} not in .entity-rail"
        assert "entity-main" not in tree.ancestors[target]
    if not listed:
        assert "ksei-section" not in tree.ancestors
        assert 'href="#ksei-section"' not in _masthead(client.get(f"/entitas/{eid}").text)


def test_ac2_route_reads_the_store_exactly_as_page_does(env):
    client, _, store, _ = env
    for eid in (LISTED, PERSON):
        store.calls.clear()
        assert client.get(f"/entitas/{eid}").status_code == 200
        route_calls = list(store.calls)
        store.calls.clear()
        entity_pages.page(store, eid, TODAY)
        assert route_calls == store.calls, "the dossier added store reads"


# ── AC3 ──────────────────────────────────────────────────────────────────────


def _assert_no_timeline(html):
    tree = _Tree(html)
    assert "linimasa-section" not in tree.ancestors
    assert 'href="#linimasa-section"' not in html
    main_ids = [i for i in tree.order if "entity-main" in tree.ancestors[i] and i.endswith("-section")]
    assert main_ids and main_ids[0] == "berita-section", main_ids


def test_ac3_disabled_flagged_and_empty_timeline_render_identically(env, monkeypatch):
    client, w, _, tmp_path = env
    url = f"/entitas/{LISTED}"

    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", False)
    disabled = client.get(url).text
    _assert_no_timeline(disabled)

    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)
    flag = tmp_path / "timeline_off.flag"
    flag.write_text("off", encoding="utf-8")
    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", flag)
    flagged = client.get(url).text

    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    w.moments = [m for m in w.moments if m[0] != LISTED]
    empty = client.get(url).text
    w.unbuilt = True
    unbuilt = client.get(url).text

    assert flagged == disabled
    assert empty == disabled
    assert unbuilt == disabled


# ── AC4 ──────────────────────────────────────────────────────────────────────


def test_ac4_templates_copy_tokens_and_no_faiss(env):
    client, _, _, _ = env
    checks = test_rag_page.TestTemplates()
    checks.test_no_template_turns_off_escaping()
    checks.test_no_literal_reader_text_in_templates()
    test_rag_page.TestCopyFormatters().test_every_copy_string_is_indonesian()

    source = (test_rag_page.TEMPLATES / "entitas.html").read_text(encoding="utf-8")
    for key in ("ENTITY_BREADCRUMB", "ENTITY_JUMP_LABEL", "ENTITY_KSEI"):
        assert f"copy.{key}" in source, f"{key} not rendered from web_copy"

    css = test_rag_contrast.CSS
    for rule in (r"\.entity-dossier\s*\{", r"\.entity-main\b", r"\.entity-rail\b", r"\.jump-pill\b",
                 r"\.entity-breadcrumb\b"):
        assert re.search(rule, css), f"style.css has no {rule} rule"
    test_rag_contrast.test_no_literal_colour_outside_the_token_blocks()
    test_rag_contrast.test_both_dark_blocks_agree_and_define_every_light_token()
    test_rag_contrast.test_focus_is_visible_on_every_control()
    for theme in ("light", "dark"):
        for fg, bg in test_rag_contrast.TEXT_PAIRS:
            test_rag_contrast.test_text_contrast(theme, fg, bg)
        for fg, bg in test_rag_contrast.NON_TEXT_PAIRS:
            test_rag_contrast.test_non_text_contrast(theme, fg, bg)

    # The fixture's _get_processor raises: every render below proves the page never loads FAISS.
    for eid in (LISTED, PERSON):
        html = client.get(f"/entitas/{eid}").text
        test_rag_page._assert_labelled(html)
        assert test_rag_page._reader_leaks(html) == []
