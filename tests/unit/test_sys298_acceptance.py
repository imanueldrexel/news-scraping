"""SYS-298 (#612): a crawl flush reconciles only the chunk ids its run saved or SYS-54-deleted.

The queue, the chunks/sitemaps tables and Qdrant are in-memory fakes; IndexReconciler.reconcile and
DataFlowRepositoryImpl's deferred block are the real code. No DB, no network, no model."""
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.domain.dtos.dataflow.details.chunk_dto import ChunkDTO
from newscrawler.infrastructure.repositories.dataflow.data_flow_repository_impl import DataFlowRepositoryImpl
from newscrawler.tools import run_lock
from newscrawler.tools.index_reconciler import IndexReconciler

T0 = datetime(2026, 12, 1)
BACKLOG = 1000
BACKLOG_GHOSTS = range(991, 1001)  # queued deletes of chunk rows some other writer removed
SAVED_SITEMAP, TERMINAL_SITEMAP = 501, 400
TERMINAL_CHUNK_IDS = [8001, 8002]


class Store:
    """chunks + sitemaps + chunk_index_queue, with the enqueue the SYS-293 triggers do."""

    def __init__(self):
        self.tick = 0
        self.chunks = {}
        self.sitemaps = {SAVED_SITEMAP: ("VIVA", None, 0), TERMINAL_SITEMAP: ("VIVA", "rejected_filter", 0)}
        self.queue = {}
        self.next_id = 9001

    def enqueue(self, chunk_id, level):
        self.tick += 1
        self.queue[chunk_id] = (level, T0 + timedelta(days=7, seconds=self.tick))

    def add_chunk(self, chunk_id, sitemap_id, level, text):
        self.chunks[chunk_id] = SimpleNamespace(sitemap_id=sitemap_id, chunk_level=level, text_content=text)


class ChunkTable:
    def __init__(self, store):
        self.store = store

    def get_existing_sitemap_level_pairs(self, sitemap_ids):
        return set()

    def load_unembedded_chunks(self, website=None):
        return []

    def set_embedding_ids(self, ids_by_key):
        return len(ids_by_key)

    def save_chunks(self, models):
        ids = []
        for m in models:
            cid = self.store.next_id
            self.store.next_id += 1
            self.store.add_chunk(cid, m.sitemap_id, m.chunk_level, m.text_content)
            self.store.enqueue(cid, m.chunk_level)
            ids.append(cid)
        return ids

    def delete_chunks_for_sitemaps(self, sitemap_ids):
        doomed = [cid for cid, c in self.store.chunks.items() if c.sitemap_id in set(sitemap_ids)]
        for cid in doomed:
            self.store.enqueue(cid, self.store.chunks.pop(cid).chunk_level)
        return doomed

    def delete_for_sitemaps(self, sitemap_ids):
        return len(self.delete_chunks_for_sitemaps(sitemap_ids))


class Faiss:
    is_deferred = False

    def begin_deferred(self):
        self.is_deferred = True
        return True

    def end_deferred(self):
        self.is_deferred = False
        return True

    def save(self, chunks):
        return [replace(c, embedding_id=f"e{c.sitemap_id}-{c.chunk_level}-{c.chunk_index}") for c in chunks]

    def discard(self, sitemap_ids):
        return 2


class Sitemaps:
    def terminal_with_chunks(self, website):
        return {TERMINAL_SITEMAP}


class Qdrant:
    def __init__(self):
        self.upserted, self.payload, self.deleted = [], [], []

    def vectors(self, level, ids):
        return set()

    def upsert(self, level, points):
        self.upserted.extend(p.chunk_id for p in points)

    def set_payload(self, level, points):
        self.payload.extend(p.chunk_id for p in points)

    def delete(self, level, ids):
        self.deleted.extend(ids)


