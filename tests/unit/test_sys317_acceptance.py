"""SYS-317 (#676): Mobile web parity & rearranged layout across all 5 routes (AC1-AC4).

Offline unit acceptance tests via FastAPI TestClient + CSS/JS static assertions.
Never loads MiniLM/Qdrant/e5-large, never touches Postgres or 127.0.0.1:8000.
"""
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
from types import SimpleNamespace
from typing import Optional

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy
from newscrawler.core.link_graph import Groups
from newscrawler.web import entity_pages
from newscrawler.web.entity_pages import EntityRow, HolderRow, PairRow
from newscrawler.web.newsletter_pages import NewsletterStore
from newscrawler.web.site_stats import SiteStats
from tests.unit import test_rag_contrast, test_rag_page, test_sys245_acceptance, test_web_copy
from tests.unit.test_sys262_acceptance import AngleRow, TimelineFakeStore, TimelineWorld

TEMPLATES_DIR = Path(app_mod.__file__).parent / "templates"
STYLE_CSS = Path(app_mod.__file__).parent / "static" / "style.css"
PAGE_JS = Path(app_mod.__file__).parent / "static" / "page.js"

TODAY = date.today()
FIRST_WEEK = TODAY - timedelta(days=TODAY.weekday()) - timedelta(weeks=entity_pages.WEEKS - 1)
AS_OF = date(2026, 12, 16)

EDITION_DEC = {
    "date": "2026-12-16",
    "title": "Ringkasan Berita 5 Menit",
    "dateline": "Rabu, 16 Desember 2026",
    "hook": "Bank Indonesia menahan suku bunga acuan sementara pasar saham menguat.",
    "sixty_seconds": ["IHSG ditutup menguat di atas 7.300."],
    "market_strip": [
        {
            "symbol": "IHSG",
            "label": "IHSG",
            "value": "7.340,25",
            "change": "+0,42%",
            "change_pct": 0.42,
            "direction": "up",
            "source_url": "https://www.kontan.co.id/news/ihsg",
            "source_name": "Kontan",
            "verified_by_lake": True,
            "as_of": "2026-12-16",
        },
        {
            "symbol": "USDIDR",
            "label": "USD/IDR",
            "value": "16.120",
            "change": "-0,18%",
            "change_pct": -0.18,
            "direction": "down",
            "source_url": "https://www.kontan.co.id/news/rupiah",
            "source_name": "Kontan",
            "verified_by_lake": True,
            "as_of": "2026-12-16",
        },
    ],
    "lead_stories": [
        {
            "id": 1,
            "topic": "markets",
            "section_name": "Pasar",
            "judul": "Saham Perbankan Besar Menopang Kenaikan IHSG",
            "inti": "Aliran dana asing kembali masuk ke saham perbankan.",
            "poin": ["BBCA mencatat transaksi bersih asing tertinggi."],
            "mengapa_penting": "Minat investor asing menjaga likuiditas pasar domestik.",
            "portals": 3,
            "sources": [
                {
                    "outlet": "Kontan",
                    "url": "https://www.kontan.co.id/news/bbca",
                    "headline": "Asing Borong BBCA",
                    "sitemap_id": 1001,
                }
            ],
            "terkait_tickers": ["BBCA"],
            "is_arc": False,
        }
    ],
    "quick_hits": [
        {
            "topic": "economy",
            "section_name": "Ekonomi",
            "headline": "Inflasi inti November tetap terkendali.",
            "outlet": "Bisnis.com",
            "url": "https://ekonomi.bisnis.com/read/inflasi",
        }
    ],
    "article_count": 420,
    "outlet_count": 24,
    "footer": "Disusun dari 420 artikel lintas 24 portal berita Indonesia.",
    "format": "v2",
    "schema_version": "2.0",
}

