"""SYS-260 (#550, ADR-036 build lane 2/5): the production pair judge, the moment tree and stable event ids.

The judge is SYS-252's arm as measured (owner, 2026-11-30): the card prompt over branch cards, one order, unsure =
different, cached by the pair key; one lock per key. Moments form top-k nearest-first behind the shared-anchor rule
and the card vetoes (`central_anchor_c000`). Ids carry forward by a Hungarian match on member Jaccard; a moment with
no new member for 3 days is frozen and never judged again."""
import threading
import time
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from newscrawler.core import event_card
from newscrawler.core.extraction_provider import Completion

WIB = timezone(timedelta(hours=7))
T0 = datetime(2026, 11, 28, 8, 0, tzinfo=WIB)


def _judge_module():
    try:
        from newscrawler.core import event_judge
    except ImportError:
        event_judge = None
    assert event_judge is not None, "SYS-260: newscrawler.core.event_judge does not exist"
    return event_judge


def _moments_module():
    from newscrawler.core import event_moments
    assert hasattr(event_moments, "form_moments_topk"), "SYS-260: event_moments has no production top-k formation"
    return event_moments


def _atom(sid, hours, vector, headline="Budi Sistuju diperiksa penyidik soal dana tol"):
    art = event_card.Article(sid, T0 + timedelta(hours=hours), headline, f"{headline}. Pemeriksaan berlangsung.",
                             {7: "Budi Sistuju"})
    return event_card.Atom(str(sid), [art], vector)


class _Provider:
    """A priced provider that answers `same`; `delay` keeps a call in flight so two threads overlap."""
    name = "deepseek-v4-flash"
    priced = True

    def __init__(self, delay=0.0):
        self.delay, self.calls = delay, 0
        self._lock = threading.Lock()

    def complete(self, prompt):
        with self._lock:
            self.calls += 1
        time.sleep(self.delay)
        return Completion('{"label": "same", "why": "satu pemeriksaan"}', 300, 12)


def _judge(provider, cap=0.50, spent=0.0):
    ej = _judge_module()
    usage = MagicMock(name="log_usage")
    return ej.PairJudge(provider, ej.MemoryStore(), usage, cap=cap, spent=spent), usage


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_a_cached_verdict_is_answered_without_a_call_at_no_cost():
    provider = _Provider()
    judge, usage = _judge(provider)
    x, y = (_atom(101, 0, [1.0, 0.0]),), (_atom(102, 1, [0.999, 0.02]),)
    assert judge(x, y) == "same"
    spent = judge.spent
    assert judge(x, y) == "same"
    assert provider.calls == 1
    assert judge.spent == spent
    assert usage.call_count == 1
    assert usage.call_args.args[0] == "timeline:deepseek-v4-flash"


def test_ac1_one_key_asked_by_two_threads_makes_exactly_one_call():
    provider = _Provider(delay=0.3)
    judge, _ = _judge(provider)
    x, y = (_atom(101, 0, [1.0, 0.0]),), (_atom(102, 1, [0.999, 0.02]),)
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(judge(x, y))) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert answers == ["same", "same"]
    assert provider.calls == 1


def test_ac1_a_spent_cap_stops_the_night_and_leaves_the_rest_split():
    em = _moments_module()
    provider = _Provider()
    judge, usage = _judge(provider, cap=0.50, spent=0.50)
    atoms = [_atom(101, 0, [1.0, 0.0]), _atom(102, 1, [0.999, 0.02]), _atom(103, 2, [0.998, 0.03])]
    run = em.form_moments_topk(atoms, judge, target_id=0)
    assert run.stopped is not None and run.stopped.startswith("budget_spent")
    assert sorted(tuple(a.atom_id for a in m) for m in run.moments) == [("101",), ("102",), ("103",)]
    assert provider.calls == 0 and usage.call_count == 0


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_a_moment_keeps_its_id_on_the_next_night():
    em = _moments_module()
    assert hasattr(em, "carry_ids"), "SYS-260: event_moments has no id carry-forward"
    previous = {10: frozenset({1, 2}), 11: frozenset({3})}
    tonight = [frozenset({1, 2, 4}), frozenset({3}), frozenset({5})]
    assert em.carry_ids(previous, tonight) == [10, 11, None]


def test_ac2_ids_are_matched_to_maximise_total_jaccard():
    em = _moments_module()
    assert hasattr(em, "carry_ids"), "SYS-260: event_moments has no id carry-forward"
    previous = {1: frozenset({1, 2, 3}), 2: frozenset({5, 6, 7, 8, 9, 10})}
    # moment 0 overlaps event 2 slightly more (3/8 vs 2/6) but moment 1 can only be event 2 (3/7)
    tonight = [frozenset({1, 2, 5, 6, 7}), frozenset({8, 9, 10, 11})]
    assert em.carry_ids(previous, tonight) == [1, 2]


def test_ac2_a_moment_quiet_for_3_days_is_frozen_and_never_judged_again():
    em = _moments_module()
    assert hasattr(em, "frozen"), "SYS-260: event_moments has no freeze rule"
    day = date(2026, 12, 5)
    assert em.frozen({10: date(2026, 12, 2), 11: date(2026, 12, 3)}, day) == {10}

    from newscrawler.core import timeline_build as tb
    assert hasattr(tb, "_judgeable"), "SYS-260: the night does not leave frozen members out"
    rows = [tb._Row(sid, "SRC", T0, "h", "b", "l", {7: "Budi Sistuju"}) for sid in (1, 2)]
    assert [r.sitemap_id for r in tb._judgeable(rows, {1})] == [2]
