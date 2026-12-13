"""SYS-302 (#636) acceptance tests -- ADR-040 P2-a: the port-backed RAG dense client
(PortDenseClient + QueryProcessor seam) and the shadow recall / top-5 parity gates of
scripts/shadow_rag_parity.py.

Frozen at the red commit; never edited afterwards.
"""
import importlib
import importlib.util
import json
import os
import pickle
import sys
import zlib
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import faiss
import numpy as np
import pytest

from newscrawler.core.constants import ARC_LOOKBACK_DAYS, RAG_FILTERED_K
from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkHit,
    ChunkPoint,
    ChunkSearchRepository,
    ChunkSearchUnavailable,
    ScrollPage,
    SearchFilters,
)
from newscrawler.tools import run_lock
from newscrawler.web.filters import Filters
from newscrawler.web.query_processor import SEMANTIC_K, QueryProcessor, passes_floor

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT_REL = "scripts/shadow_rag_parity.py"
SCRIPT = os.path.join(REPO, *SCRIPT_REL.split("/"))
CLIENT_REL = "newscrawler/infrastructure/repositories/chunk_search/port_dense_client.py"
CLIENT_MOD = "newscrawler.infrastructure.repositories.chunk_search.port_dense_client"
WINDOWS_MOD = "newscrawler.tools.crawl_windows"
QUERIES = os.path.join(REPO, "reports", "rag_latency", "queries_v1.json")
TODAY = date(2026, 12, 6)
WIB = timezone(timedelta(hours=7))
OUTSIDE = datetime(2026, 12, 9, 12, 0, tzinfo=WIB)
IN_MORNING = datetime(2026, 12, 9, 7, 30, tzinfo=WIB)
IN_EVENING = datetime(2026, 12, 9, 19, 30, tzinfo=WIB)
HIT_KEYS = {"text_content", "semantic_score", "sitemap_id", "source", "posted_at", "title", "category", "chunk_level"}
DIM = 128
FILLER = ("menurut laporan yang diterbitkan pada pekan ini para pelaku pasar menilai kebijakan "
          "pemerintah akan berdampak luas terhadap perekonomian nasional dan daerah")


def _load(modname):
    try:
        found = importlib.util.find_spec(modname) is not None
    except ModuleNotFoundError:
        found = False
    assert found, f"{modname} does not exist"
    return importlib.import_module(modname)


def _script():
    assert os.path.isfile(SCRIPT), f"missing {SCRIPT_REL}"
    spec = importlib.util.spec_from_file_location("shadow_rag_parity", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _client_cls():
    return _load(CLIENT_MOD).PortDenseClient


def _queries():
    with open(QUERIES, encoding="utf-8") as fh:
        return json.load(fh)


def _ymd(d):
    return int(d.strftime("%Y%m%d"))


def _f(filters):
    if filters is None:
        return None
    return (filters.posted_from, filters.posted_to, tuple(filters.sources or ()), tuple(filters.topics or ()))


def _unit(seed, dim=DIM):
    v = np.random.default_rng(zlib.crc32(seed.encode("utf-8"))).standard_normal(dim).astype("float32")
    return v / np.linalg.norm(v)


def _near(base, seed, noise=0.15):
    v = np.asarray(base, dtype="float32") + noise * _unit(seed, len(base))
    return (v / np.linalg.norm(v)).astype("float32")


class FakeEncoder:
    """Deterministic unit vectors per text; remembers which text each vector came from."""

    def __init__(self, dim=DIM, fixed=None):
        self.dim = dim
        self.fixed = dict(fixed or {})
        self.query_calls = []
        self.doc_calls = []
        self._texts = {}

    def vector(self, text):
        v = self.fixed.get(text)
        v = _unit("enc:" + text, self.dim) if v is None else np.asarray(v, dtype="float32")
        self._texts[v.tobytes()] = text
        return v

    def embed_query(self, text):
        self.query_calls.append(text)
        return self.vector(text).tolist()

    def embed_documents(self, texts):
        self.doc_calls.append(list(texts))
        return [self.vector(t).tolist() for t in texts]

    def text_of(self, vector):
        return self._texts.get(np.asarray(vector, dtype="float32").tobytes())

    @property
    def documents(self):
        return [t for call in self.doc_calls for t in call]


class _Result:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchall(self):
        return list(self._rows)

    def __iter__(self):
        return iter(list(self._rows))


def _session(handler):
    class _Session:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=None):
            return handler(" ".join(str(sql).split()), dict(params or {}))

        def commit(self):
            raise AssertionError("the shadow comparison never commits to Postgres")

    return _Session()


def _row(chunk_id, sitemap_id, *, posted_at=20261201, sources="KOMPAS", topic="markets", category="ekonomi",
         headline=None, text_content=None):
    return SimpleNamespace(chunk_id=chunk_id, sitemap_id=sitemap_id, posted_at=posted_at, sources=sources,
                           topic=topic, category=category, headline=headline or f"Judul berita {sitemap_id}",
                           text_content=text_content or f"Paragraf {chunk_id} {FILLER}")


class CorpusDB:
    """Answers the dense client's one chunk-row fetch (chunk_id = ANY(:ids)) and _attach_metadata's
    article fetch from `rows`; every other statement fails, as a Postgres error would, so the
    keyword half drops out."""

    def __init__(self, rows, l1_texts=None):
        self.rows = {r.chunk_id: r for r in rows}
        self.l1_texts = dict(l1_texts or {})
        self.sql = []

    def get_session(self):
        return _session(self._execute)

    def dense_fetches(self):
        return [(q, p) for q, p in self.sql if "FROM chunks c" in q and "ids" in p]

    def _execute(self, q, p):
        self.sql.append((q, p))
        assert q.upper().startswith(("SELECT", "SET")), f"the shadow comparison only reads Postgres: {q}"
        if "unnest(CAST(:ids AS bigint[]))" in q:     # SYS-307: port hits are scored by chunk_id
            return _Result(SimpleNamespace(i=n, value=0.0 if int(c) in self.rows else None)
                           for n, c in enumerate(p["ids"], 1))
        if "FROM chunks c" in q and "ids" in p:
            ids = {int(i) for i in p["ids"]}
            return _Result(SimpleNamespace(chunk_id=r.chunk_id, text_content=r.text_content, sitemap_id=r.sitemap_id,
                                           headline=r.headline, sources=r.sources, posted_at=r.posted_at,
                                           category=r.category)
                           for cid, r in self.rows.items() if cid in ids)
        if "FROM sitemaps s" in q and "ids" in p:
            wanted = set(p["ids"])
            by_sid = {}
            for r in self.rows.values():
                if r.sitemap_id in wanted:
                    by_sid.setdefault(r.sitemap_id, r)
            return _Result(SimpleNamespace(sitemap_id=sid, headline=r.headline, link=f"https://contoh.id/{sid}",
                                           sources=r.sources, posted_at=r.posted_at, topic=r.topic,
                                           l1_text=self.l1_texts.get(sid, ""), l1_embedding_id=None)
                           for sid, r in by_sid.items())
        raise RuntimeError(f"fake database has no answer for: {q[:80]}")


def _passes(filters, p):
    if filters is None:
        return True
    if filters.posted_from is not None or filters.posted_to is not None:
        if p.posted_at is None:
            return False
        if filters.posted_from is not None and p.posted_at < filters.posted_from:
            return False
        if filters.posted_to is not None and p.posted_at > filters.posted_to:
            return False
    if filters.sources and p.source not in filters.sources:
        return False
    if filters.topics and p.topic not in filters.topics:
        return False
    return True


def _pseudo(vector, chunk_id):
    key = np.asarray(vector, dtype="float32").tobytes() + str(chunk_id).encode()
    return 0.60 + 0.35 * (zlib.crc32(key) / 2 ** 32)


