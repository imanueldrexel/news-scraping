"""SYS-303 (#637) regressions for the Interrogate findings on the read cutover. Offline like
test_sys303_acceptance.py, whose fakes it reuses (that file is frozen and not edited here)."""
import logging
import subprocess
import sys
import textwrap
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import psutil
import pytest

from newscrawler.domain.repositories.chunk_search_repository import HEALTH_OK, HEALTH_UNAVAILABLE
from newscrawler.web.filters import Filters
from tests.unit.test_sys303_acceptance import (
    DENSE_MOD,
    L1_HITS,
    QUESTION,
    REPO,
    FakeEncoder,
    FakeRepo,
    Run,
    _client,
    _clocked,
    _data_flow,
    _info,
    _load,
    _retrieve_line,
    _script,
    _web,
)

FAISS_LOGGER = "newscrawler.infrastructure.datasource.dataflow.write.faiss.chunk_faiss_data_source"
STATS = {"total_articles": 7, "total_chunks": 9, "last_crawl": None, "digests_generated": 1}


def _stats_factory():
    """Stands in for SQLAlchemyNewsletterDataSource, so /api/health starts with `_stats_ds is None`."""
    ds = MagicMock()
    ds.get_stats.return_value = dict(STATS)
    factory = MagicMock(return_value=ds)
    factory.ERRORS_KEY = "errors"
    return factory


def _cold(monkeypatch, w, client_factory=None):
    """No stats reader and no database client yet, as right after start-up."""
    monkeypatch.setattr(w.app, "SQLAlchemyNewsletterDataSource", _stats_factory())
    monkeypatch.setattr(w.app, "SQLAlchemyClient", client_factory or (lambda: w.db))
    monkeypatch.setattr(w.app, "_stats_ds", None)
    monkeypatch.setattr(w.app, "_db_client", None)


# ── 1: a cold /api/health never waits for the encoder load ──────────────────

def test_cold_health_answers_while_the_encoder_is_still_loading(monkeypatch):
    from fastapi.testclient import TestClient
    w = _web(monkeypatch)
    _cold(monkeypatch, w)
    loading, release = threading.Event(), threading.Event()

    def slow_encoder():
        loading.set()
        release.wait(30)
        return w.enc

    monkeypatch.setattr(_load(DENSE_MOD), "load_encoder", slow_encoder)
    warm_up = threading.Thread(target=w.app._get_processor, daemon=True)
    warm_up.start()
    try:
        assert loading.wait(10)
        answers = []
        poll = threading.Thread(target=lambda: answers.append(TestClient(w.app.app).get("/api/health")), daemon=True)
        poll.start()
        poll.join(5)
        assert not poll.is_alive(), "a cold /api/health waited behind load_encoder()"
        assert answers[0].status_code == 200
        assert answers[0].json()["dense"] == "ok" and answers[0].json()["articles_indexed"] == 7
    finally:
        release.set()
        warm_up.join(10)


def test_concurrent_first_getters_share_one_database_client(monkeypatch):
    w = _web(monkeypatch)
    built = []

    def slow_client():
        built.append(1)
        time.sleep(0.05)
        return w.db

    _cold(monkeypatch, w, slow_client)
    for name in ("_site_stats", "_entity_store"):
        monkeypatch.setattr(w.app, name, None)
    getters = (w.app._get_stats_ds, w.app._get_processor, w.app._get_entity_store, w.app._get_site_stats)
    threads = [threading.Thread(target=get) for get in getters]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert built == [1]


# ── 2: a FAISS index load shows in a real server's log ──────────────────────

def test_a_faiss_load_line_is_written_under_uvicorns_warning_root():
    """A fresh interpreter, configured as uvicorn configures it, running the datasource's own load path."""
    code = textwrap.dedent(f"""
        import logging, logging.config
        from uvicorn.config import LOGGING_CONFIG
        logging.config.dictConfig(LOGGING_CONFIG)
        from newscrawler.web import app
        from {FAISS_LOGGER} import ChunkFAISSDatasource, index_generation
        assert logging.getLogger().level == logging.WARNING, logging.getLogger().level
        index_generation.has_index = lambda name: True
        index_generation.load_index = lambda name, embeddings: "STORE"
        store = object.__new__(ChunkFAISSDatasource)
        store.embedding_model = None
        store._check_encoder = lambda name: None
        store._load_or_create("NEWS_L2")
    """)
    done = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, timeout=100)
    assert done.returncode == 0, done.stderr[-2000:]
    assert "Loading existing FAISS index: NEWS_L2" in done.stderr


