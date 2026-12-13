"""SYS-303 (#637) acceptance tests -- ADR-040 P2-b, the read cutover: the web search and the
newsletter's L1 search read Qdrant through the port, a dense outage shows as FTS-only, and
scripts/measure_rag_footprint.py gates the live numbers (AC3/AC4; only its logic is tested here).

Frozen at the red commit; never edited afterwards. Offline: no database, no Qdrant, no embedding
model, no FAISS search.
"""
import ast
import importlib
import importlib.util
import logging
import os
import re
import threading
import time
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.core.constants import (
    ARC_FETCH_K,
    ARC_LOOKBACK_DAYS,
    EMBEDDING_MODEL_HF,
    VECTOR_DB_NAME_L1,
)
from newscrawler.core.thread_finder import find_thread, ymd
from newscrawler.core.utils.hf_cache import resolve_model
from newscrawler.domain.repositories.chunk_search_repository import (
    HEALTH_ENCODER_MISMATCH,
    HEALTH_OK,
    HEALTH_UNAVAILABLE,
    ChunkHit,
    ChunkSearchRepository,
    ChunkSearchUnavailable,
    ScrollPage,
    SearchFilters,
)
from newscrawler.web import query_processor as qp_mod
from newscrawler.web.filters import Filters
from newscrawler.web.query_processor import KEYWORD, SEMANTIC_K, QueryProcessor

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DENSE_MOD = "newscrawler.infrastructure.repositories.chunk_search.dense_backend"
CLIENT_MOD = "newscrawler.infrastructure.repositories.chunk_search.port_dense_client"
SCRIPT_REL = "scripts/measure_rag_footprint.py"
SCRIPT = os.path.join(REPO, *SCRIPT_REL.split("/"))
QUESTION = "Bagaimana kredit perbankan nasional?"
PARA = ("Penyaluran kredit perbankan nasional tumbuh pada bulan ini menurut laporan otoritas yang diterbitkan "
        "di Jakarta kepada para pelaku pasar dan pemerintah daerah")
DAY = date(2026, 12, 6)
GIB = 1024 ** 3
VEC = [1.0, 0.0, 0.0]


@pytest.fixture(autouse=True)
def _qdrant_nowhere(monkeypatch):
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:1")


def _load(modname):
    try:
        found = importlib.util.find_spec(modname) is not None
    except ModuleNotFoundError:
        found = False
    assert found, f"{modname} does not exist"
    return importlib.import_module(modname)


class FakeRepo(ChunkSearchRepository):
    """Scripted hits per level; records every read; `fail` names the methods that raise."""

    def __init__(self, l1=(), l2=None, state=HEALTH_OK, fail=()):
        today = ymd(date.today())
        self.hits = {1: list(l1), 2: [ChunkHit(c, c, today, 0.9 - 0.01 * i) for i, c in enumerate((11, 12, 13))]
                     if l2 is None else list(l2)}
        self.state = state
        self.fail = set(fail)
        self.counts = {1: 356, 2: 2550}
        self.calls = []

    def _call(self, name, *args):
        self.calls.append((name,) + args)
        if name in self.fail or (name, args[0] if args else None) in self.fail:
            raise ChunkSearchUnavailable(f"Qdrant {name} failed: ConnectError")

    def named(self, name):
        return [c[1:] for c in self.calls if c[0] == name]

    def search(self, level, vector, k, filters=None):
        self._call("search", level, k, filters)
        return self.hits[level][:k]

    def vectors(self, level, chunk_ids):
        self._call("vectors", level, tuple(chunk_ids))
        return {int(c): list(VEC) for c in chunk_ids}

    def lead_vectors(self, sitemap_ids):
        self._call("lead_vectors", tuple(sitemap_ids))
        return {int(s): list(VEC) for s in sitemap_ids}

    def count(self, level):
        self._call("count", level)
        return self.counts[level]

    def health(self):
        self.calls.append(("health",))
        if isinstance(self.state, Exception):
            raise self.state
        return self.state

    def upsert(self, level, points):
        raise AssertionError("a read path wrote the index")

    def delete(self, level, chunk_ids):
        raise AssertionError("a read path wrote the index")

    def set_payload(self, level, points):
        raise AssertionError("a read path wrote the index")

    def scroll(self, level, page=None, limit=1000):
        return ScrollPage([], None)


class FakeEncoder:
    def __init__(self):
        self.queries = []
        self.documents = []

    def embed_query(self, text):
        self.queries.append(text)
        return list(VEC)

    def embed_documents(self, texts):
        self.documents += list(texts)
        return [list(VEC) for _ in texts]


class _Result:
    def __init__(self, rows):
        self.rows = list(rows)

    def fetchall(self):
        return self.rows


class FakeDB:
    """Answers the dense client's chunk-row fetch and _attach_metadata's article fetch."""

    def get_session(self):
        db = self

        class _Session:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                return db.execute(" ".join(str(sql).split()), dict(params or {}))

        return _Session()

    def execute(self, q, p):
        today = int(date.today().strftime("%Y%m%d"))
        if "unnest(CAST(:ids AS bigint[]))" in q:     # SYS-307: coverage by chunk_id; _keyword_half's value
            return _Result(SimpleNamespace(i=n, value=0.7) for n in range(1, len(p["ids"]) + 1))
        if "FROM chunks c" in q and "ids" in p:
            return _Result(SimpleNamespace(chunk_id=int(i), text_content=PARA, sitemap_id=int(i),
                                           headline=f"Judul {i}", sources="KOMPAS", posted_at=today,
                                           category="ekonomi") for i in p["ids"])
        if "FROM sitemaps s" in q and "ids" in p:
            return _Result(SimpleNamespace(sitemap_id=i, headline=f"Judul {i}", link=f"https://contoh.id/{i}",
                                           sources="KOMPAS", posted_at=today, topic="markets", l1_text=PARA,
                                           l1_embedding_id=None) for i in p["ids"])
        raise RuntimeError(f"fake database has no answer for: {q[:80]}")


