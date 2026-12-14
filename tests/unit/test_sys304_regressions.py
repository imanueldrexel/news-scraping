"""SYS-304 (#638) regressions: the cross-vendor Interrogate findings F1-F8, each red on bd4aece.

`test_sys304_acceptance.py` (the frozen AC tests) is not edited here. What this file pins:

F1  a retired or mistyped RAG_DENSE_BACKEND stops the web server's start-up, makes /api/health a 503, and
    refuses in the newsletter before MiniLM loads (with or without NEWS_L1).
F2  the reconcile plumbing of `DataFlowRepositoryImpl`: a note never crosses sources, a full disk skips the
    reconcile, a raising embedder is a note and not an exception, the three M5 mutants are killed, and the
    lazy embedder loads once.
F4  `backfill_orphan_chunks` and `store_repair.rechunk` reconcile their saved rows and name a failure.
F7  an AST guard for the FAISS store that the frozen regex scan does not see (importlib, `.FAISS`, the
    other FAISS class names, `embedding_id IS NULL` in ORM or multi-line SQL), with its own evasion tests.
"""
import ast
import asyncio
import importlib
import importlib.util
import logging
import os
import re
import threading
import time
import warnings
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.core.disk_full import DiskFullError
from newscrawler.domain.services.crawler_service_impl import CrawlerServiceImpl
from newscrawler.infrastructure.repositories.dataflow.data_flow_repository_impl import DataFlowRepositoryImpl
from newscrawler.tools import index_reconciler, run_lock, store_repair

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ───────────────────────────────────── F2: the reconcile plumbing ─────────────────────────────────────

class StubReconciler:
    """`reconcile(chunk_ids=...)` returns a result with `error`, or raises what it was given."""

    def __init__(self, outcome=None):
        self.outcome = outcome          # None: clean; str: res.error; Exception: raised
        self.calls = []

    def reconcile(self, chunk_ids=None):
        self.calls.append(chunk_ids)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return SimpleNamespace(error=self.outcome)


class Repo(DataFlowRepositoryImpl):
    """The real deferred block and reconcile; the crawl_log writes are recorded."""

    def __init__(self, reconciler):
        self.index_reconciler = reconciler
        self.log = []

    def log_crawl_start(self, website, task):
        self.log.append(("start", website))
        return len(self.log)

    def log_crawl_complete(self, log_id, article_count=0, note=None):
        self.log.append(("complete", log_id, article_count, note))

    def log_crawl_failed(self, log_id, error_msg):
        self.log.append(("failed", log_id, error_msg))


@pytest.fixture(autouse=True)
def _private_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(run_lock, "LOCK_PATH", str(tmp_path / ".scheduled_crawl.lock"))


def _queue(repo, *ids):
    repo.__dict__.setdefault("_queued_chunk_ids", set()).update(ids)


def _service(repo, batches):
    """CrawlerServiceImpl.crawl_newsdetails over `repo`; `batches(website)` is the body of the block."""
    svc = CrawlerServiceImpl.__new__(CrawlerServiceImpl)
    svc.data_flow_repo = repo
    svc._discard_terminal_embeddings = lambda *a, **k: 0
    svc._crawl_newsdetails_batches = lambda website, specific, deadline: batches(website)
    return svc


# -- M5: the three mutants of the note plumbing ----------------------------------------------------

def test_a_reconcile_error_becomes_the_exact_note():
    repo = Repo(StubReconciler("Qdrant down"))
    _queue(repo, 1, 2)
    assert repo.reconcile_index() == "Qdrant reconcile failed (rows stay queued): Qdrant down"


def test_a_clean_reconcile_has_no_note():
    repo = Repo(StubReconciler(None))
    _queue(repo, 1)
    assert repo.reconcile_index() is None


def test_the_block_exit_stores_the_note_for_pop_reconcile_note():
    repo = Repo(StubReconciler("Qdrant down"))
    with repo.deferred_embeddings("VIVA"):
        _queue(repo, 7)
    assert repo.pop_reconcile_note() == "Qdrant reconcile failed (rows stay queued): Qdrant down"
    assert repo.pop_reconcile_note() is None, "popping clears it"


