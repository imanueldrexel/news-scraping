"""SYS-292 (#605) acceptance tests -- ADR-040 P1-b: the ChunkSearchRepository port,
the Qdrant adapter, the read-only FAISS adapter, and the one-writer guard.

Frozen at the red commit; never edited afterwards.
"""
import ast
import importlib
import importlib.util
import inspect
import os
import subprocess
import sys
from unittest.mock import MagicMock

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PORT_MOD = "newscrawler.domain.repositories.chunk_search_repository"
QDRANT_MOD = "newscrawler.infrastructure.repositories.chunk_search.qdrant_chunk_search_repository"
FAISS_MOD = "newscrawler.infrastructure.repositories.chunk_search.faiss_chunk_search_repository"
GUARD_TEST = os.path.join(REPO, "tests", "unit", "test_vector_writer_guard.py")


def _load(modname):
    """Import `modname`, failing on an assertion (not an ImportError) when it does not exist yet."""
    try:
        found = importlib.util.find_spec(modname) is not None
    except ModuleNotFoundError:
        found = False
    assert found, f"{modname} does not exist"
    return importlib.import_module(modname)


def _encoder(port, **override):
    fields = dict(model="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
                  revision="rev-a", runtime="pytorch", precision="fp32")
    fields.update(override)
    return port.EncoderRecord(**fields)


def _unit(seed, dim=384):
    v = np.random.RandomState(seed).randn(dim).astype("float32")
    return (v / np.linalg.norm(v)).tolist()


# ── AC1: the port ──────────────────────────────────────────────────────────────

def test_ac1_port_defines_the_adr040_methods_on_vectors_and_domain_types():
    port = _load(PORT_MOD)
    repo = port.ChunkSearchRepository
    expected = {
        "search": ["level", "vector", "k", "filters"],
        "vectors": ["level", "chunk_ids"],
        "lead_vectors": ["sitemap_ids"],
        "upsert": None, "delete": None, "set_payload": None,
        "scroll": ["level", "page"],
        "count": ["level"],
        "health": [],
    }
    for name, params in expected.items():
        assert hasattr(repo, name), f"port lacks {name}"
        assert getattr(getattr(repo, name), "__isabstractmethod__", False), f"{name} is not abstract"
        got = [p for p in inspect.signature(getattr(repo, name)).parameters if p != "self"]
        if params is not None:
            assert got[:len(params)] == params, f"{name}{got} != {params}"
        assert not any("text" in p for p in got), f"{name} takes text ({got}); the port takes vectors"
    with pytest.raises(TypeError):
        repo()  # abstract

    # returns domain types defined in the domain module
    hit = port.ChunkHit(chunk_id=1, sitemap_id=2, posted_at=20261201, score=0.5)
    assert tuple(hit) == (1, 2, 20261201, 0.5)
    for name in ("ChunkPoint", "SearchFilters", "ScrollPage", "EncoderRecord", "EncoderMismatchError"):
        assert getattr(port, name).__module__ == PORT_MOD, f"{name} is not a domain type"
    assert {port.HEALTH_OK, port.HEALTH_UNAVAILABLE, port.HEALTH_ENCODER_MISMATCH} == \
        {"ok", "unavailable", "encoder_mismatch"}

    # zero qdrant_client / faiss imports anywhere under newscrawler/domain/
    offenders = []
    for root, _, files in os.walk(os.path.join(REPO, "newscrawler", "domain")):
        for f in files:
            if not f.endswith(".py"):
                continue
            path = os.path.join(root, f)
            tree = ast.parse(open(path, encoding="utf-8").read())
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""] + [a.name for a in node.names]
                for n in names:
                    if n.split(".")[0] == "qdrant_client" or "faiss" in n.lower():
                        offenders.append(f"{path}: {n}")
    assert not offenders, offenders


# ── AC2: the Qdrant adapter on a fake (in-memory) client ───────────────────────

def _qdrant(encoder_kw=None, client=None):
    port = _load(PORT_MOD)
    mod = _load(QDRANT_MOD)
    from qdrant_client import QdrantClient
    client = client if client is not None else MagicMock(wraps=QdrantClient(":memory:"))
    repo = mod.QdrantChunkSearchRepository(client, _encoder(port, **(encoder_kw or {})))
    return port, mod, repo, client


