"""Acceptance tests for SYS-326 (#687, ADR-042): Price-free Conglomerate Group Radar web views."""
import ast
import inspect
import re
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import ProgrammingError

import newscrawler.web.app as app_mod
from newscrawler.web import entity_pages
from newscrawler.web import group_radar
from newscrawler.web.site_stats import SiteStats

ALLOWED_TABLES = frozenset({
    "entity_effective_ownership",
    "entity_blast_ppr",
    "entity_structural_gaps",
    "entity_drift_bridges",
    "entities",
    "listed_companies",
})

FORBIDDEN_TABLES = frozenset({
    "entity_relations",
    "entity_mentions",
    "entity_comentions",
    "chunks",
    "articles",
})

FORBIDDEN_IMPORTS = frozenset({
    "torch",
    "sentence_transformers",
    "faiss",
    "transformers",
    "scipy",
    "networkx",
    "sklearn",
    "conglomerate_graph",
    "link_graph",
})

PRICE_OR_RETURN_PATTERNS = (
    re.compile(r"\bRp\s?\d", re.I),
    re.compile(r"\bIHSG\b"),
    re.compile(r"\byfinance\b", re.I),
    re.compile(r"market-strip", re.I),
    re.compile(r"\bstock\s+price\b", re.I),
    re.compile(r"\bstock\s+return\b", re.I),
)


class _FakeEntityStore:
    def __init__(self, entities):
        self._entities = {e.entity_id: e for e in entities}

    def entity(self, entity_id):
        return self._entities.get(entity_id)

    def names(self, entity_id):
        e = self._entities.get(entity_id)
        return [e.name] if e else []

    def weekly_mentions(self, entity_id, since):
        return []

    def recent_articles(self, entity_id, limit):
        return []

    def comention_pairs(self, entity_id, limit):
        return []

    def shared_articles(self, entity_id, others, since, per_pair=20):
        return {}

    def listed(self, entity_id):
        e = self._entities.get(entity_id)
        if e and e.ticker:
            return (e.ticker, "Keuangan")
        return None

    def ksei_holders(self, entity_id):
        return []

    def ksei_edges(self):
        return []

    def listed_entities(self, ids):
        return {}

    def timeline(self, entity_id, before_date=None, before_id=None, limit=20):
        return []


