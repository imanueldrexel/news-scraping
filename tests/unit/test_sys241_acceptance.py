"""SYS-241 (#521, ADR-036 R4-R5): acceptance tests for the timeline judge arms, budget replay, end-to-end dev gates,
read-only prod safety, and <= $4.00 spend cap."""
import importlib.util
import os
import re
from datetime import datetime, timedelta, timezone

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = {
    "r4": os.path.join(ROOT, "scripts", "experiments", "timeline_r4_judge.py"),
    "r5_replay": os.path.join(ROOT, "scripts", "experiments", "timeline_r5_replay.py"),
    "r5_gates": os.path.join(ROOT, "scripts", "experiments", "timeline_r5_gates.py"),
}
T0 = datetime(2026, 11, 16, 8, 0, tzinfo=timezone.utc)


def _load(name: str):
    path = SCRIPTS[name]
    assert os.path.exists(path), f"SYS-241: missing script {path}"
    spec = importlib.util.spec_from_file_location(f"sys241_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _atom(sid: int, hours: float, title: str, lead: str, vec, entities=None):
    from newscrawler.core import event_card
    art = event_card.Article(sid, T0 + timedelta(hours=hours), title, lead, entities or {1: "KPK", 2: "Budi"})
    return event_card.Atom(f"atom-{sid}", [art], vec)


# ── AC1: R4 judge metrics, top-k arm, and tie-shuffle stability ──────────────

def test_ac1_r4_judge_metrics_and_arms_pure():
    r4 = _load("r4")
    # unsure must count as different (never as same)
    metrics = r4.arm_metrics(
        pos_ab=["same", "same", "different", "unsure"],
        pos_ba=["same", "different", "different", "unsure"],
        neg_ab=["different", "unsure", "same", "different"],
        neg_ba=["different", "different", "same", "unsure"],
        spend_usd=0.05,
    )
    # hard-negative same share: 1/4 = 0.25 (unsure counted as different)
    assert metrics["mixing_rate"] == pytest.approx(0.25)
    # positive recall (ab == same): 2/4 = 0.50
    assert metrics["recall"] == pytest.approx(0.50)
    # flip rate on canonical binary (same vs not-same): pos[1] flips (same vs diff), neg[1]/neg[3] unsure==diff -> 1/8
    assert metrics["flip_rate"] == pytest.approx(1 / 8)
    # precision per dollar: approved true positives (2) / $0.05 = 40.0
    assert metrics["precision_per_dollar"] == pytest.approx(40.0)

    # Top-k + medoid join arm forms moments respecting judge rejections
    a1 = _atom(1, 0, "KPK tahan Budi", "KPK menahan Budi di Jakarta.", [1.0, 0.0])
    a2 = _atom(2, 5, "KPK periksa saksi Budi", "KPK memeriksa saksi kasus Budi.", [0.98, 0.2])
    a3 = _atom(3, 10, "KPK gelar rapat anggaran", "KPK membahas anggaran tahunan.", [0.0, 1.0], {1: "KPK", 3: "DPR"})
    calls = []

    def fake_judge(card_a, card_b):
        calls.append((card_a.headline, card_b.headline))
        return "same" if "Budi" in card_a.headline and "Budi" in card_b.headline else "different"

    run = r4.form_moments_topk([a1, a2, a3], fake_judge, target_id=1, k=8)
    assert len(run.moments) == 2
    sizes = sorted(len(m) for m in run.moments)
    assert sizes == [1, 2]
    assert len(calls) >= 1

    # Partition diff: identical -> 0.0; different -> > 0.0
    assert r4.moment_partition_diff(run.moments, run.moments) == 0.0
    alt = [(a1,), (a2,), (a3,)]
    assert r4.moment_partition_diff(run.moments, alt) > 0.0


# ── AC2: R5 budget replay at $0.25/$0.50/$1.00 with/without fair share ───────

def test_ac2_r5_replay_uses_scheduler_and_zero_extra_spend():
    from newscrawler.core import timeline_budget as tb
    rep = _load("r5_replay")

    e_top = tb.PairEntity(1, "ORGANIZATION", central=True, has_timeline=True, prominence=1.0, mentions=2000)
    e_tail = tb.PairEntity(2, "PERSON", central=True, has_timeline=True, prominence=0.5, mentions=80)
    proposals_by_day = {
        "2026-11-16": [
            tb.Proposal("p1", 10.0, 9.0, [e_top]),
            tb.Proposal("p2", 9.5, 8.5, [e_top]),
            tb.Proposal("p3", 8.0, 7.0, [e_top]),
            tb.Proposal("p4", 5.0, 4.0, [e_tail]),
        ]
    }
    cached = {
        "p1": {"verdict": "same", "cost_usd": 0.15, "input_tokens": 500, "output_tokens": 30, "model": "deepseek-v4-flash"},
        "p2": {"verdict": "same", "cost_usd": 0.15, "input_tokens": 500, "output_tokens": 30, "model": "deepseek-v4-flash"},
        "p3": {"verdict": "different", "cost_usd": 0.15, "input_tokens": 500, "output_tokens": 30, "model": "deepseek-v4-flash"},
        "p4": {"verdict": "same", "cost_usd": 0.10, "input_tokens": 400, "output_tokens": 25, "model": "deepseek-v4-flash"},
    }
    # At $0.25/day with fair share 0.15 ($0.0375/entity): p1 consumes e_top's share -> p2, p3 deferred -> p4 (tail) judged!
    fair = rep.replay_budget(proposals_by_day, cached, cap_per_day=0.25, share=0.15, entity_tiers={1: "top", 2: "tail"})
    unfair = rep.replay_budget(proposals_by_day, cached, cap_per_day=0.25, share=1.0, entity_tiers={1: "top", 2: "tail"})

    assert fair["new_spend_usd"] == 0.0
    assert unfair["new_spend_usd"] == 0.0
    assert fair["tail_entity_coverage"] == 1.0
    assert unfair["tail_entity_coverage"] == 0.0
    assert fair["cap_deferrals_count"] >= 1
    assert fair["unmerged_tail_by_tier"]["tail"] == 0
    assert unfair["unmerged_tail_by_tier"]["tail"] == 1
    assert "duplicates" in fair and "deferred_drain_ratio" in fair


# ── AC3: R5 gates (calibration, purity, labels, dates, plain mixing, exit 0) ─

def test_ac3_r5_gates_checks_and_pass_fail_reporting():
    gates = _load("r5_gates")

    # Wilson lower bound: 96/100 -> > 0.90 PASS; 90/100 -> < 0.90 FAIL
    assert gates.wilson_lower(96, 100) >= 0.90
    assert gates.wilson_lower(90, 100) < 0.90
    assert gates.wilson_lower(116, 118) >= 0.95
    assert gates.wilson_lower(110, 118) < 0.95

    # Date sanity: valid moment passes; >7d span fails; event_date outside range fails
    good_m = {"first_date": "2026-11-16", "event_date": "2026-11-17", "last_date": "2026-11-18"}
    bad_span = {"first_date": "2026-11-01", "event_date": "2026-11-05", "last_date": "2026-11-20"}
    bad_order = {"first_date": "2026-11-16", "event_date": "2026-11-10", "last_date": "2026-11-18"}
    assert gates.check_date_sanity([good_m]) == (1, 1)
    assert gates.check_date_sanity([good_m, bad_span, bad_order]) == (1, 3)

    # Label deterministic fact precheck: faithful passes; hallucinated number or name fails
    sources = ["KPK menetapkan 3 tersangka korupsi proyek jalan pada 16 November 2026 di Bogor."]
    assert gates.label_precheck("KPK tetapkan 3 tersangka korupsi jalan di Bogor", sources) is None
    assert gates.label_precheck("KPK tetapkan 7 tersangka korupsi jalan di Bogor", sources) is not None
    assert gates.label_precheck("Kejagung tetapkan 3 tersangka korupsi jalan di Bogor", sources) is not None

    # Gate evaluator returns PASS/FAIL per required gate and always signals exit 0
    summary = gates.evaluate_gates(
        cal_splices=(39, 40),
        cal_pure_flagged=(1, 40),
        purity_ok=(96, 100),
        label_ok=(110, 118),  # intentionally failing label gate
        date_ok=(100, 100),
    )
    for key in ("moment_calibration", "purity", "label_support", "date_sanity", "plain_mixing_rate"):
        assert key in summary
    assert summary["moment_calibration"]["status"] == "PASS"
    assert summary["purity"]["status"] == "PASS"
    assert summary["label_support"]["status"] == "FAIL"
    assert summary["date_sanity"]["status"] == "PASS"
    assert summary["plain_mixing_rate"]["value"] == pytest.approx(0.04)


# ── AC4: No prod table writes & total spend cap <= $4.00 ─────────────────────

def test_ac4_scripts_never_write_prod_tables_and_enforce_4_dollar_cap():
    forbidden = re.compile(
        r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE|DROP\s+TABLE|TRUNCATE)\s+"
        r"(events|event_members|event_pair_verdicts|entity_events|articles|entities|entity_mentions|sitemaps|chunks|newsletter_digests)\b",
        re.IGNORECASE,
    )
    caps = []
    for name, path in SCRIPTS.items():
        assert os.path.exists(path), f"SYS-241: missing script {path}"
        src = open(path, encoding="utf-8").read()
        assert not forbidden.search(src), f"SYS-241 AC4: prod table write found in {name}"
        assert "SET TRANSACTION READ ONLY" in src or "read_only" in src.lower(), (
            f"SYS-241 AC4: {name} must enforce READ ONLY on DB reads"
        )
        mod = _load(name)
        assert hasattr(mod, "MAX_USD"), f"SYS-241 AC4: {name} must declare MAX_USD spend cap"
        caps.append(mod.MAX_USD)
    assert sum(caps) <= 4.00, f"SYS-241 AC4: sum of script spend caps {sum(caps):.2f} exceeds $4.00"
    assert hasattr(_load("r5_gates"), "MAX_TOTAL_USD") and _load("r5_gates").MAX_TOTAL_USD <= 4.00
