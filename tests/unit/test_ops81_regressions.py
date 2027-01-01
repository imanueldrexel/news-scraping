"""OPS-81 (#645): regressions for the Interrogate findings F1-F6 on the disk-full detector.

F1 untrusted [parameters] text and numeric/identifier boundaries, F2 a bare DiskFullError, F3 a masked or
marker-less disk-full error at the worker, F4 breadth-first walk, F5 hostile attributes and a broken __str__,
F6 winerror 39 and EDQUOT. The frozen acceptance file is not edited; its harness is reused.
Nothing here touches a database, Qdrant, Telegram or logs/.
"""
import errno
import multiprocessing
from unittest.mock import MagicMock

import pytest

from newscrawler.core.disk_full import DISK_FULL_MARKERS, DiskFullError, is_disk_full
from newscrawler.tools import source_worker as sw

from . import test_ops81_acceptance as acc
from .test_ops81_acceptance import _isolated, crawl_with, make_service  # noqa: F401  -- the acceptance fixtures
from .test_run_scheduled_crawl import harness  # noqa: F401

rc = acc.rc


def _sa(cls_name, orig, params):
    import sqlalchemy.exc as sa_exc
    return getattr(sa_exc, cls_name)("INSERT INTO chunks (text) VALUES (%(x)s)", params, orig)


def _not_disk_orig(cls_name):
    import psycopg2
    return {"DataError": psycopg2.DataError("value too long for type character varying(10)"),
            "IntegrityError": psycopg2.IntegrityError("duplicate key value violates unique constraint"),
            "OperationalError": psycopg2.OperationalError("server closed the connection unexpectedly")}[cls_name]


# ------------------------------------------------------------------ F1


SCRAPED = ["No space left on device", "an article about DiskFull and why", "see [Errno 28] in the log",
           "OSError: [WinError 112] There is not enough space on the disk"]


@pytest.mark.parametrize("scraped", SCRAPED)
@pytest.mark.parametrize("cls_name", ["DataError", "IntegrityError", "OperationalError"])
def test_f1_scraped_parameters_are_not_evidence(cls_name, scraped):
    exc = _sa(cls_name, _not_disk_orig(cls_name), {"x": scraped})
    assert any(m in str(exc).lower() for m in DISK_FULL_MARKERS), "the false-positive precondition"

    assert is_disk_full(exc) is False


@pytest.mark.parametrize("scraped", SCRAPED)
@pytest.mark.parametrize("cls_name", ["DataError", "IntegrityError", "OperationalError"])
def test_f1_scraped_parameters_stay_swallowed_on_batch_1_of_2(crawl_with, cls_name, scraped):
    exc = _sa(cls_name, _not_disk_orig(cls_name), {"x": scraped})
    svc, worker, seen = crawl_with(2, chunk_effects={0: exc})
    repo = svc.data_flow_repo

    assert repo.save_chunk_data.call_count == 2
    assert any(c.args == ([2], "saved") for c in repo.mark_sitemaps_status.call_args_list)
    repo.log_crawl_failed.assert_not_called()
    assert worker.results == [("ok", "")]
    assert len(seen["notified"]) == 1, seen["notified"]


def test_f1_a_wrapped_disk_full_orig_is_still_found():
    exc = _sa("OperationalError", acc._pg_no_marker_text(), {"x": "harmless"})
    assert is_disk_full(exc) is True


@pytest.mark.parametrize("text", [
    "[Errno 280] something else", "[Errno 2811] something else", "[WinError 1120] something else",
    "NotDiskFull", "the notdiskfull flag", "errno 281",
])
def test_f1_numbers_and_names_respect_boundaries(text):
    assert is_disk_full(RuntimeError(text)) is False


@pytest.mark.parametrize("text", [
    "[Errno 28] No space left on device", "OSError: [WinError 112] x", "DiskFull", "DiskFullError: batch 1",
    "diskfull", "psycopg2.errors.DiskFull: could not extend file",
])
def test_f1_the_real_markers_still_match(text):
    assert is_disk_full(RuntimeError(text)) is True


# ------------------------------------------------------------------ F2


def test_f2_a_disk_full_error_is_disk_full_whatever_it_says():
    assert is_disk_full(DiskFullError("bare message")) is True
    assert is_disk_full(DiskFullError("")) is True


def test_f2_a_direct_disk_full_error_on_batch_1_propagates_and_alerts(crawl_with):
    svc, worker, seen = crawl_with(2, chunk_effects={0: DiskFullError("bare message")})

    acc._disk_full_named(seen)
    assert worker.results[0][0] == "failed"
    assert svc.data_flow_repo.save_chunk_data.call_count == 1


# ------------------------------------------------------------------ F3


def _worker_detail(monkeypatch, api):
    monkeypatch.setattr(sw.threading, "Thread", lambda *a, **k: MagicMock())
    monkeypatch.setattr(sw.faulthandler, "enable", lambda *a, **k: None)
    parent, child = multiprocessing.Pipe()
    parent.send(("KOMPAS", "full_text", None))
    parent.send(None)
    sw._worker_loop(child, lambda: api)
    assert parent.recv()[0] == "ready"
    return tuple(parent.recv())


class _Raises:
    def __init__(self, make):
        self.make = make

    def crawl_website(self, website, task, deadline=None):
        raise self.make()


class _RaisesMasked:
    """D4: the finally-flush raises a non-disk error inside the DiskFullError's handler: it keeps it as __context__."""

    def crawl_website(self, website, task, deadline=None):
        import psycopg2
        try:
            raise DiskFullError("batch 1 of KOMPAS: bare")
        except DiskFullError:
            raise psycopg2.OperationalError("terminating connection due to administrator command")


