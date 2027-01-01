"""OPS-81 (#645): a disk-full error in a full_text batch save reaches the operator.

AC1: a batch save that raises OSError errno 28 makes the scheduled crawl send `disk full: <source>`.
AC2: the same for a database `DiskFull`. AC3: any other error on batch 1 of 2 still saves batch 2 and the
source ends `ok`. The service is the real CrawlerServiceImpl over a mocked repository; the worker is the
real `source_worker._worker_loop` driven in-process, so the detail string is formatted by production code.
Nothing here touches a database, Qdrant, Telegram or logs/.
"""
import errno
import multiprocessing
import sys
from unittest.mock import MagicMock, patch

import pytest

from newscrawler.application.api.crawler_api import CrawlerAPI
from newscrawler.core.importance_filter import FilterDecision
from newscrawler.domain.dtos.dataflow.details.news_details_dto import NewsDetailsDTO
from newscrawler.domain.services.crawler_service_impl import CrawlerServiceImpl
from newscrawler.tools import source_worker as sw

from . import test_run_scheduled_crawl as crawl
from .test_run_scheduled_crawl import harness  # noqa: F401  -- the crawl's fixture

rc = crawl.rc
FULL_TEXT = ("--phase", "full_text", "--website", "KOMPAS")
DISK_MSG = "No space left on device"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.setattr(rc, "DEFAULT_EXCLUDED", {})
    monkeypatch.delenv("SCHEDULE_FULL_TEXT_WEBSITES", raising=False)


# ------------------------------------------------------------------ the exceptions under test


def _pg(message=None):
    from psycopg2 import errors
    return errors.DiskFull(message or f'could not write to file "pg_wal/0001": {DISK_MSG}')


def _pg_no_marker_text():
    return _pg("could not extend file \"base/16384/2619\": wrote only 4096 of 8192 bytes at block 3\n"
               "HINT:  Check free disk space.")


def _sa_operational(orig, params=None):
    from sqlalchemy.exc import OperationalError
    return OperationalError("INSERT INTO chunks (text) VALUES (%(x)s)", params or {"x": "y" * 5000}, orig)


def _sa_dbapi(orig):
    from sqlalchemy.exc import DBAPIError
    return DBAPIError("INSERT INTO chunks (text) VALUES (%(x)s)", {"x": "y" * 40}, orig)


class _Wrapper(Exception):
    """A driver wrapper whose own text carries no marker; only `.orig` says why."""

    def __init__(self, orig):
        super().__init__("save failed")
        self.orig = orig


def _win112():
    return OSError(None, "There is not enough space on the disk", "NEWS_L1", 112)


# ------------------------------------------------------------------ harness pieces


class _InProcessWorker:
    """Drives the real `_worker_loop` in this process (a Pipe, no child) so the detail is production's."""

    def __init__(self, svc, monkeypatch):
        self.svc = svc
        self.alive = True
        self.spawned = 1
        self.closed = False
        self.calls = []
        self.results = []
        monkeypatch.setattr(sw.threading, "Thread", lambda *a, **k: MagicMock())
        monkeypatch.setattr(sw.faulthandler, "enable", lambda *a, **k: None)

    def start(self):
        self.alive = True

    def run(self, website, task, timeout):
        self.calls.append((website, task))
        parent, child = multiprocessing.Pipe()
        parent.send((website, task, None))
        parent.send(None)
        sw._worker_loop(child, lambda: CrawlerAPI(self.svc))
        assert parent.recv()[0] == "ready"
        result = tuple(parent.recv())
        self.results.append(result)
        return result

    def close(self):
        self.closed = True
        self.alive = False


def _article(sitemap_id):
    return NewsDetailsDTO(sitemap_id=sitemap_id, extracted_text=["Some economic news."],
                          meta_data={"title": "Title"}, reporter=["Reporter"])


