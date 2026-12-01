"""QA of SYS-269 (#561), round 1, audited at 9079cbc. Run from the repo root:

    venv\\Scripts\\python.exe -m pytest tests/qa/qa_20261201/test_qa_sys269.py -q -p no:cacheprovider

B1 (AC1): the dev B bar's verbatim share is under 0.98 in both measurements: the dev's committed report and QA's
re-run from the dev's caches (scripts/experiments/qa_20261201/qa_sys269_devb_rerun.json).
B2 (CRASH): the Verify command crashes at HEAD in the live tree, because the dev B spend ledger and the
`mention_pair` panel cache hold torn lines (two --dev-b processes appended to them at the same time).
The controls pass: parse rate and daily cost meet their bars, and the dev A ledger loads.
"""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "experiments"))
OUT = os.path.join(ROOT, "reports", "timeline_eval")
QA_RERUN = os.path.join(ROOT, "scripts", "experiments", "qa_20261201", "qa_sys269_devb_rerun.json")
DEV_REPORT = os.path.join(OUT, "r14_mentions_dev_b.json")


def _extraction(path):
    if not os.path.exists(path):
        pytest.skip(f"{path} not present")
    return json.load(open(path, encoding="utf-8"))["extraction"]


@pytest.mark.skip(reason="B1 #563 rejected in round 2: the owner changed AC1 (2026-12-01); the verbatim share is reported, not gated")
@pytest.mark.parametrize("path", [QA_RERUN, DEV_REPORT], ids=["qa_rerun", "dev_report"])
def test_b1_ac1_verbatim_share_meets_bar(path):
    ext = _extraction(path)
    assert ext["verbatim_rate"] >= 0.98, f"{ext['verbatim']}/{ext['mentions']} = {ext['verbatim_rate']:.4f}"


@pytest.mark.parametrize("path", [QA_RERUN, DEV_REPORT], ids=["qa_rerun", "dev_report"])
def test_b1_control_parse_and_cost_meet_bars(path):
    ext = _extraction(path)
    assert ext["parse_rate"] >= 0.99 and ext["usd_per_day"] <= 0.30


def _jsonl_ok(path):
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if line.strip():
                try:
                    json.loads(line)
                except ValueError as e:
                    return f"line {n}: {line[:40]!r}: {e}"
    return ""


@pytest.mark.parametrize("rel", ["reports/timeline_eval/r14_spend_dev_b.jsonl",
                                 "reports/judge_panel/mention_pair_cache.jsonl"])
def test_b2_verify_inputs_are_whole_jsonl(rel):
    path = os.path.join(ROOT, rel)
    if not os.path.exists(path):
        pytest.skip(f"{rel} not present")
    assert _jsonl_ok(path) == ""


def test_b2_verify_ledger_loads():
    import timeline_r14_mentions as r14
    path = os.path.join(OUT, "r14_spend_dev_b.jsonl")
    if not os.path.exists(path):
        pytest.skip("no dev B ledger")
    r14.Ledger(path)          # Verify dies here: json.decoder.JSONDecodeError: Extra data


def test_b2_control_dev_a_ledger_loads():
    import timeline_r14_mentions as r14
    path = os.path.join(OUT, "r14_spend_dev_a.jsonl")
    if not os.path.exists(path):
        pytest.skip("no dev A ledger")
    assert r14.Ledger(path).total() > 0
