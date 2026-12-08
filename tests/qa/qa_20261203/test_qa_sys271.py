r"""QA of SYS-271 (#565), round 1 (HELD check): control tests for `timeline_r16_glm_pair_judge.py` and
committed report checks. All pass at HEAD; they exist so mutants of the pure math, tie-breakers,
medoid equivalence, storage/usage guards, and report gates go red.

Run: venv\Scripts\python.exe -m pytest tests/qa/qa_20261203/test_qa_sys271.py -q -p no:cacheprovider
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
EXP_DIR = os.path.join(ROOT, "scripts", "experiments")
if ROOT not in sys.path:
    sys.path.append(ROOT)
if EXP_DIR not in sys.path:
    sys.path.append(EXP_DIR)

import timeline_r16_glm_pair_judge as r16  # noqa: E402
from newscrawler.core import event_card, judge_panel as jp  # noqa: E402

WIB = timezone(timedelta(hours=7))


def _atom(sid, centroid):
    art = event_card.Article(
        sitemap_id=sid,
        published_at=datetime(2026, 11, 20, 8, tzinfo=WIB),
        headline=f"Headline {sid}",
        lead=f"Lead {sid}.",
        entities={1: "Entity"},
    )
    return event_card.Atom(atom_id=f"a{sid}", articles=(art,), centroid=list(centroid))


def test_wilson_bounds():
    lo, hi = r16.wilson(35, 150)
    assert hi == pytest.approx(jp.wilson_upper(35, 150), abs=1e-4)
    assert hi == pytest.approx(0.2946, abs=1e-4)
    assert lo < 35 / 150 < hi

    assert r16.wilson(144, 200)[0] == pytest.approx(0.6651, abs=1e-4)
    assert r16.wilson(153, 200)[0] == pytest.approx(0.7124, abs=1e-4)
    assert r16.wilson(0, 0) == (0.0, 1.0)


def test_paired_diff_upper_newcombe10():
    # Matches dev B run 7 cells (a=138, b=19, c=6, d=37) -> 0.105968
    ub = r16.paired_diff_upper(138, 19, 6, 37)
    assert ub == pytest.approx(0.105968, abs=1e-4)

    # Positive correlation (a*d > b*c) narrows UB compared to uncorrelated (phi=0)
    l1_lo, u1_hi = r16.wilson(138 + 19, 200)
    l2_lo, u2_hi = r16.wilson(138 + 6, 200)
    p1, p2 = (138 + 19) / 200, (138 + 6) / 200
    uncorr_ub = min(1.0, p1 - p2 + ((u1_hi - p1) ** 2 + (p2 - l2_lo) ** 2) ** 0.5)
    assert ub < uncorr_ub

    # Zero disagreements with balanced margins still gives positive non-zero UB < 0.05
    same_ub = r16.paired_diff_upper(100, 0, 0, 100)
    assert 0.0 < same_ub < 0.05

    assert r16.paired_diff_upper(0, 0, 0, 0) == 1.0


def test_stratified_excludes_unsure_and_is_order_independent():
    asked_a = {
        (1, 2, "v1"): "same",
        (1, 3, "v1"): "different",
        (1, 4, "v1"): "unsure",
        (2, 3, "v1"): "same",
        (2, 4, "v1"): "different",
        (3, 4, "v1"): "unsure",
        (4, 5, "v1"): "same",
        (5, 6, "v1"): "different",
    }
    asked_b = dict(reversed(list(asked_a.items())))
    same_a, diff_a = r16.stratified(asked_a, 2, r16.SEED)
    same_b, diff_b = r16.stratified(asked_b, 2, r16.SEED)

    assert len(same_a) == 2 and len(diff_a) == 2
    assert same_a == same_b and diff_a == diff_b
    assert all(asked_a[k] == "same" for k in same_a)
    assert all(asked_a[k] == "different" for k in diff_a)
    assert (1, 4, "v1") not in same_a + diff_a
    assert (3, 4, "v1") not in same_a + diff_a


def test_counterpart_picks_max_overlap_and_breaks_ties_by_sid_key():
    m1 = (10, 20)
    m2 = (30, 40)
    m3 = (5,)
    moment_of = {10: m1, 20: m1, 30: m2, 40: m2, 5: m3}

    # Majority overlap wins
    assert r16.counterpart([10, 20, 30], moment_of) == m1
    # Tie (1 vs 1) broken by lowest r11._sid_key (sha1-based key, independent of input order)
    expected_tie = min((m1, m2), key=r16.r11._sid_key)
    assert expected_tie == m2
    assert r16.counterpart([10, 30], moment_of) == expected_tie
    assert r16.counterpart([30, 10], moment_of) == expected_tie
    # Singleton counterpart works
    assert r16.counterpart([5], moment_of) == m3


def test_fast_medoid_matches_original_and_breaks_ties_to_first():
    with pytest.raises(ValueError):
        r16.fast_medoid([], event_card.medoid)

    # Size 1 and 2 delegate to original
    a1 = _atom(1, [1.0, 0.0, 0.0])
    a2 = _atom(2, [0.0, 1.0, 0.0])
    assert r16.fast_medoid([a1], event_card.medoid) is a1
    assert r16.fast_medoid([a1, a2], event_card.medoid) is event_card.medoid([a1, a2])

    # Size >= 3: central vector wins, matches event_card.medoid
    c1 = _atom(10, [1.0, 0.0, 0.0])
    c2 = _atom(11, [0.8, 0.6, 0.0])
    c3 = _atom(12, [0.0, 1.0, 0.0])
    c4 = _atom(13, [0.6, 0.8, 0.0])
    branch = [c1, c2, c3, c4]
    assert r16.fast_medoid(branch, event_card.medoid) is event_card.medoid(branch)

    # Exact tie via duplicated atom resolves to the first occurrence
    dup_first = _atom(20, [0.70710678, 0.70710678, 0.0])
    dup_last = _atom(21, [0.70710678, 0.70710678, 0.0])
    tie_branch = [c1, dup_first, c3, dup_last]
    assert r16.fast_medoid(tie_branch, event_card.medoid) is dup_first
    assert r16.fast_medoid(tie_branch, event_card.medoid) is event_card.medoid(tie_branch)

    # Near-tie within TIE_EPS falls back to original arithmetic
    near_a = _atom(30, [1.0, 0.0, 0.0])
    near_b = _atom(31, [1.0, 1e-6, 0.0])
    near_c = _atom(32, [0.0, 1.0, 0.0])
    near_branch = [near_a, near_b, near_c]
    assert r16.fast_medoid(near_branch, event_card.medoid) is event_card.medoid(near_branch)


def test_reply_stats():
    replies = [
        {"out": 10, "parsed": "same", "cut_at": None, "usd": 0.0001},
        {"out": 20, "parsed": None, "cut_at": 1000, "usd": 0.0002},
        {"out": 30, "parsed": "different", "cut_at": None, "usd": 0.0003},
        {"out": 40, "parsed": "unsure", "cut_at": None, "usd": 0.0004},
    ]
    s = r16.reply_stats(replies)
    assert s["n"] == 4
    assert s["parsed"] == 3
    assert s["cut"] == 1
    assert s["out_p50"] == 30
    assert s["out_p95"] == 40
    assert s["out_max"] == 40
    assert s["usd_per_call"] == pytest.approx(0.00025)
    assert r16.reply_stats([])["n"] == 0


def test_ledger_and_filestore_torn_lines_and_readonly_seed(tmp_path):
    ledger_path = tmp_path / "spend.jsonl"
    ledger_path.write_text(
        '{"kind": "glm_ac1", "model": "glm-5.3-flash", "usd": 0.01}\n'
        '{"kind": "broken\n'
        '{"kind": "panel", "model": "eval:deepseek-v4-flash", "usd": 0.02}\n',
        encoding="utf-8",
    )
    ledger = r16.Ledger(str(ledger_path))
    assert ledger.total() == pytest.approx(0.03)
    assert ledger.total("glm_ac1") == pytest.approx(0.01)
    ledger.add("glm_ac1", "glm-5.3-flash", 0.005)
    assert ledger.total("glm_ac1") == pytest.approx(0.015)

    seed_path = tmp_path / "seed.jsonl"
    seed_orig = '{"key": [1, 2, "v1"], "verdict": "same", "model": "deepseek-v4-flash"}\n{"torn\n'
    seed_path.write_text(seed_orig, encoding="utf-8")
    store_path = tmp_path / "store.jsonl"
    store = r16.FileStore(str(store_path), seeds=(str(seed_path),))
    assert store.get((1, 2, "v1")) == "same"
    store.put((3, 4, "v1"), "different", "deepseek-v4-flash")
    assert seed_path.read_text(encoding="utf-8") == seed_orig
    assert r16.FileStore(str(store_path), seeds=(str(seed_path),)).get((3, 4, "v1")) == "different"


def test_ask_once_logs_eval_prefix_enforces_cap_and_caches(tmp_path):
    class FakeProvider:
        name = "glm-5.3-flash"
        priced = True

        def __init__(self):
            self.calls = 0

        def complete(self, prompt: str):
            self.calls += 1
            return SimpleNamespace(
                text='{"label": "same", "why": "same event"}',
                input_tokens=200,
                output_tokens=20,
                cut_at=None,
            )

    class FakeUsage:
        def __init__(self):
            self.rows = []

        def increment_api_call_count(self, api_name, inp, out, usd):
            self.rows.append((api_name, inp, out, usd))

    provider = FakeProvider()
    usage = FakeUsage()
    ledger = r16.Ledger(str(tmp_path / "spend.jsonl"))
    replies_path = str(tmp_path / "replies.jsonl")
    pairs = {(1, 2, "v1"): "p1", (3, 4, "v1"): "p2"}

    out1, fails1 = r16.ask_once(pairs, provider, replies_path, ledger, "glm_ac1", 0.03, usage)
    assert not fails1
    assert len(out1) == 2 and provider.calls == 2
    assert all(row[0] == "eval:glm-5.3-flash" for row in usage.rows)

    # Cached rerun makes 0 provider calls
    out2, fails2 = r16.ask_once(pairs, provider, replies_path, ledger, "glm_ac1", 0.03, usage)
    assert not fails2
    assert len(out2) == 2 and provider.calls == 2

    # Global MAX_USD budget guard triggers even if kind cap is roomy
    ledger.add("ds_form", "eval:deepseek-v4-flash", r16.MAX_USD)
    out3, fails3 = r16.ask_once({(5, 6, "v1"): "p3"}, provider, replies_path, ledger, "glm_ac1", 10.0, usage)
    assert out3 == {} and len(fails3) == 1 and "budget" in fails3[0]
    assert provider.calls == 2


def test_committed_dev_b_report_metrics_and_gates():
    path = os.path.join(ROOT, "reports", "timeline_eval", "r16_glm_pair_judge_dev_b.json")
    if not os.path.exists(path):
        pytest.skip("r16_glm_pair_judge_dev_b.json not present")
    rep = json.load(open(path, encoding="utf-8"))

    assert rep["exit_ok"] is True
    assert rep["incomplete"] == []
    assert rep["spend_usd"] <= r16.MAX_USD

    ac1 = rep["ac1"]
    assert ac1["n"] >= 300
    assert ac1["parse_rate"] >= r16.PARSE_BAR
    assert ac1["cut"] == 0

    ac2 = rep["ac2"]
    assert ac2["n"] >= 150
    assert ac2["ub"] > r16.MIXING_UB
    assert ac2["passed"] is False

    ac3 = rep["ac3"]
    assert ac3["n"] == 200
    assert ac3["paired_ub"] > r16.PAIRED_MARGIN
    assert ac3["glm_lb"] < r16.PURITY_LB
    assert ac3["glm_ds_alone_lb"] < r16.PURITY_LB
    assert ac3["passed"] is False

    ac4 = rep["ac4"]
    assert ac4["total_day"] <= 0.50
    assert ac4["line"] == "WITHIN"