class RankRepo(ChunkSearchRepository):
    """A store over `points` ({level: {chunk_id: ChunkPoint}}) ranked by a fixed pseudo-score of
    (query vector, chunk_id) in [0.60, 0.95], filtered as the port defines. `drop(level, vector,
    filters)` says how many of the top hits this arm misses (the approximate arm's errors)."""

    def __init__(self, points, stored=None, leads=None, drop=None, log=None, name="repo"):
        self.points = points
        self.stored = dict(stored or {})
        self.leads = dict(leads or {})
        self.drop = drop
        self.log = log if log is not None else []
        self.name = name
        self.searches = []
        self.vector_calls = []
        self.lead_calls = []

    def search(self, level, vector, k, filters=None):
        self.searches.append((level, k, filters))
        self.log.append((self.name, level, np.asarray(vector, dtype="float32").tobytes(), k, _f(filters)))
        cands = [p for p in self.points.get(level, {}).values() if _passes(filters, p)]
        ranked = sorted(cands, key=lambda p: (-_pseudo(vector, p.chunk_id), p.chunk_id))
        miss = self.drop(level, vector, filters) if self.drop else 0
        return [ChunkHit(p.chunk_id, p.sitemap_id, p.posted_at, _pseudo(vector, p.chunk_id))
                for p in ranked[miss:][:k]]

    def vectors(self, level, chunk_ids):
        self.vector_calls.append((level, list(chunk_ids)))
        return {int(c): list(self.stored[int(c)]) for c in chunk_ids if int(c) in self.stored}

    def lead_vectors(self, sitemap_ids):
        self.lead_calls.append(list(sitemap_ids))
        return {int(s): list(self.leads[int(s)]) for s in sitemap_ids if int(s) in self.leads}

    def upsert(self, level, points):
        raise AssertionError("the shadow comparison never writes the index")

    def delete(self, level, chunk_ids):
        raise AssertionError("the shadow comparison never writes the index")

    def set_payload(self, level, points):
        raise AssertionError("the shadow comparison never writes the index")

    def scroll(self, level, page=None, limit=1000):
        return ScrollPage([], None)

    def count(self, level):
        return len(self.points.get(level, {}))

    def health(self):
        return "ok"


class ScriptedRepo(RankRepo):
    """Returns `script(level, query_text, k, filters)` chunk ids, best first."""

    def __init__(self, script, encoder, log=None, name="repo"):
        super().__init__({}, log=log, name=name)
        self.script = script
        self.encoder = encoder

    def search(self, level, vector, k, filters=None):
        self.searches.append((level, k, filters))
        self.log.append((self.name, level, np.asarray(vector, dtype="float32").tobytes(), k, _f(filters)))
        ids = self.script(level, self.encoder.text_of(vector), k, filters)
        return [ChunkHit(int(c), int(c), 20261201, 0.9 - 0.01 * i) for i, c in enumerate(ids[:k])]


TOPICS = ("markets", "commodities_energy", "disaster_accident", "international", "economy")
SOURCES = ("KOMPAS", "DETIK", "CNBC")


def _world(n=80, l1=20):
    """L2: n paragraphs, one per sitemap, all posted on TODAY; L1: leads 30..5 days back."""
    rows, points = [], {1: {}, 2: {}}
    for i in range(n):
        cid, sid = 1000 + i, 5000 + i
        r = _row(cid, sid, posted_at=_ymd(TODAY), sources=SOURCES[i % 3], topic=TOPICS[i % 5])
        rows.append(r)
        points[2][cid] = ChunkPoint(cid, sid, r.posted_at, r.topic, r.sources)
    for i in range(l1):
        cid, sid = 100 + i, 5000 + i
        points[1][cid] = ChunkPoint(cid, sid, _ymd(TODAY - timedelta(days=5 + i % 25)), TOPICS[i % 5], SOURCES[i % 3])
    describe = {**{p.chunk_id: (p.topic, p.source) for p in points[2].values()},
                **{p.chunk_id: (p.topic, p.source) for p in points[1].values()}}
    return SimpleNamespace(rows=rows, points=points, describe=lambda c: describe.get(int(c), (None, None)))


def _processor(repo, enc, db):
    client = _client_cls()(repo, enc.embed_query, enc.embed_documents, db)
    return client, QueryProcessor(client, db, summarizer=None, usage=None, rewriter=None)


def _poison(enc, texts, miss):
    def drop(level, vector, filters):
        text = enc.text_of(vector) or ""
        return miss if any(t in text for t in texts) else 0
    return drop


KQ = SimpleNamespace(names=[], subject=[], words=[], anchors=[], need=0, weights={})


# ── AC1: the port-backed dense client and the QueryProcessor seam ───────────────

def _lc_embeddings(enc):
    from langchain_core.embeddings import Embeddings

    class _Emb(Embeddings):
        def embed_documents(self, texts):
            return enc.embed_documents(texts)

        def embed_query(self, text):
            return enc.embed_query(text)

    return _Emb()


class _Keys:
    def __init__(self, by_level):
        self.by_level = by_level

    def by_embedding(self, level, eids):
        rows = self.by_level[level]
        return {e: (rows[e][0], rows[e][1]) for e in eids if e in rows}

    def by_chunk(self, level, chunk_ids):
        rev = {v[0]: e for e, v in self.by_level[level].items()}
        return {int(c): rev[int(c)] for c in chunk_ids if int(c) in rev}


QUESTION = "Bagaimana kinerja saham perbankan nasional?"


def _legacy_world():
    """One LangChain FAISS pair (NEWS_L1 leads, NEWS_L2 paragraphs), the matching chunk rows, and both
    readers over it: ChunkFAISSDatasource and PortDenseClient over FaissChunkSearchRepository."""
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_community.vectorstores import FAISS
    from langchain_core.documents import Document

    from newscrawler.infrastructure.datasource.dataflow.write.faiss.chunk_faiss_data_source import (
        ChunkFAISSDatasource,
    )
    from newscrawler.infrastructure.repositories.chunk_search.faiss_chunk_search_repository import (
        FaissChunkSearchRepository,
    )

    enc = FakeEncoder()
    q = enc.vector(QUESTION)
    emb = _lc_embeddings(enc)
    rows, l2_vecs, l2_docs, l2_keys = [], [], {}, {}
    for i in range(12):
        cid, sid, eid = 200 + i, 9000 + i, f"f{i}"
        r = _row(cid, sid, posted_at=20261201 + (i % 5), sources=SOURCES[i % 3], topic=TOPICS[i % 5],
                 category=("ekonomi", "bisnis")[i % 2])
        rows.append(r)
        l2_vecs.append(_near(q, f"n{i}", noise=0.4) if i % 2 == 0 else _unit(f"far{i}"))
        l2_docs[eid] = Document(page_content=r.text_content, metadata={
            "sitemap_id": sid, "source": r.sources, "posted_at": str(r.posted_at), "title": r.headline,
            "category": r.category, "chunk_level": 2})
        l2_keys[eid] = (cid, r.topic)
    l2_index = faiss.IndexFlatL2(DIM)
    l2_index.add(np.stack(l2_vecs))
    vs_l2 = FAISS(emb, l2_index, InMemoryDocstore(l2_docs), {i: f"f{i}" for i in range(12)})
    l1_vecs, l1_docs, l1_keys = [], {}, {}
    for i in range(3):
        cid, sid, eid = 100 + i, 9000 + i, f"l{i}"
        l1_vecs.append(_near(q, f"lead{i}", noise=0.5) if i != 1 else _unit("lead-far"))
        l1_docs[eid] = Document(page_content=f"lead {sid}", metadata={"sitemap_id": sid, "source": "KOMPAS",
                                                                     "posted_at": "20261201", "chunk_level": 1})
        l1_keys[eid] = (cid, "markets")
    l1_index = faiss.IndexFlatL2(DIM)
    l1_index.add(np.stack(l1_vecs))
    vs_l1 = FAISS(emb, l1_index, InMemoryDocstore(l1_docs), {i: f"l{i}" for i in range(3)})

    legacy = ChunkFAISSDatasource.__new__(ChunkFAISSDatasource)
    legacy.embedding_model = emb
    legacy.vs_l1, legacy.vs_l2 = vs_l1, vs_l2
    repo = FaissChunkSearchRepository({1: vs_l1, 2: vs_l2}, _Keys({1: l1_keys, 2: l2_keys}))
    db = CorpusDB(rows)
    client = _client_cls()(repo, enc.embed_query, enc.embed_documents, db)
    return SimpleNamespace(enc=enc, legacy=legacy, client=client, repo=repo, db=db, rows=rows)