@pytest.fixture
def make_service():
    def build(n_sitemaps, chunk_effects=None, article_effects=None):
        """`n_sitemaps` rows -> n batches (<= 10 rows -> batch_size 1). `chunk_effects[k]` scripts the k-th
        save_chunk_data call: an exception to raise, or None to embed that batch's ids."""
        with patch("newscrawler.domain.services.crawler_service_impl.SemanticImportanceFilter"):
            svc = CrawlerServiceImpl(data_flow_repo=MagicMock())
        svc.semantic_filter.classify.return_value = FilterDecision(True, "score", True)
        crawler = MagicMock()
        svc.crawler_dict = {"KOMPAS": crawler}
        repo = svc.data_flow_repo
        repo.load_sitemap_data.return_value = [MagicMock(sitemap_id=i + 1, category=None)
                                               for i in range(n_sitemaps)]
        crawler.batch_crawling_details.side_effect = (
            lambda news, website_name, throttle=None: [_article(n.sitemap_id) for n in news])
        repo.pop_reconcile_note.return_value = None
        repo.reconcile_index.return_value = None
        chunk_calls = {"n": 0}

        def save_chunk_data(chunks):
            effect = (chunk_effects or {}).get(chunk_calls["n"])
            chunk_calls["n"] += 1
            if effect is not None:
                raise effect
            return list({c.sitemap_id for c in chunks})
        repo.save_chunk_data.side_effect = save_chunk_data

        def save_newsdetails_data(dtos):
            effect = (article_effects or {}).get(chunk_calls["n"] - 1)
            if effect is not None:
                raise effect
            return [d.sitemap_id for d in dtos]
        repo.save_newsdetails_data.side_effect = save_newsdetails_data
        return svc
    return build


@pytest.fixture
def crawl_with(harness, monkeypatch, make_service):
    def go(n_sitemaps, chunk_effects=None, article_effects=None):
        svc = make_service(n_sitemaps, chunk_effects, article_effects)
        worker = _InProcessWorker(svc, monkeypatch)
        seen = harness(argv=FULL_TEXT, worker=worker)
        return svc, worker, seen
    return go


def _disk_full_named(seen):
    assert len(seen["notified"]) == 2, seen["notified"]
    assert seen["notified"][1] == "disk full: KOMPAS"


# ------------------------------------------------------------------ AC1


@pytest.mark.parametrize("make", [
    pytest.param(lambda: OSError(errno.ENOSPC, DISK_MSG), id="errno28-msg"),
    pytest.param(lambda: OSError(errno.ENOSPC), id="errno28-bare"),
    pytest.param(lambda: OSError(errno.ENOSPC, ""), id="errno28-empty-strerror"),
    pytest.param(_win112, id="winerror112",
                 marks=pytest.mark.skipif(sys.platform != "win32", reason="winerror is Windows-only")),
])
def test_ac1_errno28_batch_save_names_disk_full(crawl_with, make):
    svc, worker, seen = crawl_with(1, chunk_effects={0: make()})

    _disk_full_named(seen)
    assert worker.results[0][0] == "failed"


# ------------------------------------------------------------------ AC2


@pytest.mark.parametrize("make", [
    pytest.param(_pg, id="raw-pg"),
    pytest.param(_pg_no_marker_text, id="pg-nomarker-text"),
    pytest.param(lambda: _sa_operational(_pg()), id="sa-operational-long"),
    pytest.param(lambda: _sa_dbapi(_pg()), id="sa-dbapi"),
    pytest.param(lambda: _Wrapper(_pg_no_marker_text()), id="orig-wrapper-without-text"),
])
def test_ac2_db_diskfull_batch_save_names_disk_full(crawl_with, make):
    svc, worker, seen = crawl_with(1, chunk_effects={0: make()})

    _disk_full_named(seen)
    assert worker.results[0][0] == "failed"


def test_ac2_diskfull_on_the_article_commit(crawl_with):
    svc, worker, seen = crawl_with(1, article_effects={0: _sa_operational(_pg())})

    _disk_full_named(seen)


# ------------------------------------------------------------------ the batch loop around it


def test_disk_full_on_batch_2_after_batch_1_saved(crawl_with):
    svc, worker, seen = crawl_with(3, chunk_effects={1: OSError(errno.ENOSPC, DISK_MSG)})
    repo, crawler = svc.data_flow_repo, svc.crawler_dict["KOMPAS"]

    assert any(c.args == ([1], "saved") for c in repo.mark_sitemaps_status.call_args_list)
    assert crawler.batch_crawling_details.call_count == 2, "batch 3 must not be fetched on a full disk"
    repo.log_crawl_failed.assert_called_once()
    failure = repo.log_crawl_failed.call_args.args[1].lower()
    assert any(marker in failure for marker in sw.DISK_FULL_MARKERS), failure
    repo.log_crawl_complete.assert_not_called()
    assert worker.results[0][0] == "failed"
    _disk_full_named(seen)
    assert seen["rc"] == 1