class FakeQueueReconciler(IndexReconciler):
    """The real reconcile() loop over the Store instead of SQL."""

    def __init__(self, store, qdrant, embedded):
        client = MagicMock()
        client.get_session.return_value.__enter__.return_value.execute.return_value.scalar.return_value = False
        super().__init__(client, qdrant, lambda texts: embedded.extend(texts) or [[0.0]] * len(texts))
        self.store = store

    def queue_stats(self):
        return len(self.store.queue), min((ts for _, ts in self.store.queue.values()), default=None)

    def _fetch_queue_batch(self, chunk_ids, limit):
        rows = sorted(((ts, cid, lvl) for cid, (lvl, ts) in self.store.queue.items()
                       if chunk_ids is None or cid in set(chunk_ids)))
        return [SimpleNamespace(chunk_id=cid, chunk_level=lvl, enqueued_at=ts) for ts, cid, lvl in rows[:limit]]

    def _load_chunk_state(self, ids):
        out = {}
        for cid in ids:
            c = self.store.chunks.get(cid)
            if c is None:
                continue
            source, status, failures = self.store.sitemaps[c.sitemap_id]
            out[cid] = SimpleNamespace(chunk_id=cid, sitemap_id=c.sitemap_id, chunk_level=c.chunk_level,
                                       text_content=c.text_content, posted_at=20261209, sources=source,
                                       crawl_status=status, fetch_failures=failures, articles_id=None, topic=None)
        return out

    def _delete_queue_rows(self, pairs):
        for cid, ts in pairs:
            if self.store.queue.get(cid, (None, None))[1] == ts:
                del self.store.queue[cid]


def _chunk(sid, level, idx=0):
    return ChunkDTO(sitemap_id=sid, chunk_level=level, chunk_index=idx, chunk_total=1, is_first_chunk=True,
                    is_last_chunk=True, text_content=f"new {sid}-{level}-{idx}", token_count=3, title="h",
                    source="VIVA", category="berita", posted_at=20261209)


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(run_lock, "LOCK_PATH", str(tmp_path / ".scheduled_crawl.lock"))
    store = Store()
    for cid in range(1, BACKLOG + 1):
        store.queue[cid] = (1, T0 + timedelta(seconds=cid))
        if cid not in BACKLOG_GHOSTS:
            store.add_chunk(cid, 10_000 + cid, 1, f"old {cid}")
            store.sitemaps[10_000 + cid] = ("KOMPAS", None, 0)
    for cid, level in zip(TERMINAL_CHUNK_IDS, (1, 2)):
        store.add_chunk(cid, TERMINAL_SITEMAP, level, f"terminal {cid}")

    qdrant, embedded = Qdrant(), []
    repo = DataFlowRepositoryImpl.__new__(DataFlowRepositoryImpl)
    repo.chunk_faiss_datasource = Faiss()
    repo.sql_alchemy_chunk_datasource = ChunkTable(store)
    repo.news_data_source = Sitemaps()
    repo.index_reconciler = FakeQueueReconciler(store, qdrant, embedded)

    with repo.deferred_embeddings("VIVA"):
        repo.save_chunk_data([_chunk(SAVED_SITEMAP, 1), _chunk(SAVED_SITEMAP, 2)])
        repo.discard_terminal_embeddings("VIVA")
    return SimpleNamespace(store=store, qdrant=qdrant, embedded=embedded, repo=repo, saved_ids=[9001, 9002])


def test_ac1_the_flush_reconciles_only_this_run_s_ids_and_the_1000_older_rows_stay_queued(run):
    assert sorted(run.qdrant.upserted) == run.saved_ids
    assert sorted(run.qdrant.deleted) == TERMINAL_CHUNK_IDS
    assert run.qdrant.payload == []
    assert sorted(run.embedded) == ["new 501-1-0", "new 501-2-0"]
    assert sorted(run.store.queue) == list(range(1, BACKLOG + 1))
    assert run.repo.pop_reconcile_note() is None


def test_ac2_delete_is_called_for_exactly_the_deleted_chunk_ids_and_their_queue_rows_are_acked(run):
    assert sorted(run.qdrant.deleted) == TERMINAL_CHUNK_IDS
    assert not set(TERMINAL_CHUNK_IDS) & set(run.store.queue)
    assert not set(BACKLOG_GHOSTS) - set(run.store.queue)