def test_ac1_dense_hits_carry_search_l2s_eight_fields_and_cosine_scores():
    w = _legacy_world()
    legacy = w.legacy.search_l2(QUESTION, k=12)
    port = w.client.search_l2(QUESTION, k=12)
    assert len(legacy) == 12 and len(port) == 12
    for old, new in zip(legacy, port):
        assert set(new) == HIT_KEYS | {"chunk_id"}, sorted(new)     # SYS-307: the port hit carries its chunk_id
        assert set(old) == HIT_KEYS
        assert isinstance(new["posted_at"], str)
        for key in HIT_KEYS - {"semantic_score"}:
            assert new[key] == old[key], (key, new[key], old[key])
        assert new["semantic_score"] == pytest.approx(old["semantic_score"], abs=1e-5)
    scores = [h["semantic_score"] for h in port]
    assert min(scores) == 0.0, "a negative cosine is clamped to 0, as search_l2 does"
    assert max(scores) > 0.5
    assert len(w.db.dense_fetches()) == 1, "the hits' rows come from one Postgres round trip"


def test_ac1_similarity_and_opening_similarity_match_the_legacy_reader():
    w = _legacy_world()
    texts = [w.rows[2].text_content, w.rows[5].text_content, "Paragraf yang tidak ada di indeks " + FILLER]
    old = w.legacy.similarity(QUESTION, texts, ["f2", "f5", None])
    new = w.client.similarity(QUESTION, texts, ["f2", "f5", None], chunk_ids=[202, 205, None])
    assert new == pytest.approx(old, abs=1e-5)
    assert w.enc.documents[-1:] == [texts[2]], "only the paragraph without a stored vector is embedded"

    queries = (QUESTION, QUESTION + " terbaru")
    titles = ["Saham bank naik", "", "Rupiah melemah"]
    l1_texts = ["lead satu", "lead dua", "lead tiga tanpa vektor"]
    old = w.legacy.opening_similarity(queries, titles, l1_texts, ["l0", "l1", None])
    new = w.client.opening_similarity(queries, titles, l1_texts, ["l0", "l1", None], sitemap_ids=[9000, 9001, 9077])
    assert new == pytest.approx(old, abs=1e-5)
    assert w.client.opening_similarity(queries, [], []) == []
    assert w.client.opening_similarity((), titles, l1_texts) == [0.0, 0.0, 0.0]
    assert w.client.similarity(QUESTION, []) == []


def test_ac1_scores_are_clamped_order_is_the_stores_and_missing_rows_are_skipped():
    enc = FakeEncoder()

    class Fixed(RankRepo):
        def search(self, level, vector, k, filters=None):
            self.searches.append((level, k, filters))
            return [ChunkHit(5, 50, 20261201, 0.7), ChunkHit(3, 30, 20261130, -0.2), ChunkHit(99, 990, None, 0.9),
                    ChunkHit(4, 40, 20261202, 0.61)]

    db = CorpusDB([_row(3, 30, posted_at=20261130), _row(4, 40, posted_at=None), _row(5, 50)])
    client = _client_cls()(Fixed({}), enc.embed_query, enc.embed_documents, db)
    assert client.pushes_filters is True
    hits = client.search_l2(QUESTION, k=4)
    assert [h["sitemap_id"] for h in hits] == [50, 30, 40]
    assert [h["semantic_score"] for h in hits] == pytest.approx([0.7, 0.0, 0.61])
    assert [h["posted_at"] for h in hits] == ["20261201", "20261130", ""]
    assert all(set(h) == HIT_KEYS | {"chunk_id"} and h["chunk_level"] == 2 for h in hits)    # SYS-307
    assert len(db.dense_fetches()) == 1


def test_ac1_an_unavailable_store_or_database_gives_no_hits():
    enc = FakeEncoder()

    class Down(RankRepo):
        def search(self, level, vector, k, filters=None):
            raise ChunkSearchUnavailable("Qdrant query_points failed: ConnectError")

    client = _client_cls()(Down({}), enc.embed_query, enc.embed_documents, CorpusDB([]))
    assert client.search_l2(QUESTION, k=10) == []

    from sqlalchemy.exc import OperationalError

    class BrokenDB(CorpusDB):
        def _execute(self, q, p):
            raise OperationalError(q, p, Exception("server closed the connection"))

    w = _world(n=5)
    client = _client_cls()(RankRepo(w.points), enc.embed_query, enc.embed_documents, BrokenDB(w.rows))
    assert client.search_l2(QUESTION, k=10) == []


def test_ac1_query_vectors_are_encoded_once_per_text_with_a_shared_cache():
    enc = FakeEncoder()
    w = _world(n=10)
    cache = {}
    cls = _client_cls()
    a = cls(RankRepo(w.points), enc.embed_query, enc.embed_documents, CorpusDB(w.rows), query_cache=cache)
    b = cls(RankRepo(w.points), enc.embed_query, enc.embed_documents, CorpusDB(w.rows), query_cache=cache)
    a.search_l2(QUESTION, k=5)
    b.search_l2(QUESTION, k=5)
    a.search_l2(QUESTION, k=5)
    assert enc.query_calls.count(QUESTION) == 1
    assert np.allclose(a.query_vector(QUESTION), enc.vector(QUESTION))


@pytest.mark.parametrize("filters,expected", [
    (Filters(), None),
    (Filters(days=7), (20261130, 20261206, (), ())),
    (Filters(days=30), (20261107, 20261206, (), ())),
    (Filters(date_from=date(2026, 11, 1), date_to=date(2026, 11, 15)), (20261101, 20261115, (), ())),
    (Filters(source="KOMPAS"), (None, None, ("KOMPAS",), ())),
    (Filters(topic="markets"), (None, None, (), ("markets",))),
    (Filters(topic="markets", source="DETIK", days=7), (20261130, 20261206, ("DETIK",), ("markets",))),
])
def test_ac1_web_filters_reach_search_level_2_with_semantic_k(filters, expected):
    w = _world()
    enc = FakeEncoder()
    repo = RankRepo(w.points)
    _, qp = _processor(repo, enc, CorpusDB(w.rows))
    ranked, _ = qp.candidates("Apa kata OJK soal kredit perbankan?", filters, TODAY)
    assert repo.searches, "the dense half never searched"
    for level, k, pushed in repo.searches:
        assert level == 2
        assert k == SEMANTIC_K and k != RAG_FILTERED_K, f"k={k}: filters are pushed down, not over-fetched"
        assert _f(pushed) == expected
    reaches_today = expected is None or expected[1] is None or expected[1] >= _ymd(TODAY)
    assert bool(ranked) == reaches_today, "the pushed-down hits reach the ranking"


