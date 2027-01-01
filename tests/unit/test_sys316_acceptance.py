"""SYS-316 (#674): Web UI Phase 3 acceptance tests (AC1-AC4).

Offline unit acceptance tests via FastAPI TestClient. Never loads MiniLM/Qdrant,
never touches Postgres or 127.0.0.1:8000.
"""
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy
from newscrawler.core.link_graph import Groups
from newscrawler.web import entity_pages
from newscrawler.web.entity_pages import EntityRow, HolderRow, PairRow, RisingRow
from newscrawler.web.newsletter_pages import NewsletterStore
from newscrawler.web.site_stats import SiteStats
from tests.unit import test_rag_contrast, test_web_copy
from tests.unit.test_sys262_acceptance import AngleRow, TimelineFakeStore, TimelineWorld

TEMPLATES_DIR = Path(app_mod.__file__).parent / "templates"
PAGE_JS = Path(app_mod.__file__).parent / "static" / "page.js"
TODAY = date.today()
AS_OF = date(2026, 12, 17)

PHASE3_EDITION = {
    "date": "2026-12-17",
    "title": "Rangkuman Berita",
    "dateline": "Kamis, 17 Desember 2026",
    "hook": "BI menaikkan suku bunga acuan sementara DPR mengesahkan UU Tata Cara Pelaksanaan Pidana Mati.",
    "sixty_seconds": [
        "Bank Indonesia menaikkan BI Rate 25 basis poin menjadi 6,25%.",
        "DPR mengesahkan UU Tata Cara Pelaksanaan Pidana Mati.",
    ],
    "market_strip": [
        {
            "symbol": "IHSG",
            "label": "IHSG",
            "value": "7.210,45",
            "change": "+0,55%",
            "change_pct": 0.55,
            "direction": "up",
            "source_url": "https://www.kontan.co.id/news/ihsg-menguat",
            "source_name": "Kontan",
            "verified_by_lake": True,
            "as_of": "2026-12-17",
        }
    ],
    "lead_stories": [
        {
            "id": 1,
            "topic": "macro_policy",
            "section_name": "Kebijakan & Makroekonomi",
            "judul": "BI Rate Naik ke 6,25%, Cicilan Warga Terancam",
            "inti": "Bank Indonesia menaikkan BI Rate 25 bps menjadi 6,25% untuk menjaga stabilitas rupiah.",
            "poin": [
                "Perry Warjiyo menegaskan fokus stabilitas nilai tukar.",
                "Saham perbankan besar merespons beragam.",
            ],
            "mengapa_penting": "Kenaikan suku bunga acuan berdampak langsung pada bunga kredit konsumsi dan KPR.",
            "portals": 14,
            "sources": [
                {
                    "outlet": "Kontan",
                    "url": "https://www.kontan.co.id/news/bi-rate-naik",
                    "headline": "BI Rate Naik ke 6,25%",
                    "sitemap_id": 2001,
                }
            ],
            "timeline": [
                {
                    "date": "2026-11-20",
                    "label": "BI menahan suku bunga di 6,00% sambil memantau dolar AS",
                    "sitemap_id": 1801,
                    "source": "Kontan",
                },
                {
                    "date": "2026-12-10",
                    "label": "Tekanan rupiah meningkat menjelang rapat The Fed",
                    "sitemap_id": 1950,
                    "source": "Bisnis.com",
                },
            ],
            "terkait_tickers": ["BBCA"],
            "is_arc": True,
            "watch_next": "Pantau transmisi bunga kredit bank BUKU IV pada kuartal I 2027.",
        }
    ],
    "quick_hits": [
        {
            "id": 10,
            "topic": "markets",
            "section_short": "Pasar",
            "text": "IHSG ditutup menguat 0,55% ke level 7.210.",
            "source_url": "https://www.kontan.co.id/news/ihsg-7210",
            "source_name": "Kontan",
        },
        {
            "id": 11,
            "topic": "commodities_energy",
            "section_short": "Komoditas",
            "text": "Harga emas Antam turun Rp25.000 menjadi Rp2.458.000 per gram.",
            "source_url": "https://www.kontan.co.id/news/emas-antam",
            "source_name": "Kontan",
        },
    ],
    "article_count": 480,
    "outlet_count": 26,
    "footer": "Disusun dari 480 artikel lintas 26 portal berita Indonesia.",
    "format": "v2",
    "schema_version": "2.0",
}