class _FakeGroupRadarStore:
    """In-memory fixture returning precomputed ADR-042 rows for AC1."""

    def __init__(self, empty: bool = False):
        self.empty = empty
        self.as_of = date(2026, 12, 18)

    def list_groups(self, limit: int = 50, min_members: int = 3):
        if self.empty:
            return {
                "as_of": None,
                "groups": [],
                "gaps": [],
                "drift_bridges": [],
                "cycle_count": 0,
            }
        return {
            "as_of": self.as_of,
            "cycle_count": 1,
            "groups": [
                {
                    "holder_entity_id": 100,
                    "holder_name": "Danantara AM",
                    "holder_ticker": None,
                    "listed_count": 3,
                    "has_cycle": False,
                    "max_effective_pct": 60.0,
                    "members": [
                        {"entity_id": 101, "name": "Bank Mandiri", "ticker": "BMRI", "direct_pct": 52.0, "effective_pct": 52.0, "hop_count": 1, "is_cycle_member": False},
                        {"entity_id": 102, "name": "Bank Negara Indonesia", "ticker": "BBNI", "direct_pct": 60.0, "effective_pct": 60.0, "hop_count": 1, "is_cycle_member": False},
                        {"entity_id": 103, "name": "Bank Syariah Indonesia", "ticker": "BRIS", "direct_pct": 0.0, "effective_pct": 48.54, "hop_count": 2, "is_cycle_member": False},
                    ],
                },
                {
                    "holder_entity_id": 200,
                    "holder_name": "MNC Asia Holding",
                    "holder_ticker": "BHIT",
                    "listed_count": 3,
                    "has_cycle": True,
                    "max_effective_pct": 41.75,
                    "members": [
                        {"entity_id": 201, "name": "MNC Land", "ticker": "KPIG", "direct_pct": 40.0, "effective_pct": 41.75, "hop_count": 1, "is_cycle_member": True},
                        {"entity_id": 202, "name": "MNC Kapital Indonesia", "ticker": "BCAP", "direct_pct": 35.0, "effective_pct": 36.53, "hop_count": 1, "is_cycle_member": True},
                        {"entity_id": 203, "name": "Global Mediacom", "ticker": "BMTR", "direct_pct": 30.0, "effective_pct": 31.32, "hop_count": 1, "is_cycle_member": True},
                    ],
                },
            ],
            "gaps": [
                group_radar.StructuralGapRow(301, "Saraswanti Indoland", "SWID", 302, "Saraswanti Anugerah", "SAMF", "ksei_blind_spot", 0.55, 0, self.as_of),
                group_radar.StructuralGapRow(303, "Lima Dua Lima Tiga", "LUCY", 304, "Pollux Properties", "POLL", "emergent_clique", 0.38, 4, self.as_of),
            ],
            "drift_bridges": [
                group_radar.DriftBridgeRow(401, "Bakrie Sumatera", "UNSP", 402, "KPK", None, "idx_regulator", 5, 3, [9001, 9002], self.as_of),
            ],
        }

    def group_detail(self, holder_entity_id: int):
        if self.empty or holder_entity_id not in (100, 200):
            return None
        is_cycle = holder_entity_id == 200
        return {
            "as_of": self.as_of,
            "holder_entity_id": holder_entity_id,
            "holder_name": "MNC Asia Holding" if is_cycle else "Danantara AM",
            "holder_ticker": "BHIT" if is_cycle else None,
            "has_cycle": is_cycle,
            "stakes": [
                group_radar.EffectiveStakeRow(
                    holder_entity_id,
                    "MNC Asia Holding" if is_cycle else "Danantara AM",
                    "BHIT" if is_cycle else None,
                    201 if is_cycle else 103,
                    "MNC Land" if is_cycle else "Bank Syariah Indonesia",
                    "KPIG" if is_cycle else "BRIS",
                    "Properti & Real Estat" if is_cycle else "Keuangan",
                    40.0 if is_cycle else 0.0,
                    41.75 if is_cycle else 48.54,
                    1 if is_cycle else 2,
                    [],
                    is_cycle,
                    self.as_of,
                )
            ],
            "ppr_ksei": [
                group_radar.BlastPprRow(201 if is_cycle else 103, 202 if is_cycle else 101, "MNC Kapital Indonesia" if is_cycle else "Bank Mandiri", "BCAP" if is_cycle else "BMRI", 0.24, 0.0, 1, None, self.as_of)
            ],
            "ppr_comention": [
                group_radar.BlastPprRow(201 if is_cycle else 103, 203 if is_cycle else 102, "Global Mediacom" if is_cycle else "Bank Negara Indonesia", "BMTR" if is_cycle else "BBNI", 0.0, 0.18, None, 1, self.as_of)
            ],
            "gaps": [
                group_radar.StructuralGapRow(301, "Saraswanti Indoland", "SWID", 302, "Saraswanti Anugerah", "SAMF", "ksei_blind_spot", 0.55, 0, self.as_of),
            ],
            "drift_bridges": [
                group_radar.DriftBridgeRow(401, "Bakrie Sumatera", "UNSP", 402, "KPK", None, "idx_regulator", 5, 3, [9001], self.as_of),
            ],
        }

    def entity_radar(self, entity_id: int):
        if self.empty:
            return {
                "as_of": None,
                "is_cycle_member": False,
                "incoming_stakes": [],
                "outgoing_stakes": [],
                "ppr_ksei": [],
                "ppr_comention": [],
                "gaps": [],
                "drift_bridges": [],
                "group_links": [],
            }
        return {
            "as_of": self.as_of,
            "is_cycle_member": True,
            "incoming_stakes": [
                group_radar.EffectiveStakeRow(100, "Danantara AM", None, entity_id, "Bank Syariah Indonesia", "BRIS", "Keuangan", 0.0, 48.54, 2, [], True, self.as_of),
            ],
            "outgoing_stakes": [],
            "ppr_ksei": [
                group_radar.BlastPprRow(entity_id, 101, "Bank Mandiri", "BMRI", 0.24, 0.0, 1, None, self.as_of),
            ],
            "ppr_comention": [
                group_radar.BlastPprRow(entity_id, 102, "Bank Negara Indonesia", "BBNI", 0.0, 0.18, None, 1, self.as_of),
            ],
            "gaps": [
                group_radar.StructuralGapRow(entity_id, "Bank Syariah Indonesia", "BRIS", 301, "Saraswanti Indoland", "SWID", "ksei_blind_spot", 0.55, 0, self.as_of),
                group_radar.StructuralGapRow(entity_id, "Bank Syariah Indonesia", "BRIS", 303, "Lima Dua Lima Tiga", "LUCY", "emergent_clique", 0.38, 4, self.as_of),
            ],
            "drift_bridges": [
                group_radar.DriftBridgeRow(entity_id, "Bank Syariah Indonesia", "BRIS", 402, "KPK", None, "idx_regulator", 5, 3, [9001], self.as_of),
            ],
            "group_links": [
                {"holder_entity_id": 100, "holder_name": "Danantara AM"},
            ],
        }


