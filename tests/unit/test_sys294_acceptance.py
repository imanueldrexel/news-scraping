"""SYS-294 (#607, ADR-040 P1-d): IndexReconciler.backfill and its helpers, the part that outlived scripts/backfill_qdrant.py.

SYS-304 (ADR-040 P2-c, D7) deleted the script with the FAISS stores it copied from: every AC1 (lock, crawl window, exit
codes), AC2 (FAISS reconstruct, encoder.json, torn pair) and AC3 (idempotent re-run) test and the --verify tests drove
the script over synthetic FAISS pairs and are retired (see tickets/SYS-304.md, Rule 10 table). A Qdrant rebuild is now
the enqueue-all SQL plus scripts/reconcile_index.py (OPERATIONS.md). What stays is the reconciler's own contract.
"""
import zlib

import numpy as np
import pytest

from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkPoint,
    ChunkSearchRepository,
    EncoderMismatchError,
    ScrollPage,
)

DIM = 384


def _reconciler_module():
    from newscrawler.tools import index_reconciler
    return index_reconciler


def _vec(seed: str) -> np.ndarray:
    v = np.random.default_rng(zlib.crc32(seed.encode())).random(DIM).astype("float32")
    return v / np.linalg.norm(v)


class FakeEmbed:
    def __init__(self, dim=DIM):
        self.calls = []
        self.dim = dim

    def __call__(self, texts):
        self.calls.append(list(texts))
        return [list(map(float, _vec("embed:" + t)))[: self.dim] for t in texts]

    @property
    def texts(self):
        return [t for call in self.calls for t in call]


class FakeStore(ChunkSearchRepository):
    """Qdrant stand-in: a point per (level, chunk_id); an upsert of an existing id replaces it."""

    def __init__(self, mismatch=False):
        self.points = {1: {}, 2: {}}
        self.upsert_calls = []
        self.ensured = 0
        self.mismatch = mismatch

    def ensure_collections(self):
        self.ensured += 1

    def search(self, level, vector, k, filters=None):
        return []

    def vectors(self, level, chunk_ids):
        return {c: list(self.points[level][c].vector) for c in chunk_ids if c in self.points[level]}

    def lead_vectors(self, sitemap_ids):
        return {}

    def upsert(self, level, points):
        if self.mismatch:
            raise EncoderMismatchError("news_l%d holds vectors of another encoder" % level)
        points = list(points)
        self.upsert_calls.append((level, [p.chunk_id for p in points]))
        for p in points:
            assert p.vector is not None and len(p.vector) == DIM
            self.points[level][int(p.chunk_id)] = p

    def delete(self, level, chunk_ids):
        raise AssertionError("the backfill only upserts")

    def set_payload(self, level, points):
        raise AssertionError("the backfill only upserts")

    def scroll(self, level, page=None, limit=1000):
        ids = sorted(i for i in self.points[level] if page is None or i >= page)
        sel, rest = ids[:limit], ids[limit:]
        pts = [ChunkPoint(chunk_id=i, sitemap_id=self.points[level][i].sitemap_id,
                          posted_at=self.points[level][i].posted_at, topic=self.points[level][i].topic,
                          source=self.points[level][i].source) for i in sel]
        return ScrollPage(pts, rest[0] if rest else None)

    def count(self, level):
        return len(self.points[level])

    def health(self):
        return "ok"


def test_ac2_reconciler_backfill_copies_given_vectors_and_embeds_only_the_rest():
    ir = _reconciler_module()
    store, embed = FakeStore(), FakeEmbed()

    class NoDB:
        def get_session(self):
            raise AssertionError("IndexReconciler.backfill must not touch Postgres")
    rec = ir.IndexReconciler(NoDB(), store, embed)
    given = list(map(float, _vec("given")))
    rows = [
        ir.BackfillRow(chunk_id=1, sitemap_id=10, posted_at=20261201, topic="ekonomi", source="KOMPAS", vector=given),
        ir.BackfillRow(chunk_id=2, sitemap_id=20, posted_at=None, topic=None, source="DETIK", text="teks 2"),
    ]
    res = rec.backfill(2, rows)
    assert res.upserted == 2 and res.reembedded == 1 and res.embed_seconds >= 0
    assert embed.calls == [["teks 2"]]
    assert np.allclose(store.points[2][1].vector, given)
    assert (store.points[2][2].sitemap_id, store.points[2][2].posted_at, store.points[2][2].topic,
            store.points[2][2].source) == (20, None, None, "DETIK")
    embed.calls.clear()
    res = rec.backfill(2, rows[:1])
    assert res.reembedded == 0 and embed.calls == []
    assert store.ensured == 1, "collections are ensured once per reconciler"


def test_ac2_live_has_one_definition_shared_with_the_reconciler():
    ir = _reconciler_module()
    assert ir.is_terminal_chunk(None, "rejected_filter", 0)
    assert ir.is_terminal_chunk(None, "crawled", 10 ** 6)
    assert not ir.is_terminal_chunk(7, "rejected_filter", 10 ** 6), "a chunk with an article is live"
    assert not ir.is_terminal_chunk(None, "crawled", 0)


def test_ac2_the_re_embedder_is_pytorch_minilm_fp32():
    ir = _reconciler_module()
    rec = ir.build_encoder_record()
    assert (rec.runtime, rec.precision) == ("pytorch", "fp32")
    lazy = ir.build_lazy_embedder()
    assert isinstance(lazy, ir._LazyEmbedder)
    assert lazy._fn is None, "SYS-304: MiniLM is loaded at the first embed, not at construction"


def test_measure_embed_throughput_warms_up_outside_the_timer():
    ir = _reconciler_module()
    embed = FakeEmbed()
    rec = ir.IndexReconciler(None, FakeStore(), embed)
    texts = [f"t{i}" for i in range(20)]
    count, seconds = rec.measure_embed_throughput(texts, warmup=16)
    assert count == 4 and seconds >= 0
    assert [len(c) for c in embed.calls] == [16, 4]
    embed.calls.clear()
    assert rec.measure_embed_throughput(texts[:5], warmup=16)[0] == 5
    assert [len(c) for c in embed.calls] == [5]
    bad = ir.IndexReconciler(None, FakeStore(), FakeEmbed(dim=10))
    with pytest.raises(Exception):
        bad.measure_embed_throughput(texts[:3])


def test_collection_helpers_read_counts_and_ids():
    ir = _reconciler_module()
    store = FakeStore()
    for cid in range(1, 2501):
        store.points[2][cid] = ChunkPoint(chunk_id=cid, sitemap_id=cid, posted_at=None, topic=None, source="X",
                                          vector=[0.0] * DIM)
    rec = ir.IndexReconciler(None, store, FakeEmbed())
    assert rec.collection_count(2) == 2500
    assert rec.collection_point_ids(2) == set(range(1, 2501))
    assert rec.collection_point_ids(1) == set()


def test_qdrant_health_reads_the_port():
    """SYS-294 regression M3 (kept): the reconciler's health is the port's, so an encoder mismatch is visible."""
    ir = _reconciler_module()
    store = FakeStore()
    assert ir.IndexReconciler(None, store, FakeEmbed()).qdrant_health() == "ok"
    store.health = lambda: "encoder_mismatch"
    assert ir.IndexReconciler(None, store, FakeEmbed()).qdrant_health() == "encoder_mismatch"
