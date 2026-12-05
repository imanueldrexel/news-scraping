"""SYS-285 (#594, ADR-040 Phase 0): the L2 partial GIN index on chunks.fts_vector."""
import importlib.util
import os
from datetime import date

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MIGRATE_PATH = os.path.join(REPO_ROOT, "scripts", "migrate.py")


def _load_migrate():
    spec = importlib.util.spec_from_file_location("migrate_sys285", MIGRATE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    c = SQLAlchemyClient()
    try:
        with c.get_session() as s:
            s.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    return c


def test_ac3_l2_partial_gin_index_exists_is_registered_and_used_by_fts_sql(client):
    from newscrawler.web import keywords
    from newscrawler.web.filters import Filters
    from newscrawler.web.query_processor import QueryProcessor

    migrations = [m for m in _load_migrate().MIGRATIONS
                  if "fts_l2" in m or "chunks_fts" in m]
    assert migrations, "SYS-285: the partial index migration is not in scripts/migrate.py MIGRATIONS (DBT-22)"

    with client.get_session() as s:
        row = s.execute(text(
            "SELECT indexdef FROM pg_indexes WHERE tablename = 'chunks' AND indexname = 'idx_chunks_fts_l2'"
        )).fetchone()
    assert row is not None, "SYS-285: idx_chunks_fts_l2 does not exist on newsaggregator_test"
    indexdef = " ".join(row[0].split())
    assert "USING gin (fts_vector)" in indexdef
    assert "WHERE (chunk_level = 2)" in indexdef

    kq = keywords.KeywordQuery(words=["danantara", "nikel"], weights={"danantara": 0.6, "nikel": 0.4},
                               anchors=["danantara", "nikel"], names=["danantara"], need=1)
    sql, params = QueryProcessor._fts_sql(kq, 20, Filters(), date(2026, 12, 6))
    with client.get_session() as s:
        # The test table is tiny: without this the planner reads it sequentially and names no index.
        s.execute(text("SET LOCAL enable_seqscan = off"))
        plan = "\n".join(r[0] for r in s.execute(text("EXPLAIN " + sql.text), params).fetchall())
        s.rollback()
    assert "idx_chunks_fts_l2" in plan, plan