def test_ac2_qdrant_adapter_collections_writes_encoder_refusal_and_health():
    reqs = open(os.path.join(REPO, "requirements.txt"), encoding="utf-8").read().lower()
    assert "qdrant-client==" in reqs, "qdrant-client is not in requirements.txt (DBT-01)"

    port, mod, repo, client = _qdrant()
    from qdrant_client import models as m
    repo.ensure_collections()

    created = {c.kwargs.get("collection_name", c.args[0] if c.args else None): c.kwargs
               for c in client.create_collection.call_args_list}
    assert set(created) == {"news_l1", "news_l2"}, created.keys()
    for name, kw in created.items():
        vp = kw["vectors_config"]
        assert vp.size == 384 and vp.distance == m.Distance.COSINE and vp.on_disk is True, (name, vp)
        assert kw["hnsw_config"].m == 32, name
        q = kw["quantization_config"]
        assert q.scalar.type == m.ScalarType.INT8 and q.scalar.always_ram is True, (name, q)
        assert kw["metadata"] == {"model": repo.encoder.model, "revision": "rev-a",
                                  "runtime": "pytorch", "precision": "fp32"}, kw["metadata"]
    indexed = {}
    for c in client.create_payload_index.call_args_list:
        kw = dict(zip(["collection_name", "field_name", "field_schema"], c.args), **c.kwargs)
        indexed.setdefault(kw["collection_name"], set()).add(kw["field_name"])
    assert indexed == {n: {"sitemap_id", "posted_at", "topic", "source"} for n in ("news_l1", "news_l2")}, indexed

    # a second ensure creates nothing
    n_created = client.create_collection.call_count
    repo.ensure_collections()
    assert client.create_collection.call_count == n_created

    # writes and a search on the cosine scale, with rescoring on
    pts = [port.ChunkPoint(chunk_id=10 + i, sitemap_id=100 + i, posted_at=20261201 + i,
                           topic="ekonomi" if i % 2 else "politik", source="KOMPAS" if i < 2 else "DETIK",
                           vector=_unit(i)) for i in range(4)]
    repo.upsert(2, pts)
    assert repo.count(2) == 4
    hits = repo.search(2, _unit(0), 2, port.SearchFilters())
    assert isinstance(hits[0], port.ChunkHit) and hits[0].chunk_id == 10 and hits[0].sitemap_id == 100
    assert hits[0].posted_at == 20261201 and abs(hits[0].score - 1.0) < 1e-4
    sp = client.query_points.call_args.kwargs["search_params"]
    assert sp.quantization.rescore is True
    filtered = repo.search(2, _unit(0), 10, port.SearchFilters(posted_from=20261202, posted_to=20261204,
                                                               sources=["DETIK"], topics=["ekonomi"]))
    assert [h.chunk_id for h in filtered] == [13], filtered
    repo.set_payload(2, [port.ChunkPoint(chunk_id=10, sitemap_id=100, posted_at=20261201, topic="hukum",
                                         source="KOMPAS", vector=None)])
    assert [h.chunk_id for h in repo.search(2, _unit(0), 10, port.SearchFilters(topics=["hukum"]))] == [10]
    repo.delete(2, [10])
    assert repo.count(2) == 3
    assert repo.health() == "ok"

    # encoder mismatch on each field: writes refused, health says so
    for field, other in (("model", "other-model"), ("revision", "rev-b"), ("runtime", "onnx"), ("precision", "int8")):
        _, _, foreign, _ = _qdrant({field: other}, client=client)
        for write in (lambda: foreign.upsert(2, pts[:1]), lambda: foreign.delete(2, [11]),
                      lambda: foreign.set_payload(2, pts[1:2])):
            with pytest.raises(port.EncoderMismatchError):
                write()
        assert foreign.health() == "encoder_mismatch", field
    assert repo.count(2) == 3, "a refused write changed the collection"

    # unavailable: unreachable server, or the collections missing
    down = MagicMock()
    for meth in ("get_collection", "collection_exists", "get_collections"):
        getattr(down, meth).side_effect = ConnectionError("refused")
    _, _, unreachable, _ = _qdrant(client=down)
    assert unreachable.health() == "unavailable"
    _, _, empty, _ = _qdrant()
    assert empty.health() == "unavailable"


# ── AC3: the read-only FAISS adapter on an in-memory store ─────────────────────

class _Keys:
    """chunk rows for the in-memory store: embedding_id <-> (chunk_id, topic)."""

    def __init__(self, rows):
        self.rows = rows  # embedding_id -> (chunk_id, topic)

    def by_embedding(self, level, embedding_ids):
        return {e: self.rows[e] for e in embedding_ids if e in self.rows}

    def by_chunk(self, level, chunk_ids):
        inv = {cid: e for e, (cid, _) in self.rows.items()}
        return {c: inv[c] for c in chunk_ids if c in inv}


def _faiss_store(docs, dim=8):
    import faiss
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_community.vectorstores import FAISS
    from langchain.schema import Document
    index = faiss.IndexFlatL2(dim)
    ds, ids = {}, {}
    for pos, (eid, vec, meta) in enumerate(docs):
        index.add(np.asarray([vec], dtype="float32"))
        ds[eid] = Document(page_content=f"doc {eid}", metadata=meta)
        ids[pos] = eid
    return FAISS(embedding_function=MagicMock(), index=index, docstore=InMemoryDocstore(ds),
                 index_to_docstore_id=ids)


