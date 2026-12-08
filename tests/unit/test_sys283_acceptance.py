"""SYS-283 (#592): cold /entitas/{id} p95 < 1 s via --per-query diagnostics, smaller-first shared_articles, and
nightly entity_mentions vacuum.

Offline acceptance tests (no DB, no FAISS, no LLM).
"""
import importlib
import os
import re
import sys
from contextlib import contextmanager
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from newscrawler.core import comentions
from newscrawler.web import app as app_mod
from newscrawler.web import entity_pages
from tests.unit.test_sys262_acceptance import (
    AngleRow,
    ArticleRow,
    TimelineFakeStore,
    TimelineWorld,
    _fake_db_client,
)
from tests.unit.test_sys280_acceptance import CountingStore

TODAY = date.today()


def test_ac1_per_query_flag_prints_store_method_timings_for_five_slowest(monkeypatch, tmp_path, capsys):
    saved_env = dict(os.environ)
    try:
        mod = importlib.import_module("scripts.check_timeline_p95")
    finally:
        os.environ.clear()
        os.environ.update(saved_env)

    w = TimelineWorld()
    picked = {"top": [], "mid": [], "tail": []}
    eid = 1
    for label, base_count in (("top", 2000), ("mid", 500), ("tail", 50)):
        for i in range(10):
            cnt = base_count + i
            name = f"Entitas {label} {i}"
            etype = "ORGANIZATION" if i % 2 == 0 else "PERSON"
            w.entity(eid, name, etype=etype, count=cnt)
            w.article(100 + eid, f"{name} Rilis Laporan", TODAY - timedelta(days=1), f"{name} merilis laporan.")
            w.mention(eid, 100 + eid)
            w.moment(
                eid,
                500 + eid,
                TODAY - timedelta(days=1),
                label=f"Momen {name}",
                angles=[AngleRow(f"atom-{eid}", 100 + eid, f"{name} Rilis Laporan", f"https://berita.test/{eid}", "KOMPAS", TODAY)],
            )
            picked[label].append(
                SimpleNamespace(entity_id=eid, name=name, entity_type=etype, mention_count=cnt, moments=3)
            )
            eid += 1

    store = TimelineFakeStore(w)

    class _UsageSession:
        def execute(self, *_args, **_kwargs):
            return SimpleNamespace(scalar=lambda: 0)

    class _FakeClient:
        @contextmanager
        def get_session(self):
            yield _UsageSession()

    store.client = _FakeClient()

    monkeypatch.setattr(mod, "_select_entities", lambda _session: picked)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store, raising=False)
    monkeypatch.setattr(app_mod, "_faiss_ds", None)
    monkeypatch.setattr(app_mod, "_processor", None)
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)
    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    monkeypatch.setattr(sys, "argv", ["check_timeline_p95.py", "--per-query", "--requests", "10"])

    try:
        rc = mod.main()
    except SystemExit as exc:
        rc = exc.code

    assert rc in (0, 1), f"unexpected exit code {rc} for --per-query"
    assert app_mod._get_entity_store() is store, "_get_entity_store must be restored after --per-query run"

    out = capsys.readouterr().out
    assert "5 slowest requests" in out
    per_query_section = out.split("5 slowest requests", 1)[1]
    slow_lines = [ln for ln in per_query_section.splitlines() if "ms:" in ln]
    assert len(slow_lines) == 5, f"expected 5 slowest lines, got {slow_lines!r}"
    for line in slow_lines:
        for method in ("entity", "comention_pairs", "weekly_mentions", "names", "recent_articles", "timeline"):
            assert re.search(rf"\b{method}=\d+\.\d+ ms\b", line), f"missing {method} timing in {line!r}"


