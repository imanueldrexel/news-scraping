"""SYS-304 (#638, Interrogate F3): direct unit tests of `PortDenseClient`, with no FAISS in sight.

SYS-304 deleted `test_sys302_acceptance.py` whole, and with it the six AC1 cases that never needed FAISS
(they ran on a pure in-memory rank repository and corpus). They are restored here, ported unchanged in
what they assert, plus the cases the old file never had (the clamp in `similarity`, the id truncations,
the no-vector score, `source=None`, the request's failure flag). Nothing here touches Postgres, Qdrant or disk.
"""
import zlib
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from newscrawler.core.constants import RAG_FILTERED_K
from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkHit,
    ChunkPoint,
    ChunkSearchRepository,
    ChunkSearchUnavailable,
    ScrollPage,
)
from newscrawler.infrastructure.repositories.chunk_search.port_dense_client import PortDenseClient
from newscrawler.web.filters import Filters
from newscrawler.web.query_processor import SEMANTIC_K, QueryProcessor, passes_floor

TODAY = date(2026, 12, 6)
HIT_KEYS = {"text_content", "semantic_score", "sitemap_id", "source", "posted_at", "title", "category", "chunk_level"}
DIM = 128
FILLER = ("menurut laporan yang diterbitkan pada pekan ini para pelaku pasar menilai kebijakan "
          "pemerintah akan berdampak luas terhadap perekonomian nasional dan daerah")


def _client_cls():
    return PortDenseClient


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


KQ = SimpleNamespace(names=[], subject=[], words=[], anchors=[], need=0, weights={})


QUESTION = "Bagaimana kinerja saham perbankan nasional?"


# ── search_l2: shape, clamp, order, skipped rows, one round trip ────────────────

def test_search_l2_scores_are_clamped_order_is_the_stores_and_missing_rows_are_skipped():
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
    assert [h["sitemap_id"] for h in hits] == [50, 30, 40]          # the store's order; chunk 99 has no row
    assert [h["semantic_score"] for h in hits] == pytest.approx([0.7, 0.0, 0.61])   # -0.2 clamps to 0
    assert [h["posted_at"] for h in hits] == ["20261201", "20261130", ""]           # None -> ""
    assert [h["chunk_id"] for h in hits] == [5, 3, 4]
    assert all(set(h) == HIT_KEYS | {"chunk_id"} and h["chunk_level"] == 2 for h in hits)
    assert len(db.dense_fetches()) == 1                              # one Postgres round trip


def test_search_l2_a_missing_article_field_reads_as_an_empty_string():
    enc = FakeEncoder()

    class One(RankRepo):
        def search(self, level, vector, k, filters=None):
            return [ChunkHit(7, 70, 20261201, 0.5)]

    db = CorpusDB([_row(7, 70, sources=None, category=None)])
    db.rows[7].headline = None
    client = _client_cls()(One({}), enc.embed_query, enc.embed_documents, db)
    (hit,) = client.search_l2(QUESTION, k=1)
    assert hit["source"] == "" and hit["title"] == "" and hit["category"] == ""


def test_search_l2_no_hits_asks_postgres_for_nothing():
    enc = FakeEncoder()
    db = CorpusDB([])
    client = _client_cls()(RankRepo({}), enc.embed_query, enc.embed_documents, db)
    assert client.search_l2(QUESTION, k=5) == []
    assert db.dense_fetches() == []


def test_an_unavailable_store_or_database_gives_no_hits():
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


def test_a_failed_search_marks_its_request_unavailable_but_a_good_one_does_not():
    enc = FakeEncoder()

    class Down(RankRepo):
        def search(self, level, vector, k, filters=None):
            raise ChunkSearchUnavailable("down")

    w = _world(n=5)
    down = _client_cls()(Down({}), enc.embed_query, enc.embed_documents, CorpusDB([]))
    with down.request_scope() as request:
        assert down.search_l2(QUESTION, k=3) == []
    assert request.status == "unavailable" and request.reason == "search_failed"
    ok = _client_cls()(RankRepo(w.points), enc.embed_query, enc.embed_documents, CorpusDB(w.rows))
    with ok.request_scope() as request:
        assert ok.search_l2(QUESTION, k=3)
    assert request.status == "ok" and request.reason is None


