"""SYS-300 (#616): an article INSERT enqueues its sitemap's chunks, in the article's transaction, so a
chunk reconciled before its article existed gets the article's topic on the next reconcile."""
import uuid
from contextlib import contextmanager

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

SOURCE = "SYS300"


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
        s.execute(text("DELETE FROM chunk_index_queue WHERE chunk_id IN (SELECT c.chunk_id FROM chunks c "
                       "JOIN sitemaps s2 ON s2.sitemap_id = c.sitemap_id WHERE s2.sources = :src)"), {"src": SOURCE})
        for table in ("chunks", "articles"):
            s.execute(text(f"DELETE FROM {table} WHERE sitemap_id IN "
                           "(SELECT sitemap_id FROM sitemaps WHERE sources = :src)"), {"src": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :src"), {"src": SOURCE})
        s.commit()


def _sitemap_with_two_chunks(c):
    """Chunks saved before their article (the crawl's order, DBT-11), then reconciled: queue empty."""
    with c.get_session() as s:
        sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at) "
                             "VALUES ('SYS300 test', :link, :src, 20261208) RETURNING sitemap_id"),
                        {"link": f"https://sys300.test/{uuid.uuid4().hex}", "src": SOURCE}).scalar()
        cids = [s.execute(text("INSERT INTO chunks (sitemap_id, chunk_level, chunk_index, chunk_total, "
                               "is_first_chunk, is_last_chunk, text_content, token_count, chunk_status) "
                               "VALUES (:sid, :lvl, 0, 1, true, true, 'sys300 text', 2, 'embedded') "
                               "RETURNING chunk_id"), {"sid": sid, "lvl": lvl}).scalar() for lvl in (1, 2)]
        s.execute(text("DELETE FROM chunk_index_queue WHERE chunk_id = ANY(:ids)"), {"ids": cids})
        s.commit()
    return sid, cids


def _queued(c, cids):
    with c.get_session() as s:
        return sorted(r[0] for r in s.execute(
            text("SELECT chunk_id FROM chunk_index_queue WHERE chunk_id = ANY(:ids)"), {"ids": cids}))


def _article(sid, topic="ekonomi"):
    from newscrawler.infrastructure.datasource.dataflow.model.news_details_model import NewsDetailsModel
    return NewsDetailsModel(sitemap_id=sid, extracted_text=["isi berita"], topic=topic)


def _articles(c):
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_articles_data_source import (
        SQLAlchemyArticleDataSource,
    )
    return SQLAlchemyArticleDataSource(c)


def test_ac1_article_insert_queues_both_chunks(client):
    sid, cids = _sitemap_with_two_chunks(client)
    assert _queued(client, cids) == []

    assert _articles(client).save_newsdetails([_article(sid)]) == [sid]

    assert _queued(client, cids) == sorted(cids)


class _CommitFails:
    """The client, but its session's commit raises: the article INSERT rolls back."""

    def __init__(self, real):
        self.real = real

    @contextmanager
    def get_session(self):
        with self.real.get_session() as s:
            def boom():
                raise RuntimeError("commit failed")
            s.commit = boom
            yield s


def test_ac1_a_rolled_back_article_insert_queues_nothing(client):
    sid, cids = _sitemap_with_two_chunks(client)

    with pytest.raises(RuntimeError):
        _articles(_CommitFails(client)).save_newsdetails([_article(sid)])

    with client.get_session() as s:
        assert s.execute(text("SELECT count(*) FROM articles WHERE sitemap_id = :sid"), {"sid": sid}).scalar() == 0
    assert _queued(client, cids) == []


class _RecordingChunkSearch:
    def __init__(self):
        self.points = {}

    def vectors(self, level, ids):
        return {}

    def upsert(self, level, points):
        self.points.update({p.chunk_id: p for p in points})

    def set_payload(self, level, points):
        self.points.update({p.chunk_id: p for p in points})

    def delete(self, level, ids):
        for i in ids:
            self.points.pop(i, None)


def test_ac2_reconcile_writes_the_new_article_topic(client):
    from newscrawler.tools.index_reconciler import IndexReconciler

    sid, cids = _sitemap_with_two_chunks(client)
    _articles(client).save_newsdetails([_article(sid, topic="politik")])
    search = _RecordingChunkSearch()

    res = IndexReconciler(client, search, lambda texts: [[0.0] * 4 for _ in texts]).reconcile(chunk_ids=cids)

    assert res.error is None and res.drained == 2, res
    assert {cid: search.points[cid].topic for cid in cids} == {cid: "politik" for cid in cids}
    assert _queued(client, cids) == []
