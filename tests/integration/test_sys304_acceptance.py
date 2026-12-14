"""SYS-304 (#638, ADR-040 P2-c) AC3, on newsaggregator_test with a fake port: a reconcile that follows the
crawl's SYS-54 discard, or store_repair.rechunk_articles, deletes the discarded chunks' points and embeds
and upserts every re-chunked row, and no FAISS file is written.

The repository is DataFlowRepositoryImpl over the real Postgres data sources and a real IndexReconciler
whose port is a recording fake and whose embedder counts. Run this file on its own with
QDRANT_URL=http://127.0.0.1:1 (tests/integration/test_sys292_qdrant_adapter.py writes to :6333)."""
import os
import subprocess
import sys
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

SOURCE = "SYS304"
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FAISS_FILES = [os.path.join(d, name) for d in ("NEWS_L1", "NEWS_L2") for name in ("index.faiss", "index.pkl")]


@pytest.fixture
def client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    c = SQLAlchemyClient()
    try:
        with c.get_session() as s:
            assert s.execute(text("SELECT current_database()")).scalar() == "newsaggregator_test"
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    _clean(c)
    yield c
    _clean(c)


def _clean(c):
    with c.get_session() as s:
        ids = "SELECT sitemap_id FROM sitemaps WHERE sources = :src"
        s.execute(text(f"DELETE FROM chunk_index_queue WHERE chunk_id IN "
                       f"(SELECT chunk_id FROM chunks WHERE sitemap_id IN ({ids}))"), {"src": SOURCE})
        for table in ("chunks", "articles"):
            s.execute(text(f"DELETE FROM {table} WHERE sitemap_id IN ({ids})"), {"src": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :src"), {"src": SOURCE})
        s.commit()


def _main_checkout():
    out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=REPO,
                         capture_output=True, text=True)
    return os.path.dirname(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None


def _faiss_state(roots):
    state = {}
    for root in roots:
        for rel in FAISS_FILES:
            path = os.path.join(root, rel)
            if os.path.exists(path):
                st = os.stat(path)
                state[path] = (st.st_mtime_ns, st.st_size)
    return state


@pytest.fixture
def no_faiss_write(tmp_path, monkeypatch):
    """The test runs in an empty directory; any FAISS write raises; the main checkout's index files, if
    it has them, keep their mtime and size."""
    monkeypatch.chdir(tmp_path)
    if "faiss" in sys.modules:
        def refuse(*args, **kwargs):
            raise AssertionError("a FAISS index was written")
        monkeypatch.setattr(sys.modules["faiss"], "write_index", refuse, raising=False)
    vectorstores = sys.modules.get("langchain_community.vectorstores")
    if vectorstores is not None and hasattr(vectorstores, "FAISS"):
        def refuse_save(*args, **kwargs):
            raise AssertionError("FAISS.save_local was called")
        monkeypatch.setattr(vectorstores.FAISS, "save_local", refuse_save, raising=False)
    roots = [r for r in (REPO, _main_checkout()) if r]
    before = _faiss_state(roots)
    yield
    assert _faiss_state(roots) == before, "an index.faiss / index.pkl under NEWS_L1 or NEWS_L2 changed"
    assert not os.path.exists(tmp_path / "NEWS_L1") and not os.path.exists(tmp_path / "NEWS_L2")
    assert not [p for p in tmp_path.rglob("*") if p.name in ("index.faiss", "index.pkl")]


class RecordingPort:
    """The ChunkSearchRepository writes the reconciler makes, kept in memory."""

    def __init__(self):
        self.points = {1: {}, 2: {}}

    def ensure_collections(self):
        pass

    def vectors(self, level, ids):
        return {i: self.points[level][i] for i in ids if i in self.points[level]}

    def upsert(self, level, points):
        for p in points:
            assert p.chunk_id not in self.points[level], f"chunk {p.chunk_id} upserted twice"
            self.points[level][p.chunk_id] = p

    def set_payload(self, level, points):
        for p in points:
            self.points[level][p.chunk_id] = p

    def delete(self, level, ids):
        for i in ids:
            self.points[level].pop(i, None)

    def ids(self):
        return {i for level in self.points.values() for i in level}


class World:
    def __init__(self, client, port, embedded):
        from newscrawler.infrastructure.datasource.dataflow.write.news_data_source import NewsDataSource
        from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
            SQLAlchemyChunkDataSource,
        )
        from newscrawler.infrastructure.repositories.dataflow.data_flow_repository_impl import (
            DataFlowRepositoryImpl,
        )
        from newscrawler.tools.index_reconciler import IndexReconciler

        self.client, self.port, self.embedded = client, port, embedded
        self.reconciler = IndexReconciler(client, port, lambda texts: embedded.extend(texts) or [[0.0] * 4] * len(texts))
        repo = DataFlowRepositoryImpl.__new__(DataFlowRepositoryImpl)
        repo.news_data_source = NewsDataSource(client)
        repo.sql_alchemy_chunk_datasource = SQLAlchemyChunkDataSource(client)
        repo.index_reconciler = self.reconciler
        self.repo = repo

    def queued(self):
        with self.client.get_session() as s:
            return sorted(r[0] for r in s.execute(text(
                "SELECT chunk_id FROM chunk_index_queue WHERE chunk_id IN "
                "(SELECT chunk_id FROM chunks WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources = :s)) "
                "OR chunk_id = ANY(:ids)"), {"s": SOURCE, "ids": sorted(self.port.ids())}))

    def reconcile(self, ids=None):
        res = self.reconciler.reconcile(chunk_ids=ids)
        assert res.error is None, res
        return res


@pytest.fixture
def world(client, no_faiss_write):
    return World(client, RecordingPort(), [])


def _sitemap(client, status="pending", article=None, chunk_levels=()):
    with client.get_session() as s:
        sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at, crawl_status) "
                             "VALUES ('SYS304 test', :link, :src, 20261208, :st) RETURNING sitemap_id"),
                        {"link": f"https://sys304.test/{uuid.uuid4().hex}", "src": SOURCE, "st": status}).scalar()
        if article is not None:
            s.execute(text("INSERT INTO articles (sitemap_id, extracted_text, topic) VALUES (:sid, :t, 'ekonomi')"),
                      {"sid": sid, "t": article})
        cids = [s.execute(text("INSERT INTO chunks (sitemap_id, chunk_level, chunk_index, chunk_total, "
                               "is_first_chunk, is_last_chunk, text_content, token_count, chunk_status) "
                               "VALUES (:sid, :lvl, 0, 1, true, true, :t, 2, 'embedded') RETURNING chunk_id"),
                          {"sid": sid, "lvl": lvl, "t": f"old text level {lvl}"}).scalar() for lvl in chunk_levels]
        s.commit()
    return sid, cids