def test_disk_full_detail_survives_the_200_char_cut(crawl_with):
    svc, worker, seen = crawl_with(1, chunk_effects={0: _sa_operational(_pg_no_marker_text(), {"x": "z" * 5000})})

    status, detail = worker.results[0]
    assert status == "failed"
    assert len(detail) < 300, len(detail)
    assert any(marker in detail.lower() for marker in sw.DISK_FULL_MARKERS), detail
    _disk_full_named(seen)


# ------------------------------------------------------------------ AC3


def _not_disk_full_operational():
    import psycopg2
    return _sa_operational(psycopg2.OperationalError("server closed the connection unexpectedly"), {"x": "y"})


@pytest.mark.parametrize("make", [
    pytest.param(lambda: RuntimeError("boom"), id="runtime"),
    pytest.param(_not_disk_full_operational, id="sa-operational-not-diskfull"),
    pytest.param(lambda: OSError(errno.EACCES, "Access is denied"), id="oserror-eacces"),
])
def test_ac3_other_error_on_batch_1_of_2_still_saves_batch_2(crawl_with, caplog, make):
    with caplog.at_level("ERROR"):
        svc, worker, seen = crawl_with(2, chunk_effects={0: make()})
    repo = svc.data_flow_repo

    assert "Error saving batch 1 for KOMPAS: " in caplog.text
    assert repo.save_chunk_data.call_count == 2
    assert any(c.args == ([2], "saved") for c in repo.mark_sitemaps_status.call_args_list)
    repo.log_crawl_complete.assert_called_once_with(repo.log_crawl_start.return_value, 1, note=None)
    repo.log_crawl_failed.assert_not_called()
    assert worker.results == [("ok", "")]
    assert len(seen["notified"]) == 1, seen["notified"]
    assert seen["rc"] == 0


# ------------------------------------------------------------------ the predicate and the re-export


def _chained(inner):
    try:
        try:
            raise inner
        except OSError as e:
            raise RuntimeError("x") from e
    except RuntimeError as outer:
        return outer


def _cycle():
    a, b = RuntimeError("a"), RuntimeError("b")
    a.__cause__, b.__cause__ = b, a
    return a


def test_is_disk_full_matrix():
    from newscrawler.core.disk_full import is_disk_full

    positive = [
        OSError(errno.ENOSPC, DISK_MSG),
        OSError(errno.ENOSPC),
        OSError(errno.ENOSPC, ""),
        _win112(),
        _pg(),
        _pg_no_marker_text(),
        _sa_operational(_pg()),
        _sa_dbapi(_pg()),
        _Wrapper(_pg_no_marker_text()),
        _chained(OSError(errno.ENOSPC, DISK_MSG)),
        RuntimeError("[Errno 28] No space left on device while writing the index"),
        RuntimeError("OSError: [WinError 112] There is not enough space on the disk"),
    ]
    positive.append(type("ServerError", (Exception,), {"pgcode": "53100"})("could not extend file"))
    for exc in positive:
        assert is_disk_full(exc) is True, repr(exc)

    import psycopg2
    from psycopg2 import errors
    negative = [
        RuntimeError("boom"),
        ConnectionError("reset by peer"),
        OSError(errno.EACCES, "Access is denied"),
        OSError(errno.EACCES),
        _not_disk_full_operational(),
        errors.UniqueViolation("duplicate key value violates unique constraint"),
        psycopg2.OperationalError("server closed the connection unexpectedly"),
        _chained(OSError(errno.EACCES, "Access is denied")),
        _cycle(),
        ValueError(),
    ]
    for exc in negative:
        assert is_disk_full(exc) is False, repr(exc)


def test_is_disk_full_walk_is_bounded_and_cycle_safe():
    from newscrawler.core.disk_full import is_disk_full

    a, b = RuntimeError("a"), RuntimeError("b")
    a.__cause__, b.__context__ = b, a
    assert is_disk_full(a) is False

    deepest = OSError(errno.ENOSPC, DISK_MSG)
    head = deepest
    for n in range(3):
        outer = RuntimeError(f"level {n}")
        outer.__cause__ = head
        head = outer
    assert is_disk_full(head) is True


def test_disk_full_error_name_matches_a_marker():
    from newscrawler.core.disk_full import DISK_FULL_MARKERS, DiskFullError

    assert issubclass(DiskFullError, RuntimeError)
    assert any(marker in DiskFullError.__name__.lower() for marker in DISK_FULL_MARKERS)


def test_markers_are_still_exported_by_source_worker():
    from newscrawler.core import disk_full

    assert sw.DISK_FULL_MARKERS is disk_full.DISK_FULL_MARKERS
    assert rc.DISK_FULL_MARKERS is disk_full.DISK_FULL_MARKERS
