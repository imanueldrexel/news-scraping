"""SYS-315 (#673): Web UI Phase 2 acceptance tests (AC1-AC4).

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
from newscrawler.web.entity_pages import EntityRow, HolderRow, PairRow
from newscrawler.web.newsletter_pages import NewsletterStore
from newscrawler.web.query_processor import OK, AnswerResult
from newscrawler.web.session_manager import SessionManager
from newscrawler.web.site_stats import SiteStats
from newscrawler.web.turn_store import TurnStore
from tests.unit import test_rag_contrast, test_web_copy
from tests.unit.test_sys262_acceptance import AngleRow, TimelineFakeStore, TimelineWorld

TEMPLATES_DIR = Path(app_mod.__file__).parent / "templates"
PAGE_JS = Path(app_mod.__file__).parent / "static" / "page.js"
TODAY = date.today()
FIRST_WEEK = TODAY - timedelta(days=TODAY.weekday()) - timedelta(weeks=entity_pages.WEEKS - 1)
AS_OF = date(2026, 12, 16)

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
        }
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
    "article_count": 420,
    "outlet_count": 24,
    "footer": "Disusun dari 420 artikel lintas 24 portal berita Indonesia.",
    "format": "v2",
    "schema_version": "2.0",
}

HOLDERS = [
    HolderRow("PT Dwimuria Investama Andalan", 54.94, AS_OF),
    HolderRow("Investor <script>alert(1)</script>", 3.25, AS_OF),
]


class _Phase2EntityStore(TimelineFakeStore):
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


@pytest.fixture
def phase2_env(tmp_path, monkeypatch):
    (tmp_path / "2026-12-16-edition.json").write_text(
        json.dumps(SAMPLE_EDITION, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    newsletter_store = NewsletterStore(db_client=None, digests_dir=tmp_path)
    newsletter_store.resolve_entity_links = lambda tickers: {"BBCA": 10}

    world = TimelineWorld()
    world.entity(10, "Bank Central Asia", "ORGANIZATION", count=2316, ticker="BBCA")
    world.listed[10] = ("BBCA", "Keuangan")
    world.entity(11, "Sri Mulyani", "PERSON", count=410)
    world.entity(12, "PT Global Digital Niaga Tbk", "ORGANIZATION", count=180, ticker="BELI")
    world.entity(99, "Jakarta", "LOCATION", count=900)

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
                "BBCA Catat Pertumbuhan Kredit Double Digit",
                "https://www.kontan.co.id/news/bbca-kredit",
                "KONTAN",
                AS_OF,
            )
        ],
    )

    entity_store = _Phase2EntityStore(world)
    entity_store.rising_entities = lambda as_of: []
    entity_store.recent_article_ids = lambda ids, as_of: {}

    rising = (EntityRow(10, "Bank Central Asia", "ORGANIZATION", 45, "BBCA"),)
    stats = SiteStats(
        articles=95736,
        portals=29,
        updated_wib=datetime(2026, 12, 16, 17, 0),
        portal_options=(("KONTAN", "Kontan"),),
        rising_entities=rising,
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
    monkeypatch.setattr(entity_pages, "build_groups", lambda edges: Groups([frozenset({10, 12})], []))

    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


class TestAC1ThreePaneWorkbench:
    def test_workbench_renders_rail_center_and_inspector_on_all_surfaces(self, phase2_env):
        for path in ("/", "/edisi/2026-12-16", "/entitas"):
            resp = phase2_env.get(path)
            assert resp.status_code == 200, f"{path} returned {resp.status_code}"
            html = resp.text

            # Phase 1 contracts preserved
            assert '<header class="topbar">' in html
            assert 'class="mobile-nav"' in html

            # Phase 2 3-pane workbench
            assert 'id="workbench-rail"' in html, f"{path} missing #workbench-rail"
            assert 'id="workbench-center"' in html, f"{path} missing #workbench-center"
            assert 'id="context-inspector"' in html, f"{path} missing #context-inspector"
            assert 'id="pinned-entities"' in html, f"{path} missing #pinned-entities"
            assert 'id="rail-freshness"' in html, f"{path} missing #rail-freshness"
            assert 'id="omni-modal"' in html, f"{path} missing #omni-modal"

            rail_match = re.search(r'<aside[^>]*id="workbench-rail"[^>]*>(.*?)</aside>', html, re.S)
            assert rail_match is not None, f"{path} missing <aside id='workbench-rail'>"
            rail = rail_match.group(1)
            assert 'href="/"' in rail
            assert 'href="/edisi/2026-12-16"' in rail, f"{path} Edisi Hari Ini must point to latest /edisi/{{date}}"
            assert 'href="/entitas"' in rail
            assert 'href="/edisi"' in rail
            assert "data-omni-open" in rail
            assert "27/29" in rail, f"{path} freshness badge must show active_portals/total_portals"

        # Phase 1 masthead preserved on /edisi/{date}
        edisi_html = phase2_env.get("/edisi/2026-12-16").text
        assert '<section class="edisi-masthead"' in edisi_html

    def test_web_copy_and_contrast_gates_and_zero_safe(self):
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


class TestAC2EntityInspectorAndChipWiring:
    def test_listed_entity_inspector_renders_ksei_above_fold_and_rejects_location(self, phase2_env):
        resp = phase2_env.get("/entitas/10/inspector")
        assert resp.status_code == 200
        html = resp.text

        assert "Bank Central Asia" in html
        assert "BBCA" in html
        assert "Keuangan" in html
        assert "PT Dwimuria Investama Andalan" in html
        assert "54,94%" in html
        assert "BELI" in html
        assert "PT Global Digital Niaga Tbk" in html

        # KSEI ownership & group must appear ABOVE THE FOLD (before sparkbar, co-mentions, Linimasa)
        ksei_pos = html.find('id="inspector-ksei"')
        spark_pos = html.find("inspector-sparkbar")
        comention_pos = html.find("inspector-comentions")
        timeline_pos = html.find("inspector-timeline")
        assert ksei_pos != -1, "Missing #inspector-ksei section"
        assert spark_pos != -1, "Missing SVG inspector-sparkbar"
        assert comention_pos != -1, "Missing inspector-comentions section"
        assert timeline_pos != -1, "Missing inspector-timeline section"
        assert ksei_pos < spark_pos < comention_pos < timeline_pos, (
            f"Expected KSEI above the fold before sparkbar/comentions/timeline, got "
            f"ksei={ksei_pos}, spark={spark_pos}, comention={comention_pos}, timeline={timeline_pos}"
        )

        # SVG sparkbar, co-mentions, deduplicated Linimasa, pin toggle, and Tanyakan tentang link
        assert "<svg" in html and "inspector-sparkbar" in html
        assert "Sri Mulyani" in html
        assert html.count("BBCA Catat Pertumbuhan Kredit Double Digit") == 1, "Single-angle Linimasa must not duplicate headline"
        assert "data-pin-entity" in html
        assert "Tanyakan tentang Bank Central Asia" in html
        assert "/?q=" in html

        # Autoescaped XSS payload
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html

        # LOCATION and unknown entity -> 404
        assert phase2_env.get("/entitas/99/inspector").status_code == 404
        assert phase2_env.get("/entitas/99999/inspector").status_code == 404

    def test_entity_chips_in_templates_wire_htmx_to_context_inspector(self, phase2_env):
        index_html = phase2_env.get("/").text
        assert 'hx-get="/entitas/10/inspector"' not in index_html     # SYS-367: no rising chips on /
        assert 'hx-target="#context-inspector"' not in index_html
        assert 'href="/entitas/10"' not in index_html

        edisi_html = phase2_env.get("/edisi/2026-12-16").text
        assert 'hx-get="/entitas/10/inspector"' in edisi_html
        assert 'hx-target="#context-inspector"' in edisi_html
        assert 'href="/entitas/10"' in edisi_html

        turn_src = (TEMPLATES_DIR / "_turn.html").read_text(encoding="utf-8")
        assert 'hx-get="/entitas/{{ ent.entity_id }}/inspector"' in turn_src
        assert 'hx-target="#context-inspector"' in turn_src
        assert 'href="/entitas/{{ ent.entity_id }}"' in turn_src


class TestAC3OmniSearchAndPageJs:
    def test_omni_endpoint_matches_tickers_entities_and_ask_action(self, phase2_env):
        resp = phase2_env.get("/api/omni?q=BBCA")
        assert resp.status_code == 200
        html = resp.text
        assert "Bank Central Asia" in html
        assert "BBCA" in html
        assert 'hx-get="/entitas/10/inspector"' in html
        assert 'hx-target="#context-inspector"' in html
        assert 'href="/?q=BBCA"' in html

        resp_person = phase2_env.get("/api/omni?q=Sri")
        assert resp_person.status_code == 200
        assert "Sri Mulyani" in resp_person.text

        xss = phase2_env.get("/api/omni", params={"q": "<script>alert(1)</script>"})
        assert xss.status_code == 200
        assert "<script>alert(1)</script>" not in xss.text

    def test_page_js_handles_omni_pins_and_cite_hover_with_zero_hardcoded_prose(self):
        js = PAGE_JS.read_text(encoding="utf-8")

        # Omni modal shortcuts & close
        assert "omni-modal" in js
        assert "metaKey" in js and "ctrlKey" in js
        assert "Escape" in js

        # localStorage pinned entities
        assert "na-pinned-entities" in js
        assert "pinned-entities" in js
        assert "data-pin-entity" in js

        # Citation hover & click highlighting
        assert "a.cite" in js
        assert "mouseover" in js
        assert "is-cite-hover" in js

        # Zero hardcoded reader prose in page.js
        stripped = re.sub(r"//[^\n]*", "", js)
        literals = [dq or sq for dq, sq in re.findall(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'', stripped)]
        fragments = {
            f.strip()
            for k, v in vars(copy).items()
            if k.isupper() and isinstance(v, str)
            for f in re.split(r"\{[^}]*\}", v)
            if len(re.findall(r"[^\W\d_]", f)) >= 4
        }
        for lit in literals:
            hits = [f for f in fragments if f in lit]
            assert not hits, f"page.js hardcodes reader text {hits} in {lit!r}"


class TestAC4Adr005TwoStepRagPreserved:
    def test_two_step_htmx_rag_and_autoescaped_citations_unchanged(self, monkeypatch):
        sessions = SessionManager()
        turns = TurnStore()
        fake_hits = [
            {
                "n": 1,
                "title": "BBCA Catat Laba Bersih Naik",
                "snippet": "Laba bersih Bank Central Asia tumbuh stabil.",
                "source": "KONTAN",
                "date": date(2026, 12, 16),
                "topic": "markets",
                "link": "https://www.kontan.co.id/news/bbca-laba",
                "entities": [{"entity_id": 10, "name": "Bank Central Asia", "entity_type": "ORGANIZATION"}],
            }
        ]

        monkeypatch.setattr(app_mod, "_sessions", sessions)
        monkeypatch.setattr(app_mod, "_turns", turns)
        monkeypatch.setattr(app_mod, "_retrieve", lambda q, filters, history: fake_hits)
        monkeypatch.setattr(
            app_mod,
            "_answer",
            lambda q, hits, history: AnswerResult(
                OK,
                text="Laba BBCA naik <script>x</script> [1].",
                blocks=[
                    SimpleNamespace(
                        kind="p",
                        items=[
                            [
                                SimpleNamespace(kind="text", text="Laba BBCA naik <script>x</script> "),
                                SimpleNamespace(kind="cite", n=1, text="[1]"),
                                SimpleNamespace(kind="text", text="."),
                            ]
                        ],
                    )
                ],
            ),
        )

        client = TestClient(app_mod.app, cookies={"ns2_lang": "id"})
        step1 = client.post("/api/query/form", data={"query": "Bagaimana laba BBCA?"})
        assert step1.status_code == 200
        html1 = step1.text

        turn_match = re.search(r'hx-post="/api/answer/([A-Za-z0-9]+)"', html1)
        assert turn_match is not None, "Step 1 must emit ADR-005 hx-post='/api/answer/{turn_id}'"
        turn_id = turn_match.group(1)
        assert 'hx-trigger="load"' in html1
        assert f'id="src-{turn_id}-1"' in html1
        assert 'hx-get="/entitas/10/inspector"' in html1
        assert 'hx-target="#context-inspector"' in html1
        assert 'id="followup"' in html1
        assert turns.get(turn_id) is not None

        step2 = client.post(f"/api/answer/{turn_id}")
        assert step2.status_code == 200
        html2 = step2.text
        assert f'<a class="cite" href="#src-{turn_id}-1"' in html2
        assert "<script>x</script>" not in html2
        assert "&lt;script&gt;x&lt;/script&gt;" in html2
        assert turns.get(turn_id) is None, "Completed turn must be released from TurnStore"