def test_the_block_exit_restores_the_depth_on_a_normal_and_an_exceptional_exit():
    repo = Repo(StubReconciler(None))
    with repo.deferred_embeddings("A"):
        assert repo.__dict__["_deferred_depth"] == 1
        with repo.deferred_embeddings("B"):
            assert repo.__dict__["_deferred_depth"] == 2
        assert repo.__dict__["_deferred_depth"] == 1
    assert repo.__dict__["_deferred_depth"] == 0
    with pytest.raises(ValueError):
        with repo.deferred_embeddings("A"):
            raise ValueError("body")
    assert repo.__dict__["_deferred_depth"] == 0


def test_only_the_outermost_block_reconciles():
    stub = StubReconciler(None)
    repo = Repo(stub)
    with repo.deferred_embeddings("A"):
        with repo.deferred_embeddings("B"):
            _queue(repo, 5)
        assert stub.calls == []
    assert stub.calls == [[5]]


# -- a note never outlives its block ---------------------------------------------------------------

def test_the_outermost_entry_clears_a_note_an_earlier_block_left():
    repo = Repo(StubReconciler(None))
    repo.__dict__["_reconcile_note"] = "Qdrant reconcile failed: left by the last source"
    with repo.deferred_embeddings("NEXT"):
        pass
    assert repo.pop_reconcile_note() is None


def test_source_two_does_not_inherit_the_note_of_source_one(tmp_path):
    stub = StubReconciler("Qdrant disk full")
    repo = Repo(stub)

    def source_one(website):
        _queue(repo, 11, 12)
        raise RuntimeError("source one blew up after queueing rows")

    with pytest.raises(RuntimeError, match="source one"):
        _service(repo, source_one).crawl_newsdetails("SRC1")
    stub.outcome = None
    _service(repo, lambda website: 0).crawl_newsdetails("SRC2")

    assert repo.log[-1] == ("complete", 3, 0, None), repo.log      # SRC2's row carries no note
    assert repo.pop_reconcile_note() is None


def test_a_failed_source_does_not_leave_its_note_on_the_repo():
    repo = Repo(StubReconciler("Qdrant down"))

    def body(website):
        _queue(repo, 1)
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _service(repo, body).crawl_newsdetails("SRC1")
    assert repo.pop_reconcile_note() is None


def test_a_batch_note_and_the_block_note_both_reach_the_crawl_log():
    stub = StubReconciler("first")
    repo = Repo(stub)

    def body(website):
        _queue(repo, 2)
        svc._reconcile_notes.append(repo.reconcile_index())     # what a saved batch does
        stub.outcome = "second"
        _queue(repo, 3)                                         # left for the block's exit
        return 1

    svc = _service(repo, body)
    svc.crawl_newsdetails("SRC1")
    (_, _, saved, note) = repo.log[-1]
    assert saved == 1
    assert note == ("Qdrant reconcile failed (rows stay queued): first; "
                    "Qdrant reconcile failed (rows stay queued): second")


# -- OPS-81: a full disk skips the reconcile -------------------------------------------------------

def test_a_full_disk_unwind_skips_the_reconcile_and_keeps_disk_full_in_the_crawl_log():
    stub = StubReconciler(RuntimeError("the reconcile must not run on a full disk"))
    repo = Repo(stub)

    def body(website):
        _queue(repo, 21, 22)
        raise DiskFullError("disk full saving batch 1 of SRC1: [Errno 28] No space left on device")

    with pytest.raises(DiskFullError):
        _service(repo, body).crawl_newsdetails("SRC1")
    assert stub.calls == [], "no lock file, no Postgres commit, no model load on a full disk"
    kind, _, message = repo.log[-1]
    assert kind == "failed" and "disk full saving batch 1" in message
    assert not repo.__dict__.get("_queued_chunk_ids"), "the rows stay queued in Postgres, not in this process"
    assert repo.__dict__["_deferred_depth"] == 0


def test_an_os_level_disk_full_error_skips_the_reconcile_too():
    stub = StubReconciler(None)
    repo = Repo(stub)
    with pytest.raises(OSError):
        with repo.deferred_embeddings("SRC1"):
            _queue(repo, 1)
            raise OSError(28, "No space left on device")
    assert stub.calls == []


def test_any_other_exception_still_reconciles_what_was_saved():
    stub = StubReconciler(None)
    repo = Repo(stub)
    with pytest.raises(ValueError):
        with repo.deferred_embeddings("SRC1"):
            _queue(repo, 31)
            raise ValueError("a bad batch")
    assert stub.calls == [[31]]


