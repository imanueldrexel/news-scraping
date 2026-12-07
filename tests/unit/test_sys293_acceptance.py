"""SYS-293 (#606) AC2/AC3/AC4: unit acceptance tests for single reconciler, CLI, and dual-write crawl wiring."""
import importlib
import importlib.util
import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from newscrawler.core.importance_filter import FilterDecision
from newscrawler.domain.dtos.dataflow.details.chunk_dto import ChunkDTO
from newscrawler.domain.dtos.dataflow.details.news_details_dto import NewsDetailsDTO
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkPoint,
    ChunkSearchRepository,
    ChunkSearchUnavailable,
    EncoderMismatchError,
)
from newscrawler.domain.services.crawler_service_impl import CrawlerServiceImpl
from newscrawler.infrastructure.datasource.dataflow.model.chunk_model import ChunkModel
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
    SQLAlchemyChunkDataSource,
)
from newscrawler.infrastructure.datasource.scrapers.crawler import NewsDetailsBatch
from newscrawler.infrastructure.repositories.dataflow.data_flow_repository_impl import (
    DataFlowRepositoryImpl,
)
from newscrawler.tools import run_lock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _import_reconciler():
    try:
        return importlib.import_module("newscrawler.tools.index_reconciler")
    except ImportError:
        return None


