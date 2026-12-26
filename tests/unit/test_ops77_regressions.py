"""OPS-77 (#635) Interrogate F1-F3: non-finite budgets and waits, budget_exhausted on a drained queue, error stop note."""
import importlib.util
import os
from datetime import datetime, timedelta, timezone

import pytest

from newscrawler.tools import index_reconciler as rec
from newscrawler.tools import index_upkeep

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("ops77_acceptance_fakes", os.path.join(HERE, "test_ops77_acceptance.py"))
acc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(acc)

NON_FINITE = ["nan", "inf", "-inf"]


def _reconciler(db):
    return rec.IndexReconciler(db, acc._ReadOnlyQdrant(vectors_for_all=True), lambda t: [], batch_size=256)


@pytest.mark.parametrize("value", NON_FINITE)
def test_f1_reconcile_index_rejects_a_non_finite_budget(value):
    script = acc._load_script("reconcile_index")
    script._build_reconciler = lambda **kw: pytest.fail("reconciler built for a non-finite budget")
    assert acc._rc(script.main, ["--max-minutes", value]) == 2


@pytest.mark.parametrize("flag", ["--wait-for-crawl", "--max-minutes"])
@pytest.mark.parametrize("value", NON_FINITE)
def test_f1_upkeep_job_rejects_a_non_finite_wait_or_budget(flag, value):
    job = acc._load_script("run_scheduled_index_upkeep")
    job.wait_for_lock = lambda *a, **k: pytest.fail("reached the lock wait with a non-finite argument")
    job._build_reconciler = lambda *a, **k: pytest.fail("ran a step with a non-finite argument")
    assert acc._rc(job.main, [flag, value]) == 2


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_f1_reconcile_refuses_a_non_finite_max_seconds_before_touching_the_queue(value):
    db = acc._backlog(10)
    with pytest.raises(ValueError, match="finite"):
        _reconciler(db).reconcile(max_seconds=value)
    assert len(db.queue) == 10 and db.sql == []


def test_f1_reconcile_zero_budget_runs_no_batch():
    db = acc._backlog(10)
    res = _reconciler(db).reconcile(max_seconds=0.0, clock=lambda: 5.0)
    assert res.batches == 0 and res.remaining == 10 and res.budget_exhausted is True


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_f1_crawl_drain_falls_back_to_the_default_budget_when_not_finite(monkeypatch, value):
    crawl = acc._load_script("run_scheduled_crawl")
    db = acc._backlog()
    seen = {}

    class _Clocked:
        def reconcile(self, **kw):
            seen.update(kw)
            return _reconciler(db).reconcile(clock=lambda: db.acks * 600.0, **kw)

    monkeypatch.setattr(rec, "build_reconciler", lambda client, **kw: _Clocked())
    monkeypatch.setattr(crawl, "INDEX_DRAIN_MAX_MINUTES", value)

    note = crawl._drain_index_queue(db)

    assert seen["max_seconds"] == crawl.DEFAULT_INDEX_DRAIN_MAX_MINUTES * 60.0 == 900.0
    assert len(db.queue) == 1000 - 2 * 256
    assert "remaining" in note and "budget 15m" in note and "nan" not in note and "inf" not in note


def test_f1_crawl_drain_non_positive_budget_stays_unbounded(monkeypatch):
    crawl = acc._load_script("run_scheduled_crawl")
    db = acc._backlog(300)
    seen = {}

    class _Spy:
        def reconcile(self, **kw):
            seen.update(kw)
            return _reconciler(db).reconcile(**kw)

    monkeypatch.setattr(rec, "build_reconciler", lambda client, **kw: _Spy())
    monkeypatch.setattr(crawl, "INDEX_DRAIN_MAX_MINUTES", 0.0)
    assert crawl._drain_index_queue(db) == ""
    assert seen["max_seconds"] is None and not db.queue


def test_f2_queue_emptied_at_the_deadline_is_not_a_budget_stop(capsys):
    db = acc._backlog(512)
    res = _reconciler(db).reconcile(max_seconds=120.0, clock=lambda: db.acks * 60.0)
    assert res.remaining == 0 and res.batches == 2 and res.budget_exhausted is False


def test_f2_one_slow_batch_that_drains_everything_is_not_a_budget_stop():
    db = acc._backlog(100)
    res = _reconciler(db).reconcile(max_seconds=1.0, clock=lambda: db.acks * 3600.0)
    assert res.remaining == 0 and res.batches == 1 and res.budget_exhausted is False


def test_f2_reconcile_index_prints_no_budget_stop_when_drained(capsys):
    script = acc._load_script("reconcile_index")
    db = acc._backlog(512)

    class _Clocked:
        def reconcile(self, **kw):
            return _reconciler(db).reconcile(clock=lambda: db.acks * 60.0, **kw)

    script._build_reconciler = lambda **kw: _Clocked()
    assert script.main(["--max-minutes", "2"]) == 0
    out = capsys.readouterr().out
    assert "remaining=0" in out and "stopped=budget" not in out


def test_f2_upkeep_note_says_drained_when_the_queue_emptied_at_the_deadline():
    db = acc._backlog(512)
    res = _reconciler(db).reconcile(max_seconds=120.0, clock=lambda: db.acks * 60.0)
    assert "stopped=drained" in index_upkeep.format_note(res, None, True)


def test_f3_errored_sweep_with_rows_left_is_noted_as_an_error_stop():
    sweep = rec.ReconcileResult(drained=256, batches=1, remaining=744, error="ChunkSearchUnavailable: down",
                                oldest_enqueued_at=datetime.now(timezone.utc) - timedelta(hours=2))
    note = index_upkeep.format_note(sweep, None, True)
    parsed = index_upkeep.parse_note(note)
    assert parsed["stopped"] == "error" and parsed["sweep"] == "error" and parsed["remaining"] == 744


def test_f3_error_wins_over_a_budget_stop():
    sweep = rec.ReconcileResult(remaining=5, error="EncoderMismatchError: x", budget_exhausted=True)
    assert index_upkeep.parse_note(index_upkeep.format_note(sweep, None, True))["stopped"] == "error"


@pytest.mark.parametrize("result,stopped", [
    (rec.ReconcileResult(remaining=5, budget_exhausted=True), "budget"),
    (rec.ReconcileResult(remaining=0), "drained"),
])
def test_f3_budget_and_drained_stops_still_parse(result, stopped):
    assert index_upkeep.parse_note(index_upkeep.format_note(result, None, True))["stopped"] == stopped
