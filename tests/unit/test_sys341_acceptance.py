"""SYS-341 (#707, ADR-054): Acceptance tests for zero-build Coastal Sky 2.0
server-rendered <svg> intelligence surfaces wired to #context-inspector.
"""
import ast
from datetime import date, datetime, timezone
from pathlib import Path
import re
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.exc import ProgrammingError

from newscrawler.web import app as web_app
from tests.unit import test_rag_contrast as contrast_mod

REPO_ROOT = Path(__file__).resolve().parents[2]
CSS_PATH = REPO_ROOT / "newscrawler" / "web" / "static" / "style.css"
PAGE_JS_PATH = REPO_ROOT / "newscrawler" / "web" / "static" / "page.js"
SVG_MOD_PATH = REPO_ROOT / "newscrawler" / "web" / "svg_surfaces.py"

FORBIDDEN_ML_MODULES = frozenset({
    "torch",
    "sentence_transformers",
    "faiss",
    "qdrant_client",
    "transformers",
    "sklearn",
    "lightgbm",
    "xgboost",
})

FORBIDDEN_PRICE_PATTERNS = [
    re.compile(r"\bharga saham\b", re.IGNORECASE),
    re.compile(r"\bRp\s?\d[\d.,]*\s*/\s*lembar\b", re.IGNORECASE),
    re.compile(r"\bIHSG\s*[+-]\d", re.IGNORECASE),
]


def _make_pg_42p01(table_name: str) -> ProgrammingError:
    orig = SimpleNamespace(pgcode="42P01")
    return ProgrammingError(f'relation "{table_name}" does not exist', {}, orig)


class _FakeResult:
    def __init__(self, rows=None, scalar_val=None):
        self._rows = list(rows or [])
        self._scalar = scalar_val

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        if self._scalar is not None:
            return self._scalar
        if self._rows:
            row = self._rows[0]
            return row[0] if isinstance(row, tuple) else getattr(row, "val", row)
        return None


class _FakeSession:
    def __init__(self, router, executed_sql: list):
        self._router = router
        self.executed_sql = executed_sql
        self.rollbacks = 0

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.executed_sql.append(sql)
        if sql.strip().upper().startswith("SET LOCAL JIT = OFF"):
            return _FakeResult()
        return self._router(sql, params or {})

    def rollback(self):
        self.rollbacks += 1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _FakeDbClient:
    def __init__(self, router):
        self._router = router
        self.executed_sql: list = []

    def get_session(self):
        return _FakeSession(self._router, self.executed_sql)