def _keyword_half(monkeypatch):
    """Two keyword-only articles (21, 22); no real keyword statistics, no LLM."""
    kq = SimpleNamespace(names=[], subject=[], words=[])
    hits = [{"chunk_id": c, "text_content": PARA, "sitemap_id": c, "embedding_id": f"e{c}",
             "keyword_score": 0.9, "semantic_score": 0.0} for c in (21, 22)]
    monkeypatch.setattr(qp_mod, "build_summarizer", lambda **kw: None)
    monkeypatch.setattr(QueryProcessor, "_keyword_query", lambda self, *q: kq)
    monkeypatch.setattr(QueryProcessor, "_fts_search",
                        lambda self, *a, **k: [dict(h) for h in hits])
    monkeypatch.setattr(QueryProcessor, "_coverage", lambda self, kq, texts: [0.7] * len(texts))
    monkeypatch.setattr(QueryProcessor, "_attach_entities", lambda self, hits: None)


def _forbid_faiss(monkeypatch, app_mod=None):
    """Every way the default backend could touch FAISS records its name instead."""
    from newscrawler.infrastructure.datasource.dataflow.write.faiss import chunk_faiss_data_source as cfd
    from newscrawler.infrastructure.datasource.dataflow.write.faiss import index_generation
    from newscrawler.infrastructure.datasource.dataflow.write.faiss import l1_search as l1_mod
    used = []

    def boom(name):
        def fail(*a, **k):
            used.append(name)
            raise AssertionError(f"{name} used on the default backend")
        return fail

    monkeypatch.setattr(cfd.ChunkFAISSDatasource, "refresh_stale", boom("refresh_stale"))
    monkeypatch.setattr(cfd, "ChunkFAISSDatasource", boom("ChunkFAISSDatasource"))
    monkeypatch.setattr(index_generation, "load_index", boom("load_index"))
    monkeypatch.setattr(index_generation, "is_current", boom("is_current"))
    monkeypatch.setattr(l1_mod, "l1_search", boom("l1_search"))
    if app_mod is not None:
        monkeypatch.setattr(app_mod, "ChunkFAISSDatasource", boom("ChunkFAISSDatasource"))
        monkeypatch.setattr(app_mod, "_refresh_faiss_if_stale", boom("_refresh_faiss_if_stale"))
    return used


def _stats_ds():
    ds = MagicMock()
    ds.get_stats.return_value = {"total_articles": 7, "total_chunks": 9, "last_crawl": None, "digests_generated": 1}
    return ds


def _web(monkeypatch, repo=None):
    """web/app.py on the default backend over the fakes, with fresh singletons."""
    dense = _load(DENSE_MOD)
    from newscrawler.web import app as app_mod
    monkeypatch.delenv("RAG_DENSE_BACKEND", raising=False)
    w = SimpleNamespace(app=app_mod, repo=repo or FakeRepo(), enc=FakeEncoder(), db=FakeDB(),
                        built={"repo": 0, "encoder": 0})

    def build_repo():
        w.built["repo"] += 1
        time.sleep(0.02)
        return w.repo

    def load_encoder():
        w.built["encoder"] += 1
        time.sleep(0.02)
        return w.enc

    monkeypatch.setattr(dense, "build_read_repository", build_repo)
    monkeypatch.setattr(dense, "load_encoder", load_encoder)
    for name in ("_faiss_ds", "_processor", "_dense_repo"):
        monkeypatch.setattr(app_mod, name, None)
    monkeypatch.setattr(app_mod, "_db_client", w.db)
    monkeypatch.setattr(app_mod, "_stats_ds", _stats_ds())
    monkeypatch.setattr(app_mod, "_faiss_doc_counts", lambda: {"NEWS_L1": 3, "NEWS_L2": 4})
    w.faiss_used = _forbid_faiss(monkeypatch, app_mod)
    _keyword_half(monkeypatch)
    return w


def _retrieve_line(caplog):
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("rag retrieve ")]
    assert lines, "no `rag retrieve` log line"
    return lines[-1]


def _info(caplog):
    caplog.set_level(logging.INFO, logger="newscrawler.web.query_processor")


# ── AC1: the backend switch and the port-side builders ──────────────────────

@pytest.mark.parametrize("value,expected", [(None, "qdrant"), ("", "qdrant"), ("qdrant", "qdrant"),
                                            ("faiss", "faiss")])
def test_ac1_backend_is_read_from_the_environment_at_call_time(monkeypatch, value, expected):
    dense = _load(DENSE_MOD)
    if value is None:
        monkeypatch.delenv("RAG_DENSE_BACKEND", raising=False)
    else:
        monkeypatch.setenv("RAG_DENSE_BACKEND", value)
    assert dense.backend() == expected


def test_ac1_an_unknown_backend_refuses_instead_of_loading_faiss(monkeypatch):
    dense = _load(DENSE_MOD)
    w = _web(monkeypatch)
    from newscrawler.application import newsletter_app
    monkeypatch.setenv("RAG_DENSE_BACKEND", "fais")
    with pytest.raises(ValueError, match="RAG_DENSE_BACKEND"):
        dense.backend()
    with pytest.raises(ValueError):
        w.app._get_processor()
    with pytest.raises(ValueError):
        newsletter_app.load_l1_search(FakeEncoder())
    assert w.faiss_used == []


