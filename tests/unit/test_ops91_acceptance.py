"""OPS-91 (#715): Frozen unit acceptance tests -- build_story_arc_dags commits judge verdicts
incrementally, judges borderline pairs concurrently, and stops cleanly on cap / wall clock.

No DB, no network: a FakeConn models psycopg2 commit/rollback semantics for story_arc_pair_cache.
"""
from datetime import date, timedelta
import threading
import time

import numpy as np
import pytest

from newscrawler.core.story_arc_dag import PROMPT_VERSION, EventNode, build_story_arc_dags
from scripts import build_story_arc_dags as builder


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self._rows = []
        self._one = None

    def __enter__(self):
        self.conn._enter()
        return self

    def __exit__(self, *exc):
        self.conn._exit()
        return False

    def execute(self, sql, params=None):
        c = self.conn
        self._rows, self._one = [], None
        if "INSERT INTO story_arc_pair_cache" in sql:
            p, ch, pv, verdict, _model, cost = params
            c.pending[(p, ch, pv)] = (verdict, cost)
        elif "FROM story_arc_pair_cache WHERE prompt_version" in sql:
            seen = {**c.committed, **c.pending}
            self._rows = [(k[0], k[1], k[2], v[0]) for k, v in seen.items() if k[2] == params[0]]
        elif "SUM(cost_usd)" in sql:
            self._one = (sum(v[1] for v in c.committed.values()),)
        elif "RETURNING arc_id" in sql:
            self._one = (1,)

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._one


class FakeConn:
    """Tracks committed vs pending pair-cache rows; flags concurrent use of the one connection."""

    def __init__(self):
        self.committed = {}
        self.pending = {}
        self.autocommit = False
        self.closed = False
        self._active = 0
        self._guard = threading.Lock()
        self.concurrent_use = False

    def _enter(self):
        with self._guard:
            self._active += 1
            if self._active > 1:
                self.concurrent_use = True

    def _exit(self):
        with self._guard:
            self._active -= 1

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.committed.update(self.pending)
        self.pending.clear()

    def rollback(self):
        self.pending.clear()

    def close(self):
        self.closed = True


def _word(i: int) -> str:
    out = ""
    for _ in range(4):
        out += chr(ord("a") + i % 26)
        i //= 26
    return "zq" + out


def _pair_events(n_pairs: int):
    """n_pairs independent (parent, child) borderline pairs, each sharing one private entity."""
    d0 = date(2026, 6, 1)
    events = []
    rng = np.random.default_rng(7)
    for i in range(n_pairs):
        base = rng.standard_normal(32).astype(np.float32)
        base /= np.linalg.norm(base)
        names = {1000 + i: f"Tokoh{_word(i)}"}
        for j, role in enumerate(("awal", "lanjut")):
            v = base + 0.05 * rng.standard_normal(32).astype(np.float32)
            v /= np.linalg.norm(v)
            events.append(
                EventNode(
                    event_id=2 * i + j + 1,
                    event_date=d0 + timedelta(days=5 * j),
                    title=f"{_word(i)} {role} berkembang pesat {_word(i + 7)}",
                    vector=v,
                    entity_ids=(1000 + i,),
                    entity_names=names,
                    canonical_outlet_count=3,
                )
            )
    return events


BUILD = dict(borderline_cosine_min=0.5, high_cosine_min=2.0, call_ceiling_usd=0.0005)


def test_ac1_judge_raises_on_pair_n_earlier_verdicts_already_committed_and_never_rejudged():
    events = _pair_events(12)
    conn = FakeConn()
    cache = builder.SQLPairCache(conn)
    cache.load_all(PROMPT_VERSION)
    calls, ok_keys = [], []
    lock = threading.Lock()

    def judge(parent, child, cos, jac):
        with lock:
            calls.append((parent.event_id, child.event_id))
            n = len(calls)
        if n == 6:
            raise RuntimeError("judge boom")
        with lock:
            ok_keys.append((parent.event_id, child.event_id, PROMPT_VERSION))
        return "same_arc", 0.0001

    with pytest.raises(RuntimeError, match="judge boom"):
        build_story_arc_dags(events, borderline_judge=judge, pair_cache=cache, judge_workers=1, **BUILD)

    conn.rollback()  # what a dying connection does to anything left uncommitted
    assert len(ok_keys) == 5
    assert set(conn.committed) == set(ok_keys), "verdicts 1..N-1 must already be committed"

    # a rerun on a fresh cache never re-judges the committed pairs
    cache2 = builder.SQLPairCache(conn)
    cache2.load_all(PROMPT_VERSION)
    rejudged = []

    def judge2(parent, child, cos, jac):
        rejudged.append((parent.event_id, child.event_id, PROMPT_VERSION))
        return "different", 0.0001

    res = build_story_arc_dags(events, borderline_judge=judge2, pair_cache=cache2, judge_workers=1, **BUILD)
    assert not (set(rejudged) & set(ok_keys))
    assert res.cache_hits == 5
    assert len(rejudged) == 12 - 5


