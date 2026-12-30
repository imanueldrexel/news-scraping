"""SYS-391 (#793), on newsaggregator_test only: `judge_panel.py --task merge --prune` refuses (exit 2) instead of
a traceback when a later merge blocks the undo. The panel is stubbed (no call, no spend); the listing of the batch's merges and the undo are real. The later batch
lands while the panel judges: a survivor already merged away when the prune starts is not listed at all."""
import importlib.util
import os
import sys
import uuid
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_sys389_acceptance import (ROOT, _entity, _merge, _open, _state, _sync_counts, client, merger,  # noqa: E402,F401
                                    migrated)


@pytest.fixture(scope="module")
def panel_script():
    spec = importlib.util.spec_from_file_location("judge_panel_sys391", os.path.join(ROOT, "scripts", "judge_panel.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _prune(script, monkeypatch, client, batch, while_judging=lambda: None):
    """prune() with a calibrated panel that judges every merge of the batch wrong."""
    task = script.jp.MERGE

    def judge_all(panel, items, max_usd):
        if items:       # the batch's merges, not the (empty) anchors
            while_judging()
        return {k: SimpleNamespace(label=task.failing, reason="stub") for k in items}, [], None

    monkeypatch.setattr(script, "merge_anchors", lambda session: ({}, []))
    monkeypatch.setattr(script, "judge_all", judge_all)
    monkeypatch.setattr(script.jp, "calibrate", lambda *a: SimpleNamespace(delegate_only=False))
    monkeypatch.setattr(script.jp, "calibration_text", lambda *a: "stub")
    monkeypatch.setattr(script.jp, "calibrated", lambda *a: True)
    return script.prune(SimpleNamespace(task=task, spent=0.0), client, batch, False)


def _batch(c, merger):
    with c.get_session() as s:
        surv, a, z = _entity(s, "Pr S"), _entity(s, "Pr A"), _entity(s, "Pr Z")
        _sync_counts(s, [surv, a, z])
        s.commit()
    batch = f"sys389-1-{uuid.uuid4().hex}"
    _merge(c, merger, batch, surv, a)
    return (surv, a, z), batch


def test_ac1_a_later_merge_refuses_names_it_and_changes_nothing(migrated, merger, panel_script, monkeypatch, capsys):
    c = migrated
    (surv, a, z), batch = _batch(c, merger)
    seen = {}

    def later_batch():
        _merge(c, merger, f"sys389-2-{uuid.uuid4().hex}", z, surv)
        seen["state"], seen["ledger"] = _state(c, [surv, a, z]), _open(c)

    assert _prune(panel_script, monkeypatch, c, batch, later_batch) == 2
    before, ledger = seen["state"], seen["ledger"]

    assert f"merge {ledger[surv][0]}" in capsys.readouterr().out
    assert _state(c, [surv, a, z]) == before and _open(c) == ledger


def test_ac2_without_a_later_merge_the_prune_undoes_and_exits_0(migrated, merger, panel_script, monkeypatch):
    c = migrated
    (surv, a, z), batch = _batch(c, merger)

    assert _prune(panel_script, monkeypatch, c, batch) == 0

    assert _open(c) == {}
    assert set(_state(c, [surv, a, z])["entities"]) == {surv, a, z}