# -- reconcile_index never raises ------------------------------------------------------------------

@pytest.mark.parametrize("exc", [RuntimeError("model files missing"), MemoryError(), OSError("corrupt cache")])
def test_reconcile_index_turns_an_embedder_failure_into_a_note(exc, caplog):
    repo = Repo(StubReconciler(exc))
    _queue(repo, 1)
    with caplog.at_level(logging.ERROR):
        note = repo.reconcile_index()
    assert note.startswith("Qdrant reconcile failed (rows stay queued): " + type(exc).__name__)
    assert any(r.levelno == logging.ERROR for r in caplog.records)


def test_a_raising_lazy_embedder_is_a_note_and_the_body_exception_survives(monkeypatch):
    import langchain_community.embeddings as lc

    class Broken:
        def __init__(self, *a, **k):
            raise RuntimeError("corrupt HF cache")

    monkeypatch.setattr(lc, "HuggingFaceEmbeddings", Broken, raising=False)
    monkeypatch.setattr(index_reconciler, "resolve_model", lambda name: name)
    embed = index_reconciler.build_lazy_embedder()

    class EmbeddingReconciler(StubReconciler):
        def reconcile(self, chunk_ids=None):
            embed(["a paragraph"])          # the first embed loads MiniLM

    repo = Repo(EmbeddingReconciler())
    with pytest.raises(ValueError, match="the body's own"):
        with repo.deferred_embeddings("SRC1"):
            _queue(repo, 1)
            raise ValueError("the body's own error")
    assert repo.pop_reconcile_note() == "Qdrant reconcile failed (rows stay queued): RuntimeError: corrupt HF cache"


def test_a_run_lock_held_is_still_the_skipped_note(monkeypatch):
    repo = Repo(StubReconciler(None))
    _queue(repo, 1)

    @contextmanager
    def held():
        raise run_lock.RunLockHeld("held by pid 1")
        yield

    import newscrawler.infrastructure.repositories.dataflow.data_flow_repository_impl as impl
    monkeypatch.setattr(impl, "reconcile_lock", held)
    assert repo.reconcile_index().startswith("Qdrant reconcile skipped (rows stay queued, SYS-301)")


# -- the lazy embedder loads once ------------------------------------------------------------------

def test_two_threads_share_one_model_load(monkeypatch):
    import langchain_community.embeddings as lc

    built, gate = [], threading.Barrier(2)

    class Slow:
        def __init__(self, *a, **k):
            built.append(1)
            time.sleep(0.2)
            self.embed_documents = lambda texts: [[0.0]] * len(texts)

    monkeypatch.setattr(lc, "HuggingFaceEmbeddings", Slow, raising=False)
    monkeypatch.setattr(index_reconciler, "resolve_model", lambda name: name)
    embed = index_reconciler.build_lazy_embedder()
    results = []

    def go():
        gate.wait()
        results.append(embed(["x"]))

    threads = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in threads]
    [t.join(10) for t in threads]
    assert len(built) == 1, "two first calls both loaded MiniLM"
    assert results == [[[0.0]], [[0.0]]]


# ───────────────────────────────────── F1: the retired backend refuses ─────────────────────────────────────

@pytest.fixture
def web(monkeypatch):
    from newscrawler.web import app as app_mod
    monkeypatch.setattr(app_mod, "RAG_WARM_AT_STARTUP", False)
    return app_mod


@pytest.mark.parametrize("value", ["faiss", "fais"])
def test_health_is_a_503_under_a_retired_or_mistyped_backend(web, monkeypatch, value):
    monkeypatch.setenv("RAG_DENSE_BACKEND", value)
    monkeypatch.setattr(web, "_get_stats_ds", lambda: (_ for _ in ()).throw(AssertionError("stats read first")))
    monkeypatch.setattr(web, "_dense_health", lambda: {"dense": "ok", "dense_points": {}})
    payload = web._health_payload()
    assert payload["status"] == "degraded"
    assert payload["error"].startswith("ValueError: RAG_DENSE_BACKEND")
    assert "dense" not in payload