# ── 3: a mistyped RAG_DENSE_BACKEND does not stop the crawl ─────────────────

def test_a_mistyped_backend_leaves_the_crawl_on_qdrant_with_a_warning(monkeypatch, caplog):
    repo = FakeRepo(l1=L1_HITS)
    impl, faiss_ds, built = _data_flow(monkeypatch, repo)
    monkeypatch.setenv("RAG_DENSE_BACKEND", "fais")
    monkeypatch.setattr(impl, "l1_search", lambda vs: pytest.fail("a typo selected FAISS"))
    with caplog.at_level("WARNING"):
        flow = impl.DataFlowRepositoryImpl(MagicMock())
    search = flow.newsletter_generator._search_l1
    assert isinstance(search, _load(DENSE_MOD).L1PortSearch) and search.repo is repo
    assert built == [1] and flow.chunk_faiss_datasource is faiss_ds
    assert any(r.levelname == "WARNING" and "RAG_DENSE_BACKEND='fais'" in r.getMessage() for r in caplog.records)


# ── 4: psutil refusing access ───────────────────────────────────────────────

def _raises(error):
    def fail(*a, **k):
        raise error
    return fail


class Proc:
    def __init__(self, pid, private=0, children=(), deny=()):
        self.pid, self.private, self._children, self.deny = pid, private, list(children), set(deny)
        self.killed = False

    def _may(self, call):
        if call in self.deny:
            raise psutil.AccessDenied(self.pid)

    def children(self, recursive=False):
        self._may("children")
        return list(self._children)

    def memory_info(self):
        self._may("memory_info")
        return SimpleNamespace(private=self.private, rss=self.private)

    def kill(self):
        self._may("kill")
        self.killed = True


def _psutil(process, wait_procs=lambda procs, timeout=None: None):
    return SimpleNamespace(Process=process, wait_procs=wait_procs, NoSuchProcess=psutil.NoSuchProcess,
                           AccessDenied=psutil.AccessDenied, ZombieProcess=psutil.ZombieProcess)


@pytest.mark.parametrize("error", [psutil.AccessDenied(11), psutil.ZombieProcess(11), psutil.NoSuchProcess(11)])
def test_an_unreadable_child_does_not_stop_the_memory_sample(monkeypatch, error):
    mod = _script()
    child = Proc(11, private=900)
    child.memory_info = _raises(error)
    root = Proc(10, private=5, children=[child, Proc(12, private=7)])
    monkeypatch.setattr(mod, "psutil", _psutil(lambda pid: root))
    assert mod.private_commit_bytes(10) == 12


@pytest.mark.parametrize("unreadable", ["process", "children"])
def test_an_unreadable_server_tree_is_not_measured_not_a_small_server(monkeypatch, unreadable):
    mod = _script()
    root = Proc(10, private=5, deny={"children"})
    process = _raises(psutil.AccessDenied(10)) if unreadable == "process" else (lambda pid: root)
    monkeypatch.setattr(mod, "psutil", _psutil(process))
    with pytest.raises(mod.NotMeasured, match="process tree"):
        mod.private_commit_bytes(10)


def test_kill_tree_kills_the_root_when_a_child_refuses(monkeypatch):
    mod = _script()
    stubborn, child = Proc(11, deny={"kill"}), Proc(12)
    root = Proc(10, children=[stubborn, child])
    monkeypatch.setattr(mod, "psutil", _psutil(lambda pid: root, _raises(psutil.AccessDenied(11))))
    mod.kill_tree(10)
    assert root.killed and child.killed


def test_kill_tree_kills_the_root_when_the_children_cannot_be_listed(monkeypatch):
    mod = _script()
    root = Proc(10, deny={"children"})
    monkeypatch.setattr(mod, "psutil", _psutil(lambda pid: root))
    mod.kill_tree(10)
    assert root.killed


