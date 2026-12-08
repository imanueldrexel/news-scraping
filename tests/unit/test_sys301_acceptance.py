"""SYS-301 (#617): only the holder of .scheduled_crawl.lock runs the Qdrant reconciler (ADR-040 §2).

A manual crawl's reconcile_index() takes the lock for each reconcile, so scripts/reconcile_index.py
refuses while it runs; while another live process holds the lock it does not reconcile at all."""
import importlib.util
import json
import os
from pathlib import Path
from unittest.mock import MagicMock

import psutil
import pytest

from newscrawler.infrastructure.repositories.dataflow.data_flow_repository_impl import DataFlowRepositoryImpl
from newscrawler.tools import run_lock
from newscrawler.tools.index_reconciler import ReconcileResult

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def lock_file(tmp_path, monkeypatch):
    path = tmp_path / ".scheduled_crawl.lock"
    monkeypatch.setattr(run_lock, "LOCK_PATH", str(path))
    return path


def _hold(lock_file, pid):
    lock_file.write_text(json.dumps({"pid": pid, "create_time": psutil.Process(pid).create_time(),
                                     "purpose": "scheduled crawl", "started_at": "2026-12-08T07:00:00+00:00"}),
                         encoding="utf-8")


def _foreign_pid():
    """A live process of this account (run_lock reads its creation time) that is neither us nor our parent."""
    mine = {os.getpid(), os.getppid()}
    for p in psutil.process_iter():
        if p.pid in mine or p.pid <= 4:
            continue
        try:
            p.create_time()
            return p.pid
        except psutil.Error:
            continue
    raise RuntimeError("no readable foreign process")


def _repo(reconcile):
    repo = DataFlowRepositoryImpl.__new__(DataFlowRepositoryImpl)
    repo.index_reconciler = MagicMock()
    repo.index_reconciler.reconcile.side_effect = reconcile
    return repo


def _ok(**_):
    return ReconcileResult(upserted=1, payload_updated=0, deleted=0, drained=1, remaining=0,
                           oldest_enqueued_at=None, error=None)


@pytest.mark.parametrize("call", [{"chunk_ids": [11, 12]}, {"drain": True}])
def test_ac1_lock_held_elsewhere_means_no_reconcile_and_a_note_naming_the_holder(lock_file, call):
    foreign = _foreign_pid()
    _hold(lock_file, foreign)
    repo = _repo(_ok)

    note = repo.reconcile_index(**call)

    repo.index_reconciler.reconcile.assert_not_called()
    assert note and f"pid {foreign}" in note and "queued" in note, note
    assert run_lock.holder(str(lock_file))["pid"] == foreign


def _load_script():
    spec = importlib.util.spec_from_file_location("reconcile_index_sys301", ROOT / "scripts" / "reconcile_index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ac2_reconcile_index_script_exits_2_while_a_manual_crawl_reconciles(lock_file, monkeypatch):
    script = _load_script()
    monkeypatch.setattr(script, "_build_reconciler",
                        lambda **kw: (_ for _ in ()).throw(AssertionError("second reconciler built")))
    seen = {}

    def reconcile(**kw):
        seen["holder"] = run_lock.holder(str(lock_file))
        seen["script_rc"] = script.main([])  # the 21:00 drain starts mid-reconcile
        return _ok()

    note = _repo(reconcile).reconcile_index(chunk_ids=[11])

    assert note is None
    assert seen["holder"] and seen["holder"]["pid"] == os.getpid()
    assert seen["script_rc"] == 2
    assert run_lock.holder(str(lock_file)) is None  # released after the reconcile


def test_the_scheduled_worker_still_reconciles_under_its_parent_s_lock(lock_file):
    _hold(lock_file, os.getppid())  # run_scheduled_crawl.py holds it; its worker is the child
    repo = _repo(_ok)

    assert repo.reconcile_index(drain=True) is None
    repo.index_reconciler.reconcile.assert_called_once()
    assert run_lock.holder(str(lock_file))["pid"] == os.getppid()