class _RecordingResult:
    def fetchall(self):
        return []

    def fetchone(self):
        return None

    def scalar(self):
        return None


class _RecordingSession:
    def __init__(self, statements_log):
        self._statements_log = statements_log

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self._statements_log.append(sql)
        return _RecordingResult()


class _RecordingClient:
    def __init__(self):
        self.sessions = []

    @contextmanager
    def get_session(self):
        log = []
        self.sessions.append(log)
        yield _RecordingSession(log)


class _MissingTableClient:
    @contextmanager
    def get_session(self):
        class _FailSession:
            def execute(self, stmt, params=None):
                sql = str(stmt).strip().lower()
                if sql.startswith("set local"):
                    return _RecordingResult()
                orig = type("UndefinedTable", (Exception,), {"pgcode": "42P01"})()
                raise ProgrammingError(str(stmt), params, orig)

        yield _FailSession()


def _wire_app(monkeypatch, radar_store, entity_store):
    stats = SiteStats(1000, 12, datetime(2026, 12, 18, 20, 0), (("KONTAN", "Kontan"),))
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: SimpleNamespace(latest_edition_date=lambda: None))
    monkeypatch.setattr(app_mod, "_get_group_radar_store", lambda: radar_store)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: entity_store)
    monkeypatch.setattr(app_mod, "_processor", None)
    monkeypatch.setattr(app_mod, "_dense_repo", None)
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


