"""OPS-90 (#714): Frozen Red acceptance tests for optimized Builders 5 & 6 and
isolated wiring of all 6 deterministic nightly intelligence builders in run_scheduled_extraction.py.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from newscrawler.core.knowledge_extractor import ExtractionResult

ROOT = Path(__file__).resolve().parents[2]


def _load_script(rel_path: str, name: str):
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestAC1Builder5EntityBaselines:
    """AC1: Batched Qdrant POST retrieval, graceful error handling, active/watched scoping, dry-run."""

    def test_ac1_batched_qdrant_post_retrieval_and_error_handling(self, monkeypatch):
        mod = _load_script("scripts/build_entity_baselines.py", "build_entity_baselines_ops90_ac1")

        # Must expose batched Qdrant POST helper
        assert hasattr(mod, "fetch_l1_vectors_batch"), "Missing fetch_l1_vectors_batch helper"

        rng = np.random.default_rng(90)
        v1 = (rng.normal(size=384).astype(np.float32)).tolist()
        v2 = (rng.normal(size=384).astype(np.float32)).tolist()
        v3 = (rng.normal(size=384).astype(np.float32)).tolist()

        post_calls = []

        class _FakeResp:
            def __init__(self, payload, status_code=200):
                self._payload = payload
                self.status_code = status_code

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError(f"HTTP {self.status_code}")

            def json(self):
                return self._payload

        class _FakeSession:
            def post(self, url, json=None, timeout=None):
                post_calls.append((url, json, timeout))
                ids = list(json["ids"])
                if 999 in ids:
                    raise RuntimeError("transient qdrant error")
                pts = []
                vec_map = {1: v1, 2: v2, 3: v3}
                for cid in ids:
                    if cid in vec_map:
                        pts.append({"id": cid, "vector": vec_map[cid]})
                return _FakeResp({"result": pts})

        # 5 IDs with batch_size=3 -> 2 POST calls; second batch errors gracefully without crashing
        got = mod.fetch_l1_vectors_batch(
            [1, 2, 3, 999, 1000],
            qdrant_url="http://127.0.0.1:6333",
            batch_size=3,
            session=_FakeSession(),
        )
        assert len(post_calls) == 2
        assert post_calls[0][0] == "http://127.0.0.1:6333/collections/news_l1/points"
        assert post_calls[0][1] == {"ids": [1, 2, 3], "with_vector": True, "with_payload": False}
        assert set(got.keys()) == {1, 2, 3}
        assert got[1].shape == (384,)

        # End-to-end build_baselines_for_entities in dry_run=True performs 0 persist calls
        persist_calls = []
        monkeypatch.setattr(mod, "persist_entity_baselines", lambda *a, **kw: persist_calls.append((a, kw)))

        class _FakeCursor:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                self._sql = sql
                self._params = params

            def fetchall(self):
                if "FROM entity_mentions" in self._sql and "chunks" in self._sql:
                    return [(101, 1), (101, 2), (101, 3)]
                return [(101,)]

        class _FakeConn:
            def __init__(self):
                self.commits = 0

            def cursor(self):
                return _FakeCursor()

            def commit(self):
                self.commits += 1

        monkeypatch.setattr(
            mod,
            "fetch_l1_vectors_batch",
            lambda cids, **kw: {cid: np.asarray(vec, dtype=np.float32) for cid, vec in [(1, v1), (2, v2), (3, v3)] if cid in cids},
        )
        fake_conn = _FakeConn()
        stats = mod.build_baselines_for_entities(
            fake_conn,
            as_of=date(2026, 12, 20),
            entity_ids=[101],
            dry_run=True,
        )
        assert stats["entities_scanned"] == 1
        assert stats["entities_built"] == 1
        assert stats["total_medoids"] >= 1
        assert persist_calls == []
        assert fake_conn.commits == 0

    def test_ac1_scoping_cli_flags_and_target_selector(self):
        mod = _load_script("scripts/build_entity_baselines.py", "build_entity_baselines_ops90_ac1b")
        assert hasattr(mod, "select_target_entities"), "Missing select_target_entities helper"
        assert hasattr(mod, "build_arg_parser"), "Missing build_arg_parser helper"

        parser = mod.build_arg_parser()
        args = parser.parse_args(["--dry-run", "--min-mentions", "150", "--max-entities", "500", "--limit-entities", "25"])
        assert args.dry_run is True
        assert args.min_mentions == 150
        assert args.max_entities == 500
        assert args.limit_entities == 25

        executed_sql = []

        class _FakeCursor:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                executed_sql.append((sql, params))

            def fetchone(self):
                return (True,)

            def fetchall(self):
                last = executed_sql[-1][0]
                if "watch_specs" in last:
                    return [(10,), (20,)]
                return [(20,), (30,), (40,)]

        class _FakeConn:
            def cursor(self):
                return _FakeCursor()

        targets = mod.select_target_entities(
            _FakeConn(),
            as_of=date(2026, 12, 20),
            window_days=60,
            min_mentions=100,
            max_entities=10,
            limit_entities=0,
        )
        # Watched entities prioritized and deduplicated
        assert 10 in targets and 20 in targets
        assert len(targets) == len(set(targets))


class TestAC2Builder6AffiliationsQuotes:
    """AC2: Keyset-batched article scan, extracted-article filter, lookback default, dry-run."""

    def test_ac2_keyset_batched_article_scan_skips_unextracted_and_links_named_speakers(self):
        mod = _load_script("scripts/build_affiliations_quotes.py", "build_affiliations_quotes_ops90_ac2")

        article_rows = [
            (
                1001,
                501,
                '"Kami menargetkan pertumbuhan kredit 12 persen tahun ini," ujar Darmawan Junaidi, Direktur Utama PT Bank Mandiri Tbk.',
                datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc),
                1,  # knowledge_extracted=1
            ),
            (
                1002,
                None,
                '"Kinerja perseroan tetap solid sepanjang kuartal ketiga," kata Sunarso di Jakarta.',
                datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc),
                0,  # knowledge_extracted=0, but HAS entity_mentions (like integration test)
            ),
            (
                1003,
                None,
                '"Likuiditas pasar modal masih sangat kuat," ujar Budi Gunadi di Jakarta.',
                datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc),
                0,  # unextracted, NO entity_mentions -> must be skipped by SQL filter
            ),
        ]
        mention_sids = {1001, 1002}
        article_queries = []
        write_queries = []

        class _FakeCursor:
            def __init__(self):
                self._rows = []
                self._one = None

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                s_up = " ".join(sql.split()).upper()
                if s_up.startswith("INSERT") or s_up.startswith("UPDATE") or s_up.startswith("DELETE"):
                    write_queries.append(sql)
                    self._rows = []
                    return
                if "INFORMATION_SCHEMA.COLUMNS" in s_up:
                    self._one = (True,)
                elif "INFORMATION_SCHEMA.TABLES" in s_up:
                    self._one = (False,)
                elif "FROM ENTITIES" in s_up:
                    self._rows = [
                        (101, "Darmawan Junaidi", "PERSON", None, None),
                        (102, "Sunarso", "PERSON", None, None),
                        (201, "PT Bank Mandiri (Persero) Tbk", "ORGANIZATION", "BMRI", None),
                    ]
                elif "FROM ENTITY_MENTIONS" in s_up and "FROM ARTICLES" not in s_up:
                    self._rows = [
                        (1001, 101, "Direktur Utama PT Bank Mandiri Tbk", date(2026, 12, 18)),
                        (1001, 201, None, date(2026, 12, 18)),
                        (1002, 102, "Direktur Utama BRI", date(2026, 12, 18)),
                    ]
                elif "FROM ARTICLES" in s_up:
                    article_queries.append((sql, params))
                    assert "SITEMAP_ID >" in s_up and "LIMIT" in s_up, (
                        f"Articles query must use keyset pagination (sitemap_id > ... LIMIT ...), got: {sql}"
                    )
                    assert "KNOWLEDGE_EXTRACTED = 1" in s_up or "EXISTS" in s_up, (
                        f"Articles query must filter to extracted articles, got: {sql}"
                    )
                    last_sid = int(params[-2])
                    limit = int(params[-1])
                    eligible = [
                        (sid, ev_id, txt, pub)
                        for sid, ev_id, txt, pub, ke in article_rows
                        if sid > last_sid and (ke == 1 or sid in mention_sids)
                    ]
                    self._rows = eligible[:limit]
                else:
                    self._rows = []

            def fetchone(self):
                return self._one

            def fetchall(self):
                return list(self._rows)

        class _FakeConn:
            def __init__(self):
                self.commits = 0

            def cursor(self):
                return _FakeCursor()

            def commit(self):
                self.commits += 1

        conn = _FakeConn()
        stats = mod.run_nightly_build(conn, since_posted_at=20261213, batch_size=1, dry_run=True)

        # Must paginate in bounded batches (batch_size=1 over 2 eligible articles -> >= 2 queries)
        assert len(article_queries) >= 2
        # Must link named speakers on extracted articles and NOT write in dry_run
        assert stats.named_quotes == 2
        assert stats.abstained_quotes == 0
        assert stats.quotes_upserted == 0
        assert write_queries == []
        assert conn.commits == 0

    def test_ac2_lookback_days_default_and_since_posted_at_override(self):
        mod = _load_script("scripts/build_affiliations_quotes.py", "build_affiliations_quotes_ops90_ac2b")
        assert hasattr(mod, "resolve_since_posted_at"), "Missing resolve_since_posted_at helper"
        assert hasattr(mod, "build_arg_parser"), "Missing build_arg_parser helper"

        parser = mod.build_arg_parser()
        defaults = parser.parse_args([])
        assert defaults.lookback_days == 7
        assert defaults.dry_run is False
        assert defaults.since_posted_at is None
        assert defaults.batch_size > 0

        assert mod.resolve_since_posted_at(None, lookback_days=7, today=date(2026, 12, 20)) == 20261213
        assert mod.resolve_since_posted_at(20261218, lookback_days=7, today=date(2026, 12, 20)) == 20261218
        assert mod.resolve_since_posted_at(None, lookback_days=0, today=date(2026, 12, 20)) is None


class TestAC3ScheduledExtractionWiring:
    """AC3: All 6 deterministic nightly builders wired with isolated subprocesses & error/timeout isolation."""

    EXPECTED_BUILDERS = (
        "build_conglomerate_graph.py",
        "build_structural_drift.py",
        "build_outlet_intelligence_stats.py",
        "build_journalist_graph.py",
        "build_entity_baselines.py",
        "build_affiliations_quotes.py",
        "build_story_arc_dags.py",  # OPS-98 (#766): the seventh builder
    )

    def test_ac3_all_six_builders_registered_and_invoked_after_lexeme_df(self, monkeypatch):
        mod = _load_script("scripts/run_scheduled_extraction.py", "run_scheduled_extraction_ops90_ac3")
        assert hasattr(mod, "NIGHTLY_INTELLIGENCE_BUILDERS"), "Missing NIGHTLY_INTELLIGENCE_BUILDERS"
        assert hasattr(mod, "run_nightly_intelligence_builders"), "Missing run_nightly_intelligence_builders"

        scripts_listed = tuple(spec["script"] if isinstance(spec, dict) else spec[1] for spec in mod.NIGHTLY_INTELLIGENCE_BUILDERS)
        assert scripts_listed == self.EXPECTED_BUILDERS

        order = []
        sent = []
        service = MagicMock()
        service.extract_knowledge.return_value = ExtractionResult(10, 10, 0, None, 1000, 500, 0.01, None)

        monkeypatch.setattr(
            "newscrawler.application.api.lambda_function.lambda_handler.init_crawler",
            lambda: SimpleNamespace(crawler_service=service),
        )
        monkeypatch.setattr(
            "newscrawler.infrastructure.network.clients.sqlalchemy_client.SQLAlchemyClient",
            lambda: MagicMock(
                get_session=MagicMock(
                    return_value=MagicMock(__enter__=lambda s: MagicMock(), __exit__=lambda s, *a: False)
                )
            ),
        )
        counts = iter([20, 10])
        monkeypatch.setattr(mod, "pending_count", lambda s: next(counts))
        monkeypatch.setattr("newscrawler.tools.run_lock.refused_by_run_lock", lambda log: False)
        monkeypatch.setattr(mod, "open_run_log", lambda d: (None, None))
        monkeypatch.setattr(mod, "_notify", lambda msg: sent.append(msg))
        monkeypatch.setattr(mod, "build_comentions", lambda: (order.append("comentions"), True)[1])
        monkeypatch.setattr(mod, "build_timeline", lambda: (order.append("timeline"), True)[1])
        monkeypatch.setattr(mod, "build_fts_lexeme_df", lambda: (order.append("fts_lexeme_df"), True)[1])

        def _fake_subprocess_run(cmd, **kwargs):
            script_name = Path(cmd[1]).name
            order.append(script_name)
            assert kwargs.get("timeout", 0) > 0, f"{script_name} must run with a positive timeout"
            return subprocess.CompletedProcess(cmd, 0, stdout=f"{script_name} OK\n", stderr="")

        monkeypatch.setattr(subprocess, "run", _fake_subprocess_run)

        rc = mod.main([])
        assert rc == 0
        assert order[:3] == ["comentions", "timeline", "fts_lexeme_df"]
        assert tuple(order[3:]) == self.EXPECTED_BUILDERS
        assert len(sent) == 1

    def test_ac3_per_builder_error_and_timeout_isolation_and_safety_switches_off(self, monkeypatch):
        mod = _load_script("scripts/run_scheduled_extraction.py", "run_scheduled_extraction_ops90_ac3b")

        called = []

        def _flaky_run(cmd, **kwargs):
            script_name = Path(cmd[1]).name
            called.append(script_name)
            if script_name == "build_structural_drift.py":
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=kwargs.get("timeout", 60))
            if script_name == "build_journalist_graph.py":
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")
            if script_name == "build_entity_baselines.py":
                raise OSError("spawn error")
            return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

        monkeypatch.setattr(subprocess, "run", _flaky_run)
        results = mod.run_nightly_intelligence_builders()

        # Every builder must have been attempted despite earlier timeout/failure/exception
        assert tuple(called) == self.EXPECTED_BUILDERS
        assert results["conglomerate_graph"] is True
        assert results["structural_drift"] is False
        assert results["outlet_intelligence_stats"] is True
        assert results["journalist_graph"] is False
        assert results["entity_baselines"] is False
        assert results["affiliations_quotes"] is True

        # Verify all 3 eligibility off-switches remain disabled
        for rel in (
            "data/intel_eval/pr_blast_eligibility.json",
            "data/intel_eval/byline_norm_eligibility.json",
            "data/intel_eval/ews_eligibility.json",
        ):
            p = ROOT / rel
            if p.exists():
                data = json.loads(p.read_text(encoding="utf-8"))
                assert data.get("eligible") is not True, f"{rel} must stay disabled"