def test_stored_vectors_unavailable_marks_the_request_and_embeds_instead():
    enc = FakeEncoder()

    class NoVectors(RankRepo):
        def vectors(self, level, chunk_ids):
            raise ChunkSearchUnavailable("down")

    client = _client_cls()(NoVectors({}), enc.embed_query, enc.embed_documents, CorpusDB([]))
    with client.request_scope() as request:
        scores = client.similarity(QUESTION, ["satu"], chunk_ids=[1])
    assert request.reason == "search_failed" and enc.documents == ["satu"]
    assert len(scores) == 1


# ── the query cache ──────────────────────────────────────────────────────────────

def test_query_vectors_are_encoded_once_per_text_with_a_shared_cache():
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


def test_without_a_cache_each_call_encodes_but_a_request_encodes_once():
    enc = FakeEncoder()
    w = _world(n=4)
    client = _client_cls()(RankRepo(w.points), enc.embed_query, enc.embed_documents, CorpusDB(w.rows))
    client.query_vector(QUESTION)
    client.query_vector(QUESTION)
    assert enc.query_calls.count(QUESTION) == 2
    with client.request_scope():
        client.query_vector("lain")
        client.query_vector("lain")
    assert enc.query_calls.count("lain") == 1


# ── the filter matrix ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("filters,expected", [
    (Filters(), None),
    (Filters(days=7), (20261130, 20261206, (), ())),
    (Filters(days=30), (20261107, 20261206, (), ())),
    (Filters(date_from=date(2026, 11, 1), date_to=date(2026, 11, 15)), (20261101, 20261115, (), ())),
    (Filters(source="KOMPAS"), (None, None, ("KOMPAS",), ())),
    (Filters(topic="markets"), (None, None, (), ("markets",))),
    (Filters(topic="markets", source="DETIK", days=7), (20261130, 20261206, ("DETIK",), ("markets",))),
])
def test_web_filters_reach_search_level_2_with_semantic_k(filters, expected):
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


# ── similarity ───────────────────────────────────────────────────────────────────

def _fixed_client(fixed, stored=None, leads=None, db=None):
    enc = FakeEncoder(dim=3, fixed=fixed)
    repo = RankRepo({}, stored=stored, leads=leads)
    return enc, repo, _client_cls()(repo, enc.embed_query, enc.embed_documents, db or CorpusDB([]))


def test_similarity_scores_stored_vectors_by_chunk_id_clamps_and_embeds_only_the_rest():
    enc, repo, client = _fixed_client(
        {"Q": [1, 0, 0], "c": [0.3, 0, 0]}, stored={1: [0.6, 0.8, 0], 2: [-1, 0, 0]})
    scores = client.similarity("Q", ["a", "b", "c"], chunk_ids=[1, 2, None])
    assert scores == pytest.approx([0.6, 0.0, 0.3])          # chunk 2's -1.0 clamps to 0
    assert repo.vector_calls == [(2, [1, 2])]                # one read, the ids that exist
    assert enc.documents == ["c"], "a stored vector is never re-embedded"


def test_similarity_never_reads_more_ids_than_there_are_texts():
    enc, repo, client = _fixed_client({"Q": [1, 0, 0]}, stored={1: [1, 0, 0], 2: [1, 0, 0], 77: [1, 0, 0]})
    client.similarity("Q", ["a", "b"], chunk_ids=[1, 2, 77, 88])
    assert repo.vector_calls == [(2, [1, 2])]