def test_ac3_faiss_adapter_cosine_scale_filters_and_read_only():
    port = _load(PORT_MOD)
    mod = _load(FAISS_MOD)
    dim = 8
    l2_docs, l1_docs, rows = [], [], {}
    for i in range(6):
        meta = {"sitemap_id": 100 + i, "chunk_level": 2, "chunk_index": 0, "source": "KOMPAS" if i < 3 else "DETIK",
                "posted_at": str(20261201 + i), "title": "t", "category": ""}
        l2_docs.append((f"e2-{i}", _unit(i, dim), meta))
        rows[f"e2-{i}"] = (200 + i, "ekonomi" if i % 2 else "politik")
        l1_docs.append((f"e1-{i}", _unit(50 + i, dim), dict(meta, chunk_level=1)))
        rows[f"e1-{i}"] = (300 + i, "ekonomi" if i % 2 else "politik")
    repo = mod.FaissChunkSearchRepository({1: _faiss_store(l1_docs, dim), 2: _faiss_store(l2_docs, dim)}, _Keys(rows))
    assert isinstance(repo, port.ChunkSearchRepository)

    q = np.asarray(_unit(0, dim)) * 0.6 + np.asarray(_unit(1, dim)) * 0.4
    q = (q / np.linalg.norm(q)).astype("float32")
    hits = repo.search(2, q.tolist(), 3, port.SearchFilters())
    assert all(isinstance(h, port.ChunkHit) for h in hits) and len(hits) == 3
    for h in hits:
        i = h.chunk_id - 200
        cos = float(np.dot(q, np.asarray(_unit(i, dim))))
        d = float(np.sum((q - np.asarray(_unit(i, dim))) ** 2))
        assert abs(h.score - cos) < 1e-4 and abs(h.score - (1 - d / 2)) < 1e-4, (h, cos)
        assert h.sitemap_id == 100 + i and h.posted_at == 20261201 + i
    assert [h.score for h in hits] == sorted([h.score for h in hits], reverse=True)

    # filters: posted_at range inclusive, sources any-of, topics any-of; all combined (Qdrant must)
    f = port.SearchFilters(posted_from=20261202, posted_to=20261205, sources=["DETIK"], topics=["ekonomi"])
    got = sorted(h.chunk_id for h in repo.search(2, q.tolist(), 10, f))
    assert got == [203], got  # 205 is ekonomi on DETIK but posted 20261206, past the inclusive end
    got = sorted(h.chunk_id for h in repo.search(2, q.tolist(), 10, port.SearchFilters(posted_to=20261202)))
    assert got == [200, 201], got
    # k is honoured after filtering, not before
    assert len(repo.search(2, q.tolist(), 2, port.SearchFilters(sources=["DETIK"]))) == 2

    vecs = repo.vectors(2, [202, 999])
    assert set(vecs) == {202} and np.allclose(vecs[202], _unit(2, dim), atol=1e-6)
    leads = repo.lead_vectors([104, 777])
    assert set(leads) == {104} and np.allclose(leads[104], _unit(54, dim), atol=1e-6)
    assert repo.count(2) == 6 and repo.count(1) == 6

    seen, page = [], None
    while True:
        res = repo.scroll(2, page)
        assert isinstance(res, port.ScrollPage)
        seen.extend(p.chunk_id for p in res.points)
        assert all(isinstance(p, port.ChunkPoint) for p in res.points)
        page = res.next_page
        if page is None:
            break
    assert sorted(seen) == [200, 201, 202, 203, 204, 205]
    assert repo.health() == "ok"

    pt = port.ChunkPoint(chunk_id=1, sitemap_id=1, posted_at=20261201, topic=None, source="KOMPAS", vector=_unit(1, dim))
    for write in (lambda: repo.upsert(2, [pt]), lambda: repo.delete(2, [200]), lambda: repo.set_payload(2, [pt])):
        with pytest.raises(NotImplementedError):
            write()
    assert repo.count(2) == 6


# ── AC4: the one-writer guard ─────────────────────────────────────────────────

def test_ac4_writer_guard_fails_on_a_foreign_writer_and_passes_on_head():
    assert os.path.exists(GUARD_TEST), "tests/unit/test_vector_writer_guard.py does not exist"
    spec = importlib.util.spec_from_file_location("test_vector_writer_guard", GUARD_TEST)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)

    port_writer = (
        "from newscrawler.domain.repositories.chunk_search_repository import ChunkSearchRepository\n"
        "def go(repo: ChunkSearchRepository):\n    repo.upsert(2, [])\n")
    direct_writer = (
        "from qdrant_client import QdrantClient\n"
        "c = QdrantClient('http://127.0.0.1:6333')\nc.set_payload('news_l2', payload={}, points=[1])\n")
    reader = (
        "from newscrawler.domain.repositories.chunk_search_repository import ChunkSearchRepository\n"
        "def go(repo):\n    return repo.search(2, [0.0], 5, None)\n")
    assert guard.violations("scripts/foo.py", port_writer), "a port write outside the reconciler passed"
    assert guard.violations("newscrawler/web/foo.py", direct_writer), "a direct qdrant_client write passed"
    assert not guard.violations("newscrawler/web/foo.py", reader), "a read was flagged"
    assert not guard.violations(guard.RECONCILER_MODULE, port_writer), "the reconciler itself was flagged"

    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        "tests/unit/test_vector_writer_guard.py", "tests/unit/test_run_lock.py"],
                       cwd=REPO, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
