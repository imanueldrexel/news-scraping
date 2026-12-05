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


SEED_SOURCE = "SYS285SEED"


@pytest.fixture(autouse=True)
def _planner_sees_l2_rows():
    """Added after the red commit (dev log 2026-12-06): `chunks` in newsaggregator_test is empty, and on an
    empty, unanalysed table the planner names no GIN index at all (`idx_chunks_level`, a btree, every
    time). Committed L1 + L2 rows holding a rare word and `VACUUM ANALYZE` give the planner the statistics
    prod has; the red test below is unchanged."""
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    c = SQLAlchemyClient()
    engine = c.Session.kw["bind"]

    def vacuum():
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("VACUUM ANALYZE chunks"))
            conn.execute(text("VACUUM ANALYZE sitemaps"))

    def clean():
        with c.get_session() as s:
            for table in ("chunks", "articles"):
                s.execute(text(f"DELETE FROM {table} WHERE sitemap_id IN "
                               "(SELECT sitemap_id FROM sitemaps WHERE sources = :src)"), {"src": SEED_SOURCE})
            s.execute(text("DELETE FROM sitemaps WHERE sources = :src"), {"src": SEED_SOURCE})
            s.commit()

    clean()
    with c.get_session() as s:
        s.execute(text("""
            WITH sm AS (INSERT INTO sitemaps (headline, link, sources, posted_at)
                        SELECT 'SYS285 seed', 'https://sys285.test/' || g, :src, 20261206
                        FROM generate_series(1, 2000) g RETURNING sitemap_id),
                 ar AS (INSERT INTO articles (sitemap_id, extracted_text)
                        SELECT sitemap_id, 'seed' FROM sm RETURNING sitemap_id, articles_id)
            INSERT INTO chunks (sitemap_id, article_id, chunk_level, chunk_index, chunk_total,
                                is_first_chunk, is_last_chunk, text_content, token_count, chunk_status)
            SELECT sitemap_id, articles_id, lvl, idx, 1, true, true,
                   'kata' || (articles_id % 500) || ' berita harga pasar '
                   || CASE WHEN articles_id % 97 = 0 THEN 'danantara' ELSE 'rupiah' END, 5, 'embedded'
            FROM ar CROSS JOIN (VALUES (1, 0), (2, 0), (2, 1), (2, 2)) AS v(lvl, idx)
        """), {"src": SEED_SOURCE})
        s.commit()
    vacuum()
    yield
    clean()
    vacuum()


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