def test_kill_tree_of_an_unopenable_process_returns(monkeypatch):
    mod = _script()
    monkeypatch.setattr(mod, "psutil", _psutil(_raises(psutil.AccessDenied(10))))
    mod.kill_tree(10)


def test_the_server_log_is_closed_even_when_the_kill_fails(monkeypatch, tmp_path):
    mod = _script()
    monkeypatch.setattr(mod, "kill_tree", _raises(RuntimeError("kill failed")))
    server = mod.PrivateServer(5123, tmp_path / "server.log")
    server.proc = SimpleNamespace(pid=4321)
    server._log = open(server.log_path, "w", encoding="utf-8")
    with pytest.raises(RuntimeError, match="kill failed"):
        server.stop()
    assert server._log.closed


# ── 5: _dense_health never raises ───────────────────────────────────────────

def test_health_is_200_when_a_count_raises_something_unexpected(monkeypatch, caplog):
    from fastapi.testclient import TestClient

    class Odd(FakeRepo):
        def count(self, level):
            if level == 2:
                raise AttributeError("'NoneType' object has no attribute 'count'")
            return super().count(level)

    w = _web(monkeypatch, Odd())
    with caplog.at_level("WARNING"):
        response = TestClient(w.app.app).get("/api/health")
    assert response.status_code == 200
    assert response.json()["dense"] == HEALTH_OK
    assert response.json()["dense_points"] == {"NEWS_L1": 356, "NEWS_L2": None}
    assert any("NEWS_L2" in r.getMessage() and "AttributeError" in r.getMessage() for r in caplog.records)


# ── 6: dense_ms includes the health probe ───────────────────────────────────

@pytest.mark.parametrize("state,status", [(HEALTH_OK, "ok"), (HEALTH_UNAVAILABLE, "unavailable")])
def test_dense_ms_includes_a_health_probe_but_not_a_cached_answer(monkeypatch, state, status):
    clock = _clocked(monkeypatch)

    class SlowHealth(FakeRepo):
        def health(self):
            clock[0] += 2.0
            return super().health()

    repo = SlowHealth(state=state)
    client = _client(repo, FakeEncoder(), health_ttl_s=30.0)
    with client.request_scope() as first:
        pass
    assert (first.status, first.dense_ms, first.dense_calls) == (status, 2000, 0)
    with client.request_scope() as cached:
        pass
    assert (cached.status, cached.dense_ms) == (status, 0)
    clock[0] += 31.0
    with client.request_scope() as expired:
        client.search_l2(QUESTION, k=3)
    assert expired.dense_ms == 2000 and len(repo.named("health")) == 2
    assert expired.dense_calls == (2 if state == HEALTH_OK else 0), "a probe is time, not a dense call"


# ── 7: a lead-vector outage and a crawl that ends mid-window ────────────────

def test_a_lead_vector_outage_is_logged_as_dense_unavailable(monkeypatch, caplog):
    w = _web(monkeypatch, FakeRepo(fail={"lead_vectors"}))
    _info(caplog)
    cards = w.app._retrieve(QUESTION, Filters(), [])
    assert w.repo.named("lead_vectors") and cards
    assert w.enc.documents, "the openings are still compared, by embedding them"
    assert " dense=unavailable dense_reason=search_failed " in _retrieve_line(caplog)


@pytest.mark.parametrize("at_end", [None, {"pid": 5151, "purpose": "crawl reconcile"}])
def test_ac4_is_not_measured_when_the_crawl_ends_during_the_window(monkeypatch, tmp_path, capsys, at_end):
    lock = {"pid": 4242, "started_at": "2026-12-13T07:00:00+00:00"}
    run = Run(monkeypatch, tmp_path, lock=lock)
    asked_at = []

    def holder(*a):
        asked_at.append(run.served)
        return lock if len(asked_at) == 1 else at_end

    monkeypatch.setattr(run.mod.run_lock, "holder", holder)
    assert run.mod.main(["--during-crawl"]) == 2
    out = capsys.readouterr().out
    assert "ended during the query window" in out and "PASS" not in out
    assert asked_at == [0, 1 + 72 + run.mod.CRAWL_QUERIES], "once before the start, once after the last query"
    assert run.stopped == 1