def test_ac1_read_repository_has_a_short_timeout_and_reads_the_url_at_call_time(monkeypatch):
    dense = _load(DENSE_MOD)
    import qdrant_client

    from newscrawler.tools import index_reconciler
    built = []
    monkeypatch.setattr(qdrant_client, "QdrantClient", lambda **kw: built.append(kw) or "CLIENT")
    monkeypatch.setattr(index_reconciler, "build_encoder_record", lambda: "RECORD")
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:2")
    repo = dense.build_read_repository()
    monkeypatch.delenv("QDRANT_URL")
    dense.build_read_repository()
    assert dense.READ_TIMEOUT_S == 5.0
    assert built == [{"url": "http://127.0.0.1:2", "timeout": 5.0, "check_compatibility": False},
                     {"url": "http://127.0.0.1:6333", "timeout": 5.0, "check_compatibility": False}]
    assert repo.client == "CLIENT" and repo.encoder == "RECORD"


def test_ac1_encoder_is_the_one_the_stored_vectors_came_from(monkeypatch):
    dense = _load(DENSE_MOD)
    import langchain_community.embeddings as emb
    built = []
    monkeypatch.setattr(emb, "HuggingFaceEmbeddings", lambda **kw: built.append(kw) or "ENCODER")
    assert dense.load_encoder() == "ENCODER"
    assert built == [{"model_name": resolve_model(EMBEDDING_MODEL_HF),
                      "encode_kwargs": {"batch_size": 64, "normalize_embeddings": True}}]


# ── AC1: the web app ────────────────────────────────────────────────────────

def test_ac1_default_web_query_reads_only_the_port(monkeypatch):
    w = _web(monkeypatch)
    filters = Filters(topic="markets", days=7)
    cards = w.app._retrieve(QUESTION, filters, [])
    assert cards
    start, end = filters.bounds(date.today())
    pushed = SearchFilters(posted_from=ymd(start), posted_to=ymd(end), topics=["markets"])
    searches = w.repo.named("search")
    assert searches and all(s == (2, SEMANTIC_K, pushed) for s in searches), searches
    assert (2, (21, 22)) in w.repo.named("vectors"), "keyword-only hits are scored from the stored vectors"
    assert w.repo.named("lead_vectors"), "the opening rerank reads the stored lead vectors"
    assert w.faiss_used == []
    assert w.app._faiss_ds is None
    assert w.app._get_processor().faiss_ds.pushes_filters is True
    assert w.app._get_processor().faiss_ds.health_ttl_s == 30.0


def test_ac1_default_json_query_and_warm_up_read_only_the_port(monkeypatch):
    w = _web(monkeypatch)
    w.app._warm_up()
    assert w.repo.named("search") == [(2, 1, None)]
    result = w.app._run_query(question=QUESTION, session_history=[], filters=Filters(), thread=[])
    assert result["sources"]
    assert len(w.repo.named("search")) > 1
    assert w.faiss_used == []
    assert w.built == {"repo": 1, "encoder": 1}


