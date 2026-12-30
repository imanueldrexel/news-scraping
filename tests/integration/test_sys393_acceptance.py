"""SYS-393 (#797), on newsaggregator_test only: undoing an older batch never writes its old ticker over the one a
later batch gave the survivor."""
import logging
import os
import sys
import uuid

import pytest
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_sys389_acceptance import (_entity, _merge, _open, _state, _sync_counts, client, merger,  # noqa: E402,F401
                                    migrated)

X, T = "ZZQX", "ZZQB"


def _scene(c, merger, merge_in_one):
    """Batch 1 cleared S's ticker X (with or without a merge); batch 2 merged B (ticker T) into S and gave S T."""
    with c.get_session() as s:
        surv, a = _entity(s, "Lt S", ticker=X), _entity(s, "Lt A")
        b = _entity(s, "Lt B", ticker=T)
        _sync_counts(s, [surv, a, b])
        s.commit()
    one, two = f"sys389-1-{uuid.uuid4().hex}", f"sys389-2-{uuid.uuid4().hex}"
    with c.get_session() as s:
        merger._set_ticker(s, one, surv, None)
        s.commit()
    if merge_in_one:
        _merge(c, merger, one, surv, a)
    _merge(c, merger, two, surv, b, ticker=T)
    return (surv, a, b), one, two


def _tickers(c, ids):
    with c.get_session() as s:
        return dict(s.execute(text("SELECT entity_id, ticker FROM entities WHERE entity_id = ANY(:i)"),
                              {"i": list(ids)}).fetchall())


def _removals(c, ids):
    with c.get_session() as s:
        return s.execute(text("SELECT entity_id, batch_id, old_ticker, undone_at FROM entity_ticker_removals "
                              "WHERE entity_id = ANY(:i) ORDER BY applied_at"), {"i": list(ids)}).fetchall()


@pytest.mark.parametrize("merge_in_one", [False, True], ids=["ticker_only", "with_merge"])
def test_ac1_undoing_batch_one_first_refuses_and_changes_nothing(migrated, merger, caplog, merge_in_one):
    c = migrated
    ids, one, two = _scene(c, merger, merge_in_one)
    before, ledger, removals = _state(c, ids), _open(c), _removals(c, ids)

    with caplog.at_level(logging.INFO, logger="merge_entities"):
        assert merger.main(["--undo-batch", one]) == 2

    assert two in caplog.text and "nothing was changed" in caplog.text
    assert _state(c, ids) == before and _open(c) == ledger and _removals(c, ids) == removals


@pytest.mark.parametrize("merge_in_one", [False, True], ids=["ticker_only", "with_merge"])
def test_ac2_undoing_batch_two_then_batch_one_gives_both_tickers_back(migrated, merger, merge_in_one):
    c = migrated
    (surv, a, b), one, two = _scene(c, merger, merge_in_one)

    assert merger.main(["--undo-batch", two]) == 0
    assert merger.main(["--undo-batch", one]) == 0

    assert _open(c) == {}
    assert _tickers(c, [surv, a, b]) == {surv: X, a: None, b: T}