def test_health_stays_ok_on_the_default_backend(web, monkeypatch):
    monkeypatch.delenv("RAG_DENSE_BACKEND", raising=False)
    ds = SimpleNamespace(get_stats=lambda: {"total_articles": 1, "total_chunks": 2})
    monkeypatch.setattr(web, "_get_stats_ds", lambda: ds)
    monkeypatch.setattr(web, "_dense_health", lambda: {"dense": "ok", "dense_points": {}})
    assert web._health_payload()["status"] == "ok"


def _start(web):
    async def go():
        async with web._lifespan(web.app):
            return "up"
    return asyncio.run(go())


@pytest.mark.parametrize("value", ["faiss", "fais"])
def test_the_server_refuses_to_start_under_a_retired_or_mistyped_backend(web, monkeypatch, value):
    monkeypatch.setenv("RAG_DENSE_BACKEND", value)
    with pytest.raises(ValueError, match="RAG_DENSE_BACKEND"):
        _start(web)


def test_the_server_starts_on_the_default_backend(web, monkeypatch):
    monkeypatch.delenv("RAG_DENSE_BACKEND", raising=False)
    assert _start(web) == "up"


@pytest.mark.parametrize("with_l1", [True, False])
def test_the_newsletter_refuses_a_retired_backend_before_it_loads_minilm(monkeypatch, with_l1):
    import langchain_community.embeddings as lc

    from newscrawler.application import newsletter_app

    class Loaded:
        def __init__(self, *a, **k):
            raise AssertionError("MiniLM was loaded before the backend was checked")

    monkeypatch.setattr(lc, "HuggingFaceEmbeddings", Loaded, raising=False)
    monkeypatch.setenv("RAG_DENSE_BACKEND", "faiss")
    with pytest.raises(ValueError, match="retired in SYS-304"):
        newsletter_app.build_newsletter_service(with_l1=with_l1, client=MagicMock())


# ───────────────────────────────────── F4: the repair scripts reconcile ─────────────────────────────────────

class RecordingRepo:
    def __init__(self, note):
        self.note = note
        self.events = []

    @contextmanager
    def deferred_embeddings(self, website=None):
        self.events.append(("enter", website))
        try:
            yield self
        finally:
            self.events.append(("exit", website))

    def pop_reconcile_note(self):
        self.events.append(("pop",))
        note, self.note = self.note, None
        return note