PREV_MONTH_EDITION = {
    "date": "2026-11-28",
    "title": "Edisi Harian",
    "dateline": "Sabtu, 28 November 2026",
    "hook": "",
    "sixty_seconds": ["Ekspor nikel olahan mencetak rekor baru pada November."],
    "market_strip": [],
    "lead_stories": [
        {
            "id": 1,
            "topic": "commodities_energy",
            "section_name": "Komoditas",
            "judul": "Ekspor Hilirisasi Nikel Tembus Rekor Kuartalan",
            "inti": "Pengiriman feronikel dan matte meningkat 18% secara tahunan.",
            "portals": 5,
            "sources": [],
            "terkait_tickers": [],
            "is_arc": False,
        }
    ],
    "quick_hits": [],
    "article_count": 310,
    "outlet_count": 21,
    "format": "v2",
    "schema_version": "2.0",
}

LEGACY_RINGKAS_MD = """# Rangkuman Berita

> Rabu, 16 Desember 2026 · ±5 menit baca

Indonesia dan AS menandatangani amendemen perjanjian dagang ART di sela KTT G20 Miami.

## Berita Utama

### [Indonesia-AS teken amendemen perjanjian dagang ART](https://investor.id/macroeconomy/466030)

Indonesia dan AS menandatangani amendemen Perjanjian Perdagangan Resiprokal (ART).
"""

HOLDERS = [
    HolderRow("PT Dwimuria Investama Andalan", 54.94, AS_OF),
    HolderRow("Publik & Lainnya", 42.10, AS_OF),
]


class _Phase3EntityStore(TimelineFakeStore):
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

    def listed_issuers(self, limit: int = 40):
        out = []
        for eid, (ticker, sector) in self.w.listed.items():
            name, _etype, count, _t = self.w.entities[eid]
            out.append(SimpleNamespace(
                entity_id=eid,
                name=name,
                ticker=ticker,
                sector=sector,
                mention_count=count,
            ))
        return sorted(out, key=lambda r: (-r.mention_count, r.ticker))[:limit]

    def macro_leaders_7d(self, as_of: date, limit: int = 20, kind: str = ""):
        rows = [
            EntityRow(10, "Bank Central Asia", "ORGANIZATION", 95, "BBCA"),
            EntityRow(11, "Bank Indonesia", "ORGANIZATION", 82, None),
            EntityRow(12, "Perry Warjiyo", "PERSON", 54, None),
        ]
        if kind:
            rows = [r for r in rows if r.entity_type == kind]
        return rows[:limit]

    def rising_entities(self, as_of: date):
        return [
            RisingRow(12, "Perry Warjiyo", "PERSON", None, 48, 6),
            RisingRow(10, "Bank Central Asia", "ORGANIZATION", "BBCA", 35, 8),
        ]

    def recent_article_ids(self, entity_ids, as_of: date):
        return {12: {3001, 3002}, 10: {3003, 3004}}

    def latest_headlines_for_entities(self, entity_ids, as_of: date):
        headlines = {
            12: "Perry Warjiyo Pastikan BI Jaga Stabilitas Rupiah Usai Kenaikan BI Rate",
            10: "BBCA Catat Pertumbuhan Kredit Korporasi Dua Digit",
        }
        return {eid: headlines[eid] for eid in entity_ids if eid in headlines}

    def ksei_holders(self, eid):
        return HOLDERS if eid == 10 else []

    def listed_entities(self, ids):
        return {i: ("PT Global Digital Niaga Tbk", "BELI") for i in ids if i == 13}

    def comention_pairs(self, eid, limit):
        return [PairRow(11, "Bank Indonesia", "ORGANIZATION", 12)] if eid == 10 else []

    def shared_articles(self, eid, others, since):
        return {11: [self.w.articles[20]]} if eid == 10 else {}