def _keyword_world():
    w = _world(n=12)
    enc = FakeEncoder()
    q = enc.vector(QUESTION)
    extra = [_row(900, 9900, posted_at=_ymd(TODAY), topic="markets"),
             _row(901, 9901, posted_at=_ymd(TODAY), topic="markets",
                  text_content="Paragraf tanpa vektor tersimpan " + FILLER)]
    repo = RankRepo(w.points, stored={900: _near(q, "kw900", noise=0.2)},
                    leads={5000: _near(q, "lead5000", noise=0.3), 5001: _unit("lead5001")})
    db = CorpusDB(w.rows + extra, l1_texts={5002: "lead dua tanpa vektor"})
    client, qp = _processor(repo, enc, db)
    fts = [{"chunk_id": r.chunk_id, "text_content": r.text_content, "sitemap_id": r.sitemap_id,
            "embedding_id": f"e{r.chunk_id}", "keyword_score": 0.8, "semantic_score": 0.0} for r in extra]
    qp._keyword_query = lambda *questions: KQ
    qp._fts_search = lambda kq, k, filters, today, recent=False: [dict(h) for h in fts]
    qp._coverage = lambda kq, texts: [0.0] * len(texts)
    qp._holds_subject = lambda kq, texts: [True] * len(texts)
    return SimpleNamespace(enc=enc, q=q, repo=repo, db=db, qp=qp, extra=extra)


def test_ac1_keyword_only_hits_are_scored_with_stored_vectors_by_chunk_id():
    w = _keyword_world()
    ranked, _ = w.qp.candidates(QUESTION, Filters(), TODAY)
    assert [(lvl, sorted(ids)) for lvl, ids in w.repo.vector_calls] == [(2, [900, 901])]
    by_sid = {h["sitemap_id"]: h for h in ranked}
    stored = np.asarray(w.repo.stored[900], dtype="float32")
    assert by_sid[9900]["semantic_score"] == pytest.approx(max(0.0, float(np.dot(stored, w.q))), abs=1e-5)
    assert w.extra[1].text_content in w.enc.documents
    assert w.extra[0].text_content not in w.enc.documents, "a stored vector is never re-embedded"


def test_ac1_opening_similarity_reads_lead_vectors_by_sitemap_id():
    w = _keyword_world()
    ranked, _ = w.qp.candidates(QUESTION, Filters(), TODAY)
    floor = [h["sitemap_id"] for h in ranked if passes_floor(h)]
    assert len(floor) >= 2
    assert len(w.repo.lead_calls) == 1
    assert set(w.repo.lead_calls[0]) == set(floor)
    assert "lead dua tanpa vektor" in w.enc.documents, "a sitemap without a stored lead embeds its L1 text"


def test_ac1_a_legacy_datasource_keeps_the_legacy_call_shapes():
    w = _world(n=12)
    ds = MagicMock()
    ds.search_l2.return_value = [
        {"text_content": r.text_content, "semantic_score": 0.8 - 0.01 * i, "sitemap_id": r.sitemap_id,
         "source": r.sources, "posted_at": str(r.posted_at), "title": r.headline, "category": r.category,
         "chunk_level": 2} for i, r in enumerate(w.rows)]
    ds.similarity.side_effect = lambda q, texts, ids=None: [0.5] * len(texts)
    ds.opening_similarity.side_effect = lambda queries, titles, l1_texts, l1_ids=None: [0.0] * len(titles)
    db = CorpusDB(w.rows + [_row(900, 9900, posted_at=_ymd(TODAY), topic="markets")])
    qp = QueryProcessor(ds, db, summarizer=None, usage=None, rewriter=None)
    qp._keyword_query = lambda *questions: KQ
    qp._fts_search = lambda kq, k, filters, today, recent=False: [
        {"chunk_id": 900, "text_content": db.rows[900].text_content, "sitemap_id": 9900, "embedding_id": "e900",
         "keyword_score": 0.8, "semantic_score": 0.0}]
    qp._coverage = lambda kq, texts: [0.0] * len(texts)
    qp.candidates(QUESTION, Filters(topic="markets"), TODAY)
    assert ds.search_l2.call_args_list, "the legacy reader was not searched"
    for c in ds.search_l2.call_args_list:
        assert len(c.args) == 1 and c.kwargs == {"k": RAG_FILTERED_K}, c
    assert ds.similarity.call_count == 1
    c = ds.similarity.call_args
    assert len(c.args) == 3 and c.kwargs == {} and c.args[2] == ["e900"], c
    assert ds.opening_similarity.call_count == 1
    c = ds.opening_similarity.call_args
    assert len(c.args) == 4 and c.kwargs == {}, c
    qp.candidates(QUESTION, Filters(), TODAY)
    assert ds.search_l2.call_args.kwargs == {"k": SEMANTIC_K}


# ── AC2: Recall@10 against the exact arm ─────────────────────────────────────────

SLICES = ("l2_unfiltered", "l2_7d", "l2_topic", "l2_source", "l1_arc")
WEEK = (20261130, 20261206, (), ())
ARC = (_ymd(TODAY - timedelta(days=ARC_LOOKBACK_DAYS)), _ymd(TODAY - timedelta(days=1)), (), ())


def _slice_of(level, filters):
    if level == 1:
        return "l1_arc"
    if filters is None:
        return "l2_unfiltered"
    if filters.topics:
        return "l2_topic"
    if filters.sources:
        return "l2_source"
    return "l2_7d"


def _summary(out, name):
    for line in out.splitlines():
        tokens = line.split()
        if name in tokens and any(t.startswith("mean=") for t in tokens):
            return dict(t.split("=", 1) for t in tokens if "=" in t)
    raise AssertionError(f"no summary line for {name} in:\n{out}")


def test_ac2_recall_at_10_uses_the_exact_list_as_denominator():
    mod = _script()
    exact = list(range(10))
    assert mod.recall_at_10(exact, exact) == 1.0
    assert mod.recall_at_10(exact, exact[:9] + [77]) == pytest.approx(0.9)
    assert mod.recall_at_10(exact, list(reversed(exact))) == 1.0
    assert mod.recall_at_10([1, 2, 3, 4], [1, 2, 3, 9, 10, 11]) == pytest.approx(0.75)
    assert mod.recall_at_10(list(range(15)), list(range(5)) + list(range(100, 110))) == pytest.approx(0.5)
    assert mod.recall_at_10(exact, [50] * 3 + exact) == pytest.approx(0.7)
    assert mod.recall_at_10([], [1, 2]) is None
    assert mod.recall_at_10([], []) is None
    assert tuple(mod.SLICES) == SLICES


def test_ac2_every_query_runs_five_interleaved_slices_with_the_pre_registered_filters():
    mod = _script()
    doc = _queries()
    queries = doc["queries"]
    assert len(queries) == 50 and doc["today"] == TODAY.isoformat()
    w = _world()
    enc = FakeEncoder()
    log = []
    exact = RankRepo(w.points, log=log, name="exact")
    approx = RankRepo(w.points, log=log, name="approx")
    report = mod.run_recall(queries, TODAY, exact, approx, enc.embed_query, w.describe)
    assert len(log) == 50 * 5 * 2
    assert [e[0] for e in log] == ["exact", "approx"] * 250, "the arms alternate on every search"
    for i, q in enumerate(queries):
        calls = log[i * 10:(i + 1) * 10]
        vec = enc.vector(q["query"]).tobytes()
        for a, b in zip(calls[0::2], calls[1::2]):
            assert a[1:] == b[1:], "both arms get the same level, vector, k and filters"
            assert a[2] == vec and a[3] == 10
        slices = [c[1:] for c in calls[0::2]]
        top1 = exact.search(2, enc.vector(q["query"]), 10, None)[0].chunk_id
        topic = q.get("topic") or w.describe(top1)[0]
        assert slices[0][0] == 2 and slices[0][3] is None
        assert slices[1][0] == 2 and slices[1][3] == WEEK
        assert slices[2][0] == 2 and slices[2][3] == (None, None, (), (topic,))
        assert slices[3][0] == 2 and slices[3][3] == (None, None, (w.describe(top1)[1].upper(),), ())
        assert slices[4][0] == 1 and slices[4][3] == ARC
    assert report.passed
    assert all(report.means[s] == 1.0 for s in SLICES)
    assert all(report.skips[s] == 0 for s in SLICES)