def _fixture_router(include_optional_tables: bool = True, stability_warning: bool = False):
    as_of = date(2026, 12, 20)

    def _route(sql: str, params: dict):
        low = " ".join(sql.lower().split())

        # Entity lookup
        if "from entities" in low and "where entity_id = :eid" in low:
            eid = int(params["eid"])
            entities = {
                101: SimpleNamespace(entity_id=101, name="Grup Djarum", entity_type="ORGANIZATION", ticker=None, mention_count=120),
                102: SimpleNamespace(entity_id=102, name="PT Dwimuria Investama", entity_type="ORGANIZATION", ticker=None, mention_count=45),
                103: SimpleNamespace(entity_id=103, name="Bank Central Asia", entity_type="ORGANIZATION", ticker="BBCA", mention_count=980),
                104: SimpleNamespace(entity_id=104, name="Sarana Menara Nusantara", entity_type="ORGANIZATION", ticker="TOWR", mention_count=0),
            }
            row = entities.get(eid)
            return _FakeResult([row] if row else [])

        # max(as_of) probes
        if "select max(as_of) from entity_effective_ownership" in low:
            return _FakeResult(scalar_val=as_of)
        if "select max(as_of) from entity_structural_gaps" in low:
            return _FakeResult(scalar_val=as_of)
        if "select max(as_of) from outlet_intelligence_stats" in low:
            return _FakeResult(scalar_val=as_of)
        if "select max(as_of) from outlet_alignment_edges" in low:
            if not include_optional_tables:
                raise _make_pg_42p01("outlet_alignment_edges")
            return _FakeResult(scalar_val=as_of)

        # Ownership pyramid stakes (entity_effective_ownership)
        if "from entity_effective_ownership" in low:
            return _FakeResult([
                SimpleNamespace(
                    holder_entity_id=101,
                    holder_name="Grup Djarum",
                    holder_ticker=None,
                    target_entity_id=102,
                    target_name="PT Dwimuria Investama",
                    target_ticker=None,
                    direct_pct=55.0,
                    effective_pct=55.0,
                    hop_count=1,
                    is_cycle_member=False,
                    target_mentions=45,
                ),
                SimpleNamespace(
                    holder_entity_id=102,
                    holder_name="PT Dwimuria Investama",
                    holder_ticker=None,
                    target_entity_id=103,
                    target_name="Bank Central Asia",
                    target_ticker="BBCA",
                    direct_pct=54.9,
                    effective_pct=30.2,
                    hop_count=2,
                    is_cycle_member=True,
                    target_mentions=980,
                ),
                SimpleNamespace(
                    holder_entity_id=102,
                    holder_name="PT Dwimuria Investama",
                    holder_ticker=None,
                    target_entity_id=104,
                    target_name="Sarana Menara Nusantara",
                    target_ticker="TOWR",
                    direct_pct=50.0,
                    effective_pct=27.5,
                    hop_count=2,
                    is_cycle_member=False,
                    target_mentions=0,
                ),
            ])

        # Blind-spot siblings (entity_structural_gaps)
        if "from entity_structural_gaps" in low:
            return _FakeResult([
                SimpleNamespace(entity_a=103, entity_b=104, gap_kind="ksei_blind_spot", weight=27.5, evidence_count=0),
            ])

        # Story arcs for entity
        if "from story_arcs" in low:
            return _FakeResult([
                SimpleNamespace(
                    arc_id=45,
                    root_event_id=501,
                    title="Ekspansi Kredit Digital Perbankan 2026",
                    start_date=date(2026, 11, 10),
                    last_date=date(2026, 12, 17),
                    event_count=3,
                )
            ])

        if "from story_arc_edges" in low:
            return _FakeResult([
                SimpleNamespace(
                    arc_id=45,
                    parent_event_id=501,
                    child_event_id=502,
                    cosine_sim=0.91,
                    idf_jaccard=0.52,
                    link_method="deterministic_high",
                ),
                SimpleNamespace(
                    arc_id=45,
                    parent_event_id=502,
                    child_event_id=503,
                    cosine_sim=0.88,
                    idf_jaccard=0.47,
                    link_method="deterministic_high",
                ),
                SimpleNamespace(
                    arc_id=45,
                    parent_event_id=502,
                    child_event_id=504,
                    cosine_sim=0.85,
                    idf_jaccard=0.44,
                    link_method="deterministic_high",
                ),
            ])

        if "from events" in low and "any(:eids)" in low:
            return _FakeResult([
                SimpleNamespace(event_id=501, label="Rilis Kebijakan Kredit Digital", event_date=date(2026, 11, 10), n_canonical=6, n_outlets=5),
                SimpleNamespace(event_id=502, label="OJK Tetapkan Batas Bunga Baru", event_date=date(2026, 11, 24), n_canonical=18, n_outlets=14),
                SimpleNamespace(event_id=503, label="Bank Besar Sesuaikan Tarif Digital", event_date=date(2026, 12, 5), n_canonical=9, n_outlets=7),
                SimpleNamespace(event_id=504, label="Asosiasi Fintech Ajukan Banding", event_date=date(2026, 12, 17), n_canonical=7, n_outlets=6),
            ])

        # Single event lookup
        if "from events" in low and "where event_id = :evid" in low:
            evid = int(params["evid"])
            if evid in (501, 502, 503, 504):
                return _FakeResult([
                    SimpleNamespace(
                        event_id=evid,
                        label="OJK Tetapkan Batas Bunga Baru",
                        event_date=date(2026, 11, 24),
                        first_date=date(2026, 11, 24),
                        last_date=date(2026, 11, 25),
                        n_articles=20,
                        n_canonical=18,
                        n_outlets=14,
                    )
                ])
            return _FakeResult([])

        # Event members + sitemaps cascade
        if "from event_members" in low:
            t0 = datetime(2026, 11, 24, 8, 0, tzinfo=timezone.utc)
            t1 = datetime(2026, 11, 24, 8, 12, tzinfo=timezone.utc)
            t2 = datetime(2026, 11, 24, 8, 35, tzinfo=timezone.utc)
            t3 = datetime(2026, 11, 24, 9, 5, tzinfo=timezone.utc)
            return _FakeResult([
                SimpleNamespace(sitemap_id=1, sources="KOMPAS", headline="OJK Umumkan Aturan Baru Bunga Kredit Digital", link="https://kompas.com/1", posted_at=t0),
                SimpleNamespace(sitemap_id=2, sources="DETIK", headline="Ini Dampak Aturan Bunga OJK untuk Nasabah", link="https://detik.com/2", posted_at=t1),
                SimpleNamespace(sitemap_id=3, sources="CNBC", headline="Industri Perbankan Siap Ikuti Batas Bunga OJK", link="https://cnbcindonesia.com/3", posted_at=t2),
                SimpleNamespace(sitemap_id=4, sources="BISNIS", headline="Pengamat Soroti Risiko Margin Emiten Fintech", link="https://bisnis.com/4", posted_at=t3),
            ])

        # Optional event_framing_scores
        if "from event_framing_scores" in low:
            if not include_optional_tables:
                raise _make_pg_42p01("event_framing_scores")
            return _FakeResult([
                SimpleNamespace(
                    source="KOMPAS",
                    institutional_vs_critical=0.35,
                    hype_vs_analytical=-0.42,
                    bullish_vs_risk=0.12,
                ),
                SimpleNamespace(
                    source="BISNIS",
                    institutional_vs_critical=-0.55,
                    hype_vs_analytical=-0.20,
                    bullish_vs_risk=-0.48,
                ),
            ])

        # Optional outlet_alignment_edges
        if "from outlet_alignment_edges" in low:
            if not include_optional_tables:
                raise _make_pg_42p01("outlet_alignment_edges")
            return _FakeResult([
                SimpleNamespace(
                    source_a="KOMPAS",
                    source_b="KONTAN",
                    residual_alignment=0.68,
                    shared_events=12,
                    window_days=30,
                    rolling_30d_ari=None if stability_warning else 0.74,
                    stability_warning=stability_warning,
                ),
                SimpleNamespace(
                    source_a="DETIK",
                    source_b="CNBC",
                    residual_alignment=0.72,
                    shared_events=15,
                    window_days=30,
                    rolling_30d_ari=None if stability_warning else 0.74,
                    stability_warning=stability_warning,
                ),
                SimpleNamespace(
                    source_a="KOMPAS",
                    source_b="DETIK",
                    residual_alignment=-0.18,
                    shared_events=10,
                    window_days=30,
                    rolling_30d_ari=None if stability_warning else 0.74,
                    stability_warning=stability_warning,
                ),
            ])

        # outlet_intelligence_stats
        if "from outlet_intelligence_stats" in low:
            return _FakeResult([
                SimpleNamespace(source="KOMPAS", beat="all", events_participated=120, first_mover_wins=14, first_mover_rate=0.12, exclusivity_rate=0.28, empirical_authority=0.71),
                SimpleNamespace(source="KONTAN", beat="all", events_participated=98, first_mover_wins=11, first_mover_rate=0.11, exclusivity_rate=0.31, empirical_authority=0.68),
                SimpleNamespace(source="DETIK", beat="all", events_participated=160, first_mover_wins=20, first_mover_rate=0.13, exclusivity_rate=0.22, empirical_authority=0.74),
                SimpleNamespace(source="CNBC", beat="all", events_participated=115, first_mover_wins=10, first_mover_rate=0.09, exclusivity_rate=0.25, empirical_authority=0.66),
                SimpleNamespace(source="BISNIS", beat="all", events_participated=105, first_mover_wins=9, first_mover_rate=0.08, exclusivity_rate=0.35, empirical_authority=0.69),
            ])

        return _FakeResult([])

    return _route