class TestSys326AcceptanceAC1:
    def test_grup_and_entitas_render_weff_cycle_gaps_and_drift_price_free(self, monkeypatch):
        bris = entity_pages.EntityRow(103, "Bank Syariah Indonesia", "ORGANIZATION", 250, "BRIS")
        client = _wire_app(monkeypatch, _FakeGroupRadarStore(), _FakeEntityStore([bris]))

        # 1) GET /grup index
        r_idx = client.get("/grup")
        assert r_idx.status_code == 200
        html_idx = r_idx.text
        assert "Danantara AM" in html_idx
        assert "48,54%" in html_idx
        assert "MNC Asia Holding" in html_idx
        assert "41,75%" in html_idx
        assert "4-siklus" in html_idx.lower() or "siklus" in html_idx.lower()
        assert "SWID" in html_idx and "SAMF" in html_idx
        assert "LUCY" in html_idx and "POLL" in html_idx
        assert "UNSP" in html_idx and "KPK" in html_idx

        # 2) GET /grup/{group_key} detail
        r_det = client.get("/grup/200")
        assert r_det.status_code == 200
        html_det = r_det.text
        assert "MNC Asia Holding" in html_det
        assert "41,75%" in html_det
        assert "4-siklus" in html_det.lower() or "siklus" in html_det.lower()
        assert "BCAP" in html_det and "BMTR" in html_det

        # 3) GET /entitas/{id} extended with Group Radar cards
        r_ent = client.get("/entitas/103")
        assert r_ent.status_code == 200
        html_ent = r_ent.text
        assert "Danantara AM" in html_ent
        assert "48,54%" in html_ent
        assert "4-siklus" in html_ent.lower() or "siklus" in html_ent.lower()
        assert "SWID" in html_ent and "LUCY" in html_ent
        assert "KPK" in html_ent
        assert "BMRI" in html_ent and "BBNI" in html_ent

        # 4) Hard price-free shield across all radar responses
        for label, html in (("/grup", html_idx), ("/grup/200", html_det), ("/entitas/103", html_ent)):
            for pat in PRICE_OR_RETURN_PATTERNS:
                assert not pat.search(html), f"{label} leaked forbidden price/return pattern {pat.pattern}"

        # 5) Zero ML model imports / initialization on GET path
        assert app_mod._processor is None
        assert app_mod._dense_repo is None
        source = inspect.getsource(group_radar)
        tree = ast.parse(source)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                for part in node.module.split("."):
                    imported.add(part)
        assert not (imported & FORBIDDEN_IMPORTS), f"Forbidden ML/graph imports in group_radar.py: {imported & FORBIDDEN_IMPORTS}"

    def test_empty_or_missing_precomputed_tables_render_clean_200(self, monkeypatch):
        bris = entity_pages.EntityRow(103, "Bank Syariah Indonesia", "ORGANIZATION", 250, "BRIS")
        store = group_radar.GroupRadarStore(_MissingTableClient())
        client = _wire_app(monkeypatch, store, _FakeEntityStore([bris]))

        r_idx = client.get("/grup")
        assert r_idx.status_code == 200
        r_ent = client.get("/entitas/103")
        assert r_ent.status_code == 200
        assert "Bank Syariah Indonesia" in r_ent.text


class TestSys326AcceptanceAC2:
    def test_sql_reader_sets_local_jit_off_and_reads_only_precomputed_tables(self):
        client = _RecordingClient()
        store = group_radar.GroupRadarStore(client)

        store.list_groups()
        store.group_detail(100)
        store.entity_radar(103)

        assert len(client.sessions) >= 3, "Expected separate DB sessions for list_groups, group_detail, entity_radar"
        table_pattern = re.compile(r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)", re.I)
        write_pattern = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE)\b", re.I)

        for idx, session_stmts in enumerate(client.sessions):
            assert session_stmts, f"Session {idx} executed no SQL"
            first_sql = " ".join(session_stmts[0].strip().lower().split())
            assert first_sql == "set local jit = off", f"Session {idx} did not start with SET LOCAL jit = off: {session_stmts[0]!r}"

            for stmt in session_stmts[1:]:
                assert not write_pattern.search(stmt), f"Write statement forbidden in read-only reader: {stmt}"
                tables = {m.group(1).lower() for m in table_pattern.finditer(stmt)}
                # Exclude CTE aliases if any appear in FROM
                cte_names = {m.group(1).lower() for m in re.finditer(r"\b(?:WITH|,)\s*([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", stmt, re.I)}
                real_tables = tables - cte_names
                assert not (real_tables & FORBIDDEN_TABLES), f"Forbidden live/raw table queried: {real_tables & FORBIDDEN_TABLES} in {stmt}"
                assert real_tables.issubset(ALLOWED_TABLES), f"Unexpected table(s) queried: {real_tables - ALLOWED_TABLES} in {stmt}"
