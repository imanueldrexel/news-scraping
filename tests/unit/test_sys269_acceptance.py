"""SYS-269 (#561) round 2: B2 #564 (Verify crashes on torn lines two concurrent --dev-b runs left in the dev B ledger and
the panel cache) and the owner's changed AC1/AC2 (verbatim share and the `mention` LB are reported, not gated).

B1 #563 is disputed, not tested here: its test asserts the verbatim gate the owner removed from AC1."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "experiments"))
import timeline_eval as te  # noqa: E402
import timeline_r14_mentions as r14  # noqa: E402


def _write(path, lines):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def test_b2_ledger_loads_past_a_torn_line(tmp_path):
    path = str(tmp_path / "spend.jsonl")
    _write(path, [json.dumps({"kind": "extract", "usd": 0.25}), "000001e-05}",
                  json.dumps({"kind": "mention", "usd": 0.5})])
    assert r14.Ledger(path).total() == pytest.approx(0.75)


def test_b2_reply_cache_loads_past_a_torn_line(tmp_path):
    path = str(tmp_path / "cache.jsonl")
    row = {"prompt": r14.PROMPT_ID, "sid": 7, "reply": "{}", "in": 1, "out": 1, "usd": 0.0}
    _write(path, [json.dumps(row), 'ing\\"}"}', json.dumps({**row, "sid": 8})])
    cache = r14.ReplyCache(path)
    assert cache.get(7) is not None and cache.get(8) is not None


def test_b2_read_jsonl_names_the_torn_lines(tmp_path):
    path = str(tmp_path / "panel.jsonl")
    _write(path, [json.dumps({"k": 1}), "{\"k\": ", json.dumps({"k": 3}), "}"])
    rows, torn = te.read_jsonl(path)
    assert [r["k"] for r in rows] == [1, 3] and torn == [2, 4]


def test_b2_a_second_run_of_one_draw_is_refused(tmp_path):
    with te.exclusive_run("r14_dev_b", str(tmp_path)):
        with pytest.raises(SystemExit) as refused:
            with te.exclusive_run("r14_dev_b", str(tmp_path)):
                pass
    assert refused.value.code == 2
    with te.exclusive_run("r14_dev_b", str(tmp_path)):      # released when the first run ends
        pass


def test_ac1_changed_gates_parse_cost_and_spend_not_verbatim():
    ok = {"parse_rate": 1.0, "usd_per_day": 0.18, "verbatim_rate": 0.90}
    assert r14.ac1_gate(ok, spend=0.30)
    assert not r14.ac1_gate({**ok, "parse_rate": 0.98}, spend=0.30)
    assert not r14.ac1_gate({**ok, "usd_per_day": 0.31}, spend=0.30)
    assert not r14.ac1_gate(ok, spend=1.01)
