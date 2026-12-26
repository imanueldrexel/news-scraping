"""SYS-314 (#672): Web UI Phase 1 acceptance tests (AC1-AC3).

Offline unit acceptance tests via FastAPI TestClient. Never loads MiniLM/Qdrant,
never touches Postgres or 127.0.0.1:8000.
"""
from contextlib import contextmanager
from datetime import date, datetime
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import ProgrammingError

import newscrawler.web.app as app_mod
from newscrawler.web import entity_pages
from newscrawler.web.newsletter_pages import NewsletterStore
from newscrawler.web.site_stats import SiteStats
from tests.unit import test_rag_contrast, test_web_copy
from tests.unit.test_sys262_acceptance import AngleRow, TimelineFakeStore, TimelineWorld

TEMPLATES_DIR = Path(app_mod.__file__).parent / "templates"
CSS_PATH = Path(app_mod.__file__).parent / "static" / "style.css"
FULL_PAGE_TEMPLATES = (
    "index.html",
    "edisi.html",
    "edisi_arsip.html",
    "entitas_cari.html",
    "entitas.html",
)

SAMPLE_EDITION = {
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
            "value": "Rp15.890",
            "change": "-0,18%",
            "change_pct": -0.18,
            "direction": "down",
            "source_url": "https://www.bisnis.com/news/rupiah",
            "source_name": "Bisnis.com",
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
    "quick_hits": [],
    "poll": {
        "question": "Bagaimana arah IHSG pekan depan?",
        "options": [
            {"key": "naik", "label": "Menguat"},
            {"key": "turun", "label": "Melemah"},
        ],
    },
    "article_count": 420,
    "outlet_count": 24,
    "footer": "Disusun dari 420 artikel lintas 24 portal berita Indonesia.",
    "format": "v2",
    "schema_version": "2.0",
}


class _UndefinedTableOrig(Exception):
    pgcode = "42P01"


class _FakeDbClient:
    def __init__(self, digest_rows=(), poll_error=None):
        self._digest_rows = list(digest_rows)
        self._poll_error = poll_error

    @contextmanager
    def get_session(self):
        client = self

        class _Result:
            def __init__(self, rows):
                self._rows = rows

            def fetchall(self):
                return list(self._rows)

        class _Session:
            def execute(self, stmt, params=None):
                sql = str(stmt)
                if "newsletter_poll_votes" in sql and client._poll_error is not None:
                    raise client._poll_error
                if "newsletter_digests" in sql:
                    return _Result(client._digest_rows)
                return _Result([])

            def commit(self):
                pass

        yield _Session()


def _parse_token_block(css: str, selector_regex: str) -> dict:
    m = re.search(selector_regex + r"\s*\{(.*?)\}", css, re.S)
    assert m, f"Missing CSS token block for {selector_regex}"
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", m.group(1)))


@pytest.fixture
def phase1_env(tmp_path, monkeypatch):
    (tmp_path / "2026-12-16-edition.json").write_text(
        json.dumps(SAMPLE_EDITION, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    legacy_md = tmp_path / "2026-11-10-ringkas.md"
    legacy_md.write_text("# Ringkasan Berita 5 Menit\n\n*Selasa, 10 November 2026*\n\n## Pasar\n\n- Rupiah stabil.\n", encoding="utf-8")

    undef_err = ProgrammingError(
        "SELECT option_key, vote_count FROM newsletter_poll_votes",
        {},
        _UndefinedTableOrig('relation "newsletter_poll_votes" does not exist'),
    )
    db_client = _FakeDbClient(
        digest_rows=[(date(2026, 11, 10), str(legacy_md), 5038, list(range(1, 5039)))],
        poll_error=undef_err,
    )
    newsletter_store = NewsletterStore(db_client=db_client, digests_dir=tmp_path)
    newsletter_store.resolve_entity_links = lambda tickers: {"BBCA": 10}

    world = TimelineWorld()
    world.entity(10, "Bank Central Asia", "ORGANIZATION", count=512, ticker="BBCA")
    world.moment(
        10,
        701,
        date(2026, 12, 16),
        label=None,
        n_articles=1,
        n_outlets=1,
        angles=[
            AngleRow(
                "atom-701",
                7010,
                "BI Pertahankan Suku Bunga Acuan 6% di Desember",
                "https://www.kontan.co.id/news/bi-tahan-bunga",
                "KONTAN",
                date(2026, 12, 16),
            )
        ],
    )
    entity_store = TimelineFakeStore(world)
    entity_store.rising_entities = lambda as_of: []
    entity_store.recent_article_ids = lambda ids, as_of: {}

    stats = SiteStats(95736, 29, datetime(2026, 12, 16, 17, 0), (("KONTAN", "Kontan"),))

    def _forbidden(*args, **kwargs):
        raise AssertionError("MiniLM/Qdrant/QueryProcessor must never be loaded on read-only GET routes")

    monkeypatch.setattr(app_mod, "_get_processor", _forbidden)
    monkeypatch.setattr(app_mod, "_get_dense_repo", _forbidden)
    monkeypatch.setattr(app_mod.dense_backend, "load_encoder", _forbidden)
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: newsletter_store)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: entity_store)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)
    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")

    return TestClient(app_mod.app, cookies={"ns2_lang": "id"}), newsletter_store


