"""SYS-213 (#479, ADR-009): the group_divergence backtest's gate on synthetic bars."""
import importlib.util
import os
from datetime import date, timedelta

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _backtest():
    spec = importlib.util.spec_from_file_location("backtest_group_divergence", os.path.join(
        ROOT, "scripts", "experiments", "backtest_group_divergence.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _world(seed, follow, n_days=500, groups=8, size=3, others=24, jump_p=0.015, jump=0.10):
    """8 groups of 3 and 24 outsiders in two sectors; 1% idiosyncratic noise and occasional 10% jumps. With
    `follow`, a member's jump is copied onto the rest of its group two trading days later."""
    from newscrawler.core.price_source import Bar, FakePriceSource
    rng = np.random.default_rng(seed)
    days, d = [], date(2024, 1, 1)
    while len(days) < n_days:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    members = [["G%d%d" % (g, m) for m in range(size)] for g in range(groups)]
    tickers = [t for g in members for t in g] + ["O%02d" % k for k in range(others)]
    col = {t: k for k, t in enumerate(tickers)}
    index_r = rng.normal(0, 0.01, n_days)
    r = rng.normal(0, 0.01, (n_days, len(tickers)))
    jumps = (rng.random((n_days, len(tickers))) < jump_p) * rng.choice([-jump, jump], (n_days, len(tickers)))
    r += jumps
    if follow:
        for g in members:
            for t in g:
                for day in np.nonzero(jumps[:, col[t]])[0]:
                    if day + 2 < n_days:
                        for other in g:
                            if other != t:
                                r[day + 2, col[other]] += jumps[day, col[t]]
    index_close = 1000 * np.cumprod(1 + index_r)
    closes = 100 * np.cumprod(1 + r + index_r[:, None], axis=0)
    stocks = {t: [Bar(days[i], None, float(closes[i, k]), None) for i in range(n_days)] for t, k in col.items()}
    index = [Bar(days[i], None, float(index_close[i]), None) for i in range(n_days)]
    sectors = {t: "S%d" % (k % 2) for t, k in col.items()}
    return FakePriceSource(stocks, index), [set(g) for g in members], sectors, days[0], days[-1]


def _gate(world):
    from newscrawler.core.signal_gate import events, gate
    return gate(events(_backtest().observations(*world)))


def test_ac1_a_two_day_follow_passes_and_independent_bars_fail():
    assert _gate(_world(1, follow=True)).passed
    passed = sum(_gate(_world(seed, follow=False)).passed for seed in range(100))
    assert 100 - passed >= 95


def test_ac2_two_candidates_of_one_trigger_event_are_one_event():
    from newscrawler.core.signal_gate import Observation, events
    day = date(2026, 11, 2)
    evts = events([Observation(("BBCA", day), 0.04, 0.01, 1), Observation(("BBCA", day), -0.02, 0.03, 1),
                   Observation(("BMRI", day), 0.01, 0.01, -1)])
    assert len(evts) == 2
    first = next(e for e in evts if e.key == ("BBCA", day))
    assert (round(first.value, 6), round(first.baseline, 6), round(first.signed, 6)) == (0.03, 0.02, 0.01)