@pytest.fixture
def phase3_env(tmp_path, monkeypatch):
    (tmp_path / "2026-12-17-edition.json").write_text(
        json.dumps(PHASE3_EDITION, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (tmp_path / "2026-12-16-ringkas.md").write_text(LEGACY_RINGKAS_MD, encoding="utf-8")
    (tmp_path / "2026-11-28-edition.json").write_text(
        json.dumps(PREV_MONTH_EDITION, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    newsletter_store = NewsletterStore(db_client=None, digests_dir=tmp_path)
    newsletter_store.resolve_entity_links = lambda tickers: {"BBCA": 10}
    newsletter_store.resolve_story_entities = lambda sitemap_ids: {
        2001: [
            (11, "Bank Indonesia", "ORGANIZATION", None),
            (12, "Perry Warjiyo", "PERSON", None),
        ]
    }

    world = TimelineWorld()
    world.entity(10, "Bank Central Asia", "ORGANIZATION", count=2316, ticker="BBCA")
    world.listed[10] = ("BBCA", "Keuangan")
    world.entity(11, "Bank Indonesia", "ORGANIZATION", count=1850)
    world.entity(12, "Perry Warjiyo", "PERSON", count=510)
    world.entity(13, "PT Global Digital Niaga Tbk", "ORGANIZATION", count=180, ticker="BELI")
    world.listed[13] = ("BELI", "Teknologi")
    world.article(20, "Bank Central Asia dan Bank Indonesia Bahas Likuiditas", TODAY - timedelta(days=1), "Bank Central Asia.")
    world.mention(10, 20)
    world.mention(11, 20)
    world.moment(
        10,
        701,
        AS_OF,
        label=None,
        n_articles=2,
        n_outlets=2,
        angles=[
            AngleRow(
                "atom-701",
                7010,
                "BBCA Catat Pertumbuhan Kredit Korporasi Dua Digit",
                "https://www.kontan.co.id/news/bbca-kredit",
                "KONTAN",
                AS_OF,
            )
        ],
    )

    entity_store = _Phase3EntityStore(world)
    stats = SiteStats(
        articles=95736,
        portals=29,
        updated_wib=datetime(2026, 12, 17, 17, 0),
        portal_options=(("KONTAN", "Kontan"),),
        rising_entities=(EntityRow(12, "Perry Warjiyo", "PERSON", 48, None),),
        active_portals=27,
        total_portals=29,
    )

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
    monkeypatch.setattr(entity_pages.comentions, "load_credited_source_ids", lambda *a, **k: frozenset())
    monkeypatch.setattr(entity_pages, "build_groups", lambda edges: Groups([frozenset({10, 13})], []))

    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


class TestAC1EditionConsensusArcsJumpBarAndChips:
    def test_edition_renders_consensus_arc_drawer_jump_bar_topic_chips_entities_and_ask(self, phase3_env):
        resp = phase3_env.get("/edisi/2026-12-17")
        assert resp.status_code == 200
        html = resp.text

        # Multi-portal consensus pill
        assert "Diliput 14 portal" in html

        # Expandable Alur 30 Hari drawer with timeline points + per-story watch_next
        assert "<details" in html and "Alur 30 Hari" in html
        assert "BI menahan suku bunga di 6,00%" in html
        assert "Pantau transmisi bunga kredit bank BUKU IV pada kuartal I 2027." in html

        # Sticky section jump bar with all 4 anchors
        assert 'id="edisi-jump-bar"' in html
        for anchor in ("#papan-pasar", "#dalam-60-detik", "#berita-utama", "#sekilas-lainnya"):
            assert f'href="{anchor}"' in html, f"Missing jump bar link to {anchor}"

        # Client-side topic filter chips on #sekilas-lainnya
        assert 'id="quick-hits-filters"' in html
        assert 'data-quick-topic=""' in html
        assert 'data-quick-topic="markets"' in html
        assert 'data-quick-topic="commodities_energy"' in html
        assert 'data-topic="markets"' in html
        assert 'data-topic="commodities_energy"' in html

        # Mentioned PERSON/ORGANIZATION entities beyond terkait_tickers, wired to #context-inspector
        assert 'hx-get="/entitas/10/inspector"' in html
        assert 'hx-get="/entitas/11/inspector"' in html
        assert 'hx-get="/entitas/12/inspector"' in html
        assert 'hx-target="#context-inspector"' in html
        assert "Bank Indonesia" in html
        assert "Perry Warjiyo" in html
        assert 'href="/entitas/11"' in html
        assert 'href="/entitas/12"' in html

        # One-click Tanyakan lanjutan link to /?q=...
        assert "Tanyakan lanjutan" in html
        assert re.search(r'<a[^>]*class="[^"]*edisi-ask-link[^"]*"[^>]*href="/\?q=[^"]+"', html)

        # Client JS handles quick-hits topic filtering without hardcoded reader prose
        js = PAGE_JS.read_text(encoding="utf-8")
        assert "data-quick-topic" in js or "quickTopic" in js


class TestAC2GroupedEditionArchiveWithHooks:
    def test_archive_groups_by_indonesian_month_and_shows_real_previews(self, phase3_env):
        resp = phase3_env.get("/edisi")
        assert resp.status_code == 200
        html = resp.text

        # Grouped under Indonesian month headings (Desember 2026 before November 2026)
        headings = re.findall(r'<h2[^>]*class="[^"]*edisi-archive-month[^"]*"[^>]*>(.*?)</h2>', html, re.S)
        cleaned_headings = [h.strip() for h in headings]
        assert "Desember 2026" in cleaned_headings, f"Missing Desember 2026 month heading in {cleaned_headings}"
        assert "November 2026" in cleaned_headings, f"Missing November 2026 month heading in {cleaned_headings}"
        assert cleaned_headings.index("Desember 2026") < cleaned_headings.index("November 2026")

        # Real hook / lead headline previews across v2 JSON (with hook), v2 JSON (lead fallback), and pre-v2 -ringkas.md
        assert "BI menaikkan suku bunga acuan sementara DPR mengesahkan UU Tata Cara Pelaksanaan Pidana Mati." in html
        assert "Indonesia dan AS menandatangani amendemen perjanjian dagang ART di sela KTT G20 Miami." in html
        assert "Ekspor Hilirisasi Nikel Tembus Rekor Kuartalan" in html


class TestAC3EntityDiscoveryTabsAndKseiAboveFold:
    def test_entitas_three_discovery_tabs_and_ksei_above_fold(self, phase3_env):
        # Tab 1: Emiten IDX (listed KSEI profiles with ticker + sector badges)
        r_emiten = phase3_env.get("/entitas", params={"tab": "emiten"})
        assert r_emiten.status_code == 200
        html_emiten = r_emiten.text
        assert "Emiten IDX" in html_emiten
        assert "Penggerak Makro 7H" in html_emiten
        assert "Lonjakan" not in html_emiten        # SYS-367: the tab is gone
        assert "BBCA" in html_emiten and "Keuangan" in html_emiten
        assert "BELI" in html_emiten and "Teknologi" in html_emiten

        # Tab 2: Penggerak Makro 7H (7-day volume leaders)
        r_makro = phase3_env.get("/entitas", params={"tab": "makro"})
        assert r_makro.status_code == 200
        html_makro = r_makro.text
        assert "Bank Central Asia" in html_makro
        assert "Bank Indonesia" in html_makro
        assert "Perry Warjiyo" in html_makro
        assert "95" in html_makro

        # SYS-367: the retired Lonjakan tab opens on Emiten IDX, with no burst headline
        r_lonjakan = phase3_env.get("/entitas", params={"tab": "lonjakan"})
        assert r_lonjakan.status_code == 200
        html_lonjakan = r_lonjakan.text
        assert 'id="tab-panel-emiten"' in html_lonjakan
        assert "Perry Warjiyo Pastikan BI Jaga Stabilitas Rupiah Usai Kenaikan BI Rate" not in html_lonjakan

        # Listed entity page: #ksei-section appears BEFORE #rail-section
        r_detail = phase3_env.get("/entitas/10")
        assert r_detail.status_code == 200
        html_detail = r_detail.text
        ksei_pos = html_detail.find('id="ksei-section"')
        rail_pos = html_detail.find('id="rail-section"')
        assert ksei_pos != -1, "Missing #ksei-section on /entitas/10"
        assert rail_pos != -1, "Missing #rail-section on /entitas/10"
        assert ksei_pos < rail_pos, f"Expected #ksei-section ({ksei_pos}) before #rail-section ({rail_pos})"


class TestAC4WebCopyContrastAndZeroSafeGates:
    def test_zero_safe_zero_literal_prose_and_wcag_aa_contrast(self):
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
