"""SYS-239 (#519, ADR-036 "Budget and rationing"; guardrails spec §1, as amended): the timeline judge's fair-share
budget. In a round, proposals are taken by pair salience (the max of the two branches); one is judged while any of
its gate entities (central PERSON/ORGANIZATION with a timeline, never a LOCATION) is under TIMELINE_ENTITY_SHARE x
the cap, its cost debited once to the most prominent eligible one; otherwise it is deferred, and the deferred queue
is drained after the round, share ignored, while spend is under the cap. The judge is a fake; no DB, no model."""
import importlib.util
import os

import pytest

import newscrawler.core as core

CONSTANTS = os.path.join(os.path.dirname(__file__), "..", "..", "newscrawler", "core", "constants.py")


def _tb():
    try:
        from newscrawler.core import timeline_budget
    except ImportError:
        timeline_budget = None
    assert timeline_budget is not None, f"SYS-239: {core.__name__}.timeline_budget does not exist"
    return timeline_budget


def _e(entity_id, prominence=1.0, mentions=5000, entity_type="PERSON", central=True, has_timeline=True):
    return _tb().PairEntity(entity_id, entity_type, central, has_timeline, prominence, mentions)


def _p(pair_id, left, right, *entities):
    return _tb().Proposal(pair_id, left, right, tuple(entities))


class FakeJudge:
    """Each call costs `cost` unless its pair is in `cached` (a cache hit: $0, no call)."""

    def __init__(self, cost=0.01, cached=()):
        self.cost, self.cached, self.calls = cost, set(cached), []

    def __call__(self, proposal):
        self.calls.append(proposal.pair_id)
        if proposal.pair_id in self.cached:
            return _tb().JudgeCall("same", "deepseek-v4-flash", 0, 0, 0.0, True)
        return _tb().JudgeCall("same", "deepseek-v4-flash", 500, 20, self.cost, False)


def _scheduler(cap=1.0, share=0.15, usage=None):
    log = usage if usage is not None else []
    return _tb().Scheduler(cap=cap, share=share, log_usage=lambda *row: log.append(row))


def test_ac1_judged_by_pair_salience_debited_once_to_the_most_prominent_eligible_gate_entity():
    judge = FakeJudge(cost=0.02)
    s = _scheduler(cap=1.0, share=0.15)          # share $0.15
    big, small = _e(1, prominence=0.9), _e(2, prominence=0.3)
    proposals = [_p("low", 0.1, 0.2, small), _p("high", 0.3, 0.8, big, small), _p("mid", 0.5, 0.4, big)]
    verdicts = s.run_round(proposals, judge)
    assert judge.calls == ["high", "mid", "low"], "max of the two branches' salience, highest first"
    assert verdicts == {"high": "same", "mid": "same", "low": "same"}
    assert s.entity_spent[1] == pytest.approx(0.04) and s.entity_spent[2] == pytest.approx(0.02)
    assert s.spent == pytest.approx(0.06), "each call's cost counted once"


def test_ac1_an_entity_at_its_share_is_not_debited_its_eligible_co_entity_is():
    judge = FakeJudge(cost=0.1)
    s = _scheduler(cap=1.0, share=0.15)
    big, small = _e(1, prominence=0.9), _e(2, prominence=0.3)
    s.run_round([_p("a", 0.9, 0.9, big), _p("b", 0.8, 0.8, big), _p("c", 0.7, 0.7, big, small)], judge)
    # a: big 0.1; b: big 0.2 (it was under its share when reached); c: big at its share -> small is debited
    assert judge.calls == ["a", "b", "c"]
    assert s.entity_spent[1] == pytest.approx(0.2) and s.entity_spent[2] == pytest.approx(0.1)


def test_ac1_locations_non_central_and_timeline_less_entities_never_gate():
    judge = FakeJudge(cost=0.2)
    s = _scheduler(cap=1.0, share=0.15)
    capped = _e(1, prominence=0.9)
    s.run_round([_p("first", 0.9, 0.9, capped)], judge)                   # entity 1 now at $0.2 >= $0.15
    others = (_e(10, 0.99, entity_type="LOCATION"), _e(11, 0.99, central=False), _e(12, 0.99, has_timeline=False))
    org = _e(13, 0.1, entity_type="ORGANIZATION")
    second = FakeJudge(cost=0.2)
    s.run_round([_p("blocked", 0.8, 0.8, capped, *others), _p("org", 0.7, 0.7, capped, org)], second)
    # "blocked" has no open gate (deferred, drained after); the ORGANIZATION opens "org"
    assert second.calls == ["org", "blocked"], second.calls
    assert 10 not in s.entity_spent and 11 not in s.entity_spent and 12 not in s.entity_spent
    assert s.entity_spent[13] == pytest.approx(0.2)


def test_ac1_a_cache_hit_debits_nothing():
    judge = FakeJudge(cost=0.05, cached={"hit"})
    usage = []
    s = _scheduler(cap=1.0, share=0.15, usage=usage)
    verdicts = s.run_round([_p("hit", 0.9, 0.9, _e(1)), _p("miss", 0.5, 0.5, _e(1))], judge)
    assert verdicts == {"hit": "same", "miss": "same"}
    assert s.spent == pytest.approx(0.05) and s.entity_spent[1] == pytest.approx(0.05)
    assert len(usage) == 1, usage