def _chunk_rows(client, sid):
    with client.get_session() as s:
        return s.execute(text("SELECT chunk_id, chunk_level, chunk_index, text_content, embedding_id, chunk_status "
                              "FROM chunks WHERE sitemap_id = :sid ORDER BY chunk_id"), {"sid": sid}).fetchall()


def test_ac3_a_terminal_sitemap_discarded_by_the_sys54_path(client, world):
    sid, cids = _sitemap(client, article=None, chunk_levels=(1, 2))
    world.reconcile()
    assert world.port.ids() == set(cids) and world.queued() == []
    embedded_before = list(world.embedded)
    with client.get_session() as s:      # the crawl settles it: no article, rejected by the filter
        s.execute(text("UPDATE sitemaps SET crawl_status = 'rejected_filter' WHERE sitemap_id = :sid"), {"sid": sid})
        s.execute(text("DELETE FROM chunk_index_queue WHERE chunk_id = ANY(:ids)"), {"ids": cids})
        s.commit()

    with world.repo.deferred_embeddings(SOURCE):
        assert world.repo.discard_terminal_embeddings(SOURCE) == 2

    assert _chunk_rows(client, sid) == []
    assert world.port.ids() == set()
    assert world.queued() == []
    assert world.embedded == embedded_before
    assert world.repo.pop_reconcile_note() is None


def test_ac3_an_article_rechunked_by_store_repair(client, world):
    from newscrawler.tools import store_repair

    body = "\n\n".join(" ".join(f"kata{p}x{i}" for i in range(60)) for p in range(3))
    sid, old_ids = _sitemap(client, article=body, chunk_levels=(1, 2))
    world.reconcile()
    assert world.port.ids() == set(old_ids) and world.queued() == []
    embedded_before = len(world.embedded)
    with client.get_session() as s:      # what the repair scripts do before they re-chunk
        s.execute(text("DELETE FROM chunks WHERE sitemap_id = :sid"), {"sid": sid})
        s.commit()

    repaired, empty, failed, left = store_repair.rechunk(client, SOURCE, 10, None, make_repo=lambda c: world.repo)

    assert (repaired, empty, failed, left) == (1, 0, 0, 0)
    # the block's exit reconciled the new rows; the script's own DELETE queued the old ones, and the
    # reconcile that follows (a crawl's drain, the sweeper) deletes their points
    assert world.queued() == sorted(old_ids)
    world.reconcile()
    new_rows = _chunk_rows(client, sid)
    new_ids = {r.chunk_id for r in new_rows}
    assert new_rows and not new_ids & set(old_ids)
    assert world.port.ids() == new_ids                                   # old points deleted, every new row upserted
    assert all(world.port.points[r.chunk_level][r.chunk_id].chunk_id == r.chunk_id for r in new_rows)
    assert sorted(world.embedded[embedded_before:]) == sorted(r.text_content for r in new_rows)   # once per row
    assert all(r.embedding_id is None and r.chunk_status == "embedded" for r in new_rows)
    assert world.queued() == []
    assert world.repo.pop_reconcile_note() is None