EDITION_NOV = {
    "date": "2026-11-28",
    "title": "Ringkasan Berita 5 Menit",
    "dateline": "Sabtu, 28 November 2026",
    "hook": "Surplus perdagangan berlanjut di akhir November.",
    "sixty_seconds": ["Ekspor komoditas menopang neraca dagang."],
    "market_strip": [],
    "lead_stories": [],
    "quick_hits": [],
    "article_count": 310,
    "outlet_count": 22,
    "footer": "Disusun dari 310 artikel lintas 22 portal berita Indonesia.",
    "format": "v2",
    "schema_version": "2.0",
}

HOLDERS = [
    HolderRow("PT Dwimuria Investama Andalan", 54.94, AS_OF),
    HolderRow("Publik Masyarakat", 45.06, AS_OF),
]


def _css_rules():
    css = test_sys245_acceptance._strip_comments(STYLE_CSS.read_text(encoding="utf-8"))
    return test_sys245_acceptance._parse_rules(css)


def _find_decls(rules, selector_sub: str, prop: str, media_sub: Optional[str] = None):
    out = []
    for media, selector, decls in rules:
        if media_sub is not None and media_sub.lower() not in (media or "").lower():
            continue
        selectors = [s.strip() for s in selector.split(",")]
        if any(selector_sub in s for s in selectors):
            for p, v in decls:
                if p.lower() == prop.lower():
                    out.append((media or "<root>", selector, v.strip()))
    return out


def _px_value(val: str) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(px|rem)\b", val.lower())
    if not m:
        return None
    num = float(m.group(1))
    return num * 16.0 if m.group(2) == "rem" else num


class _MobileEntityStore(TimelineFakeStore):
    def search(self, q: str):
        needle = q.strip().casefold()
        out = []
        for eid, (name, etype, count, ticker) in self.w.entities.items():
            if etype not in entity_pages.PAGE_TYPES:
                continue
            t_low = (ticker or "").casefold()
            if needle in name.casefold() or (t_low and needle in t_low):
                out.append(EntityRow(eid, name, etype, count, ticker))
        return sorted(out, key=lambda r: (-r.mention_count, r.name))

    def ksei_holders(self, eid):
        return HOLDERS if eid == 10 else []

    def listed_entities(self, ids):
        return {i: ("PT Global Digital Niaga Tbk", "BELI") for i in ids if i == 12}

    def comention_pairs(self, eid, limit):
        return [PairRow(11, "Sri Mulyani", "PERSON", 9)] if eid == 10 else []

    def shared_articles(self, eid, others, since):
        return {11: [self.w.articles[20]]} if eid == 10 else {}

    def rising_entities(self, as_of):
        return [entity_pages.RisingRow(10, "Bank Central Asia", "ORGANIZATION", "BBCA", 25, 2)]

    def recent_article_ids(self, ids, as_of):
        return {}

    def listed_issuers(self, limit=40):
        return [entity_pages.ListedIssuerRow(10, "Bank Central Asia", "BBCA", "Keuangan", 2316)]

    def macro_leaders_7d(self, today, limit=30, kind=""):
        return [EntityRow(10, "Bank Central Asia", "ORGANIZATION", 42, "BBCA")]


