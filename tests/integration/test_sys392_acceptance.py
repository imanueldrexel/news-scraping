"""SYS-392 (#796), on newsaggregator_test only: a merge that an undo only replays does not need its old ticker
back, so a third entity holding it by now does not refuse the undo."""
import os
import sys
import uuid

import pytest
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_sys389_acceptance import (_entity, _merge, _open, _state, _sync_counts, client, merger,  # noqa: E402,F401
                                    migrated)

TICKER = "ZZQB"


def _set(c, merger, entity, ticker, batch=None):
    with c.get_session() as s:
        merger._set_ticker(s, batch or f"sys389-t-{uuid.uuid4().hex}", entity, ticker)
        s.commit()


def _scene(c, merger):
    """Batch 1: A into S. Batch 2: B (ticker T) into S and S gets T. T then moves from S to U."""
    with c.get_session() as s:
        surv, a, u = _entity(s, "Th S"), _entity(s, "Th A"), _entity(s, "Th U")
        b = _entity(s, "Th B", ticker=TICKER)
        _sync_counts(s, [surv, a, b, u])
        s.commit()
    one, two = f"sys389-1-{uuid.uuid4().hex}", f"sys389-2-{uuid.uuid4().hex}"
    _merge(c, merger, one, surv, a)
    _merge(c, merger, two, surv, b, ticker=TICKER)
    _set(c, merger, surv, None)
    _set(c, merger, u, TICKER)
    return (surv, a, b, u), one, two


def _tickers(c, ids):
    with c.get_session() as s:
        return dict(s.execute(text("SELECT entity_id, ticker FROM entities WHERE entity_id = ANY(:i)"),
                              {"i": list(ids)}).fetchall())


def _logged_ticker(c, merged_id):
    with c.get_session() as s:
        return s.execute(text("SELECT merged_entity->>'ticker' FROM entity_merges WHERE undone_at IS NULL "
                              "AND (merged_entity->>'entity_id')::bigint = :m"), {"m": merged_id}).scalar()


@pytest.mark.parametrize("how", ["batch", "merged"])
def test_ac1_undoing_batch_one_keeps_batch_two_merged_and_the_ticker_on_u(migrated, merger, how):
    c = migrated
    (surv, a, b, u), one, two = _scene(c, merger)
    argv = ["--undo-batch", one] if how == "batch" else ["--undo-merged", str(a), "--batch", one]

    assert merger.main(argv) == 0

    assert {m: v[1:] for m, v in _open(c).items()} == {b: (two, surv)}
    assert _tickers(c, [surv, a, u]) == {surv: None, a: None, u: TICKER}
    assert _logged_ticker(c, b) == TICKER       # B still comes back with it when batch 2 is undone


@pytest.mark.parametrize("after_batch_one", [False, True], ids=["as_is", "after_undoing_batch_one"])
def test_ac2_undoing_batch_two_refuses_and_changes_nothing(migrated, merger, after_batch_one):
    c = migrated
    ids, one, two = _scene(c, merger)
    if after_batch_one:
        assert merger.main(["--undo-batch", one]) == 0
    before, ledger = _state(c, ids), _open(c)

    assert merger.main(["--undo-batch", two]) == 2

    assert _state(c, ids) == before and _open(c) == ledger


def test_batch_two_comes_back_whole_once_the_ticker_is_free_again(migrated, merger):
    c = migrated
    (surv, a, b, u), one, two = _scene(c, merger)
    assert merger.main(["--undo-batch", one]) == 0
    _set(c, merger, u, None)

    assert merger.main(["--undo-batch", two]) == 0

    assert _open(c) == {}
    assert _tickers(c, [surv, b, u]) == {surv: None, b: TICKER, u: None}
