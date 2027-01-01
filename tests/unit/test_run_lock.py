"""OPS-26 (#175): the scheduled crawl's run-level lock, and every writer script's
refusal while it is held.

SYS-304 (ADR-040 P2-c) retired the FAISS stores: the save chokepoint, the FAISS-writer marker scan and
repair_store_consistency's crawl_log guard went with them. What stays: the lock itself, the foreign-writer
refusal, and the exit-2 behaviour of every script that still takes the guard.
"""
import glob
import importlib.util
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from newscrawler.tools import run_lock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _hold(pid, **fields):
    """Write the lock as if process `pid` held it (its real creation time
    unless `fields` say otherwise)."""
    import psutil
    try:
        created = psutil.Process(pid).create_time()
    except psutil.NoSuchProcess:
        created = 0.0
    info = {"pid": pid, "create_time": created, "started_at": "2026-09-26T12:00:00+00:00"}
    info.update(fields)
    info = {k: v for k, v in info.items() if v is not None}
    with open(run_lock.LOCK_PATH, "w", encoding="utf-8") as f:
        json.dump(info, f)


@pytest.fixture
def fresh_process():
    """A live process created just now: what a reused pid looks like."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        yield p.pid
    finally:
        p.kill()
        p.wait()


def _dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def _load_script(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, "scripts", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestLock:
    def test_held_for_the_block_and_released_after(self):
        with run_lock.RunLock():
            assert run_lock.holder()["pid"] == os.getpid()
        assert run_lock.holder() is None and not os.path.exists(run_lock.LOCK_PATH)

    def test_released_when_the_block_raises(self):
        with pytest.raises(RuntimeError):
            with run_lock.RunLock():
                raise RuntimeError("worker failed to start")
        assert not os.path.exists(run_lock.LOCK_PATH)

    def test_a_live_holder_refuses_a_second_run(self):
        _hold(os.getppid())  # a live process that is not us
        with pytest.raises(run_lock.RunLockHeld):
            with run_lock.RunLock():
                pass
        assert json.load(open(run_lock.LOCK_PATH))["pid"] == os.getppid(), "the holder's lock was taken"

    def test_a_dead_holder_is_stale_and_taken_over(self):
        """Task Scheduler's ExecutionTimeLimit kills the run without `finally`."""
        _hold(_dead_pid())
        assert run_lock.holder() is None
        with run_lock.RunLock():
            assert run_lock.holder()["pid"] == os.getpid()

    def test_two_runs_that_both_found_no_lock_do_not_both_get_it(self, monkeypatch):
        """The check and the write are not one step: os.link refuses to replace
        a lock that another run wrote in between."""
        real_link = os.link

        def another_run_gets_there_first(src, dst):
            _hold(os.getppid())
            return real_link(src, dst)
        monkeypatch.setattr(os, "link", another_run_gets_there_first)
        with pytest.raises(run_lock.RunLockHeld):
            run_lock.RunLock().__enter__()
        assert json.load(open(run_lock.LOCK_PATH))["pid"] == os.getppid()

    def test_release_leaves_someone_elses_lock_alone(self):
        lock = run_lock.RunLock().__enter__()
        _hold(os.getppid())  # replaced under us
        lock.release()
        assert json.load(open(run_lock.LOCK_PATH))["pid"] == os.getppid()