class TestAC1SharedBaseShellAndNavigation:
    def test_all_five_full_page_templates_extend_base_without_duplicated_head(self):
        base_path = TEMPLATES_DIR / "base.html"
        assert base_path.is_file(), "newscrawler/web/templates/base.html must exist"
        base_src = base_path.read_text(encoding="utf-8")
        assert "<head>" in base_src
        assert "na-theme" in base_src
        assert "/static/style.css" in base_src
        assert "/static/htmx.min.js" in base_src
        assert "/static/page.js" in base_src
        assert not re.search(r"\|\s*safe\b", base_src)

        for name in FULL_PAGE_TEMPLATES:
            src = (TEMPLATES_DIR / name).read_text(encoding="utf-8")
            assert re.search(r'\{%\s*extends\s+["\']base\.html["\']\s*%\}', src), f"{name} must extend base.html"
            assert "<head" not in src.lower(), f"{name} must not duplicate <head>"
            assert not re.search(r"\|\s*safe\b", src), f"{name} must not use | safe"

        test_web_copy.test_templates_have_no_literal_reader_prose()
        test_web_copy.test_every_web_copy_string_is_indonesian()

    def test_all_five_routes_render_shell_and_mobile_nav_without_ml_loads(self, phase1_env):
        client, _ = phase1_env
        for path in ("/", "/edisi", "/edisi/2026-12-16", "/entitas", "/entitas/10"):
            resp = client.get(path)
            assert resp.status_code == 200, f"{path} returned {resp.status_code}"
            html = resp.text
            assert 'class="topbar"' in html, f"{path} missing .topbar"
            assert 'class="mobile-nav"' in html, f"{path} missing .mobile-nav"
            mobile_nav = re.search(r'<nav[^>]*class="mobile-nav"[^>]*>.*?</nav>', html, re.S)
            assert mobile_nav is not None, f"{path} missing <nav class='mobile-nav'>"
            for href in ('href="/"', 'href="/edisi"', 'href="/entitas"'):
                assert href in mobile_nav.group(0), f"{path} mobile-nav missing {href}"

    def test_css_defines_52px_single_row_topbar_and_fixed_mobile_nav(self):
        css = CSS_PATH.read_text(encoding="utf-8")
        assert re.search(r"--topbar-h:\s*52px\s*;", css), "style.css must set --topbar-h: 52px"
        topbar_inner = re.search(r"\.topbar-inner\s*\{([^}]*)\}", css, re.S)
        assert topbar_inner and "flex-wrap: nowrap" in topbar_inner.group(1), ".topbar-inner must use flex-wrap: nowrap"
        assert re.search(r"\.mobile-nav\s*\{[^}]*position:\s*fixed", css, re.S), ".mobile-nav must be position: fixed"


