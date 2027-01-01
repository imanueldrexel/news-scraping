"""SYS-304 (#638, ADR-040 P2-c): the crawl and the maintained scripts stop writing FAISS.

AC1 scans newscrawler/ and scripts/ for the FAISS store; AC2 runs the crawl's save path
(DataFlowRepositoryImpl.save_chunk_data and the deferred block) over in-memory fakes: a chunk table
with the DO NOTHING insert and its enqueue, and the real IndexReconciler.reconcile loop over a fake
queue. No DB, no network, no model. AC3 is tests/integration/test_sys304_acceptance.py; AC4 is a live run.
"""
import ast
import hashlib
import importlib
import os
import re
import warnings
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.domain.dtos.dataflow.details.chunk_dto import ChunkDTO
from newscrawler.infrastructure.repositories.dataflow.data_flow_repository_impl import DataFlowRepositoryImpl
from newscrawler.tools import run_lock
from newscrawler.tools.index_reconciler import IndexReconciler

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---------------------------------------------------------------- AC1: the scan

NAMES = re.compile(r"\b(ChunkFAISSDatasource|index_generation|VECTOR_DB_NAME_L1|VECTOR_DB_NAME_L2)\b")
FAISS_DIR = "newscrawler/infrastructure/datasource/dataflow/write/faiss"
DELETED_FILES = [
    f"{FAISS_DIR}/chunk_faiss_data_source.py",
    f"{FAISS_DIR}/index_generation.py",
    f"{FAISS_DIR}/faiss_news_data_source.py",
    f"{FAISS_DIR}/l1_search.py",
    f"{FAISS_DIR}/__init__.py",
    "newscrawler/infrastructure/repositories/chunk_search/faiss_chunk_search_repository.py",
    "scripts/backfill_qdrant.py",
    "scripts/shadow_rag_parity.py",
    "scripts/backfill_pending_embeddings.py",
    "scripts/repair_faiss_posted_at.py",
    "scripts/recrawl_faiss_orphans.py",
    "scripts/reset_faiss_index.py",
    # Owner D5/D6: scripts whose every input is a FAISS store
    "scripts/repair_store_consistency.py",
    "scripts/fix_rejected_filter_with_faiss_evidence.py",
    "scripts/backfill_sitemap_crawl_status.py",
]