@pytest.mark.parametrize("api", [
    pytest.param(_RaisesMasked(), id="d4-masked"),
    pytest.param(_Raises(lambda: OSError(errno.ENOSPC)), id="markerless-oserror-outside-the-batch-loop"),
    pytest.param(_Raises(lambda: acc._pg_no_marker_text()), id="markerless-pg-diskfull"),
])
def test_f3_the_worker_detail_always_names_the_disk(monkeypatch, api):
    status, detail = _worker_detail(monkeypatch, api)

    assert status == "failed"
    assert "diskfull" in detail.lower() or any(m in detail.lower() for m in DISK_FULL_MARKERS), detail
    causes = rc.alert_causes({"full_text": {"KOMPAS": (status, detail)}}, None)
    assert causes == ["disk full: KOMPAS"]


def test_f3_an_unrelated_failure_gets_no_prefix(monkeypatch):
    status, detail = _worker_detail(monkeypatch, _Raises(lambda: RuntimeError("boom")))

    assert (status, detail) == ("failed", "RuntimeError: boom")


def test_f3_source_worker_stays_light_and_keeps_the_marker_object():
    from newscrawler.core import disk_full
    assert sw.DISK_FULL_MARKERS is disk_full.DISK_FULL_MARKERS


# ------------------------------------------------------------------ F4


def _context_chain(n):
    head = None
    for i in range(n):
        node = RuntimeError(f"ctx {i}")
        node.__context__ = head
        head = node
    return head


def test_f4_a_deep_context_chain_cannot_starve_cause():
    root = RuntimeError("root")
    root.__context__ = _context_chain(31)
    root.__cause__ = OSError(errno.ENOSPC, acc.DISK_MSG)

    assert is_disk_full(root) is True


def test_f4_a_deep_context_chain_cannot_starve_orig():
    root = acc._Wrapper(OSError(errno.ENOSPC, acc.DISK_MSG))
    root.__context__ = _context_chain(31)

    assert is_disk_full(root) is True


def test_f4_a_deep_chain_without_a_disk_error_is_false_and_terminates():
    assert is_disk_full(_context_chain(200)) is False


def test_f4_self_references_are_safe():
    e = RuntimeError("loop")
    e.__cause__ = e
    e.__context__ = e
    assert is_disk_full(e) is False


# ------------------------------------------------------------------ F5


class _BrokenErrno(Exception):
    @property
    def errno(self):
        raise RuntimeError("no errno for you")


class _BrokenOrig(Exception):
    @property
    def orig(self):
        raise RuntimeError("no orig for you")


class _BrokenWinerror(Exception):
    @property
    def winerror(self):
        raise RuntimeError("nope")


class _BrokenPgcode(Exception):
    @property
    def pgcode(self):
        raise RuntimeError("nope")


class _NoneArgs(OSError):
    args = property(lambda self: None)


class _WeirdArgs(OSError):
    args = property(lambda self: [errno.ENOSPC])


class _BrokenCause(Exception):
    @property
    def __cause__(self):
        raise RuntimeError("nope")


@pytest.mark.parametrize("cls", [_BrokenErrno, _BrokenOrig, _BrokenWinerror, _BrokenPgcode, _NoneArgs,
                                 _WeirdArgs, _BrokenCause])
def test_f5_hostile_attributes_do_not_crash_the_detector(cls):
    assert is_disk_full(cls("x")) is False


def test_f5_a_hostile_wrapper_still_reaches_a_readable_disk_error():
    class Hostile(Exception):
        errno = property(lambda self: 1 / 0)

    exc = Hostile("x")
    exc.__cause__ = OSError(errno.ENOSPC, acc.DISK_MSG)
    assert is_disk_full(exc) is True


class _BrokenStr(OSError):
    def __str__(self):
        raise RuntimeError("str is broken")


def test_f5_a_broken_str_still_raises_disk_full_and_alerts(crawl_with):
    svc, worker, seen = crawl_with(1, chunk_effects={0: _BrokenStr(errno.ENOSPC, acc.DISK_MSG)})

    acc._disk_full_named(seen)
    assert worker.results[0][0] == "failed"
    assert "disk full" in svc.data_flow_repo.log_crawl_failed.call_args.args[1].lower()


@pytest.mark.parametrize("make", [
    pytest.param(lambda: OSError(errno.ENOSPC), id="bare-oserror-28"),
    pytest.param(lambda: acc._pg_no_marker_text(), id="markerless-diskfull"),
])
def test_f5_crawl_log_error_msg_says_disk_full(crawl_with, make):
    svc, worker, seen = crawl_with(1, chunk_effects={0: make()})

    repo = svc.data_flow_repo
    repo.log_crawl_failed.assert_called_once()
    assert "disk full" in repo.log_crawl_failed.call_args.args[1].lower()
    acc._disk_full_named(seen)


# ------------------------------------------------------------------ F6


class _WinError(Exception):
    def __init__(self, winerror):
        super().__init__("x")
        self.winerror = winerror


@pytest.mark.parametrize("code,expected", [(112, True), (39, True), (5, False), (1120, False)])
def test_f6_winerror_codes(code, expected):
    assert is_disk_full(_WinError(code)) is expected


@pytest.mark.skipif(getattr(errno, "EDQUOT", None) is None, reason="no EDQUOT on this platform")
def test_f6_a_quota_error_is_a_full_disk():
    assert is_disk_full(OSError(errno.EDQUOT, "Disk quota exceeded")) is True


def test_f6_other_errnos_are_not():
    assert is_disk_full(OSError(errno.EACCES, "Access is denied")) is False