def test_ac3_shared_articles_uses_smaller_first_nested_loop_and_preserves_page_store_calls(monkeypatch, tmp_path):
    rows = [
        SimpleNamespace(
            other=608,
            sitemap_id=101,
            headline="A &amp; B",
            link="https://x.test/101",
            sources="KOMPAS",
            posted_at=date(2026, 12, 1),
        )
    ]
    fake_client, executed = _fake_db_client(rows=rows)
    res = entity_pages.EntityStore(fake_client).shared_articles(10094, [608, 1755], date(2026, 9, 6))

    assert res == {
        608: [ArticleRow(101, "A & B", "https://x.test/101", "KOMPAS", date(2026, 12, 1), "")]
    }
    stmts = [sql.lower() for sql, _ in executed]
    assert any("set local enable_hashjoin = off" in s for s in stmts), f"missing enable_hashjoin=off in {stmts!r}"
    assert any("set local enable_mergejoin = off" in s for s in stmts), f"missing enable_mergejoin=off in {stmts!r}"
    assert any("set local enable_material = off" in s for s in stmts), f"missing enable_material=off in {stmts!r}"
    select_sql = next(s for s in stmts if "from pairs" in s or "unnest" in s)
    assert "materialized" in select_sql
    assert "mention_count" in select_sql
    assert "small_id" in select_sql and "big_id" in select_sql
    assert "entity_mentions" in select_sql

    w = TimelineWorld()
    w.entity(1, "Bank Central Asia", count=2316, ticker="BBCA")
    w.listed[1] = ("BBCA", "Keuangan")
    w.entity(2, "Sri Mulyani", "PERSON", count=300)
    w.article(10, "Bank Central Asia Bagikan Dividen", TODAY - timedelta(days=1), "Bank Central Asia membagikan dividen.")
    w.article(11, "Sri Mulyani Paparkan APBN", TODAY - timedelta(days=2), "Sri Mulyani memaparkan APBN.")
    w.mention(1, 10)
    w.mention(2, 11)
    for eid, sid in ((1, 10), (2, 11)):
        a = w.articles[sid]
        w.moment(
            eid,
            500 + eid,
            a.posted_at,
            label=f"Momen {a.headline}",
            angles=[AngleRow(f"atom-{sid}", sid, a.headline, a.link, a.source, a.posted_at)],
        )
    store = CountingStore(TimelineFakeStore(w))
    monkeypatch.setattr(app_mod, "_get_processor", lambda: (_ for _ in ()).throw(AssertionError("FAISS loaded")))
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store, raising=False)
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)

    client = TestClient(app_mod.app)
    for eid in (1, 2):
        store.calls.clear()
        assert client.get(f"/entitas/{eid}").status_code == 200
        route_calls = list(store.calls)
        store.calls.clear()
        entity_pages.page(store, eid, TODAY)
        assert route_calls == store.calls


def test_ac3_comentions_run_vacuums_entity_mentions_on_autocommit(monkeypatch):
    autocommit_calls = []

    class _FakeConn:
        def __init__(self, level):
            self.level = level

        def execute(self, stmt, _params=None):
            autocommit_calls.append((self.level, str(stmt)))
            return SimpleNamespace(fetchall=list, scalar=lambda: None)

    class _FakeConnect:
        def execution_options(self, isolation_level=None):
            @contextmanager
            def _ctx():
                yield _FakeConn(isolation_level)

            return _ctx()

    class _FakeEngine:
        def connect(self):
            return _FakeConnect()

    class _FakeSession:
        def execute(self, _stmt, _params=None):
            return SimpleNamespace(scalar=lambda: 77)

        def commit(self):
            pass

    class _FakeClient:
        Session = SimpleNamespace(kw={"bind": _FakeEngine()})

        @contextmanager
        def get_session(self):
            yield _FakeSession()

    monkeypatch.setattr(comentions, "rebuild", lambda _client, _today=None: 42)
    monkeypatch.setattr(comentions, "_finish", lambda *_args, **_kwargs: None)

    assert comentions.run(_FakeClient()) == 42
    assert any(
        level == "AUTOCOMMIT" and "vacuum analyze entity_mentions" in sql.lower()
        for level, sql in autocommit_calls
    ), f"expected VACUUM ANALYZE entity_mentions on AUTOCOMMIT, got {autocommit_calls!r}"