def test_ac2_frozen_topic_wins_and_derived_topic_and_source_follow_the_exact_top_hit(capsys):
    mod = _script()
    queries = [{"query": "Bagaimana kinerja IHSG pekan ini?", "topic": "markets", "days": 7},
               {"query": "Apa kata OJK soal kredit perbankan?"},
               {"query": "Siapa Menteri Keuangan sekarang?"},
               {"query": "qwerty asdf zxcv"}]
    describe = {11: (None, "kompas"), 12: (None, "DETIK"), 13: ("politik", "CNBC"), 21: (None, None),
                22: (None, "DETIK")}.get
    enc = FakeEncoder()

    def script(level, text, k, filters):
        if text == "qwerty asdf zxcv":
            return []
        if text == "Siapa Menteri Keuangan sekarang?" and level == 2 and filters is None:
            return [21, 22]
        return [11, 12, 13]

    exact = ScriptedRepo(script, enc, name="exact")
    approx = ScriptedRepo(script, enc, name="approx")
    report = mod.run_recall(queries, TODAY, exact, approx, enc.embed_query, lambda c: describe(c, (None, None)))
    topics = [_f(f)[3] for lvl, k, f in exact.searches if f is not None and f.topics]
    sources = [_f(f)[2] for lvl, k, f in exact.searches if f is not None and f.sources]
    assert topics == [("markets",), ("politik",)]
    assert sources == [("KOMPAS",), ("KOMPAS",)]
    assert report.skips["l2_unfiltered"] == 1, "a query whose exact list is empty scores nothing"
    assert report.skips["l2_topic"] == 2, "no frozen topic and no topic in the exact top 10"
    assert report.skips["l2_source"] == 2, "no exact top hit, or a top hit without a source"
    out = capsys.readouterr().out
    assert _summary(out, "l2_topic")["skipped"] == "2"
    assert _summary(out, "l2_unfiltered")["skipped"] == "1"


def _graded(mod, queries, slow_slice, worse, total=50):
    """Exact lists of 10 per query and slice; the approximate arm misses one of them on `worse`
    of the queries in `slow_slice` (recall 0.9 there, 1.0 elsewhere)."""
    enc = FakeEncoder()
    index = {q["query"]: i for i, q in enumerate(queries)}

    def exact_script(level, text, k, filters):
        return [index[text] * 100 + j for j in range(10)]

    def approx_script(level, text, k, filters):
        ids = exact_script(level, text, k, filters)
        if _slice_of(level, filters) == slow_slice and index[text] < worse:
            ids = ids[:9] + [10 ** 6 + index[text]]
        return ids

    exact = ScriptedRepo(exact_script, enc, name="exact")
    approx = ScriptedRepo(approx_script, enc, name="approx")
    return mod.run_recall(queries, TODAY, exact, approx, enc.embed_query, lambda c: ("markets", "KOMPAS"))


def test_ac2_prints_recall_pass_when_every_slice_mean_is_at_least_0_95(capsys):
    mod = _script()
    queries = _queries()["queries"]
    report = _graded(mod, queries, "l2_7d", worse=10)
    out = capsys.readouterr().out
    assert report.passed and report.means["l2_7d"] == pytest.approx(0.98)
    for s in SLICES:
        fields = _summary(out, s)
        assert fields["skipped"] == "0"
        assert float(fields["mean"]) >= 0.95
    assert "RECALL: PASS" in out and "RECALL: FAIL" not in out
    for q in queries:
        assert q["query"] in out, "each query's recall is printed"


@pytest.mark.parametrize("slow", SLICES)
def test_ac2_prints_recall_fail_when_any_slice_mean_is_0_94(slow, capsys):
    mod = _script()
    report = _graded(mod, _queries()["queries"], slow, worse=30)
    out = capsys.readouterr().out
    assert report.means[slow] == pytest.approx(0.94)
    assert all(report.means[s] == 1.0 for s in SLICES if s != slow)
    assert not report.passed
    assert "RECALL: FAIL" in out and "RECALL: PASS" not in out
    assert float(_summary(out, slow)["mean"]) == pytest.approx(0.94, abs=1e-3)


def test_ac2_a_slice_with_no_scored_query_fails(capsys):
    mod = _script()
    enc = FakeEncoder()
    queries = _queries()["queries"]

    def script(level, text, k, filters):
        return [] if level == 1 else [1, 2, 3]

    report = mod.run_recall(queries, TODAY, ScriptedRepo(script, enc), ScriptedRepo(script, enc),
                            enc.embed_query, lambda c: ("markets", "KOMPAS"))
    out = capsys.readouterr().out
    assert report.means["l1_arc"] is None and report.skips["l1_arc"] == 50
    assert not report.passed and "RECALL: FAIL" in out


def test_ac2_qdrant_search_params_are_a_constructor_hook_inert_by_default():
    from qdrant_client import models

    from newscrawler.domain.repositories.chunk_search_repository import EncoderRecord
    from newscrawler.infrastructure.repositories.chunk_search import qdrant_chunk_search_repository as qmod

    enc = EncoderRecord(model="m", revision="r", runtime="pytorch", precision="fp32")
    client = MagicMock()
    client.query_points.return_value = SimpleNamespace(points=[])
    qmod.QdrantChunkSearchRepository(client, enc).search(2, [0.1] * 4, 10)
    assert client.query_points.call_args.kwargs["search_params"] == qmod.SEARCH_PARAMS
    tuned = models.SearchParams(hnsw_ef=256,
                                quantization=models.QuantizationSearchParams(rescore=True, oversampling=3.0))
    qmod.QdrantChunkSearchRepository(client, enc, search_params=tuned).search(2, [0.1] * 4, 10)
    assert client.query_points.call_args.kwargs["search_params"] == tuned


# ── AC2 / AC5 support: the exact arm (mmap + slim Postgres metadata) ───────────────

def _encoder_json():
    from newscrawler.tools.index_reconciler import build_encoder_record
    rec = build_encoder_record()
    return {"model": rec.model, "revision": rec.revision}


def _write_store(directory, entries):
    """entries: (eid, vector, metadata) in position order -> index.faiss, index.pkl, encoder.json."""
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_core.documents import Document

    os.makedirs(directory)
    index = faiss.IndexFlatL2(DIM)
    index.add(np.stack([v for _, v, _ in entries]).astype("float32"))
    faiss.write_index(index, os.path.join(directory, "index.faiss"))
    docstore = InMemoryDocstore({e: Document(page_content=f"teks {e}", metadata=m) for e, _, m in entries})
    with open(os.path.join(directory, "index.pkl"), "wb") as f:
        pickle.dump((docstore, {i: e for i, (e, _, _) in enumerate(entries)}), f)
    with open(os.path.join(directory, "encoder.json"), "w", encoding="utf-8") as f:
        json.dump(_encoder_json(), f)


def _slim(chunk_id, level, eid, sitemap_id, *, posted_at=20261201, sources="KOMPAS", topic="markets",
          articles_id=1, crawl_status="crawled", fetch_failures=0):
    return SimpleNamespace(chunk_id=chunk_id, chunk_level=level, embedding_id=eid, sitemap_id=sitemap_id,
                           posted_at=posted_at, sources=sources, topic=topic, articles_id=articles_id,
                           crawl_status=crawl_status, fetch_failures=fetch_failures)


