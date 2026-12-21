"""SYS-318 (#678): Web UI polish -- static centered header, harmonized topbar, and tidy mobile cards (AC1-AC4).

Offline unit acceptance tests via FastAPI TestClient + CSS/HTML static assertions.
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
from newscrawler.core.link_graph import Groups
from newscrawler.web import entity_pages
from newscrawler.web.entity_pages import EntityRow, HolderRow, PairRow
from newscrawler.web.newsletter_pages import NewsletterStore
from newscrawler.web.site_stats import SiteStats
from tests.unit import (
    test_rag_contrast,
    test_rag_page,
    test_sys245_acceptance,
    test_web_copy,
)
from tests.unit.test_sys262_acceptance import AngleRow, TimelineFakeStore, TimelineWorld

TEMPLATES_DIR = Path(app_mod.__file__).parent / "templates"
HEADER_HTML = TEMPLATES_DIR / "_header.html"
STYLE_CSS = Path(app_mod.__file__).parent / "static" / "style.css"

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
        {
            "symbol": "GOLD",
            "label": "Emas Antam",
            "value": "Rp1.520.000",
            "change": "+0,33%",
            "change_pct": 0.33,
            "direction": "up",
            "source_url": "https://www.kontan.co.id/news/emas",
            "source_name": "Kontan",
            "verified_by_lake": True,
            "as_of": "2026-12-16",
        },
        {
            "symbol": "BRENT",
            "label": "Minyak Brent",
            "value": "$73,40",
            "change": "-0,50%",
            "change_pct": -0.50,
            "direction": "down",
            "source_url": "https://www.kontan.co.id/news/brent",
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

HOLDERS = [
    HolderRow("PT Dwimuria Investama Andalan", 54.94, AS_OF),
    HolderRow("Publik Masyarakat", 45.06, AS_OF),
]


def _css_rules():
    css = test_sys245_acceptance._strip_comments(STYLE_CSS.read_text(encoding="utf-8"))
    return test_sys245_acceptance._parse_rules(css)


def _find_decls(rules, selector_exact: str, prop: str, media_sub: Optional[str] = None, exact: bool = False):
    out = []
    for media, selector, decls in rules:
        if media_sub is not None and media_sub.lower() not in (media or "").lower():
            continue
        if media_sub == "" and media:
            continue
        selectors = [s.strip() for s in selector.split(",")]
        matched = (
            any(s == selector_exact for s in selectors)
            if exact
            else any(selector_exact in s for s in selectors)
        )
        if matched:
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


def _has_token_fade_mask(rules, selector_sub: str, media_sub: str = "640px") -> bool:
    masks = _find_decls(rules, selector_sub, "mask-image", media_sub=media_sub)
    webkit_masks = _find_decls(rules, selector_sub, "-webkit-mask-image", media_sub=media_sub)
    has_std = any(
        "linear-gradient" in v and "var(--ink)" in v and "transparent" in v and "#" not in v
        for _, _, v in masks
    )
    has_wk = any(
        "linear-gradient" in v and "var(--ink)" in v and "transparent" in v and "#" not in v
        for _, _, v in webkit_masks
    )
    return has_std and has_wk


class _PolishEntityStore(TimelineFakeStore):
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
def polish_env(tmp_path, monkeypatch):
    (tmp_path / "2026-12-16-edition.json").write_text(
        json.dumps(EDITION_DEC, ensure_ascii=False, indent=2),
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
    entity_store = _PolishEntityStore(world)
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


class TestAC1StaticCenteredHeaderAndScrollbar:
    def test_ac1_topbar_equal_flex_tracks_and_preserved_invariants(self):
        css = STYLE_CSS.read_text(encoding="utf-8")
        assert re.search(r"--topbar-h\s*:\s*52px\s*;", css), "Must preserve --topbar-h: 52px;"
        assert re.search(r"\.topbar-inner\s*\{[^}]*display\s*:\s*flex", css, re.S)
        assert re.search(r"\.topbar-inner\s*\{[^}]*flex-wrap\s*:\s*nowrap", css, re.S)

        rules = _css_rules()
        brand_flex = _find_decls(rules, ".brand", "flex", media_sub="", exact=True)
        assert any("1 1 0" in v for _, _, v in brand_flex), (
            f"Expected .brand {{ flex: 1 1 0 }} for centered mode-nav, got {brand_flex}"
        )

        actions_flex = _find_decls(rules, ".topbar-actions", "flex", media_sub="", exact=True)
        actions_jc = _find_decls(rules, ".topbar-actions", "justify-content", media_sub="", exact=True)
        assert any("1 1 0" in v for _, _, v in actions_flex), (
            f"Expected .topbar-actions {{ flex: 1 1 0 }}, got {actions_flex}"
        )
        assert any(v == "flex-end" for _, _, v in actions_jc), (
            f"Expected .topbar-actions {{ justify-content: flex-end }}, got {actions_jc}"
        )

        nav_flex = _find_decls(rules, ".mode-nav", "flex", media_sub="", exact=True)
        assert any("0 0 auto" in v for _, _, v in nav_flex), (
            f"Expected .mode-nav {{ flex: 0 0 auto }}, got {nav_flex}"
        )

    def test_ac1_header_omits_dateline_across_all_five_routes(self, polish_env):
        header_src = HEADER_HTML.read_text(encoding="utf-8")
        assert 'class="dateline"' not in header_src, (
            "_header.html must omit route-conditional <span class=\"dateline\">"
        )

        for path in ("/", "/edisi", "/edisi/2026-12-16", "/entitas", "/entitas/10"):
            resp = polish_env.get(path)
            assert resp.status_code == 200, f"{path} returned {resp.status_code}"
            html = resp.text
            assert test_rag_page._reader_leaks(html) == []
            hdr_m = re.search(r'<header[^>]*class="topbar"[^>]*>(.*?)</header>', html, re.S)
            assert hdr_m is not None, f"{path} missing <header class=\"topbar\">"
            assert 'class="dateline"' not in hdr_m.group(1), (
                f"{path} must not render .dateline inside topbar"
            )

        # Body datelines remain intact on / and /edisi/{date}
        home_html = polish_env.get("/").text
        assert "mobile-meta-bar" in home_html
        edisi_html = polish_env.get("/edisi/2026-12-16").text
        assert "edisi-masthead-top" in edisi_html

    def test_ac1_scrollbar_gutter_stable_and_workbench_minus_1px(self):
        rules = _css_rules()
        gutter = _find_decls(rules, "html", "scrollbar-gutter", media_sub="", exact=True)
        assert any(v == "stable" for _, _, v in gutter), (
            f"Expected html {{ scrollbar-gutter: stable }}, got {gutter}"
        )

        wb_mh = _find_decls(rules, ".workbench", "min-height", media_sub="", exact=True)
        assert any("calc(100vh - var(--topbar-h) - 1px)" in v for _, _, v in wb_mh), (
            f"Expected .workbench {{ min-height: calc(100vh - var(--topbar-h) - 1px) }}, got {wb_mh}"
        )

        test_sys245_acceptance.test_ac1_no_nested_scroll_containers()


class TestAC2HarmonizedTopbarButtons:
    def test_ac2_desktop_border_and_equal_36px_height(self):
        rules = _css_rules()
        for sel in (".topbar-omni-btn", ".theme-toggle"):
            borders = _find_decls(rules, sel, "border", media_sub="", exact=True)
            heights = _find_decls(rules, sel, "height", media_sub="", exact=True)
            assert any("1px solid var(--control-line)" in v for _, _, v in borders), (
                f"Expected {sel} border: 1px solid var(--control-line), got {borders}"
            )
            assert any(_px_value(v) == 36.0 for _, _, v in heights), (
                f"Expected {sel} height: 36px on desktop, got {heights}"
            )

    def test_ac2_mobile_44px_matching_circles_gap_and_token_only(self):
        rules = _css_rules()
        for sel in (".topbar-omni-btn", ".theme-toggle"):
            widths = (
                _find_decls(rules, sel, "width", media_sub="640px")
                + _find_decls(rules, sel, "min-width", media_sub="640px")
            )
            heights = (
                _find_decls(rules, sel, "height", media_sub="640px")
                + _find_decls(rules, sel, "min-height", media_sub="640px")
            )
            radii = _find_decls(rules, sel, "border-radius", media_sub="640px")
            assert any((_px_value(v) or 0) >= 44 for _, _, v in widths), f"{sel} must be >=44px wide on mobile"
            assert any((_px_value(v) or 0) >= 44 for _, _, v in heights), f"{sel} must be >=44px tall on mobile"
            assert any("999px" in v for _, _, v in radii), (
                f"Expected {sel} border-radius: 999px at <=640px, got {radii}"
            )

        actions_gap = _find_decls(rules, ".topbar-actions", "gap", media_sub="640px", exact=True)
        assert any(_px_value(v) == 8.0 for _, _, v in actions_gap), (
            f"Expected .topbar-actions {{ gap: 0.5rem }} (8px) at <=640px, got {actions_gap}"
        )

        test_rag_contrast.test_no_literal_colour_outside_the_token_blocks()
        test_web_copy.test_templates_have_no_literal_reader_prose()


class TestAC3EntitasMobilePolish:
    def test_ac3_filter_bar_flush_spacing_balanced_and_tabs_fade(self):
        rules = _css_rules()

        # .entity-filter-bar drops margin-top: .5rem -> 0 at <=640px
        efb_mt = _find_decls(rules, ".entity-filter-bar", "margin-top", media_sub="640px", exact=True)
        assert efb_mt and all(v in ("0", "0px", "0rem") for _, _, v in efb_mt), (
            f"Expected .entity-filter-bar margin-top: 0 at <=640px, got {efb_mt}"
        )

        # Balanced mobile spacing on .hero-entity h1, .hero-entity, and .entity-results
        h1_mb = _find_decls(rules, ".hero-entity h1", "margin-bottom", media_sub="640px", exact=True)
        assert any((_px_value(v) or 0) >= 8.0 for _, _, v in h1_mb), (
            f"Expected .hero-entity h1 margin-bottom >= 0.5rem (8px) at <=640px, got {h1_mb}"
        )

        results_mt = _find_decls(rules, ".entity-results", "margin-top", media_sub="640px", exact=True)
        assert any(0 < (_px_value(v) or 999) <= 16.0 for _, _, v in results_mt), (
            f"Expected tightened .entity-results margin-top <= 1rem (16px) at <=640px, got {results_mt}"
        )

        # .entity-tabs preserves flex-wrap: nowrap; overflow-x: auto + token-based right-edge fade mask
        tab_wrap = _find_decls(rules, ".entity-tabs", "flex-wrap", media_sub="640px", exact=True)
        tab_ox = _find_decls(rules, ".entity-tabs", "overflow-x", media_sub="640px", exact=True)
        assert any(v == "nowrap" for _, _, v in tab_wrap)
        assert any(v == "auto" for _, _, v in tab_ox)
        assert _has_token_fade_mask(rules, ".entity-tabs", media_sub="640px"), (
            "Expected token-based right-edge fade mask (var(--ink) -> transparent) on .entity-tabs at <=640px"
        )

        tab_pad = _find_decls(rules, ".entity-tab", "padding", media_sub="640px", exact=True)
        assert tab_pad, "Expected harmonized .entity-tab padding at <=640px"

        # Preserve frozen .filter-chip[aria-pressed="true"] tokens (test_sys279)
        pressed_color = _find_decls(rules, '.filter-chip[aria-pressed="true"]', "color")
        pressed_bg = _find_decls(rules, '.filter-chip[aria-pressed="true"]', "background")
        assert any("var(--accent)" in v for _, _, v in pressed_color)
        assert any("var(--accent-soft)" in v for _, _, v in pressed_bg)


class TestAC4HomeAndCrossRouteMobilePolish:
    def test_ac4_home_card_rhythm_alignment_and_2col_grids(self):
        rules = _css_rules()

        # .landing-decks gap: 0.85rem + zero margins on children
        ld_gap = _find_decls(rules, ".landing-decks", "gap", media_sub="640px", exact=True)
        assert any(0 < (_px_value(v) or 999) <= 14.0 for _, _, v in ld_gap), (
            f"Expected .landing-decks gap: 0.85rem (13.6px) at <=640px, got {ld_gap}"
        )

        for sel in (".home-edition-card", ".trending-deck", ".examples"):
            margins = _find_decls(rules, sel, "margin", media_sub="640px", exact=True)
            assert any(v == "0" for _, _, v in margins), (
                f"Expected {sel} {{ margin: 0 }} at <=640px to eliminate flex margin stacking, got {margins}"
            )
            mt = _find_decls(rules, sel, "margin-top", media_sub="640px", exact=True)
            mb = _find_decls(rules, sel, "margin-bottom", media_sub="640px", exact=True)
            assert not any(v not in ("0", "0px", "0rem") for _, _, v in mt + mb), (
                f"Unexpected non-zero margin-top/bottom on {sel} at <=640px: mt={mt}, mb={mb}"
            )

        # .home-edition-head top alignment
        head_ai = _find_decls(rules, ".home-edition-head", "align-items", media_sub="640px", exact=True)
        assert any(v == "flex-start" for _, _, v in head_ai), (
            f"Expected .home-edition-head {{ align-items: flex-start }} at <=640px, got {head_ai}"
        )

        # .home-market-strip 2-col grid
        ms_disp = _find_decls(rules, ".home-market-strip", "display", media_sub="640px", exact=True)
        ms_cols = _find_decls(rules, ".home-market-strip", "grid-template-columns", media_sub="640px", exact=True)
        assert any(v == "grid" for _, _, v in ms_disp), f"Expected .home-market-strip display: grid, got {ms_disp}"
        assert any("repeat(2, minmax(0, 1fr))" in v for _, _, v in ms_cols), (
            f"Expected .home-market-strip 2-col grid, got {ms_cols}"
        )

        # .trending-deck tightened padding + .entity-pills 2-col grid with truncation
        td_pad = _find_decls(rules, ".trending-deck", "padding", media_sub="640px", exact=True)
        assert any(0 < (_px_value(v) or 999) <= 14.0 for _, _, v in td_pad), (
            f"Expected tightened .trending-deck padding <= 0.85rem at <=640px, got {td_pad}"
        )

        ep_disp = _find_decls(rules, ".entity-pills", "display", media_sub="640px", exact=True)
        ep_cols = _find_decls(rules, ".entity-pills", "grid-template-columns", media_sub="640px", exact=True)
        assert any(v == "grid" for _, _, v in ep_disp), f"Expected .entity-pills display: grid, got {ep_disp}"
        assert any("repeat(2, minmax(0, 1fr))" in v for _, _, v in ep_cols), (
            f"Expected .entity-pills 2-col grid, got {ep_cols}"
        )

        pill_mw = _find_decls(rules, ".entity-pill", "min-width", media_sub="640px")
        pill_ov = _find_decls(rules, ".entity-pill", "overflow", media_sub="640px")
        name_el = _find_decls(rules, ".entity-pill-name", "text-overflow", media_sub="640px")
        assert any(v == "0" for _, _, v in pill_mw), f"Expected min-width: 0 on .entity-pill at <=640px, got {pill_mw}"
        assert any(v == "hidden" for _, _, v in pill_ov), f"Expected overflow: hidden on .entity-pill at <=640px, got {pill_ov}"
        assert any(v == "ellipsis" for _, _, v in name_el), (
            f"Expected text-overflow: ellipsis on .entity-pill-name at <=640px, got {name_el}"
        )

    def test_ac4_cross_route_padding_jump_bar_and_scroll_fade_cues(self):
        rules = _css_rules()

        for sel in (".surface-card", ".edisi-archive-card"):
            pads = _find_decls(rules, sel, "padding", media_sub="640px", exact=True)
            assert any(0 < (_px_value(v) or 999) <= 16.0 for _, _, v in pads), (
                f"Expected tightened {sel} padding <= 1rem at <=640px, got {pads}"
            )

        jb_top = _find_decls(rules, ".edisi-jump-bar", "top", media_sub="640px", exact=True)
        jb_z = _find_decls(rules, ".edisi-jump-bar", "z-index", media_sub="640px", exact=True)
        assert any("calc(var(--topbar-h) + 1px)" in v for _, _, v in jb_top), (
            f"Expected .edisi-jump-bar top: calc(var(--topbar-h) + 1px) at <=640px, got {jb_top}"
        )
        assert any(v == "19" for _, _, v in jb_z), (
            f"Expected .edisi-jump-bar z-index: 19 at <=640px, got {jb_z}"
        )

        assert _has_token_fade_mask(rules, ".entity-jump-nav", media_sub="640px"), (
            "Expected token-based right-edge fade mask on .entity-jump-nav at <=640px"
        )
        assert _has_token_fade_mask(rules, "#quick-hits-filters", media_sub="640px"), (
            "Expected token-based right-edge fade mask on #quick-hits-filters at <=640px"
        )