def faiss_imports(tree):
    """(line, module) for `import faiss`, `from faiss ...` and LangChain's `FAISS` import."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(node.lineno, a.name) for a in node.names if a.name.split(".")[0] == "faiss"]
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod.split(".")[0] == "faiss" or (
                    mod.startswith("langchain") and any(a.name == "FAISS" for a in node.names)):
                out.append((node.lineno, mod))
    return out


def scan_source(source):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # old scripts' invalid escape sequences
        tree = ast.parse(source)
    found = [f"L{line} import {mod}" for line, mod in faiss_imports(tree)]
    for number, line in enumerate(source.splitlines(), 1):
        found += [f"L{number} {m.group(1)}" for m in NAMES.finditer(line)]
    return found


def _python_files(*tops):
    for top in tops:
        for root, dirs, files in os.walk(os.path.join(REPO, top)):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if name.endswith(".py"):
                    path = os.path.join(root, name)
                    rel = os.path.relpath(path, REPO).replace("\\", "/")
                    if not rel.startswith("scripts/experiments/"):
                        yield rel, path


def _scan_repo():
    hits, scanned = {}, 0
    for rel, path in _python_files("newscrawler", "scripts"):
        with open(path, encoding="utf-8") as fh:
            found = scan_source(fh.read())
        scanned += 1
        if found:
            hits[rel] = found
    return hits, scanned


def test_ac1_no_module_imports_faiss_or_names_the_faiss_store():
    hits, scanned = _scan_repo()
    assert scanned > 250, f"scanned only {scanned} modules"
    detail = "\n".join(f"{rel}: {', '.join(found)}" for rel, found in sorted(hits.items()))
    assert not hits, f"{len(hits)} module(s) import faiss or name the FAISS store (ADR-040 P2-c):\n{detail}"


@pytest.mark.parametrize("source", [
    "import faiss\n",
    "import faiss.contrib\n",
    "from faiss import IndexFlatL2\n",
    "from langchain_community.vectorstores import FAISS\n",
    "from langchain.vectorstores import FAISS as F\n",
    "x = ChunkFAISSDatasource()\n",
    "from a.b import index_generation\n",
    "from a import VECTOR_DB_NAME_L1\n",
    "p = VECTOR_DB_NAME_L2\n",
    "s = 'ChunkFAISSDatasource'\n",
    "# index_generation was here\n",
    '"""docstring naming VECTOR_DB_NAME_L1"""\n',
])
def test_ac1_the_scan_catches_each_form(source):
    assert scan_source(source), source


@pytest.mark.parametrize("source", [
    "# FAISS is retired\n",
    "x = 'faiss store retired'\n",
    "import numpy\n",
    "from langchain_community.vectorstores import Chroma\n",
    "newindex_generation = 1\n",
])
def test_ac1_the_scan_leaves_other_text_alone(source):
    assert scan_source(source) == [], source


def test_ac1_the_deleted_files_are_gone():
    present = [rel for rel in DELETED_FILES if os.path.exists(os.path.join(REPO, rel))]
    assert not present, f"deleted by SYS-304: {present}"
    leftover = os.path.join(REPO, FAISS_DIR)
    assert not os.path.isdir(leftover) or not [f for f in os.listdir(leftover) if f.endswith(".py")]


def test_ac1_the_legacy_faiss_datasource_test_is_gone():
    assert not os.path.exists(os.path.join(REPO, "tests", "test_faiss_data_source.py"))


def test_ac1_the_vector_writer_guard_is_the_writer_test():
    from tests.unit import test_vector_writer_guard as guard

    guard.test_no_module_but_the_reconciler_writes_the_vector_index()


def test_ac1_run_lock_tests_keep_runlock_without_the_faiss_marker_scan():
    path = os.path.join(REPO, "tests", "unit", "test_run_lock.py")
    with open(path, encoding="utf-8") as fh:
        source = fh.read()
    tree = ast.parse(source)
    assigned = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets
                if isinstance(t, ast.Name)}
    classes = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    assert "FAISS_WRITER_MARKERS" not in assigned
    assert "chunk_faiss" not in source and "index_generation" not in source
    assert {"TestLock", "TestReusedPid"} <= classes


# ---------------------------------------------------------------- AC2: the save path

SAVED_SITEMAP, TERMINAL_SITEMAP = 501, 400
T0 = datetime(2026, 12, 1)


class Store:
    """chunks, sitemaps and chunk_index_queue, with the enqueue the SYS-293 triggers do."""

    def __init__(self):
        self.tick = 0
        self.chunks = {}
        self.sitemaps = {SAVED_SITEMAP: ("VIVA", None, 0), TERMINAL_SITEMAP: ("VIVA", "rejected_filter", 0)}
        self.queue = {}
        self.next_id = 9001

    def enqueue(self, chunk_id, level):
        self.tick += 1
        self.queue[chunk_id] = (level, T0 + timedelta(days=7, seconds=self.tick))


class ChunkTable:
    """SQLAlchemyChunkDataSource over the Store: DO NOTHING on the unique key, in-transaction enqueue."""

    def __init__(self, store):
        self.store = store
        self.models = []

    def get_existing_sitemap_level_pairs(self, sitemap_ids):
        return {(c.sitemap_id, c.chunk_level) for c in self.store.chunks.values() if c.sitemap_id in set(sitemap_ids)}

    def save_chunks(self, models):
        ids = []
        for m in models:
            self.models.append(m)
            key = (m.sitemap_id, m.chunk_level, m.chunk_index)
            if any((c.sitemap_id, c.chunk_level, c.chunk_index) == key for c in self.store.chunks.values()):
                continue
            cid = self.store.next_id
            self.store.next_id += 1
            self.store.chunks[cid] = SimpleNamespace(
                sitemap_id=m.sitemap_id, chunk_level=m.chunk_level, chunk_index=m.chunk_index,
                text_content=m.text_content, embedding_id=m.embedding_id, chunk_status=m.chunk_status)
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


def _chunk(sid, level, idx=0, **kw):
    return ChunkDTO(sitemap_id=sid, chunk_level=level, chunk_index=idx, chunk_total=1, is_first_chunk=True,
                    is_last_chunk=True, text_content=f"new {sid}-{level}-{idx}", token_count=3, title="h",
                    source="VIVA", category="berita", posted_at=20261209, **kw)


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(run_lock, "LOCK_PATH", str(tmp_path / ".scheduled_crawl.lock"))
    store, qdrant, embedded = Store(), Qdrant(), []
    repo = DataFlowRepositoryImpl.__new__(DataFlowRepositoryImpl)
    repo.sql_alchemy_chunk_datasource = ChunkTable(store)
    repo.news_data_source = Sitemaps()
    repo.index_reconciler = FakeQueueReconciler(store, qdrant, embedded)
    return SimpleNamespace(store=store, qdrant=qdrant, embedded=embedded, repo=repo,
                           table=repo.sql_alchemy_chunk_datasource)


def test_ac2_new_rows_have_null_embedding_id_and_status_embedded_and_are_queued(world):
    returned = world.repo.save_chunk_data([_chunk(SAVED_SITEMAP, 1), _chunk(SAVED_SITEMAP, 2)])

    assert returned == [SAVED_SITEMAP]
    assert len(world.table.models) == 2
    assert all(m.embedding_id is None and m.chunk_status == "embedded" for m in world.table.models)
    assert sorted(world.store.queue) == [9001, 9002]
    assert world.repo.__dict__["_queued_chunk_ids"] == {9001, 9002}


def test_ac2_a_dto_that_arrives_pending_is_still_saved_embedded_with_no_embedding_id(world):
    dto = _chunk(SAVED_SITEMAP, 1, embedding_id="stale-uuid", chunk_status="pending_embedding")

    world.repo.save_chunk_data([dto])

    (model,) = world.table.models
    assert model.embedding_id is None and model.chunk_status == "embedded"


def test_ac2_an_existing_key_inserts_no_row_but_still_returns_its_sitemap_id(world):
    world.repo.save_chunk_data([_chunk(SAVED_SITEMAP, 1), _chunk(SAVED_SITEMAP, 2)])
    world.repo.__dict__.pop("_queued_chunk_ids")
    rows_before, queue_before = dict(world.store.chunks), dict(world.store.queue)

    # the prefilter (a level already has rows) and the table's DO NOTHING both hold
    assert world.repo.save_chunk_data([_chunk(SAVED_SITEMAP, 1), _chunk(SAVED_SITEMAP, 2)]) == [SAVED_SITEMAP]
    world.table.get_existing_sitemap_level_pairs = lambda ids: set()
    assert world.repo.save_chunk_data([_chunk(SAVED_SITEMAP, 1), _chunk(SAVED_SITEMAP, 2)]) == [SAVED_SITEMAP]

    assert world.store.chunks == rows_before and world.store.queue == queue_before
    assert not world.repo.__dict__.get("_queued_chunk_ids")


def test_ac2_a_level_with_any_row_counts_as_saved_whatever_its_embedding_id(world):
    world.store.chunks[1] = SimpleNamespace(sitemap_id=SAVED_SITEMAP, chunk_level=1, chunk_index=0,
                                            text_content="t", embedding_id=None, chunk_status="embedded")

    world.repo.save_chunk_data([_chunk(SAVED_SITEMAP, 1), _chunk(SAVED_SITEMAP, 2)])

    assert [(m.sitemap_id, m.chunk_level) for m in world.table.models] == [(SAVED_SITEMAP, 2)]


def test_ac2_each_new_chunk_is_embedded_once_and_only_by_the_reconciler(world):
    with world.repo.deferred_embeddings("VIVA"):
        world.repo.save_chunk_data([_chunk(SAVED_SITEMAP, 1), _chunk(SAVED_SITEMAP, 2)])
        assert world.embedded == []          # nothing embeds while the crawl saves
        assert sorted(world.store.queue) == [9001, 9002]

    assert sorted(world.embedded) == ["new 501-1-0", "new 501-2-0"]
    assert sorted(world.qdrant.upserted) == [9001, 9002]
    assert world.store.queue == {}
    assert world.repo.pop_reconcile_note() is None

    with world.repo.deferred_embeddings("VIVA"):   # a retried batch embeds nothing again
        world.repo.save_chunk_data([_chunk(SAVED_SITEMAP, 1), _chunk(SAVED_SITEMAP, 2)])
    assert sorted(world.embedded) == ["new 501-1-0", "new 501-2-0"]
    assert sorted(world.qdrant.upserted) == [9001, 9002]


def test_ac2_the_sys54_discard_deletes_rows_and_the_reconciler_deletes_the_points(world):
    for cid, level in ((8001, 1), (8002, 2)):
        world.store.chunks[cid] = SimpleNamespace(sitemap_id=TERMINAL_SITEMAP, chunk_level=level, chunk_index=0,
                                                  text_content="t", embedding_id=None, chunk_status="embedded")

    with world.repo.deferred_embeddings("VIVA"):
        assert world.repo.discard_terminal_embeddings("VIVA") == 2

    assert world.store.chunks == {}
    assert sorted(world.qdrant.deleted) == [8001, 8002]
    assert world.store.queue == {} and world.embedded == []


def test_ac2_the_repository_builds_no_faiss_and_loads_no_model_before_an_upsert(tmp_path, monkeypatch):
    import langchain_community.embeddings as lce
    from newscrawler.tools import index_reconciler

    loaded = []

    class Boom:
        def __init__(self, *a, **kw):
            loaded.append(kw.get("model_name"))
            raise AssertionError("MiniLM loaded while the repository was built")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(lce, "HuggingFaceEmbeddings", Boom)
    try:
        legacy = importlib.import_module(
            "newscrawler.infrastructure.datasource.dataflow.write.faiss.chunk_faiss_data_source")
    except ImportError:
        legacy = None
    if legacy is not None:
        monkeypatch.setattr(legacy, "HuggingFaceEmbeddings", Boom)
    monkeypatch.setattr(index_reconciler, "build_qdrant_repository", lambda **kw: MagicMock())

    repo = DataFlowRepositoryImpl(MagicMock())

    assert loaded == []
    assert not hasattr(repo, "chunk_faiss_datasource")
    assert not os.path.exists(tmp_path / "NEWS_L1") and not os.path.exists(tmp_path / "NEWS_L2")
    assert callable(repo.index_reconciler.embed_documents)
    assert repo.newsletter_generator._embed_documents is repo.index_reconciler.embed_documents


def test_ac2_save_chunks_is_insert_do_nothing_with_the_enqueue_in_the_same_session():
    from sqlalchemy.dialects import postgresql

    from newscrawler.infrastructure.datasource.dataflow.model.chunk_model import ChunkModel
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
        SQLAlchemyChunkDataSource,
    )

    session = MagicMock()
    session.execute.return_value.fetchall.return_value = [(11, 1), (12, 2)]
    client = MagicMock()
    client.get_session.return_value.__enter__.return_value = session
    models = [ChunkModel(sitemap_id=1, chunk_level=lvl, chunk_index=0, chunk_total=1, is_first_chunk=True,
                         is_last_chunk=True, text_content="t", token_count=1, embedding_id=None,
                         chunk_status="embedded") for lvl in (1, 2)]

    assert SQLAlchemyChunkDataSource(client).save_chunks(models) == [11, 12]

    executed = [" ".join(str(c.args[0].compile(dialect=postgresql.dialect()) if hasattr(c.args[0], "compile")
                           else c.args[0]).split()) for c in session.execute.call_args_list]
    assert "ON CONFLICT (sitemap_id, chunk_level, chunk_index) DO NOTHING" in executed[0]
    assert "RETURNING chunks.chunk_id, chunks.chunk_level" in executed[0]
    assert "DO UPDATE" not in executed[0]
    enqueue = [i for i, sql in enumerate(executed) if "INSERT INTO chunk_index_queue" in sql]
    assert enqueue and enqueue[0] > 0
    names = [c[0] for c in session.method_calls]
    assert names.index("commit") > len(names) - 2   # nothing after the commit but the context exit
    assert session.commit.call_count == 1
    assert session.execute.call_count == len(executed)


def test_ac2_an_existing_key_returns_no_chunk_id_from_save_chunks():
    from newscrawler.infrastructure.datasource.dataflow.model.chunk_model import ChunkModel
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
        SQLAlchemyChunkDataSource,
    )

    session = MagicMock()
    session.execute.return_value.fetchall.return_value = []   # DO NOTHING: no row returned
    client = MagicMock()
    client.get_session.return_value.__enter__.return_value = session
    model = ChunkModel(sitemap_id=1, chunk_level=1, chunk_index=0, chunk_total=1, is_first_chunk=True,
                       is_last_chunk=True, text_content="t", token_count=1, embedding_id=None,
                       chunk_status="embedded")

    assert SQLAlchemyChunkDataSource(client).save_chunks([model]) == []
    assert session.execute.call_count == 1   # nothing enqueued


def test_ac2_the_existing_pairs_query_counts_any_row_not_only_embedded_ones():
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
        SQLAlchemyChunkDataSource,
    )

    session = MagicMock()
    session.execute.return_value.fetchall.return_value = [(5, 1)]
    client = MagicMock()
    client.get_session.return_value.__enter__.return_value = session

    assert SQLAlchemyChunkDataSource(client).get_existing_sitemap_level_pairs([5]) == {(5, 1)}

    sql = " ".join(str(session.execute.call_args[0][0]).split())
    assert "DISTINCT sitemap_id, chunk_level" in sql
    assert "HAVING" not in sql and "embedding_id" not in sql


def test_ac2_no_reader_of_embedding_id_is_null():
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
        SQLAlchemyChunkDataSource,
    )

    for name in ("load_unembedded_chunks", "set_embedding_ids", "count_unembedded"):
        assert not hasattr(SQLAlchemyChunkDataSource, name), name
    import scripts.run_scheduled_crawl as rsc

    assert not hasattr(rsc, "null_embedding_by_source")
    reads_null = re.compile(r"embedding_id(\.name\})?\s+IS\s+NULL", re.IGNORECASE)
    found = []
    for rel, path in _python_files("newscrawler", "scripts"):
        with open(path, encoding="utf-8") as fh:
            for number, line in enumerate(fh, 1):
                if reads_null.search(line):
                    found.append(f"{rel}:{number}: {line.strip()}")
    assert not found, "a reader of embedding_id IS NULL:\n" + "\n".join(found)


MARK_ATTEMPTED_SHA256 = "8cc0ad33787566756aabe0323d8ec1dc72ea7f2b1f8b5f20bf3e08eb98f07133"


def test_ac2_mark_attempted_wiring_passes_unchanged():
    path = os.path.join(REPO, "tests", "unit", "test_mark_attempted_wiring.py")
    with open(path, "rb") as fh:
        digest = hashlib.sha256(fh.read().replace(b"\r\n", b"\n")).hexdigest()
    assert digest == MARK_ATTEMPTED_SHA256, "tests/unit/test_mark_attempted_wiring.py changed (AC2: unchanged)"
    import pytest as _pytest

    assert _pytest.main(["-q", "-p", "no:cacheprovider", "-p", "no:randomly", path]) == 0