class PagingDB:
    """Pages slim chunk rows by (chunk_level, chunk_id > last_id, LIMIT); paragraph text is never read."""

    def __init__(self, rows):
        self.rows = rows
        self.sql = []

    def get_session(self):
        return _session(self._execute)

    def _execute(self, q, p):
        self.sql.append((q, p))
        assert q.upper().startswith("SELECT"), q
        assert "text_content" not in q, f"the exact arm must not read paragraph text: {q}"
        assert "chunk_index_queue" not in q
        assert "FROM chunks" in q, q
        sel = sorted((r for r in self.rows if r.chunk_level == p["level"] and r.chunk_id > p["last_id"]),
                     key=lambda r: r.chunk_id)
        return _Result(sel[: p["limit"]])


@pytest.fixture
def stores(tmp_path, monkeypatch):
    mod = _script()
    l2 = [(f"f{i}", _unit(f"vec-f{i}"), {"sitemap_id": 900 + i, "posted_at": "20261201", "source": "X"})
          for i in range(6)]
    l1 = [(f"e{i}", _unit(f"vec-e{i}"), {"sitemap_id": 10 * (i + 1), "posted_at": "20261201"}) for i in range(3)]
    _write_store(str(tmp_path / "NEWS_L1"), l1)
    _write_store(str(tmp_path / "NEWS_L2"), l2)
    monkeypatch.setattr(mod, "FAISS_DIRS", {1: str(tmp_path / "NEWS_L1"), 2: str(tmp_path / "NEWS_L2")})
    rows = [
        _slim(101, 1, "e0", 10), _slim(102, 1, "e1", 20), _slim(103, 1, None, 30),
        _slim(201, 2, "f0", 900, sources="KOMPAS", topic="markets", posted_at=20261201),
        _slim(202, 2, "f1", 901, sources="DETIK", topic="politik", posted_at=20261205),
        _slim(203, 2, "f2", 902, articles_id=None, topic=None, crawl_status="rejected_filter"),
        _slim(204, 2, "f3", 903, sources="CNBC", topic="markets", posted_at=20261120),
        _slim(206, 2, None, 906),
    ]
    return SimpleNamespace(mod=mod, l1=l1, l2=l2, db=PagingDB(rows))