@pytest.fixture
def mobile_env(tmp_path, monkeypatch):
    (tmp_path / "2026-12-16-edition.json").write_text(
        json.dumps(EDITION_DEC, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (tmp_path / "2026-11-28-edition.json").write_text(
        json.dumps(EDITION_NOV, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    newsletter_store = NewsletterStore(db_client=None, digests_dir=tmp_path)
    newsletter_store.resolve_entity_links = lambda tickers: {"BBCA": 10}

    world = TimelineWorld()
    world.entity(10, "Bank Central Asia", "ORGANIZATION", count=2316, ticker="BBCA")
    world.listed[10] = ("BBCA", "Keuangan")
    world.entity(11, "Sri Mulyani", "PERSON", count=410)
    world.entity(12, "PT Global Digital Niaga Tbk", "ORGANIZATION", count=180, ticker="BELI")

    sid = 100
    for k, n in ((0, 1), (10, 4), (entity_pages.WEEKS - 1, 2)):
        for _ in range(n):
            world.article(sid, f"Bank Central Asia Kabar {sid}", FIRST_WEEK + timedelta(weeks=k), "Bank Central Asia.")
            world.mention(10, sid)
            sid += 1
    world.article(20, "Bank Central Asia dan Sri Mulyani Bahas Dividen", TODAY - timedelta(days=1), "Bank Central Asia.")
    world.mention(10, 20)
    world.mention(11, 20)
    world.moment(
        10,
        701,
        AS_OF,
        label=None,
        n_articles=1,
        n_outlets=1,
        angles=[
            AngleRow(
                "atom-701",
                7010,
                "Asing Borong Saham BBCA di Tengah Penguatan IHSG",
                "https://www.kontan.co.id/news/bbca",
                "KONTAN",
                AS_OF,
            )
        ],
    )
    entity_store = _MobileEntityStore(world)
    stats = SiteStats(
        articles=95736,
        portals=29,
        updated_wib=datetime(2026, 12, 16, 20, 16),
        portal_options=(("KONTAN", "Kontan"),),
        rising_entities=(EntityRow(10, "Bank Central Asia", "ORGANIZATION", 2316, "BBCA"),),
        active_portals=27,
        total_portals=29,
    )

    def _forbid_ml(*_a, **_kw):
        raise AssertionError("ML / dense / QueryProcessor must not load on GET routes")

    monkeypatch.setattr(app_mod, "_get_processor", _forbid_ml)
    monkeypatch.setattr(app_mod, "_get_dense_repo", _forbid_ml)
    monkeypatch.setattr(app_mod.dense_backend, "load_encoder", _forbid_ml)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: newsletter_store)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: entity_store)
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)
    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    monkeypatch.setattr(entity_pages.comentions, "load_credited_source_ids", lambda *a, **k: frozenset())
    monkeypatch.setattr(entity_pages, "build_groups", lambda edges: Groups([frozenset({10, 12})], []))

    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


class TestAC1MobileOverlaysAndScrolling:
    def test_ac1_inspector_bottom_sheet_scrollable_with_sticky_grabber_and_44px_controls(self):
        rules = _css_rules()

        max_heights = _find_decls(rules, ".context-inspector", "max-height", media_sub="1023px")
        assert any("84dvh" in val for _, _, val in max_heights), (
            f"Expected .context-inspector max-height: 84dvh at <=1023px, got {max_heights}"
        )

        overflow_blocks = _find_decls(rules, ".context-inspector", "overflow-block", media_sub="1023px")
        assert any("auto" in val for _, _, val in overflow_blocks), (
            f"Expected .context-inspector overflow-block: auto at <=1023px, got {overflow_blocks}"
        )

        header_pos = _find_decls(rules, ".inspector-header", "position", media_sub="1023px")
        assert any(val == "sticky" for _, _, val in header_pos), (
            f"Expected sticky .inspector-header at <=1023px, got {header_pos}"
        )

        grabber = _find_decls(rules, ".context-inspector::before", "content", media_sub="1023px")
        assert grabber, "Expected .context-inspector::before grabber bar at <=1023px"

        for sel in (".inspector-close-btn", ".omni-close-btn"):
            widths = _find_decls(rules, sel, "width") + _find_decls(rules, sel, "min-width")
            heights = _find_decls(rules, sel, "height") + _find_decls(rules, sel, "min-height")
            assert any((_px_value(v) or 0) >= 44 for _, _, v in widths), f"{sel} must be >=44px wide: {widths}"
            assert any((_px_value(v) or 0) >= 44 for _, _, v in heights), f"{sel} must be >=44px tall: {heights}"

        for sel in (".topbar-omni-btn", ".theme-toggle"):
            widths = _find_decls(rules, sel, "width", media_sub="640px") + _find_decls(rules, sel, "min-width", media_sub="640px")
            heights = _find_decls(rules, sel, "height", media_sub="640px") + _find_decls(rules, sel, "min-height", media_sub="640px")
            assert any((_px_value(v) or 0) >= 44 for _, _, v in widths), f"{sel} must be >=44px wide on mobile: {widths}"
            assert any((_px_value(v) or 0) >= 44 for _, _, v in heights), f"{sel} must be >=44px tall on mobile: {heights}"

    def test_ac1_omni_modal_mobile_top_pinned_16px_input_and_scrollable_results(self):
        rules = _css_rules()

        omni_scroll = _find_decls(rules, ".omni-results", "overflow-block")
        assert any("auto" in val for _, _, val in omni_scroll), (
            f"Expected .omni-results overflow-block: auto, got {omni_scroll}"
        )

        input_fonts = _find_decls(rules, ".omni-input", "font-size")
        assert any((_px_value(v) or 0) >= 16 for _, _, v in input_fonts), (
            f"Expected .omni-input font-size >= 16px (1rem) to prevent iOS zoom, got {input_fonts}"
        )

        panel_mobile_max = _find_decls(rules, ".omni-panel", "max-height", media_sub="640px")
        assert any("dvh" in val for _, _, val in panel_mobile_max), (
            f"Expected .omni-panel dvh max-height at <=640px, got {panel_mobile_max}"
        )

        modal_mobile_pad = _find_decls(rules, ".omni-modal", "padding", media_sub="640px")
        assert modal_mobile_pad, "Expected top-pinned mobile .omni-modal padding at <=640px"

    def test_ac1_body_overlay_scroll_lock_focus_restore_and_sys245_untouched(self):
        rules = _css_rules()
        lock_decls = _find_decls(rules, "body.is-overlay-open", "overflow")
        assert any(val == "hidden" for _, _, val in lock_decls), (
            f"Expected body.is-overlay-open {{ overflow: hidden }}, got {lock_decls}"
        )

        js = PAGE_JS.read_text(encoding="utf-8")
        assert "is-overlay-open" in js, "page.js must toggle body.is-overlay-open"
        assert "activeElement" in js, "page.js must capture activeElement for focus restore on overlay close"

        test_sys245_acceptance.test_ac1_no_nested_scroll_containers()


class TestAC2MobileShellParity:
    def test_ac2_mobile_nav_has_four_tabs_with_direct_hari_ini_on_all_five_routes(self, mobile_env):
        for path in ("/", "/edisi", "/edisi/2026-12-16", "/entitas", "/entitas/10"):
            resp = mobile_env.get(path)
            assert resp.status_code == 200, f"{path} returned {resp.status_code}"
            html = resp.text

            m = re.search(r'<nav[^>]*class="mobile-nav"[^>]*>(.*?)</nav>', html, re.S)
            assert m is not None, f"{path} missing .mobile-nav"
            nav = m.group(1)
            links = re.findall(r'<a[^>]*class="mobile-nav-link"[^>]*href="([^"]+)"', nav)
            assert len(links) == 4, f"{path} expected 4 .mobile-nav links, got {links}"
            assert "/" in links
            assert "/edisi/2026-12-16" in links, f"{path} missing direct Hari Ini /edisi/2026-12-16 link"
            assert "/edisi" in links
            assert "/entitas" in links

        css = STYLE_CSS.read_text(encoding="utf-8")
        assert re.search(r"--topbar-h\s*:\s*52px\s*;", css)
        assert re.search(r"\.topbar-inner\s*\{[^}]*flex-wrap\s*:\s*nowrap", css, re.S)

    def test_ac2_mobile_pinned_strip_client_rendered_without_extra_server_entity_links(self, mobile_env):
        for path in ("/", "/edisi", "/edisi/2026-12-16", "/entitas", "/entitas/10"):
            html = mobile_env.get(path).text
            m = re.search(r'<section[^>]*data-pinned-mirror[^>]*>(.*?)</section>', html, re.S)
            assert m is not None, f"{path} missing [data-pinned-mirror] mobile pinned strip"
            assert "hidden" in m.group(0).split(">", 1)[0], f"{path} mobile pinned strip must start hidden"
            assert not re.search(r'href="/entitas/\d+"', m.group(1)), (
                f"{path} mobile pinned strip must not server-render /entitas/{{id}} links"
            )

        # Verify test_sys244 regex invariant on /entitas?q=bank
        search_html = mobile_env.get("/entitas?q=bank").text
        assert re.findall(r'href="/entitas/(\d+)"', search_html) == ["10"]

        js = PAGE_JS.read_text(encoding="utf-8")
        assert "data-pinned-mirror" in js
        assert "data-omni-pinned" in js

    def test_ac2_omni_modal_empty_state_quick_hub_has_pins_today_and_freshness(self, mobile_env):
        for path in ("/", "/edisi", "/edisi/2026-12-16", "/entitas", "/entitas/10"):
            html = mobile_env.get(path).text
            m = re.search(r'<div[^>]*id="omni-modal"[^>]*>(.*?)<nav class="mobile-nav"', html, re.S)
            assert m is not None, f"{path} missing #omni-modal"
            omni = m.group(1)
            assert "data-omni-pinned" in omni, f"{path} #omni-modal missing [data-omni-pinned]"
            assert 'href="/edisi/2026-12-16"' in omni, f"{path} #omni-modal missing direct Edisi Hari Ini link"
            assert "27/29" in omni, f"{path} #omni-modal missing portal freshness badge"


class TestAC3PerRouteMobileRearrangement:
    def test_ac3_home_compact_hero_inline_filters_papan_pasar_and_followup(self, mobile_env):
        html = mobile_env.get("/").text
        assert test_rag_page._reader_leaks(html) == []

        # Mobile status meta row (dateline + freshness) inside <main>
        main_m = re.search(r'<main class="page">(.*?)</main>', html, re.S)
        assert main_m is not None
        main = main_m.group(1)
        assert "mobile-meta-bar" in main, "Missing .mobile-meta-bar dateline/freshness row on /"
        assert "27/29" in main, "Missing portal freshness in / mobile meta row"

        # Compact Edisi Hari Ini + Papan Pasar numeric mini-card on /
        assert 'id="home-edition-card"' in main, "Missing #home-edition-card on /"
        assert 'href="/edisi/2026-12-16"' in main
        assert "IHSG" in main and "7.340,25" in main and "▲" in main

        # Inline filters preserved (no <details class="filters">)
        form_m = re.search(r'<form[^>]*id="search-form"[^>]*>(.*?)</form>', main, re.S)
        assert form_m is not None
        assert '<details class="filters"' not in form_m.group(1)

        rules = _css_rules()
        hero_align = _find_decls(rules, ".hero", "text-align", media_sub="640px")
        assert any(v == "left" for _, _, v in hero_align), f"Expected left-aligned .hero on mobile: {hero_align}"

        filter_grid = _find_decls(rules, ".filter-controls", "grid-template-columns", media_sub="640px")
        assert any("1fr 1fr" in v for _, _, v in filter_grid), (
            f"Expected 2-col .filter-controls grid on mobile: {filter_grid}"
        )

        followup_pos = _find_decls(rules, ".followup", "position", media_sub="640px")
        followup_bot = _find_decls(rules, ".followup", "bottom", media_sub="640px")
        assert any(v == "static" for _, _, v in followup_pos) or any("calc(" in v for _, _, v in followup_bot), (
            f"Expected non-colliding .followup on mobile: pos={followup_pos}, bottom={followup_bot}"
        )

    def test_ac3_edisi_reader_1row_jump_bar_quick_filters_and_scroll_margin(self):
        rules = _css_rules()
        for sel in (".edisi-jump-bar", ".edisi-quick-filters"):
            wraps = _find_decls(rules, sel, "flex-wrap", media_sub="640px")
            ox = _find_decls(rules, sel, "overflow-x", media_sub="640px")
            assert any(v == "nowrap" for _, _, v in wraps), f"Expected {sel} flex-wrap: nowrap on mobile: {wraps}"
            assert any(v == "auto" for _, _, v in ox), f"Expected {sel} overflow-x: auto on mobile: {ox}"

        for target in ("#papan-pasar", "#dalam-60-detik", "#berita-utama", "#sekilas-lainnya"):
            sm = _find_decls(rules, target, "scroll-margin-top")
            assert sm, f"Expected scroll-margin-top on {target}"

        for sel in (".edisi-jump-link", ".edisi-topic-chip"):
            mh = _find_decls(rules, sel, "min-height", media_sub="640px")
            assert any((_px_value(v) or 0) >= 38 for _, _, v in mh), f"Expected {sel} min-height >=38px on mobile: {mh}"

    def test_ac3_edisi_archive_month_jump_strip_and_44px_cta(self, mobile_env):
        html = mobile_env.get("/edisi").text
        assert 'id="archive-month-jump"' in html, "Missing #archive-month-jump strip on /edisi"
        assert 'href="#archive-month-1"' in html
        assert 'href="#archive-month-2"' in html
        assert html.index('id="archive-month-jump"') < html.index('id="edisi-archive-list"')

        rules = _css_rules()
        ox = _find_decls(rules, ".edisi-month-jump", "overflow-x")
        assert any(v == "auto" for _, _, v in ox), f"Expected .edisi-month-jump overflow-x: auto: {ox}"
        sm = _find_decls(rules, ".edisi-archive-month", "scroll-margin-top")
        assert sm, "Expected scroll-margin-top on .edisi-archive-month"
        cta_mh = _find_decls(rules, ".edisi-archive-cta", "min-height")
        assert any((_px_value(v) or 0) >= 44 for _, _, v in cta_mh), (
            f"Expected .edisi-archive-cta min-height >=44px: {cta_mh}"
        )

    def test_ac3_entitas_discovery_compact_hero_1row_tabs_and_lonjakan_inspector(self, mobile_env):
        html = mobile_env.get("/entitas").text
        panel_m = re.search(r'<section[^>]*id="tab-panel-lonjakan"[^>]*>(.*?)</section>', html, re.S)
        assert panel_m is not None, "Missing #tab-panel-lonjakan on /entitas"
        assert 'hx-get="/entitas/10/inspector"' in panel_m.group(1), (
            "Lonjakan cards must open #context-inspector consistently with emiten/makro"
        )
        assert 'hx-target="#context-inspector"' in panel_m.group(1)

        rules = _css_rules()
        hero_align = _find_decls(rules, ".hero-entity", "text-align", media_sub="640px")
        assert any(v == "left" for _, _, v in hero_align), f"Expected left-aligned .hero-entity on mobile: {hero_align}"
        tab_wrap = _find_decls(rules, ".entity-tabs", "flex-wrap", media_sub="640px")
        tab_ox = _find_decls(rules, ".entity-tabs", "overflow-x", media_sub="640px")
        assert any(v == "nowrap" for _, _, v in tab_wrap), f"Expected .entity-tabs flex-wrap: nowrap: {tab_wrap}"
        assert any(v == "auto" for _, _, v in tab_ox), f"Expected .entity-tabs overflow-x: auto: {tab_ox}"

    def test_ac3_entitas_dossier_ksei_hoist_jump_pills_weeks_click_and_pin_button(self, mobile_env):
        html = mobile_env.get("/entitas/10").text
        actions_m = re.search(r'<div class="entity-head-actions">(.*?)</div>', html, re.S)
        assert actions_m is not None
        assert "data-pin-entity" in actions_m.group(1), "Missing Sematkan pin button in .entity-head-actions"
        assert 'data-entity-id="10"' in actions_m.group(1)
        assert html.index('id="ksei-section"') < html.index('id="rail-section"')

        rules = _css_rules()
        dc_main = _find_decls(rules, ".entity-main", "display", media_sub="959px")
        dc_rail = _find_decls(rules, ".entity-rail", "display", media_sub="959px")
        assert any(v == "contents" for _, _, v in dc_main), f"Expected .entity-main display: contents at <=959px: {dc_main}"
        assert any(v == "contents" for _, _, v in dc_rail), f"Expected .entity-rail display: contents at <=959px: {dc_rail}"

        ksei_order = [int(v) for _, _, v in _find_decls(rules, "#ksei-section", "order", media_sub="959px") if v.isdigit()]
        linimasa_order = [int(v) for _, _, v in _find_decls(rules, "#linimasa-section", "order", media_sub="959px") if v.isdigit()]
        assert ksei_order and linimasa_order and min(ksei_order) < min(linimasa_order), (
            f"Expected #ksei-section order < #linimasa-section at <=959px: ksei={ksei_order}, linimasa={linimasa_order}"
        )

        jump_wrap = _find_decls(rules, ".entity-jump-nav", "flex-wrap", media_sub="640px")
        jump_ox = _find_decls(rules, ".entity-jump-nav", "overflow-x", media_sub="640px")
        assert any(v == "nowrap" for _, _, v in jump_wrap), f"Expected .entity-jump-nav flex-wrap: nowrap: {jump_wrap}"
        assert any(v == "auto" for _, _, v in jump_ox), f"Expected .entity-jump-nav overflow-x: auto: {jump_ox}"

        for target in ("#linimasa-section", "#ksei-section", "#berita-section", "#aktivitas-section", "#rail-section"):
            assert _find_decls(rules, target, "scroll-margin-top"), f"Expected scroll-margin-top on {target}"

        js = PAGE_JS.read_text(encoding="utf-8")
        assert re.search(r'weeksBars\.addEventListener\(\s*["\']click["\']', js), (
            "page.js must register click listener on #weeks-bars for touchscreens"
        )
        assert "querySelectorAll" in js and "[data-pin-entity]" in js, (
            "page.js must sync all [data-pin-entity] buttons (inspector + dossier masthead)"
        )


class TestAC4OfflineGates:
    def test_ac4_zero_safe_copy_discipline_contrast_and_no_js_prose(self):
        for path in sorted(TEMPLATES_DIR.glob("*.html")):
            src = re.sub(r"\{#.*?#\}", "", path.read_text(encoding="utf-8"), flags=re.S)
            assert not re.search(r"\|\s*safe\b", src), f"{path.name} must not use | safe"

        test_web_copy.test_templates_have_no_literal_reader_prose()
        test_web_copy.test_every_web_copy_string_is_indonesian()
        test_rag_contrast.test_no_literal_colour_outside_the_token_blocks()
        test_rag_contrast.test_both_dark_blocks_agree_and_define_every_light_token()
        for theme in ("light", "dark"):
            for fg, bg in test_rag_contrast.TEXT_PAIRS:
                test_rag_contrast.test_text_contrast(theme, fg, bg)
            for fg, bg in test_rag_contrast.NON_TEXT_PAIRS:
                test_rag_contrast.test_non_text_contrast(theme, fg, bg)

        js = PAGE_JS.read_text(encoding="utf-8")
        for forbidden in (
            copy.RAIL_PINNED_EMPTY,
            copy.INSPECTOR_PIN,
            copy.INSPECTOR_UNPIN,
            copy.OMNI_EMPTY_HINT,
            copy.RAIL_EDISI_TODAY,
        ):
            assert forbidden not in js, f"page.js must not hardcode reader prose {forbidden!r}"