def test_similarity_without_ids_embeds_every_text_and_without_texts_returns_nothing():
    enc, repo, client = _fixed_client({"Q": [1, 0, 0], "a": [0.5, 0, 0], "b": [0, 1, 0]})
    assert client.similarity("Q", ["a", "b"]) == pytest.approx([0.5, 0.0])
    assert repo.vector_calls == []
    enc.query_calls.clear()
    assert client.similarity("Q", []) == []
    assert enc.query_calls == [], "no texts: the query is not even encoded"


# ── opening_similarity ───────────────────────────────────────────────────────────

def test_opening_similarity_is_the_best_dot_of_lead_or_title_against_any_query_and_never_negative():
    enc, repo, client = _fixed_client(
        {"q1": [1, 0, 0], "q2": [0, 1, 0], "t1": [0, 0, 1], "t2": [0.5, 0, 0.866], "l1b": [-1, 0, 0],
         "l1c": [-0.6, -0.8, 0]},
        leads={10: [0.6, 0.8, 0]})
    scores = client.opening_similarity(
        ("q1", "q2"), ["t1", "t2", "", ""], ["lead a", "l1b", "", "l1c"], sitemap_ids=[10, 11, 12, 13])
    # 0: lead (0.6, 0.8, 0) . q2 = 0.8 beats its title (orthogonal); 1: title t2 . q1 = 0.5 beats l1b's -1;
    # 2: nothing to embed -> 0.0; 3: only a lead pointing away from both queries (-0.6, -0.8) -> clamped to 0.0
    assert scores == pytest.approx([0.8, 0.5, 0.0, 0.0])
    assert "lead a" not in enc.documents, "a stored lead is not re-embedded"
    assert "l1b" in enc.documents, "a sitemap without a stored lead embeds its L1 text"


def test_opening_similarity_reads_lead_vectors_by_sitemap_id_for_the_first_n_only():
    enc, repo, client = _fixed_client({"q": [1, 0, 0], "t": [0.2, 0, 0]}, leads={10: [0.4, 0, 0]})
    scores = client.opening_similarity(("q",), ["t", "t"], ["", ""], sitemap_ids=[10, 11, 12, 13])
    assert repo.lead_calls == [[10, 11]]
    assert scores == pytest.approx([0.4, 0.2])


def test_opening_similarity_edges():
    enc, repo, client = _fixed_client({"q": [1, 0, 0]})
    assert client.opening_similarity(("q",), [], []) == []
    assert client.opening_similarity((), ["t1", "t2", "t3"], ["a", "b", "c"]) == [0.0, 0.0, 0.0]
    assert enc.query_calls == [] and enc.doc_calls == []


# ── the QueryProcessor seam: keyword-only hits and openings ─────────────────────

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


def test_keyword_only_hits_are_scored_with_stored_vectors_by_chunk_id():
    w = _keyword_world()
    ranked, _ = w.qp.candidates(QUESTION, Filters(), TODAY)
    assert [(lvl, sorted(ids)) for lvl, ids in w.repo.vector_calls] == [(2, [900, 901])]
    by_sid = {h["sitemap_id"]: h for h in ranked}
    stored = np.asarray(w.repo.stored[900], dtype="float32")
    assert by_sid[9900]["semantic_score"] == pytest.approx(max(0.0, float(np.dot(stored, w.q))), abs=1e-5)
    assert w.extra[1].text_content in w.enc.documents
    assert w.extra[0].text_content not in w.enc.documents, "a stored vector is never re-embedded"


def test_opening_similarity_through_the_processor_reads_lead_vectors_by_sitemap_id():
    w = _keyword_world()
    ranked, _ = w.qp.candidates(QUESTION, Filters(), TODAY)
    floor = [h["sitemap_id"] for h in ranked if passes_floor(h)]
    assert len(floor) >= 2
    assert len(w.repo.lead_calls) == 1
    assert set(w.repo.lead_calls[0]) == set(floor)
    assert "lead dua tanpa vektor" in w.enc.documents, "a sitemap without a stored lead embeds its L1 text"