def _load_reconcile_script():
    path = os.path.join(REPO_ROOT, "scripts", "reconcile_index.py")
    assert os.path.isfile(path), f"Missing {path}"
    spec = importlib.util.spec_from_file_location("reconcile_index", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeChunkSearch(ChunkSearchRepository):
    def __init__(self, existing_vectors=None, fail_on=None):
        self.existing_vectors = dict(existing_vectors or {})  # (level, chunk_id) -> vector
        self.fail_on = fail_on
        self.upserts = []
        self.payload_updates = []
        self.deletes = []
        self.ensured = False

    def ensure_collections(self):
        if self.fail_on is not None:
            raise self.fail_on
        self.ensured = True

    def search(self, level, vector, k, filters=None):
        return []

    def vectors(self, level, chunk_ids):
        if self.fail_on is not None:
            raise self.fail_on
        return {cid: self.existing_vectors[(level, cid)] for cid in chunk_ids if (level, cid) in self.existing_vectors}

    def lead_vectors(self, sitemap_ids):
        return {}

    def upsert(self, level, points):
        if self.fail_on is not None:
            raise self.fail_on
        self.upserts.append((level, list(points)))

    def delete(self, level, chunk_ids):
        if self.fail_on is not None:
            raise self.fail_on
        self.deletes.append((level, list(chunk_ids)))

    def set_payload(self, level, points):
        if self.fail_on is not None:
            raise self.fail_on
        self.payload_updates.append((level, list(points)))

    def scroll(self, level, page=None, limit=1000):
        raise NotImplementedError

    def count(self, level):
        return 0

    def health(self):
        return "ok"


class _FakeResult:
    def __init__(self, rows=None, scalar_val=None):
        self._rows = list(rows or [])
        self._scalar = scalar_val

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._scalar


class _FakeReconcilerDB:
    def __init__(self, queue_rows, chunk_rows):
        self.queue = {r.chunk_id: r for r in queue_rows}
        self.chunks = {r.chunk_id: r for r in chunk_rows}
        self.executed_sql = []
        self.commits = 0

    def get_session(self):
        db = self

        class _Sess:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                q = " ".join(str(sql).split())
                db.executed_sql.append((q, params))
                if "COUNT(*)" in q and "FROM chunk_index_queue" in q:
                    if not db.queue:
                        return _FakeResult([(0, None)])
                    oldest = min(r.enqueued_at for r in db.queue.values())
                    return _FakeResult([(len(db.queue), oldest)])
                if "FROM chunk_index_queue" in q and "SELECT" in q:
                    rows = sorted(db.queue.values(), key=lambda r: (r.enqueued_at, r.chunk_id))
                    if params and "ids" in params:
                        ids = set(params["ids"])
                        rows = [r for r in rows if r.chunk_id in ids]
                    limit = int((params or {}).get("limit", len(rows) or 100))
                    return _FakeResult(rows[:limit])
                if "FROM chunks" in q:
                    ids = set((params or {}).get("ids") or [])
                    return _FakeResult([r for cid, r in db.chunks.items() if cid in ids])
                if "DELETE FROM chunk_index_queue" in q:
                    items = params if isinstance(params, list) else [params]
                    for p in items:
                        cur = db.queue.get(p["chunk_id"])
                        if cur is not None and cur.enqueued_at == p["enqueued_at"]:
                            del db.queue[p["chunk_id"]]
                    return _FakeResult()
                return _FakeResult()

            def commit(self):
                db.commits += 1

        return _Sess()


def test_ac2_reconciler_upsert_set_payload_delete_and_no_chunk_status_change():
    mod = _import_reconciler()
    assert mod is not None, "newscrawler.tools.index_reconciler does not exist"

    t0 = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    queue_rows = [
        SimpleNamespace(chunk_id=10, chunk_level=2, enqueued_at=t0),
        SimpleNamespace(chunk_id=20, chunk_level=2, enqueued_at=t0 + timedelta(seconds=1)),
        SimpleNamespace(chunk_id=30, chunk_level=1, enqueued_at=t0 + timedelta(seconds=2)),
        SimpleNamespace(chunk_id=40, chunk_level=2, enqueued_at=t0 + timedelta(seconds=3)),
    ]
    chunk_rows = [
        SimpleNamespace(
            chunk_id=10, sitemap_id=100, chunk_level=2, text_content="live new text",
            posted_at=20261207, sources="KOMPAS", crawl_status="saved", fetch_failures=0,
            articles_id=500, topic="ekonomi",
        ),
        SimpleNamespace(
            chunk_id=20, sitemap_id=101, chunk_level=2, text_content="live existing text",
            posted_at=20261207, sources="DETIK", crawl_status="saved", fetch_failures=0,
            articles_id=501, topic="politik",
        ),
        # chunk 30 is missing from chunks table
        # chunk 40 has a terminal sitemap (rejected_filter, no article)
        SimpleNamespace(
            chunk_id=40, sitemap_id=102, chunk_level=2, text_content="rejected text",
            posted_at=20261207, sources="CNBC", crawl_status="rejected_filter", fetch_failures=0,
            articles_id=None, topic=None,
        ),
    ]
    db = _FakeReconcilerDB(queue_rows, chunk_rows)
    repo = _FakeChunkSearch(existing_vectors={(2, 20): [0.2] * 384})
    embedded_texts = []

    def fake_embed(texts):
        embedded_texts.extend(texts)
        return [[0.5] * 384 for _ in texts]

    reconciler = mod.IndexReconciler(db, repo, fake_embed, batch_size=10)
    res = reconciler.reconcile()

    assert res.error is None
    assert res.upserted == 1
    assert res.payload_updated == 1
    assert res.deleted == 2
    assert res.remaining == 0
    assert db.queue == {}

    assert embedded_texts == ["live new text"]
    assert len(repo.upserts) == 1
    lvl_u, pts_u = repo.upserts[0]
    assert lvl_u == 2 and len(pts_u) == 1
    assert isinstance(pts_u[0], ChunkPoint)
    assert pts_u[0].chunk_id == 10 and pts_u[0].topic == "ekonomi" and pts_u[0].source == "KOMPAS"

    assert len(repo.payload_updates) == 1
    lvl_p, pts_p = repo.payload_updates[0]
    assert lvl_p == 2 and [p.chunk_id for p in pts_p] == [20]
    assert pts_p[0].topic == "politik"

    deletes_by_lvl = {lvl: set(ids) for lvl, ids in repo.deletes}
    assert deletes_by_lvl == {1: {30}, 2: {40}}

    for sql, _ in db.executed_sql:
        assert "UPDATE chunks" not in sql and "chunk_status" not in sql


@pytest.mark.parametrize("err", [
    ChunkSearchUnavailable("qdrant down"),
    EncoderMismatchError("wrong encoder"),
])
def test_ac2_reconciler_leaves_queue_intact_on_outage_and_encoder_mismatch(err):
    mod = _import_reconciler()
    assert mod is not None, "newscrawler.tools.index_reconciler does not exist"

    t0 = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    queue_rows = [SimpleNamespace(chunk_id=10, chunk_level=2, enqueued_at=t0)]
    chunk_rows = [
        SimpleNamespace(
            chunk_id=10, sitemap_id=100, chunk_level=2, text_content="text",
            posted_at=20261207, sources="KOMPAS", crawl_status="saved", fetch_failures=0,
            articles_id=500, topic="ekonomi",
        ),
    ]
    db = _FakeReconcilerDB(queue_rows, chunk_rows)
    repo = _FakeChunkSearch(fail_on=err)
    reconciler = mod.IndexReconciler(db, repo, lambda texts: [[0.1] * 384 for _ in texts])

    res = reconciler.reconcile()
    assert res.error is not None
    assert 10 in db.queue
    assert not any("DELETE FROM chunk_index_queue" in sql for sql, _ in db.executed_sql)


def _live_foreign_pid():
    import psutil

    mine = {os.getpid(), os.getppid()}
    for p in psutil.process_iter(["pid"]):
        if p.info["pid"] not in mine and p.info["pid"] > 4:
            return p.info["pid"]
    raise RuntimeError("no foreign process found")


def test_ac3_reconcile_index_script_refuses_when_lock_held_and_drains_when_unheld(tmp_path, monkeypatch, capsys):
    script = _load_reconcile_script()
    lock_file = tmp_path / ".scheduled_crawl.lock"
    monkeypatch.setattr(run_lock, "LOCK_PATH", str(lock_file))

    import psutil

    foreign = _live_foreign_pid()
    lock_file.write_text(json.dumps({
        "pid": foreign,
        "create_time": psutil.Process(foreign).create_time(),
        "started_at": "2026-12-07T07:00:00+00:00",
    }), encoding="utf-8")

    monkeypatch.setattr(
        script, "_build_reconciler",
        lambda **kw: (_ for _ in ()).throw(AssertionError("touched Qdrant/reconciler while lock held")),
    )
    assert script.main([]) == 2

    lock_file.unlink()
    mod = _import_reconciler()
    assert mod is not None, "newscrawler.tools.index_reconciler does not exist"
    seen = {}

    class _FakeReconciler:
        def reconcile(self, chunk_ids=None, batch_size=None):
            seen["holder"] = run_lock.holder(str(lock_file))
            seen["batch_size"] = batch_size
            return mod.ReconcileResult(
                upserted=3,
                payload_updated=1,
                deleted=2,
                drained=6,
                remaining=0,
                oldest_enqueued_at=datetime.now(timezone.utc) - timedelta(minutes=15),
                error=None,
            )

    monkeypatch.setattr(script, "_build_reconciler", lambda **kw: _FakeReconciler())
    rc = script.main(["--batch-size", "2"])
    out = capsys.readouterr().out

    assert rc == 0
    assert seen["holder"] is not None and seen["holder"]["pid"] == os.getpid()
    assert seen["batch_size"] == 2
    assert run_lock.holder(str(lock_file)) is None
    assert "upserted=3" in out and "payload_updated=1" in out and "deleted=2" in out
    assert "oldest_age" in out


def test_ac4_dual_write_chunk_save_terminal_delete_and_qdrant_failure_note():
    # 1) SQLAlchemyChunkDataSource.save_chunks enqueues in the same transaction
    session = MagicMock()
    session.execute.return_value.fetchall.return_value = [(101, 1), (102, 2)]
    client = MagicMock()
    client.get_session.return_value.__enter__.return_value = session
    client.get_session.return_value.__exit__.return_value = False

    ds = SQLAlchemyChunkDataSource(client)
    ds.save_chunks([
        ChunkModel(sitemap_id=1, chunk_level=1, chunk_index=0, chunk_total=1, is_first_chunk=True,
                   is_last_chunk=True, text_content="a", token_count=1, embedding_id="e1", chunk_status="embedded"),
        ChunkModel(sitemap_id=1, chunk_level=2, chunk_index=0, chunk_total=1, is_first_chunk=True,
                   is_last_chunk=True, text_content="b", token_count=1, embedding_id="e2", chunk_status="embedded"),
    ])
    sqls = [" ".join(str(c.args[0]).split()) for c in session.execute.call_args_list]
    assert any("INSERT INTO chunk_index_queue" in s and "ON CONFLICT (chunk_id) DO UPDATE" in s for s in sqls)
    session.commit.assert_called_once()

    # 2) SQLAlchemyChunkDataSource.delete_for_sitemaps enqueues deleted chunks in the same transaction
    session2 = MagicMock()
    session2.execute.return_value.fetchall.return_value = [(201, 2)]
    client2 = MagicMock()
    client2.get_session.return_value.__enter__.return_value = session2
    client2.get_session.return_value.__exit__.return_value = False

    ds2 = SQLAlchemyChunkDataSource(client2)
    deleted_count = ds2.delete_for_sitemaps([99])
    assert deleted_count == 1
    sqls2 = [" ".join(str(c.args[0]).split()) for c in session2.execute.call_args_list]
    assert any("DELETE FROM chunks" in s and "RETURNING" in s for s in sqls2)
    assert any("INSERT INTO chunk_index_queue" in s and "ON CONFLICT (chunk_id) DO UPDATE" in s for s in sqls2)
    session2.commit.assert_called_once()

    # 3) DataFlowRepositoryImpl.save_chunk_data keeps FAISS writes intact and returns all sitemap_ids
    repo = DataFlowRepositoryImpl.__new__(DataFlowRepositoryImpl)
    dto = ChunkDTO(sitemap_id=7, chunk_level=2, chunk_index=0, chunk_total=1, is_first_chunk=True,
                   is_last_chunk=True, text_content="t", token_count=1, title="h", source="KOMPAS",
                   category="ekonomi", posted_at=20261207)
    repo.chunk_faiss_datasource = MagicMock()
    repo.chunk_faiss_datasource.is_deferred = False
    repo.chunk_faiss_datasource.save.return_value = [
        ChunkDTO(sitemap_id=7, chunk_level=2, chunk_index=0, chunk_total=1, is_first_chunk=True,
                 is_last_chunk=True, text_content="t", token_count=1, title="h", source="KOMPAS",
                 category="ekonomi", posted_at=20261207, embedding_id="uuid-7", chunk_status="embedded")
    ]
    repo.sql_alchemy_chunk_datasource = MagicMock()
    repo.sql_alchemy_chunk_datasource.get_existing_sitemap_level_pairs.return_value = set()
    repo.sql_alchemy_chunk_datasource.save_chunks.return_value = [301]
    assert repo.save_chunk_data([dto]) == [7]
    repo.chunk_faiss_datasource.save.assert_called_once()

    # 4) CrawlerServiceImpl records a Qdrant reconcile failure note without failing the run
    with patch("newscrawler.domain.services.crawler_service_impl.SemanticImportanceFilter"):
        svc = CrawlerServiceImpl(data_flow_repo=MagicMock())
    svc.crawler_dict = {"KOMPAS": MagicMock()}
    svc.data_flow_repo.log_crawl_start.return_value = 11
    svc.data_flow_repo.get_saved_category_pairs.return_value = None
    svc.data_flow_repo.load_sitemap_data.return_value = [
        SitemapDTO(sitemap_id=7, headline="h", link="http://k/7", sources="KOMPAS", category="ekonomi")
    ]
    svc.crawler_dict["KOMPAS"].batch_crawling_details.return_value = NewsDetailsBatch([
        NewsDetailsDTO(sitemap_id=7, extracted_text=["body text"], meta_data={"title": "h"}, reporter=[])
    ])
    svc.semantic_filter.classify.return_value = FilterDecision(is_important=True, gate="allow", score_passed=True)
    svc.data_flow_repo.save_chunk_data.return_value = [7]
    svc.data_flow_repo.save_newsdetails_data.return_value = [7]
    svc.data_flow_repo.discard_terminal_embeddings.return_value = 0
    svc.data_flow_repo.reconcile_index.return_value = "Qdrant reconcile failed (rows stay queued): down"
    svc.data_flow_repo.pop_reconcile_note.return_value = None

    with patch("newscrawler.domain.services.crawler_service_impl.build_check_text", lambda t, b: b):
        svc.crawl_newsdetails("KOMPAS")

    svc.data_flow_repo.log_crawl_failed.assert_not_called()
    svc.data_flow_repo.log_crawl_complete.assert_called_once()
    note = svc.data_flow_repo.log_crawl_complete.call_args.kwargs.get("note")
    assert note is not None and "Qdrant" in note