def test_ac1_eight_first_requests_build_one_repository_and_one_encoder(monkeypatch):
    w = _web(monkeypatch)
    got = []
    threads = [threading.Thread(target=lambda: got.append(w.app._get_processor())) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert w.built == {"repo": 1, "encoder": 1}
    assert len(got) == 8 and len({id(p) for p in got}) == 1
    assert w.faiss_used == []


def test_ac1_health_does_not_wait_behind_the_encoder_load(monkeypatch):
    w = _web(monkeypatch)
    payload = []
    with w.app._singleton_lock:    # held for the whole encoder load by the warm-up thread
        t = threading.Thread(target=lambda: payload.append(w.app._health_payload()), daemon=True)
        t.start()
        t.join(5)
        assert not t.is_alive(), "/api/health waited for the processor's lock"
    assert payload[0]["dense"] == "ok"
    assert w.built == {"repo": 1, "encoder": 0}


# ── AC1: the newsletter's arcs ──────────────────────────────────────────────

L1_HITS = [ChunkHit(1, 11, ymd(DAY - timedelta(days=2)), 0.9), ChunkHit(2, 12, None, 0.95),
           ChunkHit(3, 13, ymd(DAY - timedelta(days=ARC_LOOKBACK_DAYS)), 0.8)]


def _window(day):
    return SearchFilters(posted_from=ymd(day - timedelta(days=ARC_LOOKBACK_DAYS)),
                         posted_to=ymd(day - timedelta(days=1)))


def _lookup(ids):
    return {i: {"headline": f"h{i}", "source": "KOMPAS", "posted_at": 0, "l1_text": PARA} for i in ids}


def _arc_inputs(generator, day):
    generator.ds = MagicMock()
    generator.ds.get_recent_editions.return_value = []
    plan = SimpleNamespace(date=day, articles=[{"sitemap_id": 1}], vectors=[[0.6, 0.8, 0.0]])
    return plan, generator._arc_inputs(plan)


def _service(monkeypatch, repo):
    dense = _load(DENSE_MOD)
    import langchain_community.embeddings as emb

    from newscrawler.application import newsletter_app
    from newscrawler.core import newsletter_generator
    monkeypatch.delenv("RAG_DENSE_BACKEND", raising=False)
    monkeypatch.setattr(emb, "HuggingFaceEmbeddings", lambda **kw: FakeEncoder())
    monkeypatch.setattr(dense, "build_read_repository", lambda: repo)
    monkeypatch.setattr(newsletter_generator, "build_summarizer", lambda **kw: None)
    used = _forbid_faiss(monkeypatch)
    return newsletter_app.build_newsletter_service(client=MagicMock()), used


def test_ac1_default_newsletter_arcs_search_l1_over_the_window(monkeypatch):
    repo = FakeRepo(l1=L1_HITS)
    service, used = _service(monkeypatch, repo)
    plan, inputs = _arc_inputs(service.generator, DAY)
    items = find_thread(inputs.centroid(plan.articles), DAY, [], inputs.search, _lookup)
    assert repo.named("search") == [(1, ARC_FETCH_K, _window(DAY))]
    assert [i.sitemap_id for i in items] == [13, 11]
    assert inputs.search(VEC, ARC_FETCH_K) == [(11, L1_HITS[0].posted_at, 0.9), (13, L1_HITS[2].posted_at, 0.8)]
    assert used == []


def test_ac1_each_edition_searches_its_own_days_window(monkeypatch):
    repo = FakeRepo(l1=L1_HITS)
    service, _ = _service(monkeypatch, repo)
    for day in (DAY, DAY - timedelta(days=45)):
        _, inputs = _arc_inputs(service.generator, day)
        inputs.search(VEC, 5)
        assert repo.named("search")[-1] == (1, 5, _window(day))


def test_ac1_an_l1_outage_gives_no_timeline_not_a_failed_edition(monkeypatch, caplog):
    repo = FakeRepo(l1=L1_HITS, fail={"search"})
    service, _ = _service(monkeypatch, repo)
    plan, inputs = _arc_inputs(service.generator, DAY)
    with caplog.at_level("WARNING"):
        assert find_thread(inputs.centroid(plan.articles), DAY, [], inputs.search, _lookup) == []
    assert any(r.levelname == "WARNING" and "ChunkSearchUnavailable" in r.getMessage() for r in caplog.records)


def _data_flow(monkeypatch, repo):
    from newscrawler.infrastructure.repositories.dataflow import data_flow_repository_impl as impl
    from newscrawler.tools import index_reconciler
    faiss_ds = MagicMock()
    built = []
    monkeypatch.setattr(impl, "ChunkFAISSDatasource", lambda: built.append(1) or faiss_ds)
    for name in ("NewsDataSource", "SQLAlchemyChunkDataSource", "SQLAlchemyKnowledgeDataSource",
                 "KnowledgeExtractor", "SQLAlchemyNewsletterDataSource"):
        monkeypatch.setattr(impl, name, MagicMock())
    monkeypatch.setattr(index_reconciler, "build_reconciler",
                        lambda client, **kw: SimpleNamespace(chunk_search=repo))
    return impl, faiss_ds, built


def test_ac1_data_flow_repository_hands_thread_finder_the_port(monkeypatch):
    dense = _load(DENSE_MOD)
    repo = FakeRepo(l1=L1_HITS)
    impl, faiss_ds, built = _data_flow(monkeypatch, repo)
    monkeypatch.delenv("RAG_DENSE_BACKEND", raising=False)
    monkeypatch.setattr(dense, "build_read_repository", lambda: pytest.fail("the reconciler's repository is reused"))
    monkeypatch.setattr(impl, "l1_search", lambda vs: pytest.fail("l1_search on the default backend"))
    flow = impl.DataFlowRepositoryImpl(MagicMock())
    _, inputs = _arc_inputs(flow.newsletter_generator, DAY)
    assert inputs.search(VEC, 5)
    assert repo.named("search") == [(1, 5, _window(DAY))]
    assert built == [1] and flow.chunk_faiss_datasource is faiss_ds, "the crawl still writes FAISS (P2-c)"


# ── AC1: RAG_DENSE_BACKEND=faiss restores today's path ──────────────────────

def test_ac1_faiss_backend_restores_todays_web_path(monkeypatch):
    from newscrawler.web import app as app_mod
    monkeypatch.setenv("RAG_DENSE_BACKEND", "faiss")
    ds, processor, order, built = MagicMock(), MagicMock(), [], []
    ds.refresh_stale.side_effect = lambda: order.append("refresh")
    processor.retrieve.side_effect = lambda *a, **k: order.append("retrieve") or []
    processor.query.side_effect = lambda **k: order.append("query") or {}
    monkeypatch.setattr(app_mod, "ChunkFAISSDatasource", lambda: built.append("faiss") or ds)
    monkeypatch.setattr(app_mod, "QueryProcessor", lambda reader, db: built.append(reader) or processor)
    for name in ("_faiss_ds", "_processor"):
        monkeypatch.setattr(app_mod, name, None)
    monkeypatch.setattr(app_mod, "_db_client", FakeDB())
    monkeypatch.setattr(app_mod, "_stats_ds", _stats_ds())
    monkeypatch.setattr(app_mod, "_faiss_doc_counts", lambda: {"NEWS_L1": 3, "NEWS_L2": 4})
    monkeypatch.setattr(app_mod, "FAISS_RELOAD_CHECK_S", 0)
    monkeypatch.setattr(app_mod, "_last_reload_check", 0.0)
    app_mod._retrieve("q", Filters(), [])
    app_mod._run_query(question="q")
    assert built == ["faiss", ds]
    assert order == ["refresh", "retrieve", "refresh", "query"]
    payload = app_mod._health_payload()
    assert "faiss_in_memory" in payload and "dense" not in payload and "dense_points" not in payload


def test_ac1_faiss_backend_restores_todays_newsletter_search(monkeypatch):
    from newscrawler.application import newsletter_app
    from newscrawler.infrastructure.datasource.dataflow.write.faiss import index_generation
    from newscrawler.infrastructure.datasource.dataflow.write.faiss import l1_search as l1_mod
    monkeypatch.setenv("RAG_DENSE_BACKEND", "faiss")
    loaded = []
    monkeypatch.setattr(index_generation, "load_index", lambda name, emb: loaded.append((name, emb)) or "STORE")
    monkeypatch.setattr(l1_mod, "l1_search", lambda vs: ("SEARCH", vs))
    assert newsletter_app.load_l1_search("EMBEDDINGS") == ("SEARCH", "STORE")
    assert loaded == [(VECTOR_DB_NAME_L1, "EMBEDDINGS")]


def test_ac1_faiss_backend_keeps_the_crawls_newsletter_on_faiss(monkeypatch):
    impl, faiss_ds, _ = _data_flow(monkeypatch, FakeRepo())
    monkeypatch.setenv("RAG_DENSE_BACKEND", "faiss")
    monkeypatch.setattr(impl, "l1_search", lambda vs: ("SEARCH", vs))
    flow = impl.DataFlowRepositoryImpl(MagicMock())
    assert flow.newsletter_generator._search_l1 == ("SEARCH", faiss_ds.vs_l1)


# ── AC2: an outage or an encoder mismatch is FTS-only, and says so ──────────

def test_ac2_search_unavailable_returns_fts_only_and_logs_dense_unavailable(monkeypatch, caplog):
    w = _web(monkeypatch, FakeRepo(fail={"search", "vectors", "lead_vectors"}))
    _info(caplog)
    cards = w.app._retrieve(QUESTION, Filters(), [])
    assert sorted(c["sitemap_id"] for c in cards) == [21, 22]
    assert all(c["origin"] == KEYWORD for c in cards)
    line = _retrieve_line(caplog)
    assert " dense=unavailable " in line and " dense_reason=search_failed " in line


@pytest.mark.parametrize("state,reason", [
    (HEALTH_UNAVAILABLE, "health_unavailable"),
    (HEALTH_ENCODER_MISMATCH, "encoder_mismatch"),
    (ChunkSearchUnavailable("probe failed"), "health_unavailable"),
])
def test_ac2_health_not_ok_skips_every_qdrant_read(monkeypatch, caplog, state, reason):
    w = _web(monkeypatch, FakeRepo(state=state))
    _info(caplog)
    cards = w.app._retrieve(QUESTION, Filters(), [])
    assert sorted(c["sitemap_id"] for c in cards) == [21, 22]
    assert all(c["origin"] == KEYWORD for c in cards)
    assert [w.repo.named(n) for n in ("search", "vectors", "lead_vectors")] == [[], [], []]
    line = _retrieve_line(caplog)
    assert f" dense=unavailable dense_reason={reason} " in line
    encoded = len(w.enc.queries)
    assert w.app._get_processor().faiss_ds.search_l2("lain", k=3) == []
    assert len(w.enc.queries) == encoded, "a closed gate does not encode for the dense search"


def _client(repo, enc, **kwargs):
    return _load(CLIENT_MOD).PortDenseClient(repo, enc.embed_query, enc.embed_documents, FakeDB(), **kwargs)


def _clocked(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(_load(CLIENT_MOD), "time",
                        SimpleNamespace(monotonic=lambda: clock[0], perf_counter=lambda: clock[0]), raising=False)
    return clock


def test_ac2_health_is_probed_once_per_ttl_and_the_gate_reopens(monkeypatch):
    clock = _clocked(monkeypatch)
    repo, enc = FakeRepo(state=HEALTH_UNAVAILABLE), FakeEncoder()
    client = _client(repo, enc, health_ttl_s=30.0)
    assert client.search_l2(QUESTION, k=3) == []
    repo.state = HEALTH_OK
    clock[0] += 29.0
    assert client.search_l2(QUESTION, k=3) == []
    assert len(repo.named("health")) == 1
    clock[0] += 2.0
    assert len(client.search_l2(QUESTION, k=3)) == 3
    assert len(repo.named("health")) == 2


def test_ac2_without_a_ttl_the_client_never_probes_health():
    repo, enc = FakeRepo(state=HEALTH_UNAVAILABLE), FakeEncoder()
    assert len(_client(repo, enc).search_l2(QUESTION, k=3)) == 3
    assert repo.named("health") == []


def test_ac2_the_log_line_keeps_its_order_and_ends_with_the_dense_state(monkeypatch, caplog):
    w = _web(monkeypatch)
    _info(caplog)
    w.app._retrieve(QUESTION, Filters(), [])
    line = _retrieve_line(caplog)
    assert re.match(r"rag retrieve ms=\d+ semantic=\d+ fts=\d+ articles=\d+ kept=\d+ keyword_only=2 "
                    r"recent=\S+ window=\S+ followup=False rewrite=\S+ filters=.* "
                    r"dense=ok dense_ms=\d+ dense_calls=3$", line), line
    assert "dense_reason" not in line


def test_ac2_the_query_vector_is_cached_for_one_request_only(monkeypatch):
    w = _web(monkeypatch)
    w.app._retrieve(QUESTION, Filters(), [])
    assert w.enc.queries == [QUESTION], "search, similarity and the opening rerank share one encode"
    w.app._retrieve(QUESTION, Filters(), [])
    assert w.enc.queries == [QUESTION, QUESTION], "no cache survives the request"


def test_ac2_dense_time_is_encode_search_and_vectors_only(monkeypatch):
    clock = _clocked(monkeypatch)

    def spend(seconds, value):
        clock[0] += seconds
        return value

    class Slow(FakeRepo):
        def search(self, *a, **k):
            return spend(0.5, super().search(*a, **k))

        def vectors(self, *a):
            return spend(1.0, super().vectors(*a))

        def lead_vectors(self, *a):
            return spend(8.0, super().lead_vectors(*a))

    class SlowEncoder(FakeEncoder):
        def embed_query(self, text):
            return spend(0.25, super().embed_query(text))

        def embed_documents(self, texts):
            return spend(16.0, super().embed_documents(texts))

    client = _client(Slow(), SlowEncoder())
    with client.request_scope() as dense:
        client.search_l2(QUESTION, k=3)
        client.similarity(QUESTION, [PARA], ["e1"], chunk_ids=[11])
        client.opening_similarity((QUESTION,), ["Judul", "Judul dua"], [PARA, PARA], sitemap_ids=[11, 99])
    assert (dense.status, dense.reason, dense.dense_calls, dense.dense_ms) == ("ok", None, 3, 1750)


def test_ac2_a_failed_vector_read_marks_the_request_unavailable():
    client = _client(FakeRepo(fail={"vectors"}), FakeEncoder())
    with client.request_scope() as dense:
        client.similarity(QUESTION, [PARA], ["e1"], chunk_ids=[11])
    assert (dense.status, dense.reason) == ("unavailable", "search_failed")
    with client.request_scope() as fresh:
        pass
    assert (fresh.status, fresh.reason, fresh.dense_calls) == ("ok", None, 0)


def test_ac2_the_legacy_reader_logs_no_dense_token(monkeypatch, caplog):
    _keyword_half(monkeypatch)
    _info(caplog)
    reader = MagicMock()
    reader.search_l2.return_value = []
    reader.similarity.return_value = [0.7, 0.7]
    QueryProcessor(reader, FakeDB(), summarizer=None, usage=None, rewriter=None).retrieve(QUESTION)
    assert "dense" not in _retrieve_line(caplog)


@pytest.mark.parametrize("state,fail,points", [
    (HEALTH_OK, (), {"NEWS_L1": 356, "NEWS_L2": 2550}),
    (HEALTH_OK, (("count", 2),), {"NEWS_L1": 356, "NEWS_L2": None}),
    (HEALTH_UNAVAILABLE, ("count",), {"NEWS_L1": None, "NEWS_L2": None}),
    (HEALTH_ENCODER_MISMATCH, (), {"NEWS_L1": 356, "NEWS_L2": 2550}),
])
def test_ac2_health_endpoint_answers_200_with_dense_and_counts(monkeypatch, state, fail, points):
    from fastapi.testclient import TestClient
    w = _web(monkeypatch, FakeRepo(state=state, fail=fail))
    response = TestClient(w.app.app).get("/api/health")
    body = response.json()
    assert response.status_code == 200 and body["status"] == "ok"
    assert body["dense"] == state
    assert body["dense_points"] == points
    assert "faiss_in_memory" not in body
    assert body["faiss_docs"] == {"NEWS_L1": 3, "NEWS_L2": 4}, "kept until P2-c: the crawl still writes FAISS"
    assert w.faiss_used == [] and w.built["encoder"] == 0


def test_ac2_health_is_200_when_the_repository_cannot_be_built(monkeypatch):
    w = _web(monkeypatch)

    def broken():
        raise RuntimeError("no encoder record")

    monkeypatch.setattr(_load(DENSE_MOD), "build_read_repository", broken)
    payload = w.app._health_payload()
    assert payload["status"] == "ok" and payload["dense"] == "unavailable"
    assert payload["dense_points"] == {"NEWS_L1": None, "NEWS_L2": None}


# ── AC3 / AC4: scripts/measure_rag_footprint.py, offline ────────────────────

def _exec(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _script():
    assert os.path.isfile(SCRIPT), f"missing {SCRIPT_REL}"
    import dotenv
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
        return _exec(SCRIPT, "measure_rag_footprint")


def _line(ms=100, dense="ok", dense_ms=50):
    reason = "" if dense == "ok" else " dense_reason=search_failed"
    return (f"INFO:newscrawler.web.query_processor:rag retrieve ms={ms} semantic=3 fts=2 articles=5 kept=5 "
            f"keyword_only=2 recent=None window=None followup=False rewrite=None filters= "
            f"dense={dense}{reason} dense_ms={dense_ms} dense_calls=3\n")


class Run:
    """One fake run of the script's main(): query 0 is the cold-start query, then the passes."""

    def __init__(self, monkeypatch, tmp_path, lock=None):
        self.mod = _script()
        self.ms = lambda n: 100
        self.dense_ms = lambda n: 50
        self.dense = lambda n: "ok"
        self.commit = lambda served: 2 * GIB
        self.health_body = {"status": "ok", "dense": "ok", "dense_points": {"NEWS_L1": 1, "NEWS_L2": 2}}
        self.log_head = "INFO:newscrawler.web.app:RAG warm-up done in 9.0s\n"
        self.status = lambda n: 200
        self.usage = [(4, 0.01), (4, 0.01)]
        self.chunk_ids = [100, 130]
        self.log, self.served, self.forms, self.started, self.stopped = "", 0, [], 0, 0
        run = self

        class Server:
            def __init__(self, port, log_path):
                run.port = port

            def start(self):
                run.started += 1
                run.log = run.log_head

            def exited(self):
                return None

            def health(self):
                return dict(run.health_body)

            def query(self, form):
                n = run.served
                run.forms.append(form)
                status = run.status(n)
                if status == 200:
                    run.log += _line(run.ms(n), run.dense(n), run.dense_ms(n))
                    run.served += 1
                return status

            def log_text(self):
                return run.log

            def private_commit(self):
                return run.commit(run.served)

            def stop(self):
                run.stopped += 1

        class DB:
            def web_usage(self):
                return run.usage.pop(0)

            def max_chunk_id(self):
                return run.chunk_ids.pop(0)

        turns = [SimpleNamespace(question=f"tanya {i}", filters=Filters(), history=()) for i in range(72)]
        monkeypatch.setattr(self.mod, "PrivateServer", Server)
        monkeypatch.setattr(self.mod, "Database", DB)
        monkeypatch.setattr(self.mod, "standalone_turns", lambda: turns)
        monkeypatch.setattr(self.mod, "listener_pid", lambda port: None)
        monkeypatch.setattr(self.mod, "LOG_ROOT", tmp_path)
        monkeypatch.setattr(self.mod.run_lock, "holder", lambda *a: lock)
        monkeypatch.setattr(self.mod.run_lock, "RunLock",
                            lambda *a, **k: pytest.fail("the measurement never takes the run lock"))
        monkeypatch.setenv("PGOPTIONS", "")


def test_ac3_passes_and_prints_the_measured_values(monkeypatch, tmp_path, capsys):
    run = Run(monkeypatch, tmp_path)
    run.ms = lambda n: 5000 if n <= 72 else 120      # the cold query and pass 1 are warm-up, not gated
    assert run.mod.main([]) == 0
    out = capsys.readouterr().out
    assert out.rstrip().endswith("PASS")
    for wanted in ("cold start", "private commit", "p95", "120 ms", "2.00 GiB"):
        assert wanted in out, wanted
    assert run.served == 1 + 2 * 72
    assert run.stopped == 1 and run.port != 8000
    assert run.forms[1] == {"query": "tanya 0", "topic": "", "rentang": ""}


@pytest.mark.parametrize("breaks", ["p95", "commit_at_100", "commit_at_end", "usage", "dense_query"])
def test_ac3_a_missed_bar_exits_1(monkeypatch, tmp_path, capsys, breaks):
    run = Run(monkeypatch, tmp_path)
    if breaks == "p95":
        run.ms = lambda n: 500 if n > 72 else 100
    elif breaks == "commit_at_100":
        run.commit = lambda served: 4 * GIB if served == 101 else 2 * GIB
    elif breaks == "commit_at_end":
        run.commit = lambda served: 4 * GIB if served == 145 else 2 * GIB
    elif breaks == "usage":
        run.usage = [(4, 0.01), (5, 0.011)]
    else:
        run.dense = lambda n: "unavailable" if n == 90 else "ok"
    assert run.mod.main([]) == 1
    assert capsys.readouterr().out.rstrip().endswith("FAIL")
    assert run.stopped == 1


@pytest.mark.parametrize("breaks", ["encoder_mismatch", "faiss_backend", "index_load", "http_error"])
def test_ac3_a_run_that_cannot_measure_exits_2_and_stops_the_server(monkeypatch, tmp_path, capsys, breaks):
    run = Run(monkeypatch, tmp_path)
    if breaks == "encoder_mismatch":
        run.health_body["dense"] = "encoder_mismatch"
    elif breaks == "faiss_backend":
        run.health_body["faiss_in_memory"] = None
    elif breaks == "index_load":
        run.log_head += "INFO:root:Loading existing FAISS index from: NEWS_L2\n"
    else:
        run.status = lambda n: 500 if n == 5 else 200
    assert run.mod.main([]) == 2
    assert "PASS" not in capsys.readouterr().out
    assert run.stopped == 1


def test_ac3_the_owners_port_and_a_busy_port_are_refused(monkeypatch, tmp_path):
    run = Run(monkeypatch, tmp_path)
    assert run.mod.main(["--port", "8000"]) == 2
    monkeypatch.setattr(run.mod, "listener_pid", lambda port: 123 if port == 5555 else None)
    assert run.mod.main(["--port", "5555"]) == 2
    assert run.started == 0


def test_ac3_private_commit_sums_only_the_servers_own_tree(monkeypatch):
    mod = _script()

    def proc(pid, private, rss, children=()):
        info = SimpleNamespace(rss=rss) if private is None else SimpleNamespace(private=private, rss=rss)
        return SimpleNamespace(pid=pid, memory_info=lambda: info,
                               children=lambda recursive=False: list(children))

    child = proc(11, 900, 10)
    grandchild = proc(12, None, 7)
    table = {10: proc(10, 5, 1, [child, grandchild]), 8000: proc(8000, 10 ** 12, 1)}

    class NoSuchProcess(Exception):
        pass

    monkeypatch.setattr(mod, "psutil", SimpleNamespace(Process=lambda pid: table[pid], NoSuchProcess=NoSuchProcess))
    assert mod.private_commit_bytes(10) == 5 + 900 + 7


def test_ac3_retrieve_lines_are_parsed():
    mod = _script()
    text = ("INFO:x:RAG warm-up done\n" + _line(321, "ok", 45) + "INFO:x:rag follow-up rewrite=kept ms=9\n"
            + _line(7, "unavailable", 0) + "INFO:x:rag retrieve ms=12 semantic=0 fts=0 filters=\n")
    got = mod.parse_retrieves(text)
    assert [(r.ms, r.dense, r.dense_ms) for r in got] == [(321, "ok", 45), (7, "unavailable", 0), (12, None, None)]


def test_ac3_percentiles_are_nearest_rank():
    mod = _script()
    values = list(range(100, 0, -1))
    assert mod.percentile(values, 95) == 95 and mod.percentile(values, 99) == 99
    assert mod.percentile(list(range(1, 73)), 95) == 69
    assert mod.percentile([7], 99) == 7


def test_ac3_and_ac4_bars_at_their_boundaries():
    mod = _script()

    def oks(gates):
        return [ok for _, _, ok in gates]

    assert oks(mod.footprint_gates(29.99, 3 * GIB, 3 * GIB, 499)) == [True, True, True, True]
    assert oks(mod.footprint_gates(30.0, 3 * GIB + 1, 3 * GIB + 1, 500)) == [False, False, False, False]
    assert oks(mod.crawl_gates(199)) == [True]
    assert oks(mod.crawl_gates(200)) == [False]


def test_ac3_the_turns_are_the_72_standalone_parity_questions():
    mod = _script()
    import dotenv
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
        turns = mod.standalone_turns()
    assert len(turns) == 72 and not any(t.history for t in turns)
    framed = [mod.form_of(t) for t in turns if t.filters.topic and t.filters.days]
    assert framed and all(f["topic"] and f["rentang"] in ("7", "30") for f in framed)


def test_ac3_the_server_is_a_private_read_only_uvicorn_whose_tree_is_killed(monkeypatch, tmp_path):
    mod = _script()
    launched, killed = [], []

    def popen(cmd, **kwargs):
        launched.append((cmd, kwargs))
        return SimpleNamespace(pid=4321, poll=lambda: None, wait=lambda timeout=None: 0)

    monkeypatch.setattr(mod.subprocess, "Popen", popen)
    monkeypatch.setattr(mod, "kill_tree", killed.append)
    server = mod.PrivateServer(5123, tmp_path / "server.log")
    server.start()
    server.stop()
    (cmd, kwargs), = launched
    assert cmd[1:] == ["-m", "uvicorn", "newscrawler.web.app:app", "--host", "127.0.0.1", "--port", "5123"]
    env = kwargs["env"]
    assert env["RAG_WARM_AT_STARTUP"] == "1" and env["PYTHONUNBUFFERED"] == "1"
    assert env["PGOPTIONS"] == "-c default_transaction_read_only=on"
    assert killed == [4321]


def test_ac4_refuses_without_a_live_scheduled_crawl(monkeypatch, tmp_path, capsys):
    run = Run(monkeypatch, tmp_path, lock=None)
    assert run.mod.main(["--during-crawl"]) == 2
    assert run.started == 0 and "lock" in capsys.readouterr().out


def test_ac4_refuses_when_the_crawl_saved_nothing_during_the_window(monkeypatch, tmp_path, capsys):
    run = Run(monkeypatch, tmp_path, lock={"pid": 4242, "started_at": "2026-12-13T07:00:00+00:00"})
    run.chunk_ids = [100, 100]
    assert run.mod.main(["--during-crawl"]) == 2
    out = capsys.readouterr().out
    assert "chunk" in out and "PASS" not in out
    assert run.stopped == 1


def test_ac4_gates_dense_p99_over_at_least_100_queries(monkeypatch, tmp_path, capsys):
    run = Run(monkeypatch, tmp_path, lock={"pid": 4242, "started_at": "2026-12-13T07:00:00+00:00"})
    run.ms = lambda n: 9000                     # the whole retrieve() is not gated during a crawl
    run.dense_ms = lambda n: 900 if n <= 72 else 120
    run.commit = lambda served: 9 * GIB
    assert run.mod.main(["--during-crawl"]) == 0
    out = capsys.readouterr().out
    assert run.served - 1 - 72 >= 100, "measured queries after the warm-up pass"
    for wanted in ("4242", "100", "130", "p99", "120 ms"):
        assert wanted in out, wanted
    assert out.rstrip().endswith("PASS")


def test_ac4_a_slow_dense_path_fails(monkeypatch, tmp_path, capsys):
    run = Run(monkeypatch, tmp_path, lock={"pid": 4242})
    run.dense_ms = lambda n: 200 if n in (100, 101) else 20
    assert run.mod.main(["--during-crawl"]) == 1
    assert capsys.readouterr().out.rstrip().endswith("FAIL")


def test_ac3_the_script_passes_the_repo_guards():
    assert os.path.isfile(SCRIPT), f"missing {SCRIPT_REL}"
    with open(SCRIPT, encoding="utf-8") as fh:
        source = fh.read()
    with open(os.path.join(REPO, "tests", "unit", "test_run_lock.py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    markers = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                   and getattr(n.targets[0], "id", "") == "FAISS_WRITER_MARKERS")
    assert [m for m in markers if m in source] == []
    for banned in (".delete(", ".upsert(", "web_process_stats"):
        assert banned not in source
    guard = _exec(os.path.join(REPO, "tests", "unit", "test_vector_writer_guard.py"), "writer_guard")
    assert guard.violations(SCRIPT_REL, source) == []
    from pathlib import Path

    from newscrawler.tools import repo_rules
    assert [m for k, m in repo_rules.dotenv_violations(Path(REPO)) if k == SCRIPT_REL] == []
