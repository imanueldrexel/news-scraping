"""SYS-340 (#706, ADR-053): Frozen unit acceptance tests for 180-day Story Arc DAGs
and moment_salience.retrospective_factor() activation.
"""
from datetime import date, timedelta
from unittest.mock import MagicMock

import numpy as np
import pytest
from sqlalchemy.exc import ProgrammingError

from newscrawler.core import moment_salience
from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES
from newscrawler.core.story_arc_dag import (
    DAILY_JUDGE_CAP_USD,
    EventNode,
    build_story_arc_dags,
    compute_refer_back_outlets,
    load_refer_back_outlets,
)


def _unit_vec(seed: int, dim: int = 32, base: np.ndarray = None, noise: float = 0.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    if base is None:
        v = rng.standard_normal(dim).astype(np.float32)
    else:
        v = base.astype(np.float32) + noise * rng.standard_normal(dim).astype(np.float32)
    norm = float(np.linalg.norm(v))
    return (v / norm).astype(np.float32)


def test_clean_entity_types_contract():
    assert CLEAN_ENTITY_TYPES == ("PERSON", "ORGANIZATION")


def test_transitive_reduction_removes_shortcut_edges():
    """A -> B -> C with high similarity across all three pairs must drop shortcut A -> C."""
    base = _unit_vec(101)
    d0 = date(2026, 11, 10)
    entities = {10: "Danantara", 11: "Rosan Roeslani"}
    events = [
        EventNode(1, d0, "Danantara resmi dibentuk pemerintah", _unit_vec(1, base=base, noise=0.02), (10, 11), entities, canonical_outlet_count=5),
        EventNode(2, d0 + timedelta(days=10), "Danantara tunjuk jajaran direksi baru", _unit_vec(2, base=base, noise=0.02), (10, 11), entities, canonical_outlet_count=4),
        EventNode(3, d0 + timedelta(days=25), "Danantara mulai konsolidasi aset BUMN", _unit_vec(3, base=base, noise=0.02), (10, 11), entities, canonical_outlet_count=6),
    ]

    result = build_story_arc_dags(events)
    edge_pairs = {(e.parent_event_id, e.child_event_id) for e in result.edges}

    assert (1, 2) in edge_pairs
    assert (2, 3) in edge_pairs
    assert (1, 3) not in edge_pairs, "Transitive shortcut A->C must be removed"
    assert len(result.arcs) == 1
    assert result.arcs[0].root_event_id == 1
    assert result.arcs[0].event_count == 3


def test_anti_hub_idf_jaccard_prevents_cross_case_kpk_merges():
    """Two distinct KPK corruption cases sharing only KPK/Prabowo must produce 0 cross-case merges."""
    base = _unit_vec(202)
    d0 = date(2026, 11, 10)
    ent_names = {
        1: "KPK",
        2: "Prabowo Subianto",
        101: "Hasto Kristiyanto",
        102: "Harun Masiku",
        201: "Syahrul Yasin Limpo",
        202: "Kementerian Pertanian",
    }
    events = [
        # Case A (Hasto / Harun Masiku)
        EventNode(10, d0, "KPK periksa Hasto Kristiyanto soal kasus Harun Masiku", _unit_vec(10, base=base, noise=0.03), (1, 101, 102), ent_names, canonical_outlet_count=4),
        EventNode(11, d0 + timedelta(days=8), "KPK tahan Hasto Kristiyanto dalam penyidikan Harun Masiku", _unit_vec(11, base=base, noise=0.03), (1, 101, 102), ent_names, canonical_outlet_count=7),
        # Case B (SYL / Kementan) - deliberately close vector to test anti-hub guard
        EventNode(20, d0 + timedelta(days=3), "KPK periksa Syahrul Yasin Limpo kasus korupsi Kementan", _unit_vec(20, base=base, noise=0.03), (1, 2, 201, 202), ent_names, canonical_outlet_count=5),
        EventNode(21, d0 + timedelta(days=15), "KPK tuntut Syahrul Yasin Limpo di pengadilan tipikor", _unit_vec(21, base=base, noise=0.03), (1, 2, 201, 202), ent_names, canonical_outlet_count=6),
    ]

    result = build_story_arc_dags(events)
    edge_pairs = {(e.parent_event_id, e.child_event_id) for e in result.edges}

    assert (10, 11) in edge_pairs
    assert (20, 21) in edge_pairs
    # Zero cross-case edges between Case A {10, 11} and Case B {20, 21}
    case_a, case_b = {10, 11}, {20, 21}
    cross_edges = [
        (u, v) for u, v in edge_pairs
        if (u in case_a and v in case_b) or (u in case_b and v in case_a)
    ]
    assert cross_edges == [], f"Cross-case KPK merge detected: {cross_edges}"
    assert len(result.arcs) == 2


def test_recurring_series_guard_suppresses_daily_recap_chains():
    """Recurring daily gold/IHSG/rupiah recaps must produce 0 daily-recap chains."""
    base = _unit_vec(303)
    d0 = date(2026, 11, 10)
    ent_names = {50: "Aneka Tambang", 51: "Bursa Efek Indonesia"}
    events = [
        EventNode(100 + i, d0 + timedelta(days=i), f"Harga emas Antam hari ini turun Rp {1000 * (i + 1)} per gram", _unit_vec(100 + i, base=base, noise=0.01), (50,), ent_names, canonical_outlet_count=3)
        for i in range(5)
    ] + [
        EventNode(200 + i, d0 + timedelta(days=i), f"IHSG ditutup menguat {0.5 + 0.1 * i:.1f} persen pada perdagangan hari ini", _unit_vec(200 + i, base=base, noise=0.01), (51,), ent_names, canonical_outlet_count=3)
        for i in range(5)
    ]

    result = build_story_arc_dags(events)
    assert len(result.edges) == 0, f"Daily recap chain must be suppressed, got {result.edges}"
    assert len(result.arcs) == 0


def test_retrospective_factor_receives_real_inbound_refer_back_outlets():
    """Foundational root event receives SUM(canonical_outlet_count) of verified descendants."""
    base = _unit_vec(404)
    d0 = date(2026, 11, 10)
    ent_names = {70: "Otoritas Jasa Keuangan", 71: "PT Indofarma Tbk"}
    events = [
        EventNode(1, d0, "OJK investigasi dugaan manipulasi laporan keuangan PT Indofarma Tbk", _unit_vec(1, base=base, noise=0.02), (70, 71), ent_names, canonical_outlet_count=3),
        EventNode(2, d0 + timedelta(days=12), "OJK jatuhkan sanksi administratif ke PT Indofarma Tbk", _unit_vec(2, base=base, noise=0.02), (70, 71), ent_names, canonical_outlet_count=5),
        EventNode(3, d0 + timedelta(days=28), "Direksi PT Indofarma Tbk diperiksa terkait temuan OJK", _unit_vec(3, base=base, noise=0.02), (70, 71), ent_names, canonical_outlet_count=4),
    ]

    result = build_story_arc_dags(events)
    outlet_counts = {e.event_id: e.canonical_outlet_count for e in events}
    refer_back = compute_refer_back_outlets(result.edges, outlet_counts)

    # Event 1 has descendants {2, 3} => 5 + 4 = 9; Event 2 has {3} => 4; Event 3 has {} => 0
    assert refer_back[1] == 9
    assert refer_back[2] == 4
    assert refer_back.get(3, 0) == 0

    base_score = moment_salience.score({"KOMPAS": 2, "CNBC": 1}, refer_back_outlets=0)
    boosted_score = moment_salience.score({"KOMPAS": 2, "CNBC": 1}, refer_back_outlets=refer_back[1])
    assert boosted_score == pytest.approx(base_score * moment_salience.retrospective_factor(9))
    assert boosted_score > base_score


def test_load_refer_back_outlets_graceful_42p01_fallback():
    """When story_arc_edges table does not exist yet (PostgreSQL 42P01), return {} without crashing."""
    orig = MagicMock()
    orig.pgcode = "42P01"
    err = ProgrammingError("SELECT ... FROM story_arc_edges", {}, orig)

    session = MagicMock()
    session.begin_nested.return_value.__enter__.return_value = None
    session.execute.side_effect = err

    assert load_refer_back_outlets(session) == {}


def test_borderline_judge_hard_spend_cap_and_cache():
    """Borderline band enforces <= $0.15/day cap and never re-judges cached pairs."""
    v0 = np.zeros(32, dtype=np.float32)
    v0[0] = 1.0
    # Construct unit vectors with cosine ~ 0.79 (strictly in [0.74, 0.84) borderline band)
    cos_target = 0.79
    sin_target = float(np.sqrt(1.0 - cos_target ** 2))
    d0 = date(2026, 11, 10)
    ent_names = {90: "PT Garuda Indonesia Tbk", 91: "Kementerian BUMN"}

    events = [EventNode(1, d0, "Garuda Indonesia ajukan restrukturisasi utang baru", v0, (90, 91), ent_names, canonical_outlet_count=4)]
    for i in range(1, 6):
        vi = np.zeros(32, dtype=np.float32)
        vi[0] = cos_target
        vi[i] = sin_target
        events.append(
            EventNode(
                1 + i,
                d0 + timedelta(days=5 * i),
                f"Kreditur Garuda Indonesia bahas skema restrukturisasi tahap {i}",
                vi,
                (90, 91),
                ent_names,
                canonical_outlet_count=3,
            )
        )

    calls = []
    cache = {}

    def fake_judge(parent: EventNode, child: EventNode, cos_sim: float, jaccard: float):
        calls.append((parent.event_id, child.event_id))
        return "same_arc", 0.06  # 2 calls = $0.12 <= $0.15; 3rd call would exceed $0.15 cap

    res1 = build_story_arc_dags(
        events,
        borderline_judge=fake_judge,
        pair_cache=cache,
        daily_cap_usd=DAILY_JUDGE_CAP_USD,
        call_ceiling_usd=0.06,
    )
    assert res1.judge_spend_usd <= DAILY_JUDGE_CAP_USD
    assert res1.judge_calls == 2
    assert res1.cap_reached is True

    # Rerun with larger cap: the 2 cached pairs must NOT be re-judged
    calls.clear()
    res2 = build_story_arc_dags(
        events,
        borderline_judge=fake_judge,
        pair_cache=cache,
        daily_cap_usd=DAILY_JUDGE_CAP_USD,
        call_ceiling_usd=0.06,
    )
    assert res2.cache_hits >= 2
    for pair in [(e.parent_event_id, e.child_event_id) for e in res1.edges]:
        assert pair not in calls