def test_ac1_concurrent_judge_failure_keeps_every_finished_verdict():
    events = _pair_events(15)
    conn = FakeConn()
    cache = builder.SQLPairCache(conn)
    cache.load_all(PROMPT_VERSION)
    done, lock, counter = [], threading.Lock(), [0]

    def judge(parent, child, cos, jac):
        with lock:
            counter[0] += 1
            n = counter[0]
        time.sleep(0.01)
        if n == 9:
            raise RuntimeError("judge boom")
        with lock:
            done.append((parent.event_id, child.event_id, PROMPT_VERSION))
        return "same_arc", 0.0001

    with pytest.raises(RuntimeError, match="judge boom"):
        build_story_arc_dags(events, borderline_judge=judge, pair_cache=cache, judge_workers=4, **BUILD)
    conn.rollback()
    assert done and set(conn.committed) == set(done)
    assert not conn.concurrent_use, "one psycopg2 connection must never be used by two threads at once"


def test_ac2_100_borderline_pairs_with_50ms_judge_finish_within_2s_and_all_cached():
    events = _pair_events(100)
    conn = FakeConn()
    cache = builder.SQLPairCache(conn)
    cache.load_all(PROMPT_VERSION)

    def judge(parent, child, cos, jac):
        time.sleep(0.05)
        return "same_arc", 0.0001

    t0 = time.monotonic()
    res = build_story_arc_dags(events, borderline_judge=judge, pair_cache=cache, judge_workers=16, **BUILD)
    wall = time.monotonic() - t0
    assert res.judge_calls == 100
    assert wall <= 2.0, f"100 x 50 ms judge took {wall:.2f}s"
    assert len(conn.committed) == 100 and not conn.pending
    assert not conn.concurrent_use


def test_ac2_default_pool_is_concurrent_in_the_cli_builder():
    assert builder.DEFAULT_JUDGE_WORKERS >= 4


def test_ac3_daily_cap_stops_judging_keeps_cached_verdicts():
    events = _pair_events(30)
    conn = FakeConn()
    cache = builder.SQLPairCache(conn)
    cache.load_all(PROMPT_VERSION)

    def judge(parent, child, cos, jac):
        time.sleep(0.005)
        return "same_arc", 0.001

    res = build_story_arc_dags(
        events, borderline_judge=judge, pair_cache=cache, judge_workers=4, daily_cap_usd=0.01,
        **{**BUILD, "call_ceiling_usd": 0.001},
    )
    assert res.cap_reached is True
    assert 0 < res.judge_calls < 30
    assert res.judge_spend_usd <= 0.01 + 1e-9
    assert len(conn.committed) == res.judge_calls


def test_ac3_wall_clock_limit_stops_judging_keeps_cached_verdicts():
    events = _pair_events(60)
    conn = FakeConn()
    cache = builder.SQLPairCache(conn)
    cache.load_all(PROMPT_VERSION)

    def judge(parent, child, cos, jac):
        time.sleep(0.05)
        return "same_arc", 0.0001

    res = build_story_arc_dags(
        events, borderline_judge=judge, pair_cache=cache, judge_workers=2,
        deadline_monotonic=time.monotonic() + 0.3, **BUILD,
    )
    assert res.wall_limit_reached is True
    assert 0 < res.judge_calls < 60
    assert len(conn.committed) == res.judge_calls


def _install_main_fakes(monkeypatch, n_pairs, judge):
    conn = FakeConn()
    monkeypatch.setattr(builder, "_connect_db", lambda: conn)
    events = _pair_events(n_pairs)
    monkeypatch.setattr(builder, "load_event_nodes", lambda c, **kw: (events, {"min_date": None, "max_date": None}))
    monkeypatch.setattr(builder, "make_live_borderline_judge", lambda: judge)
    monkeypatch.setattr(builder, "BORDERLINE_COSINE_MIN", 0.5, raising=False)
    monkeypatch.setattr(builder, "PROD_BORDERLINE_COSINE_MIN", 0.5)
    return conn


def test_ac3_main_wall_clock_limit_exits_zero_and_keeps_verdicts(monkeypatch):
    def judge(parent, child, cos, jac):
        time.sleep(0.05)
        return "different", 0.0001

    conn = _install_main_fakes(monkeypatch, 80, judge)
    rc = builder.main(["--daily-cap-usd", "0.15", "--max-wall-seconds", "0.4", "--judge-workers", "2"])
    assert rc == 0
    assert 0 < len(conn.committed) < 80
    assert not conn.pending


def test_ac3_main_daily_cap_reached_exits_zero_and_keeps_verdicts(monkeypatch):
    def judge(parent, child, cos, jac):
        return "different", 0.01

    conn = _install_main_fakes(monkeypatch, 40, judge)
    rc = builder.main(["--daily-cap-usd", "0.05", "--judge-workers", "1"])
    assert rc == 0
    assert 0 < len(conn.committed) <= 5