class TestReusedPid:
    """OPS-31 (#184): a run killed without `finally` leaves its lock, and Windows
    hands its pid to another process. pid_exists said "held" and every run
    after it failed until the file was deleted by hand."""

    def test_a_lock_whose_pid_now_belongs_to_a_newer_process_is_taken_over(self, fresh_process):
        import psutil
        created = psutil.Process(fresh_process).create_time()
        _hold(fresh_process, create_time=created - 3600)   # the owner was created an hour earlier
        assert run_lock.holder() is None
        with run_lock.RunLock():
            assert run_lock.holder()["pid"] == os.getpid()

    def test_a_pre_ops31_lock_is_stale_when_its_pid_was_created_after_it(self, fresh_process):
        _hold(fresh_process, create_time=None, started_at="2026-09-26T00:00:00+00:00")
        assert run_lock.holder() is None
        with run_lock.RunLock():
            pass

    def test_a_pre_ops31_lock_still_holds_when_its_process_predates_it(self):
        from datetime import datetime, timezone
        _hold(os.getppid(), create_time=None, started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        with pytest.raises(run_lock.RunLockHeld):
            run_lock.RunLock().__enter__()

    def test_the_real_owner_still_holds_it(self, fresh_process):
        _hold(fresh_process)
        assert run_lock.holder()["pid"] == fresh_process
        with pytest.raises(run_lock.RunLockHeld):
            run_lock.RunLock().__enter__()

    def test_the_lock_records_its_owners_creation_time(self):
        import psutil
        with run_lock.RunLock():
            info = json.load(open(run_lock.LOCK_PATH))
        assert info["create_time"] == psutil.Process().create_time()

    def test_the_refusal_names_the_holder_and_how_to_clear_a_stale_lock(self, fresh_process):
        import psutil
        _hold(fresh_process)
        with pytest.raises(run_lock.RunLockHeld) as e:
            run_lock.refuse_if_running()
        msg = str(e.value)
        assert psutil.Process(fresh_process).name() in msg and str(fresh_process) in msg
        assert "stale: delete %s by hand" % run_lock.LOCK_PATH in msg

    def test_a_pid_this_account_may_not_inspect_is_not_the_owner(self, fresh_process, monkeypatch):
        """DBT-47 (#195), OPS-31's AccessDenied branch: the scheduled crawl runs
        as this account, so a process we may not read cannot hold its lock.
        Without the branch AccessDenied escapes holder(), and every FAISS
        writer's refuse_if_running raises it instead of treating the lock as
        stale."""
        import psutil
        _hold(fresh_process)

        def denied(self):
            raise psutil.AccessDenied(self.pid)
        monkeypatch.setattr(psutil.Process, "create_time", denied)
        assert run_lock.holder() is None
        run_lock.refuse_if_running()        # no RunLockHeld, no AccessDenied


class TestForeignWriterGuard:
    """refuse_foreign_writer: a foreign process may not write while a scheduled crawl runs (OPS-26)."""

    def test_a_foreign_process_is_refused_while_a_scheduled_crawl_runs(self):
        _hold(_live_foreign_pid())
        with pytest.raises(run_lock.RunLockHeld):
            run_lock.refuse_foreign_writer()

    def test_the_run_itself_and_its_worker_may_write(self):
        _hold(os.getpid())
        run_lock.refuse_foreign_writer()
        _hold(os.getppid())  # the worker's parent holds it
        run_lock.refuse_foreign_writer()

    def test_no_lock_no_refusal(self):
        run_lock.refuse_foreign_writer()


# Every guarded script's write path (not its dry run).
WRITE_PATHS = [
    ("requeue_cascaded_articles", ["--website", "EMITENNEWS", "--apply"]),
    ("dedupe_chunks", []),
    ("cleanup_offtopic_articles", []),
    ("dedupe_sitemap_links", []),
    ("backfill_missing_articles", ["--website", "VIVA"]),
    ("backfill_orphan_chunks", ["--website", "VIVA"]),
    ("run_scheduled_newsletter", []),
    ("run_scheduled_extraction", []),
    ("repair_boilerplate_bodies", ["--apply", "--source", "DETIK"]),
    ("rechunk_stale_chunks", ["--apply"]),
    ("settle_out_of_scope_links", ["--apply", "--source", "KUMPARAN"]),
    ("drop_oversized_queued_chunks", ["--apply", "--source", "VIVA"]),
]


def _live_foreign_pid():
    """A live pid that is neither this process nor its parent."""
    import psutil
    mine = {os.getpid(), os.getppid()}
    for p in psutil.process_iter(["pid"]):
        if p.info["pid"] not in mine and p.info["pid"] > 4:
            return p.info["pid"]
    raise RuntimeError("no other live process")


# It takes the lock itself; its worker is the lock owner's child.
LOCK_OWNER = "run_scheduled_crawl.py"
# It waits for the lock instead of refusing at once (--wait-for-crawl); that wait has its own tests (OPS-77).
WAITS_FOR_THE_LOCK = "run_scheduled_index_upkeep.py"


def _guarded_scripts():
    for path in sorted(glob.glob(os.path.join(REPO, "scripts", "*.py"))):
        src = open(path, encoding="utf-8").read()
        if os.path.basename(path) not in (LOCK_OWNER, WAITS_FOR_THE_LOCK) and "refused_by_run_lock(logger)" in src:
            yield os.path.basename(path)


class TestEveryGuardedWriterRefuses:
    def test_every_guarded_script_is_in_the_exit_2_test(self):
        """So a new guarded writer gets the behavioural test below, not only the grep."""
        tested = {s + ".py" for s, _ in WRITE_PATHS}
        assert set(_guarded_scripts()) == tested

    @pytest.mark.parametrize("script,argv", WRITE_PATHS)
    def test_the_write_path_exits_2_before_touching_anything(self, script, argv, monkeypatch):
        import newscrawler.infrastructure.network.clients.sqlalchemy_client as sac

        def no_db(*a, **k):
            raise AssertionError("%s opened the database under a held lock" % script)
        monkeypatch.setattr(sac, "SQLAlchemyClient", no_db)
        _hold(_live_foreign_pid())
        mod = _load_script(script)
        monkeypatch.setattr(sys, "argv", [script + ".py"] + argv)
        rc = mod.main(argv) if _takes_argv(mod) else mod.main()
        assert rc == 2


def _takes_argv(mod):
    import inspect
    return len(inspect.signature(mod.main).parameters) > 0