def test_exact_arm_reads_index_pkl_positions_in_a_child_process(stores, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("index.pkl was unpickled in the shadow process itself")
    monkeypatch.setattr(pickle, "load", boom)
    got = stores.mod.read_positions(stores.mod.FAISS_DIRS[2])
    assert list(got) == [e for e, _, _ in stores.l2]


def test_exact_arm_is_mmap_ifc_with_slim_postgres_metadata_and_exact_search(stores, monkeypatch):
    real = faiss.read_index
    flags = []

    def spy(path, *args):
        flags.append(args)
        return real(path, *args)
    monkeypatch.setattr(faiss, "read_index", spy)
    arm = stores.mod.open_exact_arm(stores.db, lambda: None)
    assert flags and all(a == (faiss.IO_FLAG_MMAP_IFC | faiss.IO_FLAG_READ_ONLY,) for a in flags), flags
    repo = arm.repo
    assert repo.count(2) == 6 and repo.count(1) == 3
    query = stores.l2[0][1]
    hits = repo.search(2, query, 10)
    assert sorted(h.chunk_id for h in hits) == [201, 202, 204], "terminal and orphan positions are not served"
    vecs = np.stack([v for _, v, _ in stores.l2])
    want = sorted([201, 202, 204], key=lambda c: -float(np.dot(vecs[{201: 0, 202: 1, 204: 3}[c]], query)))
    assert [h.chunk_id for h in hits] == want
    assert hits[0].score == pytest.approx(1.0, abs=1e-5)
    assert [h.sitemap_id for h in hits if h.chunk_id == 202] == [901]
    assert [h.chunk_id for h in repo.search(2, query, 10, SearchFilters(topics=["politik"]))] == [202]
    assert [h.chunk_id for h in repo.search(2, query, 10, SearchFilters(sources=["CNBC"]))] == [204]
    assert sorted(h.chunk_id for h in repo.search(2, query, 10, SearchFilters(posted_from=20261201,
                                                                              posted_to=20261206))) == [201, 202]
    assert arm.describe(202) == ("politik", "DETIK")
    assert arm.describe(201) == ("markets", "KOMPAS")
    assert arm.describe(999) == (None, None)
    assert set(repo.vectors(2, [201, 206])) == {201}
    assert np.allclose(repo.vectors(2, [201])[201], stores.l2[0][1], atol=1e-6)
    leads = repo.lead_vectors([10, 20, 30])
    assert set(leads) == {10, 20}
    assert np.allclose(leads[20], stores.l1[1][1], atol=1e-6)
    assert stores.db.sql and all(":last_id" in q and ":level" in q for q, _ in stores.db.sql)
    arm.close()


def test_faiss_ntotal_is_read_through_mmap_ifc(stores, monkeypatch):
    real = faiss.read_index
    flags = []

    def spy(path, *args):
        flags.append(args)
        return real(path, *args)
    monkeypatch.setattr(faiss, "read_index", spy)
    assert stores.mod._faiss_ntotal(2) == 6
    assert stores.mod._faiss_ntotal(1) == 3
    assert flags == [(faiss.IO_FLAG_MMAP_IFC | faiss.IO_FLAG_READ_ONLY,)] * 2


# ── AC3: top-5 card parity through QueryProcessor.candidates() ─────────────────────

def test_ac3_top5_overlap_and_displaced_cards():
    mod = _script()
    a = [1, 2, 3, 4, 5]
    assert (mod.top5_overlap(a, a), mod.displaced_count(a, a)) == (1.0, 0)
    assert (mod.top5_overlap(a, [5, 4, 3, 2, 1]), mod.displaced_count(a, [5, 4, 3, 2, 1])) == (1.0, 0)
    assert mod.top5_overlap(a, [1, 2, 3, 4, 9]) == pytest.approx(0.8)
    assert mod.displaced_count(a, [1, 2, 3, 4, 9]) == 1
    assert mod.top5_overlap(a, [1, 2, 3, 8, 9]) == pytest.approx(0.6)
    assert mod.displaced_count(a, [1, 2, 3, 8, 9]) == 2
    assert (mod.top5_overlap([], []), mod.displaced_count([], [])) == (1.0, 0)
    assert mod.top5_overlap([1, 2, 3], [1, 2, 3, 4, 5]) == pytest.approx(0.6)
    assert mod.displaced_count([1, 2, 3], [1, 2, 3, 4, 5]) == 2
    assert mod.top5_overlap([1, 2, 3, 4, 5], []) == 0.0
    assert mod.displaced_count([1, 2, 3, 4, 5], []) == 5
    assert mod.top5_overlap([1, 2, 3, 4, 5, 6, 7], [1, 2, 3, 4, 5, 8, 9]) == 1.0


def test_ac3_the_turn_set_is_50_unfiltered_8_frozen_filtered_and_16_replay_turns():
    mod = _script()
    doc = _queries()
    questions = mod.load_replay_questions()
    assert len(questions) == 14
    turns, note = mod.build_turns(doc["queries"], questions)
    assert len(turns) == 74
    kinds = [t.kind for t in turns]
    assert kinds.count("unfiltered") == 50 and kinds.count("filtered") == 8 and kinds.count("replay") == 16
    unfiltered = [t for t in turns if t.kind == "unfiltered"]
    assert [t.question for t in unfiltered] == [q["query"] for q in doc["queries"]]
    assert all(t.filters == Filters() and not t.history for t in unfiltered)
    framed = [q for q in doc["queries"] if q.get("topic") or q.get("days")]
    filtered = [t for t in turns if t.kind == "filtered"]
    assert [(t.question, t.filters) for t in filtered] == [
        (q["query"], Filters(topic=q.get("topic"), days=q.get("days"))) for q in framed]
    replay = [t for t in turns if t.kind == "replay"]
    followups = [t for t in replay if t.history]
    assert len(followups) == 2
    for q in questions:
        f = Filters(topic=q.get("topic"), days=int(q["rentang"]) if q.get("rentang") else None)
        assert any(t.question == q["query"] and t.filters == f and not t.history for t in replay)
        if q.get("followup"):
            assert any(t.question == q["followup"] and list(t.history) == [{"question": q["query"]}]
                       and t.filters == f for t in followups)
    assert "42" in note


def _parity_world(miss=0, poisoned=()):
    w = _world()
    enc = FakeEncoder()
    db = CorpusDB(w.rows)
    exact = RankRepo(w.points, name="exact")
    approx = RankRepo(w.points, drop=_poison(enc, poisoned, miss) if poisoned else None, name="approx")
    _, exact_qp = _processor(exact, enc, db)
    _, approx_qp = _processor(approx, enc, db)
    return SimpleNamespace(w=w, enc=enc, db=db, exact=exact, approx=approx, exact_qp=exact_qp, approx_qp=approx_qp)


def _turns(mod):
    return mod.build_turns(_queries()["queries"], mod.load_replay_questions())[0]


def test_ac3_identical_arms_print_every_turn_and_parity_pass_with_a_fixed_today(capsys, monkeypatch):
    mod = _script()
    pw = _parity_world()
    seen = []
    real = QueryProcessor.candidates

    def spy(self, question, filters, today, history=()):
        seen.append((today, self.rewriter))
        return real(self, question, filters, today, history)
    monkeypatch.setattr(QueryProcessor, "candidates", spy)
    turns = _turns(mod)
    report = mod.run_parity(turns, TODAY, pw.exact_qp, pw.approx_qp)
    out = capsys.readouterr().out
    assert len(seen) == 2 * 74 and all(s == (TODAY, None) for s in seen)
    assert len(report.rows) == 74
    assert sum(1 for r in report.rows if len(r.exact_ids) == 5) >= 60, "the synthetic world gives real cards"
    assert report.mean == 1.0 and report.max_displaced == 0 and report.passed
    lines = [ln for ln in out.splitlines()
             if {t.split("=", 1)[0] for t in ln.split() if "=" in t} >= {"overlap", "displaced"}]
    assert len(lines) == 74
    for t in turns:
        assert t.question in out
    assert "PARITY: PASS" in out and "PARITY: FAIL" not in out


def test_ac3_one_turn_displacing_two_cards_fails_even_when_the_mean_holds(capsys):
    mod = _script()
    pw = _parity_world(miss=2, poisoned=("Apa itu Danantara",))
    report = mod.run_parity(_turns(mod), TODAY, pw.exact_qp, pw.approx_qp)
    out = capsys.readouterr().out
    assert report.mean >= 0.95
    assert report.max_displaced == 2
    assert not report.passed
    bad = [r for r in report.rows if r.displaced == 2]
    assert bad and all("Apa itu Danantara" in r.turn.question for r in bad)
    line = next(ln for ln in out.splitlines() if "Apa itu Danantara" in ln and "displaced=2" in ln)
    for sid in set(bad[0].exact_ids) ^ set(bad[0].approx_ids):
        assert str(sid) in line, "a displaced turn prints the card ids"
    assert "PARITY: FAIL" in out and "PARITY: PASS" not in out


def test_ac3_one_displaced_card_on_a_turn_still_passes(capsys):
    mod = _script()
    pw = _parity_world(miss=1, poisoned=("Apa itu Danantara",))
    report = mod.run_parity(_turns(mod), TODAY, pw.exact_qp, pw.approx_qp)
    out = capsys.readouterr().out
    assert report.max_displaced == 1 and report.mean >= 0.95 and report.passed
    assert "PARITY: PASS" in out


class StubProcessor:
    """candidates() of six floor-passing articles; the turns in `moved` lose their 5th card."""

    def __init__(self, moved=()):
        self.moved = set(moved)

    def candidates(self, question, filters, today, history=()):
        ids = [1, 2, 3, 4, 6, 7] if (question, filters, tuple(t["question"] for t in history)) in self.moved             else [1, 2, 3, 4, 5, 6]
        return [{"sitemap_id": i, "semantic_score": 0.9 - 0.01 * i} for i in ids], {}


def test_ac3_a_mean_below_0_95_fails_even_with_one_displaced_card_per_turn(capsys):
    mod = _script()
    turns = _turns(mod)
    moved = {(t.question, t.filters, tuple(h["question"] for h in t.history)) for t in turns[:20]}
    report = mod.run_parity(turns, TODAY, StubProcessor(), StubProcessor(moved))
    out = capsys.readouterr().out
    assert report.max_displaced == 1
    assert report.mean < 0.95
    assert not report.passed and "PARITY: FAIL" in out
    report = mod.run_parity(turns, TODAY, StubProcessor(), StubProcessor(set(list(moved)[:3])))
    assert report.max_displaced == 1 and report.mean >= 0.95 and report.passed


# ── AC4: refusals before any search, and the mid-run window ─────────────────────────

def _hold_foreign_lock():
    import psutil
    mine = {os.getpid(), os.getppid()}
    pid = next(p.info["pid"] for p in psutil.process_iter(["pid"]) if p.info["pid"] not in mine and p.info["pid"] > 4)
    with open(run_lock.LOCK_PATH, "w", encoding="utf-8") as f:
        json.dump({"pid": pid, "create_time": psutil.Process(pid).create_time(),
                   "started_at": "2026-12-09T00:00:00+00:00", "purpose": "scheduled crawl"}, f)


class FakeQdrant:
    def __init__(self, counts):
        self.counts = counts

    def count(self, level):
        return self.counts[level]

    def health(self):
        return "ok"


def _guard(mod, monkeypatch, *, queue=0, qdrant=None, faiss_counts=None, arms=None):
    seen = SimpleNamespace(params=[], built=0)
    qdrant = qdrant or {1: 20, 2: 80}
    faiss_counts = faiss_counts or dict(qdrant)

    def boom(what):
        def _f(*a, **k):
            raise AssertionError(f"{what} before the pre-flight guards passed")
        return _f

    def repo(params):
        seen.params.append(params)
        return FakeQdrant(qdrant)

    def build(*a, **k):
        seen.built += 1
        return arms() if arms else boom("built the arms (FAISS mmap, MiniLM)")()

    monkeypatch.setattr(mod, "_sql_client", lambda: CorpusDB([]))
    monkeypatch.setattr(mod, "_queue_count", lambda sql: queue)
    monkeypatch.setattr(mod, "_qdrant_repository", repo)
    monkeypatch.setattr(mod, "_faiss_ntotal", lambda level: faiss_counts[level])
    monkeypatch.setattr(mod, "_load_encoder", boom("loaded the encoder"))
    monkeypatch.setattr(mod, "build_arms", build)
    return seen


def _main(mod, capsys, argv=(), now=OUTSIDE, now_fn=None):
    rc = mod.main(list(argv), now_fn=now_fn or (lambda: now))
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def test_ac4_a_live_scheduled_crawl_lock_refuses_with_exit_2(monkeypatch, capsys):
    mod = _script()
    seen = _guard(mod, monkeypatch)
    _hold_foreign_lock()
    rc, out = _main(mod, capsys)
    assert rc == 2
    assert ".scheduled_crawl.lock" in out
    assert seen.built == 0


def test_ac4_a_stale_lock_does_not_refuse(monkeypatch, capsys):
    mod = _script()
    seen = _guard(mod, monkeypatch)
    with open(run_lock.LOCK_PATH, "w", encoding="utf-8") as f:
        json.dump({"pid": 999999991, "create_time": 1.0, "started_at": "2026-12-09T00:00:00+00:00"}, f)
    with pytest.raises(AssertionError, match="built the arms"):
        mod.main([], now_fn=lambda: OUTSIDE)
    assert seen.built == 1


@pytest.mark.parametrize("now,name", [(IN_MORNING, "07:00 crawl window"), (IN_EVENING, "19:00 crawl window")])
def test_ac4_inside_a_crawl_window_refuses_with_exit_2(now, name, monkeypatch, capsys):
    mod = _script()
    seen = _guard(mod, monkeypatch)
    rc, out = _main(mod, capsys, now=now)
    assert rc == 2
    assert name in out
    assert seen.built == 0


def test_ac4_crawl_windows_are_half_open_in_wib_and_shared_with_the_backfill():
    windows = _load(WINDOWS_MOD)
    cases = [((6, 49, 59), None), ((6, 50, 0), "07:00"), ((10, 29, 59), "07:00"), ((10, 30, 0), None),
             ((18, 49, 59), None), ((18, 50, 0), "19:00"), ((21, 59, 59), "19:00"), ((22, 0, 0), None),
             ((12, 0, 0), None)]
    for (h, m, s), want in cases:
        got = windows.crawl_window(datetime(2026, 12, 9, h, m, s, tzinfo=windows.WIB))
        assert (got is None) if want is None else (got is not None and got.startswith(want)), (h, m, s, got)
        assert windows.crawl_window(datetime(2026, 12, 9, h, m, s)) == got, "a naive time is read as WIB"
        utc = datetime(2026, 12, 9, h, m, s, tzinfo=windows.WIB).astimezone(timezone.utc)
        assert windows.crawl_window(utc) == got, "an aware time is converted to WIB"
    spec = importlib.util.spec_from_file_location("backfill_qdrant_sys302", os.path.join(REPO, "scripts",
                                                                                          "backfill_qdrant.py"))
    backfill = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(backfill)
    assert backfill.crawl_window is windows.crawl_window
    assert backfill.CRAWL_WINDOWS is windows.CRAWL_WINDOWS and backfill.WIB is windows.WIB
    assert _script().crawl_window is windows.crawl_window


def test_ac4_a_non_empty_chunk_index_queue_refuses_with_exit_2(monkeypatch, capsys):
    mod = _script()
    seen = _guard(mod, monkeypatch, queue=3)
    rc, out = _main(mod, capsys)
    assert rc == 2
    assert "chunk_index_queue" in out
    assert seen.built == 0


@pytest.mark.parametrize("level", [1, 2])
def test_ac4_qdrant_count_differing_from_faiss_ntotal_refuses_with_exit_2(level, monkeypatch, capsys):
    mod = _script()
    faiss_counts = {1: 20, 2: 80}
    faiss_counts[level] += 1
    seen = _guard(mod, monkeypatch, qdrant={1: 20, 2: 80}, faiss_counts=faiss_counts)
    rc, out = _main(mod, capsys)
    assert rc == 2
    assert "ntotal" in out and f"level={level}" in out
    assert seen.built == 0


def _arms(mod, pw, closed):
    w = pw.w
    client = _client_cls()(pw.exact, pw.enc.embed_query, pw.enc.embed_documents, pw.db)
    return mod.Arms(exact=pw.exact, approx=pw.approx, encode=client.query_vector, describe=w.describe,
                    exact_qp=pw.exact_qp, approx_qp=pw.approx_qp, close=lambda: closed.append(True))


def test_ac4_a_window_opening_mid_run_stops_with_exit_3_and_releases_the_arms(monkeypatch, capsys):
    mod = _script()
    pw = _parity_world()
    closed = []
    state = SimpleNamespace(calls=0, opened=False, late=0)

    def now_fn():
        state.calls += 1
        if state.calls > 4:
            state.opened = True
            return IN_EVENING
        return OUTSIDE

    for repo in (pw.exact, pw.approx):
        real = repo.search

        def search(level, vector, k, filters=None, _real=real):
            state.late += state.opened
            return _real(level, vector, k, filters)
        repo.search = search
    _guard(mod, monkeypatch, arms=lambda: _arms(mod, pw, closed))
    rc, out = _main(mod, capsys, now_fn=now_fn)
    assert rc == 3
    assert "19:00 crawl window" in out
    assert state.opened and state.late == 0, "no search after the window opened"
    assert closed == [True], "the FAISS handles are released"
    assert "RECALL: PASS" not in out and "PARITY:" not in out


def test_a_full_run_prints_both_verdicts_corpus_counts_and_memory_and_exits_0(monkeypatch, capsys):
    mod = _script()
    pw = _parity_world()
    closed = []
    seen = _guard(mod, monkeypatch, arms=lambda: _arms(mod, pw, closed))
    rc, out = _main(mod, capsys)
    assert "RECALL: PASS" in out and "PARITY: PASS" in out
    assert rc == 0
    assert seen.params == [None]
    assert "search_params" in out
    for label in ("start", "end"):
        line = next(ln for ln in out.splitlines() if "corpus" in ln and label in ln)
        for key in ("chunk_index_queue=0", "qdrant_l1=20", "qdrant_l2=80", "faiss_l1=20", "faiss_l2=80"):
            assert key in line, (key, line)
    assert "rss" in out.lower()
    assert "42" in out
    assert closed == [True]


def test_a_failing_gate_exits_1_and_tuning_flags_reach_the_qdrant_adapter(monkeypatch, capsys):
    mod = _script()
    pw = _parity_world(miss=2, poisoned=("Apa itu Danantara",))
    closed = []
    seen = _guard(mod, monkeypatch, arms=lambda: _arms(mod, pw, closed))
    rc, out = _main(mod, capsys, argv=["--hnsw-ef", "256", "--oversampling", "3.0"])
    assert "PARITY: FAIL" in out
    assert rc == 1
    params = seen.params[0]
    assert params.hnsw_ef == 256
    assert params.quantization.rescore is True and params.quantization.oversampling == 3.0
    assert "hnsw_ef=256" in out and "oversampling=3.0" in out


# ── Static guards ───────────────────────────────────────────────────────────────────

def _test_module(name):
    sys.path.insert(0, os.path.join(REPO, "tests", "unit"))
    try:
        return importlib.import_module(name)
    finally:
        sys.path.pop(0)


def test_the_script_and_client_pass_the_writer_guards_and_dotenv_order():
    _script()
    src = open(SCRIPT, encoding="utf-8").read()
    client_src = open(os.path.join(REPO, *CLIENT_REL.split("/")), encoding="utf-8").read()
    markers = _test_module("test_run_lock").FAISS_WRITER_MARKERS
    assert [m for m in markers if m in src] == [], "the shadow script is read-only: no FAISS writer marker"
    guard = _test_module("test_vector_writer_guard")
    assert guard.violations(SCRIPT_REL, src) == []
    assert guard.violations(CLIENT_REL, client_src) == []
    for banned in (".load_local(", ".upsert(", ".delete(", ".set_payload(", "RunLock(", "IO_FLAG_MMAP)"):
        assert banned not in src, f"{SCRIPT_REL} contains {banned!r}"
        assert banned not in client_src, f"{CLIENT_REL} contains {banned!r}"
    from pathlib import Path

    from newscrawler.tools import repo_rules
    assert [v for v in repo_rules.dotenv_violations(Path(REPO)) if v[0] == SCRIPT_REL] == []
    assert [v for v in repo_rules.load_local_violations(Path(REPO)) if SCRIPT_REL in v[1] or CLIENT_REL in v[1]] == []
