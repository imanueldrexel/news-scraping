"""SYS-293 (#606) AC1: integration acceptance tests for chunk_index_queue migration on newsaggregator_test."""
import importlib.util
import os
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MIGRATION_FILE = "migrate_chunk_index_queue.sql"
MIGRATE_PATH = os.path.join(REPO_ROOT, "scripts", "migrate.py")
MIGRATION_SQL_PATH = os.path.join(REPO_ROOT, "scripts", MIGRATION_FILE)
CLAUDE_MD_PATH = os.path.join(REPO_ROOT, "CLAUDE.md")
SOURCE = "SYS293"


def _load_migrate():
    spec = importlib.util.spec_from_file_location("migrate_sys293", MIGRATE_PATH)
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
    _clean(c)
    yield c
    _clean(c)


def _clean(c):
    with c.get_session() as s:
        if s.execute(text("SELECT to_regclass('chunk_index_queue') IS NOT NULL")).scalar():
            s.execute(text(
                "DELETE FROM chunk_index_queue WHERE chunk_id IN ("
                "SELECT c.chunk_id FROM chunks c JOIN sitemaps s2 ON s2.sitemap_id = c.sitemap_id "
                "WHERE s2.sources = :src)"
            ), {"src": SOURCE})
        s.execute(text(
            "DELETE FROM chunks WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources = :src)"
        ), {"src": SOURCE})
        s.execute(text(
            "DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources = :src)"
        ), {"src": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :src"), {"src": SOURCE})
        s.commit()


def test_ac1_migration_registered_in_migrate_py_and_claude_md():
    assert os.path.isfile(MIGRATION_SQL_PATH), f"Missing migration file: {MIGRATION_SQL_PATH}"
    migrate_mod = _load_migrate()
    assert MIGRATION_FILE in migrate_mod.MIGRATIONS, f"{MIGRATION_FILE} missing from scripts/migrate.py MIGRATIONS"
    with open(CLAUDE_MD_PATH, encoding="utf-8") as fh:
        claude_text = fh.read()
    assert MIGRATION_FILE in claude_text, f"{MIGRATION_FILE} missing from CLAUDE.md"


def test_ac1_chunk_insert_payload_update_delete_and_concurrent_reenqueue(client):
    with client.get_session() as s:
        exists = s.execute(text("SELECT to_regclass('chunk_index_queue') IS NOT NULL")).scalar()
        assert exists, "chunk_index_queue table does not exist in newsaggregator_test"

        cols = {
            r[0]: r[1]
            for r in s.execute(text(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_name = 'chunk_index_queue'"
            )).fetchall()
        }
        assert set(cols) == {"chunk_id", "chunk_level", "enqueued_at"}

        pk_cols = [
            r[0]
            for r in s.execute(text(
                "SELECT a.attname FROM pg_index i "
                "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                "WHERE i.indrelid = 'chunk_index_queue'::regclass AND i.indisprimary"
            )).fetchall()
        ]
        assert pk_cols == ["chunk_id"]

        fk_count = s.execute(text(
            "SELECT COUNT(*) FROM pg_constraint "
            "WHERE conrelid = 'chunk_index_queue'::regclass AND contype = 'f'"
        )).scalar()
        assert fk_count == 0, "chunk_index_queue must have no FK blocking chunk deletion"

    # 1) Insert chunk -> queue row created
    with client.get_session() as s:
        sid = s.execute(text(
            "INSERT INTO sitemaps (headline, link, sources, posted_at) "
            "VALUES ('SYS293 test', :link, :src, 20261207) RETURNING sitemap_id"
        ), {"link": f"https://sys293.test/{uuid.uuid4().hex}", "src": SOURCE}).scalar()
        aid = s.execute(text(
            "INSERT INTO articles (sitemap_id, extracted_text, topic) "
            "VALUES (:sid, 'body', 'ekonomi') RETURNING articles_id"
        ), {"sid": sid}).scalar()
        cid = s.execute(text(
            "INSERT INTO chunks (sitemap_id, article_id, chunk_level, chunk_index, chunk_total, "
            "is_first_chunk, is_last_chunk, text_content, token_count, chunk_status) "
            "VALUES (:sid, :aid, 2, 0, 1, true, true, 'sys293 text', 2, 'embedded') RETURNING chunk_id"
        ), {"sid": sid, "aid": aid}).scalar()
        s.commit()

    try:
        with client.get_session() as s:
            row1 = s.execute(text(
                "SELECT chunk_id, chunk_level, enqueued_at FROM chunk_index_queue WHERE chunk_id = :cid"
            ), {"cid": cid}).fetchone()
            assert row1 is not None, "chunk insert did not enqueue row into chunk_index_queue"
            assert int(row1.chunk_level) == 2
            ts1 = row1.enqueued_at

        # 2) Update articles.topic -> enqueued_at bumped via ON CONFLICT DO UPDATE
        with client.get_session() as s:
            s.execute(text("UPDATE articles SET topic = 'politik' WHERE articles_id = :aid"), {"aid": aid})
            s.commit()
        with client.get_session() as s:
            ts2 = s.execute(
                text("SELECT enqueued_at FROM chunk_index_queue WHERE chunk_id = :cid"),
                {"cid": cid},
            ).scalar()
            assert ts2 > ts1, "articles.topic update did not bump chunk_index_queue.enqueued_at"

        # 3) Update sitemaps.posted_at -> enqueued_at bumped via ON CONFLICT DO UPDATE
        with client.get_session() as s:
            s.execute(text("UPDATE sitemaps SET posted_at = 20261208 WHERE sitemap_id = :sid"), {"sid": sid})
            s.commit()
        with client.get_session() as s:
            ts3 = s.execute(
                text("SELECT enqueued_at FROM chunk_index_queue WHERE chunk_id = :cid"),
                {"cid": cid},
            ).scalar()
            assert ts3 > ts2, "sitemaps.posted_at update did not bump chunk_index_queue.enqueued_at"

        # 4) Delete chunk -> succeeds (no FK) and keeps queue row with bumped enqueued_at
        with client.get_session() as s:
            s.execute(text("DELETE FROM chunks WHERE chunk_id = :cid"), {"cid": cid})
            s.commit()
        with client.get_session() as s:
            ts4 = s.execute(
                text("SELECT enqueued_at FROM chunk_index_queue WHERE chunk_id = :cid"),
                {"cid": cid},
            ).scalar()
            assert ts4 is not None and ts4 > ts3, "chunk delete must retain/bump queue row"

        # 5) Concurrent re-enqueue bumps enqueued_at so DELETE ... WHERE chunk_id = ? AND enqueued_at = ? keeps newer
        with client.get_session() as s:
            s.execute(text(
                "INSERT INTO chunk_index_queue (chunk_id, chunk_level, enqueued_at) "
                "VALUES (:cid, 2, clock_timestamp()) "
                "ON CONFLICT (chunk_id) DO UPDATE "
                "SET enqueued_at = GREATEST(clock_timestamp(), chunk_index_queue.enqueued_at + interval '1 microsecond')"
            ), {"cid": cid})
            ts5 = s.execute(
                text("SELECT enqueued_at FROM chunk_index_queue WHERE chunk_id = :cid"),
                {"cid": cid},
            ).scalar()
            assert ts5 > ts4
            deleted = s.execute(text(
                "DELETE FROM chunk_index_queue WHERE chunk_id = :cid AND enqueued_at = :old_ts"
            ), {"cid": cid, "old_ts": ts4}).rowcount
            s.commit()
            assert deleted == 0
            retained = s.execute(
                text("SELECT enqueued_at FROM chunk_index_queue WHERE chunk_id = :cid"),
                {"cid": cid},
            ).scalar()
            assert retained == ts5
    finally:
        with client.get_session() as s:
            s.execute(text("DELETE FROM chunk_index_queue WHERE chunk_id = :cid"), {"cid": cid})
            s.commit()


# --- QA round 1 blocker B1 (#611): a DB without migrate_chunk_index_queue.sql (prod before AC5) ---

class _SchemaClient:
    """A client whose search_path is a private schema holding only `chunks` (and, for the control, the queue)."""

    def __init__(self, schema):
        from contextlib import contextmanager

        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        engine = create_engine(
            "postgresql+psycopg2://postgres:postgres@localhost:5431/newsaggregator_test",
            connect_args={"options": f"-csearch_path={schema}"},
        )
        self.Session = sessionmaker(bind=engine)

        @contextmanager
        def get_session():
            s = self.Session()
            try:
                yield s
            except Exception:
                s.rollback()
                raise
            finally:
                s.close()

        self.get_session = get_session


@pytest.fixture
def b1_schema(request):
    from sqlalchemy import create_engine

    name = f"sys293_b1_{uuid.uuid4().hex[:8]}"
    admin = create_engine("postgresql+psycopg2://postgres:postgres@localhost:5431/newsaggregator_test")
    with admin.begin() as c:
        c.execute(text(f"CREATE SCHEMA {name}"))
        c.execute(text(f"CREATE TABLE {name}.chunks (LIKE public.chunks INCLUDING ALL)"))
        if request.param == "control":
            c.execute(text(f"CREATE TABLE {name}.chunk_index_queue (LIKE public.chunk_index_queue INCLUDING ALL)"))
    yield name
    with admin.begin() as c:
        c.execute(text(f"DROP SCHEMA {name} CASCADE"))
    admin.dispose()


def _b1_chunk(i):
    from types import SimpleNamespace

    return SimpleNamespace(sitemap_id=999000001, chunk_level=2, chunk_index=i, chunk_total=2,
                           is_first_chunk=i == 0, is_last_chunk=i == 1, text_content=f"qa sys293 {i}",
                           token_count=3, embedding_id=None, chunk_status="pending_embedding")


@pytest.mark.parametrize("b1_schema", ["premig", "control"], indirect=True)
def test_b1_save_and_delete_chunks_commit_whether_or_not_the_queue_migration_ran(b1_schema):
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
        SQLAlchemyChunkDataSource,
    )

    ds = SQLAlchemyChunkDataSource(_SchemaClient(b1_schema))
    ds.save_chunks([_b1_chunk(0), _b1_chunk(1)])
    with _SchemaClient(b1_schema).get_session() as s:
        n = s.execute(text("SELECT count(*) FROM chunks WHERE sitemap_id = 999000001")).scalar()
    assert n == 2, f"{n} chunk rows committed in schema {b1_schema}"

    assert ds.delete_for_sitemaps([999000001]) == 2
    with _SchemaClient(b1_schema).get_session() as s:
        n = s.execute(text("SELECT count(*) FROM chunks WHERE sitemap_id = 999000001")).scalar()
    assert n == 0, f"{n} chunk rows left after delete in schema {b1_schema}"


@pytest.mark.parametrize("b1_schema", ["premig"], indirect=True)
def test_b1_reconcile_without_queue_table_returns_a_named_error_and_never_touches_qdrant(b1_schema):
    from unittest.mock import MagicMock

    from newscrawler.tools.index_reconciler import IndexReconciler

    search = MagicMock()
    rec = IndexReconciler(_SchemaClient(b1_schema), chunk_search=search, embed_documents=MagicMock())
    res = rec.reconcile()
    assert res.error and "chunk_index_queue" in res.error
    assert search.method_calls == []