def _build_client(monkeypatch, include_optional_tables: bool = True, stability_warning: bool = False):
    from newscrawler.web import svg_surfaces

    fake_db = _FakeDbClient(_fixture_router(include_optional_tables=include_optional_tables, stability_warning=stability_warning))
    store = svg_surfaces.SvgSurfaceStore(fake_db, ttl_s=0)
    monkeypatch.setattr(web_app, "_get_svg_surface_store", lambda: store)
    monkeypatch.setattr(web_app, "_shell_context", lambda stats=None: {
        "latest_edition_date": "2026-12-20",
        "active_portals": 36,
        "total_portals": 38,
    })
    return TestClient(web_app.app, cookies={"ns2_lang": "id"}), fake_db


class TestSys341AcceptanceAC1:
    """AC1: Deterministic server-rendered <svg>, zero npm/bundler, zero ML imports,
    0 prices/body prose, WCAG-AA TEXT_PAIRS coverage, keyboard tabindex/Escape focus restore."""

    @pytest.mark.parametrize("path", [
        "/entitas/101/peta-grup",
        "/entitas/101/alur",
        "/peristiwa/502/spektrum",
        "/media/peta",
    ])
    def test_four_endpoints_render_deterministic_svg_and_use_jit_off(self, monkeypatch, path):
        client, fake_db = _build_client(monkeypatch, include_optional_tables=True)
        r1 = client.get(path)
        r2 = client.get(path)
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert "<svg" in r1.text
        assert r1.text == r2.text, f"{path} output is not deterministic"

        # HTMX fragment mode also returns deterministic <svg>
        rh = client.get(path, headers={"HX-Request": "true"})
        assert rh.status_code == 200
        assert "<svg" in rh.text
        assert "<!DOCTYPE html>" not in rh.text

        # Zero prices or paywalled body prose
        for pat in FORBIDDEN_PRICE_PATTERNS:
            assert not pat.search(r1.text), f"Forbidden price pattern matched on {path}"

        # SET LOCAL jit = off executed
        assert any("SET LOCAL jit = off" in q for q in fake_db.executed_sql)

    @pytest.mark.parametrize("path", [
        "/peristiwa/502/spektrum",
        "/media/peta",
    ])
    def test_graceful_42p01_fallback_for_retired_optional_tables(self, monkeypatch, path):
        client, _ = _build_client(monkeypatch, include_optional_tables=False)
        resp = client.get(path)
        assert resp.status_code == 200
        assert "<svg" in resp.text

    def test_zero_npm_bundler_or_heavy_graph_js_assets(self, monkeypatch):
        for forbidden_file in ("package.json", "vite.config.js", "vite.config.ts", "webpack.config.js"):
            assert not (REPO_ROOT / forbidden_file).exists(), f"Forbidden bundler file: {forbidden_file}"
        client, _ = _build_client(monkeypatch, include_optional_tables=True)
        for path in ("/entitas/101/peta-grup", "/entitas/101/alur", "/peristiwa/502/spektrum", "/media/peta"):
            html = client.get(path).text.lower()
            for banned in ("d3.min.js", "cytoscape", "three.min.js", "webgl"):
                assert banned not in html, f"Forbidden asset {banned} in {path}"

    def test_zero_ml_imports_in_svg_surfaces_module(self):
        assert SVG_MOD_PATH.exists(), "newscrawler/web/svg_surfaces.py must exist"
        tree = ast.parse(SVG_MOD_PATH.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        leaked = imported & FORBIDDEN_ML_MODULES
        assert not leaked, f"ML imports forbidden in svg_surfaces.py: {sorted(leaked)}"

    def test_all_new_svg_tokens_registered_in_contrast_pairs(self):
        light_tokens = set(contrast_mod.LIGHT.keys())
        svg_tokens = {t for t in light_tokens if t.startswith("svg-")}
        assert svg_tokens, "Expected Coastal Sky --svg-* tokens in style.css"
        registered = {tok for pair in (contrast_mod.TEXT_PAIRS + contrast_mod.NON_TEXT_PAIRS) for tok in pair}
        missing = svg_tokens - registered
        assert not missing, f"Unregistered --svg-* tokens not in TEXT_PAIRS/NON_TEXT_PAIRS: {sorted(missing)}"

    def test_keyboard_tabindex_and_escape_focus_restore_wiring(self, monkeypatch):
        client, _ = _build_client(monkeypatch, include_optional_tables=True)
        for path in ("/entitas/101/peta-grup", "/entitas/101/alur", "/peristiwa/502/spektrum", "/media/peta"):
            html = client.get(path).text
            assert 'role="button"' in html, f"Missing role=button on SVG nodes in {path}"
            assert 'tabindex="0"' in html, f"Missing tabindex=0 on SVG nodes in {path}"
            assert 'aria-label="' in html, f"Missing aria-label on SVG nodes in {path}"
            assert 'hx-target="#context-inspector"' in html, f"Missing #context-inspector target in {path}"
            assert 'data-focus-restore="escape"' in html, f"Missing Escape focus-restore attribute in {path}"

        js = PAGE_JS_PATH.read_text(encoding="utf-8")
        assert "closeInspector" in js
        assert "restoreFocus" in js
        assert 'event.key === "Enter"' in js or "Enter" in js


class TestSys341AcceptanceAC2:
    """AC2: Responsive <= 375px accessible tree/list fallback for ownership pyramids & arc DAGs,
    and every interactive SVG node links to a #context-inspector HTMX detail target."""

    def test_pyramid_and_arc_dag_have_mobile_tree_fallback_and_badges(self, monkeypatch):
        client, _ = _build_client(monkeypatch, include_optional_tables=True)

        peta = client.get("/entitas/101/peta-grup").text
        assert "svg-mobile-fallback" in peta
        assert "svg-tree-list" in peta
        assert "svg-canvas-desktop" in peta
        assert "hx-target=\"#context-inspector\"" in peta
        assert "/entitas/103/inspector" in peta
        assert "4-siklus" in peta.lower() or "siklus" in peta.lower()
        assert "blind" in peta.lower() or "titik buta" in peta.lower()

        alur = client.get("/entitas/101/alur").text
        assert "svg-mobile-fallback" in alur
        assert "svg-tree-list" in alur
        assert "svg-canvas-desktop" in alur
        assert "hx-target=\"#context-inspector\"" in alur
        assert "/peristiwa/502/inspector" in alur

    def test_spektrum_and_media_peta_wire_inspector_and_suppress_unstable_blocs(self, monkeypatch):
        client, _ = _build_client(monkeypatch, include_optional_tables=True, stability_warning=False)
        spek = client.get("/peristiwa/502/spektrum").text
        assert "hx-target=\"#context-inspector\"" in spek
        assert "/media/KOMPAS/inspector" in spek or "/peristiwa/502/inspector" in spek
        assert "KOMPAS" in spek

        media_ok = client.get("/media/peta").text
        assert "hx-target=\"#context-inspector\"" in media_ok
        assert "/media/" in media_ok
        assert "TEMPO" in media_ok and "TIRTO" in media_ok

        # When stability_warning=True / rolling_30d_ari is None, bloc labels are suppressed
        client_warn, _ = _build_client(monkeypatch, include_optional_tables=True, stability_warning=True)
        media_warn = client_warn.get("/media/peta").text
        assert 'data-bloc-labels-suppressed="true"' in media_warn
        assert "TEMPO" in media_warn and "TIRTO" in media_warn

    def test_mobile_375px_css_media_query_switches_to_tree_fallback(self):
        css = CSS_PATH.read_text(encoding="utf-8")
        assert re.search(r"@media\s*\(max-width:\s*(?:375|480)px\)", css), "Missing <= 480px/375px mobile breakpoint"
        assert ".svg-mobile-fallback" in css
        assert ".svg-canvas-desktop" in css

    def test_event_and_media_inspector_endpoints_render_without_prices_or_body(self, monkeypatch):
        client, _ = _build_client(monkeypatch, include_optional_tables=True)
        r_ev = client.get("/peristiwa/502/inspector")
        assert r_ev.status_code == 200
        assert "OJK Tetapkan Batas Bunga Baru" in r_ev.text
        assert "data-inspector-close" in r_ev.text

        r_med = client.get("/media/KOMPAS/inspector")
        assert r_med.status_code == 200
        assert "KOMPAS" in r_med.text or "Kompas" in r_med.text
        assert "data-inspector-close" in r_med.text