class TestAC2CoastalSkyTokensContrastAndBtnSecondary:
    def test_btn_secondary_defined_and_coral_text_token_meets_wcag_aa(self):
        css = CSS_PATH.read_text(encoding="utf-8")
        assert re.search(r"\.btn-secondary\s*\{", css), "style.css must define .btn-secondary"

        # No text color or badge background may use decorative --edisi-coral directly
        css_no_comments = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        assert not re.search(r"(?<!border-)(?<!border-left: 3px solid )(?<![\w-])color:\s*var\(--edisi-coral\)", css_no_comments), (
            "Decorative --edisi-coral must not be used as text color; use --edisi-coral-text"
        )
        assert not re.search(r"background(?:-color)?:\s*var\(--edisi-coral\)", css_no_comments), (
            "Decorative --edisi-coral must not be used as badge/CTA background; use --edisi-coral-text"
        )

        light = _parse_token_block(css, r"(?m)^:root")
        dark = _parse_token_block(css, r':root\[data-theme="dark"\]')
        dark_media = _parse_token_block(css, r':root:not\(\[data-theme="light"\]\)')
        assert dark == dark_media
        assert set(light) == set(dark)
        assert "edisi-coral-text" in light, "style.css must define --edisi-coral-text"

        coastal_text_pairs = [
            ("edisi-ink", "edisi-paper"),
            ("edisi-ink", "edisi-masthead"),
            ("edisi-ink", "edisi-butter"),
            ("edisi-ink", "edisi-mint"),
            ("edisi-ink-muted", "edisi-paper"),
            ("edisi-ink-muted", "edisi-masthead"),
            ("edisi-ink-muted", "edisi-butter"),
            ("edisi-ink-muted", "edisi-mint"),
            ("edisi-coral-text", "edisi-paper"),
            ("edisi-coral-text", "edisi-masthead"),
            ("edisi-coral-text", "edisi-butter"),
            ("edisi-coral-text", "edisi-mint"),
            ("edisi-coral-ink", "edisi-coral-text"),
            ("edisi-up", "edisi-paper"),
            ("edisi-down", "edisi-paper"),
        ]
        for theme_name, tokens in (("light", light), ("dark", dark)):
            for fg, bg in coastal_text_pairs:
                ratio = test_rag_contrast.contrast(tokens[fg], tokens[bg])
                assert ratio >= 4.5, f"{theme_name}: --{fg} on --{bg} is {ratio:.2f}:1 (< 4.5)"

        test_rag_contrast.test_no_literal_colour_outside_the_token_blocks()


class TestAC3LiveTrustFixes:
    def test_archive_never_displays_sitemap_count_as_portal_count(self, phase1_env):
        client, store = phase1_env
        editions = store.list_editions()
        legacy = next(e for e in editions if e.iso_date == "2026-11-10")
        assert legacy.outlet_count != 5038
        resp = client.get("/edisi")
        assert resp.status_code == 200
        assert "5.038 portal" not in resp.text

    def test_single_angle_linimasa_with_null_label_renders_headline_once(self, phase1_env):
        client, _ = phase1_env
        resp = client.get("/entitas/10")
        assert resp.status_code == 200
        moment = re.search(
            r'<li class="timeline-moment" data-event-id="701">.*?</li>\s*(?=</ol>|<li class="timeline-)',
            resp.text,
            re.S,
        )
        assert moment is not None
        headline = "BI Pertahankan Suku Bunga Acuan 6% di Desember"
        assert moment.group(0).count(headline) == 1, f"Headline duplicated in single-angle moment:\n{moment.group(0)}"

    def test_market_strip_renders_directional_arrows_and_indonesian_date(self, phase1_env):
        client, _ = phase1_env
        resp = client.get("/edisi/2026-12-16")
        assert resp.status_code == 200
        strip = re.search(r'<section[^>]*id="papan-pasar"[^>]*>.*?</section>', resp.text, re.S)
        assert strip is not None
        strip_html = strip.group(0)
        assert "▲" in strip_html, "Papan Pasar missing accessible ▲ marker for direction='up'"
        assert "▼" in strip_html, "Papan Pasar missing accessible ▼ marker for direction='down'"
        assert "16 Des 2026" in strip_html, "Papan Pasar must format ISO as_of as '16 Des 2026'"
        assert "2026-12-16" not in strip_html, "Papan Pasar must not leak raw ISO date"

    def test_undefined_table_on_poll_votes_degrades_gracefully(self, phase1_env):
        client, store = phase1_env
        assert store.get_poll_counts(date(2026, 12, 16)) == {}
        counts = store.record_poll_vote(date(2026, 12, 16), "naik")
        assert isinstance(counts, dict)

        get_resp = client.get("/edisi/2026-12-16")
        assert get_resp.status_code == 200

        post_resp = client.post(
            "/api/edisi/2026-12-16/poll",
            data={"option_key": "naik"},
            headers={"HX-Request": "true"},
        )
        assert post_resp.status_code == 200
        assert "edisi-poll" in post_resp.text
