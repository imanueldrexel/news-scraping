"""SYS-389 round 3 (#795), on newsaggregator_test only: a merge that an undo replays keeps the ticker it gave the
survivor, although the restored entity holds that ticker until the replay deletes it again."""
import os
import sys
import uuid

import pytest
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_sys389_acceptance import (_affiliation, _entity, _merge, _open, _sync_counts, client,  # noqa: E402,F401
                                    merger, migrated)

TICKER = "ZZQB"


def _tickers(c, ids):
    with c.get_session() as s:
        return dict(s.execute(text("SELECT entity_id, ticker FROM entities WHERE entity_id = ANY(:i)"),
                              {"i": list(ids)}).fetchall())


def _removals(c, entity_id):
    """Every entity_ticker_removals row of this entity, open or undone."""
    with c.get_session() as s:
        return s.execute(text("SELECT batch_id, old_ticker, undone_at FROM entity_ticker_removals "
                              "WHERE entity_id = :e ORDER BY applied_at"), {"e": entity_id}).fetchall()


@pytest.mark.parametrize("how", ["earlier_batch", "same_batch_merged"])
@pytest.mark.parametrize("moves", [False, True], ids=["control_survivor_had_it", "survivor_took_it"])
def test_a_replayed_merge_keeps_the_ticker_it_gave_the_survivor(migrated, merger, how, moves):
    c = migrated
    with c.get_session() as s:
        surv = _entity(s, "Tr S", ticker=None if moves else TICKER)
        first = _entity(s, "Tr C")
        a = _entity(s, "Tr A", ticker=TICKER if moves else None)
        _sync_counts(s, [surv, first, a])
        s.commit()
    one = f"sys389-1-{uuid.uuid4().hex}"
    two = one if how == "same_batch_merged" else f"sys389-2-{uuid.uuid4().hex}"
    _merge(c, merger, one, surv, first)
    _merge(c, merger, two, surv, a, ticker=TICKER if moves else None)   # the ticker plan
    assert _tickers(c, [surv]) == {surv: TICKER}
    removals = _removals(c, surv)
    assert len(removals) == (1 if moves else 0)

    argv = ["--undo-batch", one] if how == "earlier_batch" else ["--undo-merged", str(first), "--batch", one]
    assert merger.main(argv) == 0

    assert set(_open(c)) == {a}                       # the other merge stays
    assert _tickers(c, [surv]) == {surv: TICKER}      # and so does the ticker it gave the survivor
    assert _removals(c, surv) == removals             # still logged once, under the batch that gave it


def test_a_replayed_chain_carries_the_ticker_into_the_next_ledger_row(migrated, merger):
    """S takes A's ticker and is later merged away; both merges are replayed, so the second one must log S with
    the ticker, or undoing it afterwards brings S back without."""
    c = migrated
    with c.get_session() as s:
        other, person = _entity(s, "Ch Z", "PERSON"), _entity(s, "Ch C", "PERSON")
        surv, w = _entity(s, "Ch S"), _entity(s, "Ch W")
        a = _entity(s, "Ch A", ticker=TICKER)
        _affiliation(s, person, surv)       # makes the merges around S depend on the merge of person C
        _sync_counts(s, [other, person, surv, w, a])
        s.commit()
    one, two, three = (f"sys389-{n}-{uuid.uuid4().hex}" for n in (1, 2, 3))
    _merge(c, merger, one, other, person)
    _merge(c, merger, two, surv, a, ticker=TICKER)
    _merge(c, merger, three, w, surv)

    assert merger.main(["--undo-batch", one]) == 0
    assert set(_open(c)) == {a, surv}
    assert merger.main(["--undo-batch", three]) == 0

    assert _tickers(c, [surv]) == {surv: TICKER}