def _load_script(name):
    path = os.path.join(REPO, "scripts", name + ".py")
    spec = importlib.util.spec_from_file_location("sys304_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_backfill_orphan_chunks_runs_inside_a_deferred_block_and_names_a_failed_reconcile(monkeypatch, caplog):
    mod = _load_script("backfill_orphan_chunks")
    repo = RecordingRepo("Qdrant reconcile failed (rows stay queued): down")
    session = MagicMock()
    session.execute.return_value.fetchall.return_value = [SimpleNamespace(sources="VIVA")]
    client = MagicMock()
    client.get_session.return_value.__enter__.return_value = session
    monkeypatch.setattr(mod, "SQLAlchemyClient", lambda: client)
    monkeypatch.setattr(mod, "DataFlowRepositoryImpl", lambda c: repo)
    monkeypatch.setattr(mod, "HierarchicalChunker", lambda: object())

    def rechunk(r, chunker, rows):
        repo.events.append(("rechunk",))
        return 1, 0, 0

    monkeypatch.setattr(mod, "rechunk_articles", rechunk)
    monkeypatch.setattr(run_lock, "refused_by_run_lock", lambda logger: False)
    with caplog.at_level(logging.WARNING):
        summary = mod.main(["--website", "VIVA"])
    assert summary["repaired"] == 1
    assert [e[0] for e in repo.events] == ["enter", "rechunk", "exit", "pop"]
    assert any(r.levelno == logging.WARNING and "Qdrant reconcile failed" in r.getMessage() for r in caplog.records)


def test_backfill_orphan_chunks_is_quiet_when_the_reconcile_is_clean(monkeypatch, caplog):
    mod = _load_script("backfill_orphan_chunks")
    repo = RecordingRepo(None)
    session = MagicMock()
    session.execute.return_value.fetchall.return_value = [SimpleNamespace(sources="VIVA")]
    client = MagicMock()
    client.get_session.return_value.__enter__.return_value = session
    monkeypatch.setattr(mod, "SQLAlchemyClient", lambda: client)
    monkeypatch.setattr(mod, "DataFlowRepositoryImpl", lambda c: repo)
    monkeypatch.setattr(mod, "HierarchicalChunker", lambda: object())
    monkeypatch.setattr(mod, "rechunk_articles", lambda r, c, rows: (1, 0, 0))
    monkeypatch.setattr(run_lock, "refused_by_run_lock", lambda logger: False)
    with caplog.at_level(logging.WARNING):
        mod.main([])
    assert not [r for r in caplog.records if "reconcile" in r.getMessage().lower()]


def test_store_repair_rechunk_names_a_failed_or_skipped_reconcile(monkeypatch, caplog):
    repo = RecordingRepo("Qdrant reconcile skipped (rows stay queued, SYS-301): held")
    session = MagicMock()
    session.execute.return_value.fetchall.return_value = [1, 2]
    client = MagicMock()
    client.get_session.return_value.__enter__.return_value = session
    monkeypatch.setattr(store_repair, "rechunk_articles", lambda r, c, rows, group_size=1: (len(rows), 0, 0))
    with caplog.at_level(logging.WARNING, logger=store_repair.logger.name):
        out = store_repair.rechunk(client, "VIVA", 1, None, make_repo=lambda c: repo)
    assert out == (2, 0, 0, 0)
    assert [e[0] for e in repo.events] == ["enter", "exit", "pop", "enter", "exit", "pop"]
    assert any("Qdrant reconcile skipped" in r.getMessage() and "VIVA" in r.getMessage() for r in caplog.records)


# ───────────────────────────────────── F7: an evasion-resistant FAISS guard ─────────────────────────────────────

FAISS_NAMES = frozenset({
    "FaissChunkSearchRepository", "FAISSNewsDataSource", "ChunkFAISSDatasource", "VECTOR_DB_NAME_L1",
    "VECTOR_DB_NAME_L2", "write_index",
})
NULL_EMBEDDING = re.compile(r"embedding_id(\.name\})?\s+IS\s+NULL", re.IGNORECASE)


def _folded(node):
    """The string a node evaluates to when it is built from constants ('fa' + 'iss'), else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _folded(node.left), _folded(node.right)
        if left is not None and right is not None:
            return left + right
    if isinstance(node, ast.JoinedStr) and all(isinstance(v, ast.Constant) for v in node.values):
        return "".join(v.value for v in node.values)
    return None


def _is_faiss_module(name):
    return any(part.lower().startswith("faiss") for part in name.split("."))


def _is_embedding_id(node):
    return (isinstance(node, ast.Attribute) and node.attr == "embedding_id") or (
        isinstance(node, ast.Name) and node.id == "embedding_id")


def _is_none(node):
    return isinstance(node, ast.Constant) and node.value is None


def faiss_violations(source):
    """Every way a module can reach the FAISS store or read NULL as 'not embedded', as 'L<line> what'."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")     # old scripts' invalid escape sequences
        tree = ast.parse(source)
    found = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Import):
            found += [f"L{line} import {a.name}" for a in node.names if _is_faiss_module(a.name)]
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            names = [a.name for a in node.names]
            if _is_faiss_module(mod) or any(n == "FAISS" or n.lower() in ("faiss", "faiss_cpu") for n in names):
                found.append(f"L{line} from {mod} import {', '.join(names)}")
            found += [f"L{line} imports {n}" for n in names if n in FAISS_NAMES]
        elif isinstance(node, ast.Call):
            func = node.func
            dynamic = (isinstance(func, ast.Attribute) and func.attr == "import_module") or (
                isinstance(func, ast.Name) and func.id in ("__import__", "import_module"))
            if dynamic and node.args:
                target = _folded(node.args[0])
                if target is not None and _is_faiss_module(target):
                    found.append(f"L{line} dynamic import {target}")
            if isinstance(func, ast.Name) and func.id == "getattr" and len(node.args) >= 2:
                attr = _folded(node.args[1])
                if attr == "FAISS" or attr in FAISS_NAMES:
                    found.append(f"L{line} getattr {attr}")
            if isinstance(func, ast.Attribute) and func.attr in ("is_", "isnot", "is_not") and node.args:
                if func.attr == "is_" and _is_embedding_id(func.value) and _is_none(node.args[0]):
                    found.append(f"L{line} embedding_id.is_(None)")
        elif isinstance(node, ast.Attribute):
            if node.attr == "FAISS" or node.attr in FAISS_NAMES:
                found.append(f"L{line} .{node.attr}")
        elif isinstance(node, ast.Name):
            if node.id in FAISS_NAMES:
                found.append(f"L{line} {node.id}")
        elif isinstance(node, ast.Compare):
            operands = [node.left] + list(node.comparators)
            if any(isinstance(op, (ast.Eq, ast.Is)) for op in node.ops) and any(
                    _is_embedding_id(o) for o in operands) and any(_is_none(o) for o in operands):
                found.append(f"L{line} embedding_id == None")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if NULL_EMBEDDING.search(node.value):
                found.append(f"L{line} embedding_id IS NULL (string)")
        elif isinstance(node, ast.JoinedStr):
            if NULL_EMBEDDING.search(ast.get_source_segment(source, node) or ""):
                found.append(f"L{line} embedding_id IS NULL (f-string)")
    return found


