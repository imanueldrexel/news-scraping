"""SYS-389 round 2 (#794), on newsaggregator_test only: an undo after a ticker moved between entities never
ends in an uncaught UniqueViolation on entities_ticker_uq. It succeeds, or refuses (exit 2) and changes nothing."""
import logging
import os
import sys
import uuid

import pytest
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_sys389_acceptance import (_entity, _merge, _open, _state, _sync_counts, client, merger,  # noqa: E402,F401
                                    migrated)

TICKER = "ZZQB"


def _four(c, ticker_of_a=None):
    with c.get_session() as s:
        surv = _entity(s, "Tk S")
        a = _entity(s, "Tk A", ticker=ticker_of_a)
        b, u = _entity(s, "Tk B"), _entity(s, "Tk U")
        _sync_counts(s, [surv, a, b, u])
        s.commit()
    return surv, a, b, u


def _give(c, merger, entity, ticker):
    with c.get_session() as s:
        merger._set_ticker(s, f"sys389-t-{uuid.uuid4().hex}", entity, ticker)
        s.commit()


def _tickers(c, ids):
    with c.get_session() as s:
        return dict(s.execute(text("SELECT entity_id, ticker FROM entities WHERE entity_id = ANY(:i)"),
                              {"i": list(ids)}).fetchall())


def _two_batches(c, merger, moved):
    """A into S, S gets the ticker, B into S; then (moved) the ticker goes from S to U."""
    surv, a, b, u = _four(c)
    one, two = f"sys389-1-{uuid.uuid4().hex}", f"sys389-2-{uuid.uuid4().hex}"
    _merge(c, merger, one, surv, a)
    _give(c, merger, surv, TICKER)
    _merge(c, merger, two, surv, b)
    if moved:
        _give(c, merger, surv, None)
        _give(c, merger, u, TICKER)
    return (surv, a, b, u), one, two


@pytest.mark.parametrize("moved", [False, True], ids=["control_ticker_stays", "ticker_moved"])
def test_undoing_batch_one_keeps_batch_two_and_the_tickers(migrated, merger, moved):
    c = migrated
    (surv, a, b, u), one, two = _two_batches(c, merger, moved)

    assert merger.main(["--undo-batch", one]) == 0

    assert {m: v[1:] for m, v in _open(c).items()} == {b: (two, surv)}
    assert _tickers(c, [surv, a, u]) == {surv: None if moved else TICKER, a: None, u: TICKER if moved else None}


@pytest.mark.parametrize("how", ["batch", "merged"])
def test_undoing_batch_two_after_the_ticker_moved(migrated, merger, how):
    c = migrated
    (surv, a, b, u), one, two = _two_batches(c, merger, moved=True)
    argv = ["--undo-batch", two] if how == "batch" else ["--undo-merged", str(b), "--batch", two]

    assert merger.main(argv) == 0

    assert set(_open(c)) == {a}
    assert _tickers(c, [surv, b, u]) == {surv: None, b: None, u: TICKER}


@pytest.mark.parametrize("how", ["batch", "merged"])
def test_a_restored_entity_whose_ticker_is_taken_is_refused(migrated, merger, caplog, how):
    c = migrated
    surv, a, b, u = _four(c, ticker_of_a=TICKER)
    batch = f"sys389-1-{uuid.uuid4().hex}"
    _merge(c, merger, batch, surv, a)
    _give(c, merger, u, TICKER)         # free while A is merged away
    ids = [surv, a, b, u]
    before, ledger = _state(c, ids), _open(c)
    argv = ["--undo-batch", batch] if how == "batch" else ["--undo-merged", str(a), "--batch", batch]

    with caplog.at_level(logging.INFO, logger="merge_entities"):
        assert merger.main(argv) == 2

    assert TICKER in caplog.text and "nothing was changed" in caplog.text
    assert _state(c, ids) == before and _open(c) == ledger


def test_a_ticker_removal_that_cannot_come_back_is_refused(migrated, merger):
    c = migrated
    surv, a, b, u = _four(c, ticker_of_a=TICKER)
    batch = f"sys389-strip-{uuid.uuid4().hex}"
    with c.get_session() as s:
        merger._set_ticker(s, batch, a, None)
        s.commit()
    _give(c, merger, u, TICKER)
    before = _state(c, [surv, a, b, u])

    assert merger.main(["--undo-batch", batch]) == 2

    assert _state(c, [surv, a, b, u]) == before


def test_a_ticker_the_survivor_took_from_the_merged_entity_goes_back(migrated, merger):
    c = migrated
    surv, a, b, u = _four(c, ticker_of_a=TICKER)
    batch = f"sys389-1-{uuid.uuid4().hex}"
    _merge(c, merger, batch, surv, a, ticker=TICKER)    # the ticker plan: merge, then give the survivor the ticker

    assert merger.main(["--undo-batch", batch]) == 0

    assert _tickers(c, [surv, a]) == {surv: None, a: TICKER}
