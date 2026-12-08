"""SYS-292 AC5 (live): QdrantChunkSearchRepository against the running
newsaggregator-qdrant container (OPS-67), on throwaway collections that are
dropped on teardown. news_l1/news_l2 are never touched.
"""
import uuid

import numpy as np
import pytest
from qdrant_client import QdrantClient

from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkHit, ChunkPoint, EncoderMismatchError, EncoderRecord, SearchFilters,
)
from newscrawler.infrastructure.repositories.chunk_search.qdrant_chunk_search_repository import (
    COLLECTIONS, QdrantChunkSearchRepository,
)

QDRANT_URL = "http://127.0.0.1:6333"
ENCODER = EncoderRecord(model="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
                        revision="sys292-test", runtime="pytorch", precision="fp32")


def _unit(seed):
    v = np.random.RandomState(seed).randn(384).astype("float32")
    return (v / np.linalg.norm(v)).tolist()


@pytest.fixture
def repo():
    client = QdrantClient(url=QDRANT_URL, timeout=30)
    tag = uuid.uuid4().hex[:8]
    names = {1: f"sys292_test_l1_{tag}", 2: f"sys292_test_l2_{tag}"}
    assert not set(names.values()) & set(COLLECTIONS.values())
    r = QdrantChunkSearchRepository(client, ENCODER, collections=names)
    try:
        yield r
    finally:
        for name in names.values():
            if client.collection_exists(name):
                client.delete_collection(name)
        assert not any(client.collection_exists(n) for n in names.values())
        client.close()


def _points(level):
    return [ChunkPoint(chunk_id=1000 * level + i, sitemap_id=500 + i, posted_at=20261201 + i,
                       topic="ekonomi" if i % 2 else "politik", source="KOMPAS" if i < 3 else "DETIK",
                       vector=_unit(10 * level + i))
            for i in range(6)]


def test_ac5_live_round_trip_on_isolated_collections(repo):
    repo.ensure_collections()
    assert repo.health() == "ok"
    info = repo.client.get_collection(repo.collections[2])
    assert info.config.params.vectors.size == 384 and info.config.hnsw_config.m == 32
    assert info.config.params.vectors.on_disk is True and info.config.quantization_config.scalar.always_ram is True
    assert set(info.payload_schema) == {"sitemap_id", "posted_at", "topic", "source"}

    repo.upsert(1, _points(1))
    repo.upsert(2, _points(2))
    assert repo.count(1) == 6 and repo.count(2) == 6

    hits = repo.search(2, _unit(20), 3, SearchFilters())
    assert isinstance(hits[0], ChunkHit) and hits[0].chunk_id == 2000 and abs(hits[0].score - 1.0) < 1e-3
    assert hits[0].sitemap_id == 500 and hits[0].posted_at == 20261201
    f = SearchFilters(posted_from=20261202, posted_to=20261205, sources=["DETIK"], topics=["ekonomi"])
    assert [h.chunk_id for h in repo.search(2, _unit(23), 10, f)] == [2003]

    vecs = repo.vectors(2, [2002, 9999])
    assert set(vecs) == {2002} and np.allclose(vecs[2002], _unit(22), atol=1e-5)
    leads = repo.lead_vectors([504, 777])
    assert set(leads) == {504} and np.allclose(leads[504], _unit(14), atol=1e-5)

    moved = ChunkPoint(chunk_id=2001, sitemap_id=501, posted_at=20261230, topic="hukum", source="KOMPAS")
    repo.set_payload(2, [moved])
    assert [h.chunk_id for h in repo.search(2, _unit(21), 10, SearchFilters(topics=["hukum"],
                                                                         posted_from=20261230))] == [2001]

    repo.delete(2, [2000, 2005])
    assert repo.count(2) == 4

    seen, page = [], None
    while True:
        res = repo.scroll(2, page, limit=3)
        seen += [(p.chunk_id, p.topic) for p in res.points]
        page = res.next_page
        if page is None:
            break
    assert seen == [(2001, "hukum"), (2002, "politik"), (2003, "ekonomi"), (2004, "politik")]

    foreign = QdrantChunkSearchRepository(repo.client, EncoderRecord(ENCODER.model, ENCODER.revision, "onnx", "int8"),
                                          collections=repo.collections)
    assert foreign.health() == "encoder_mismatch"
    with pytest.raises(EncoderMismatchError):
        foreign.upsert(2, _points(2)[:1])
    assert repo.count(2) == 4