def test_ac2_all_gate_entities_at_share_defers_then_drains_in_salience_order_ignoring_the_share():
    judge = FakeJudge(cost=0.125)
    s = _scheduler(cap=0.5, share=0.2)           # share $0.10
    big, tail = _e(1, prominence=0.9), _e(2, prominence=0.1, mentions=50)
    proposals = [_p("b1", 0.9, 0.1, big), _p("b2", 0.8, 0.1, big), _p("b3", 0.7, 0.1, big),
                 _p("t1", 0.2, 0.1, tail), _p("b4", 0.75, 0.1, big)]
    s.run_round(proposals, judge)
    # main pass: b1 (big -> 0.125, at share), b2/b4/b3 deferred, t1 judged; drain: b2, b4, then the cap stops b3
    assert judge.calls == ["b1", "t1", "b2", "b4"], judge.calls
    assert s.spent == pytest.approx(0.5)
    report = s.report()
    assert report.cap_deferrals_count == 3
    assert report.deferred_drain_ratio == pytest.approx(2 / 3)


def test_ac2_nothing_left_to_drain_once_spend_reaches_the_cap():
    judge = FakeJudge(cost=0.1)
    s = _scheduler(cap=0.1, share=0.5)           # share $0.05
    s.run_round([_p("a", 0.9, 0.9, _e(1)), _p("b", 0.8, 0.8, _e(1))], judge)
    assert judge.calls == ["a"]


def test_ac3_at_the_cap_no_call_is_made_and_the_run_reports_its_counters():
    judge = FakeJudge(cost=0.125)
    usage = []
    s = _scheduler(cap=0.375, share=0.34, usage=usage)        # share $0.1275
    big = _e(1, prominence=0.9, mentions=8000)
    tail_a, tail_b = _e(2, prominence=0.2, mentions=300), _e(3, prominence=0.1, mentions=40)
    s.run_round([_p("x1", 0.9, 0.9, big), _p("x2", 0.8, 0.8, big), _p("t", 0.5, 0.5, tail_a)], judge)
    s.run_round([_p("y", 0.95, 0.95, big), _p("u", 0.4, 0.4, tail_b)], judge)
    # round 1: x1 (big 0.125), x2 (big 0.25), t (tail_a 0.125): spend 0.375 = the cap; round 2 makes no call
    assert judge.calls == ["x1", "x2", "t"], judge.calls
    assert len(usage) == 3
    report = s.report()
    assert report.stopped is not None and "cap" in report.stopped
    assert report.spend == pytest.approx(0.375)
    assert report.cap_deferrals_count == 0
    assert report.tail_entity_coverage == pytest.approx(0.5), "tail_a judged, tail_b queued but never judged"
    assert report.deferred_drain_ratio is None, "nothing was deferred"


def test_ac3_deferred_work_cut_by_the_cap_shows_in_the_drain_ratio():
    judge = FakeJudge(cost=0.125)
    s = _scheduler(cap=0.25, share=0.25)         # share $0.0625
    s.run_round([_p("a", 0.9, 0.9, _e(1)), _p("b", 0.8, 0.8, _e(1)), _p("c", 0.7, 0.7, _e(1))], judge)
    report = s.report()
    assert judge.calls == ["a", "b"]
    assert report.cap_deferrals_count == 2 and report.deferred_drain_ratio == pytest.approx(0.5)
    assert report.spend == pytest.approx(0.25)


def test_ac4_spend_is_logged_as_timeline_model():
    usage = []
    s = _scheduler(usage=usage)
    s.run_round([_p("a", 0.9, 0.9, _e(1))], FakeJudge(cost=0.01))
    assert usage == [("timeline:deepseek-v4-flash", 500, 20, 0.01)], usage


def _fresh_constants(monkeypatch, **env):
    for name in ("TIMELINE_DAILY_COST_LIMIT_USD", "TIMELINE_ENTITY_SHARE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    spec = importlib.util.spec_from_file_location("constants_sys239", CONSTANTS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ac4_defaults_are_050_and_015_read_from_env_vars(monkeypatch):
    defaults = _fresh_constants(monkeypatch)
    assert getattr(defaults, "TIMELINE_DAILY_COST_LIMIT_USD", None) == 0.50
    assert getattr(defaults, "TIMELINE_ENTITY_SHARE", None) == 0.15
    overridden = _fresh_constants(monkeypatch, TIMELINE_DAILY_COST_LIMIT_USD="0.25", TIMELINE_ENTITY_SHARE="0.3")
    assert (overridden.TIMELINE_DAILY_COST_LIMIT_USD, overridden.TIMELINE_ENTITY_SHARE) == (0.25, 0.3)
    s = _tb().Scheduler(log_usage=lambda *row: None)
    from newscrawler.core import constants
    assert (s.cap, s.share) == (constants.TIMELINE_DAILY_COST_LIMIT_USD, constants.TIMELINE_ENTITY_SHARE)