def _tracked_modules():
    for top in ("newscrawler", "scripts"):
        for root, dirs, files in os.walk(os.path.join(REPO, top)):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "experiments")]
            for name in files:
                if name.endswith(".py"):
                    path = os.path.join(root, name)
                    yield os.path.relpath(path, REPO).replace("\\", "/"), path


def test_the_ast_guard_finds_no_faiss_store_and_no_null_embedding_read_on_head():
    hits, scanned = {}, 0
    for rel, path in _tracked_modules():
        with open(path, encoding="utf-8") as fh:
            found = faiss_violations(fh.read())
        scanned += 1
        if found:
            hits[rel] = found
    assert scanned > 250, f"scanned only {scanned} modules"
    detail = "\n".join(f"{rel}: {', '.join(found)}" for rel, found in sorted(hits.items()))
    assert not hits, f"{len(hits)} module(s) reach the FAISS store:\n{detail}"


@pytest.mark.parametrize("source", [
    "import importlib\nm = importlib.import_module('faiss')\n",
    "m = __import__('faiss')\n",
    "import importlib\nm = importlib.import_module('fa' + 'iss')\n",
    "import importlib\nm = importlib.import_module('langchain_community.vectorstores.faiss')\n",
    "from langchain_community import vectorstores\nv = vectorstores.FAISS\n",
    "import langchain_community.vectorstores as v\nv.FAISS.load_local('x')\n",
    "from langchain_community.vectorstores.faiss import *\n",
    "from langchain_community.vectorstores import faiss as f\n",
    "import langchain_community.vectorstores.faiss\n",
    "import faiss_cpu\n",
    "m = getattr(v, 'FAI' + 'SS')\n",
    "from a.faiss_chunk_search_repository import FaissChunkSearchRepository\n",
    "x = FaissChunkSearchRepository({}, None)\n",
    "from a import FAISSNewsDataSource\n",
    "x = a.ChunkFAISSDatasource\n",
    "n = VECTOR_DB_NAME_L1\n",
    "faiss.write_index(i, 'f')\n",
    "q = select(ChunksTable).where(ChunksTable.embedding_id.is_(None))\n",
    "q = select(ChunksTable).where(ChunksTable.embedding_id == None)\n",
    "q = select(ChunksTable).where(None == ChunksTable.embedding_id)\n",
    "sql = '''SELECT 1 FROM chunks\n WHERE embedding_id\n   IS NULL'''\n",
    "sql = ('SELECT 1 FROM chunks WHERE embedding_id '\n       'IS NULL')\n",
    "sql = f'WHERE {c.embedding_id.name} IS NULL'.lower()\n",
])
def test_the_ast_guard_catches_each_evasion(source):
    assert faiss_violations(source), source


@pytest.mark.parametrize("source", [
    "# FAISS is retired\n",
    "x = 'faiss store retired'\n",
    "import numpy\n",
    "from langchain_community.vectorstores import Chroma\n",
    "import importlib\nm = importlib.import_module('numpy')\n",
    "q = select(T).where(T.embedding_id.isnot(None))\n",
    "q = select(T).where(T.embedding_id == 'abc')\n",
    "sql = 'SELECT embedding_id FROM chunks'\n",
    "w = open('index.faiss.bak')\n",
    "write = 1\n",
])
def test_the_ast_guard_leaves_other_code_alone(source):
    assert faiss_violations(source) == [], source
