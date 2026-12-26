"""SYS-330 (#692, ADR-045): Acceptance tests for Composite EWS engine, 8-medoid novelty baselines,
copyright-safe Telegram flash card formatter, and eval_ews_precision.py safety guards.
"""
import importlib.util
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from newscrawler.core.ews_engine import (
    GLOBAL_WATCH_ID,
    MAX_MEDOIDS,
    TELEGRAM_MAX_CHARS,
    VALID_TIERS,
    TelegramFlashCard,
    build_entity_medoids,
    classify_ews_tier,
    compute_blast_z,
    compute_composite_ews,
    compute_novelty_distance,
    compute_novelty_z,
    compute_velocity_z,
    count_independent_media_groups,
    decode_fp16,
    encode_fp16,
    format_telegram_flash_card,
    score_ews,
)

ROOT = Path(__file__).resolve().parents[2]
WIB = timezone(timedelta(hours=7))


def _load_module(rel_path: str, name: str):
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ac2_mirrored_mnc_portals_collapse_to_one_media_group_vs_independent_groups():
    """AC2: Mirrored MNC portals count as 1 media group; independent groups yield higher velocity & EWS."""
    t0 = datetime(2026, 12, 19, 9, 0, tzinfo=WIB)
    mnc_outlets = [
        ("INEWS", t0),
        ("SINDONEWS", t0 + timedelta(minutes=5)),
        ("OKEZONE", t0 + timedelta(minutes=10)),
        ("IDXCHANNEL", t0 + timedelta(minutes=15)),
    ]
    indep_outlets = [
        ("KONTAN", t0),
        ("DETIK", t0 + timedelta(minutes=5)),
        ("ANTARANEWS", t0 + timedelta(minutes=10)),
        ("BLOOMBERGTECHNOZ", t0 + timedelta(minutes=15)),
    ]

    mnc_count, mnc_groups = count_independent_media_groups(mnc_outlets, window_minutes=60.0)
    indep_count, indep_groups = count_independent_media_groups(indep_outlets, window_minutes=60.0)

    assert mnc_count == 1
    assert mnc_groups == ("MNC",)
    assert indep_count == 4
    assert len(set(indep_groups)) == 4

    # Same novelty and blast, only media-group diversity differs
    mnc_res = score_ews(
        novelty_z=1.5,
        ppr_ksei=0.35,
        w_eff=0.52,
        ppr_comention_damped=0.10,
        outlets=mnc_outlets,
        is_direct_seed=True,
    )
    indep_res = score_ews(
        novelty_z=1.5,
        ppr_ksei=0.35,
        w_eff=0.52,
        ppr_comention_damped=0.10,
        outlets=indep_outlets,
        is_direct_seed=True,
    )

    assert mnc_res.velocity_groups == 1
    assert indep_res.velocity_groups == 4
    assert indep_res.ews_score > mnc_res.ews_score
    assert 0.0 < mnc_res.ews_score < 100.0
    assert 0.0 < indep_res.ews_score < 100.0


def test_ac2_composite_ews_formula_and_deterministic_tier_mapping():
    """AC2: EWS = 100 * (Phi(N) * Phi(B) * Phi(V))^(1/3) maps deterministically to WATCH/ELEVATED/CRITICAL."""
    def _phi(x: float) -> float:
        return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

    for n_z, b_z, v_z in [(-1.0, -0.5, -1.0), (0.0, 0.0, 0.0), (1.2, 0.8, 0.5), (2.5, 2.0, 1.8)]:
        expected = 100.0 * (_phi(n_z) * _phi(b_z) * _phi(v_z)) ** (1.0 / 3.0)
        got = compute_composite_ews(n_z, b_z, v_z)
        assert got == pytest.approx(expected, rel=1e-9)

    # Deterministic tier mapping across full score range
    assert classify_ews_tier(10.0) is None
    t_watch = classify_ews_tier(55.0)
    t_elevated = classify_ews_tier(72.0)
    t_critical = classify_ews_tier(90.0)
    assert t_watch == "WATCH"
    assert t_elevated == "ELEVATED"
    assert t_critical == "CRITICAL"
    assert set(VALID_TIERS) == {"WATCH", "ELEVATED", "CRITICAL"}
    assert GLOBAL_WATCH_ID == 0

    # Repeated calls with identical inputs are strictly deterministic
    assert classify_ews_tier(72.0) == classify_ews_tier(72.0)
    assert compute_velocity_z(3) > compute_velocity_z(1)
    assert compute_blast_z(ppr_ksei=0.4, w_eff=0.5, is_direct_seed=True) > compute_blast_z(
        ppr_ksei=0.0, w_eff=0.0, ppr_comention_damped=0.0, is_direct_seed=False
    )


def test_ac2_telegram_flash_card_strict_copyright_shield_and_length_cap():
    """AC2 / G45-4: Telegram card emits strictly [TIER] + headline + outlet + time + URL + watched entity context,
    0 LLM prose, 0 prices, capped at 5 outlets + '+N sumber lainnya', and < 4,096 chars.
    """
    card = TelegramFlashCard(
        tier="CRITICAL",
        headline="BRI Tetapkan Dividen Interim Rp140 per Saham untuk Pemegang Saham",
        primary_outlet="KONTAN",
        is_paywall=True,
        outlets=("KONTAN", "DETIK", "CNBC", "ANTARANEWS", "BLOOMBERGTECHNOZ", "KOMPAS", "BISNIS"),
        published_at=datetime(2026, 12, 19, 9, 30, tzinfo=WIB),
        url="https://investasi.kontan.co.id/news/bri-tetapkan-dividen-interim",
        entity_name="PT Bank Rakyat Indonesia (Persero) Tbk",
        entity_ticker="BBRI",
        watch_name="Danantara / BUMN",
        provenance="seed",
    )
    rendered = format_telegram_flash_card(card)

    assert len(rendered) < TELEGRAM_MAX_CHARS
    assert rendered.startswith("[CRITICAL]")
    assert card.headline in rendered
    assert "KONTAN" in rendered
    assert "[Paywall]" in rendered
    assert "+2 sumber lainnya" in rendered
    assert "2026-12-19 09:30 WIB" in rendered
    assert card.url in rendered
    assert "PT Bank Rakyat Indonesia (Persero) Tbk" in rendered
    assert "BBRI" in rendered
    assert "Danantara / BUMN" in rendered
    # No LLM prose summary sections or stock price-lake labels
    assert "Ringkasan:" not in rendered
    assert "Summary:" not in rendered
    assert "Harga Saham:" not in rendered
    assert "Close:" not in rendered

    # Even with an abusively long headline, card stays strictly < 4,096 chars
    long_card = TelegramFlashCard(
        tier="ELEVATED",
        headline="X" * 5000,
        primary_outlet="DETIK",
        is_paywall=False,
        outlets=("DETIK", "KONTAN"),
        published_at=datetime(2026, 12, 19, 10, 0, tzinfo=WIB),
        url="https://finance.detik.com/test",
        entity_name="Bank Mandiri",
        entity_ticker="BMRI",
        watch_name="Danantara / BUMN",
    )
    long_rendered = format_telegram_flash_card(long_card)
    assert len(long_rendered) < TELEGRAM_MAX_CHARS
    assert long_rendered.startswith("[ELEVATED]")
    assert long_card.url in long_rendered


def test_medoid_builder_and_novelty_distance_unit_invariants():
    """8-medoid builder produces <= 8 unit-normalized medoids and fp16 round-trip preserves unit norm."""
    rng = np.random.default_rng(20261219)
    vecs = rng.normal(size=(40, 384)).astype(np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)

    medoids = build_entity_medoids(vecs, max_medoids=MAX_MEDOIDS, random_state=42)
    assert 1 <= len(medoids) <= MAX_MEDOIDS
    for m in medoids:
        assert m.shape == (384,)
        assert np.linalg.norm(m) == pytest.approx(1.0, abs=1e-4)
        rt = decode_fp16(encode_fp16(m))
        assert rt.shape == (384,)
        assert np.linalg.norm(rt) == pytest.approx(1.0, abs=1e-3)
        assert float(np.dot(m, rt)) > 0.999

    # Exact medoid match has ~0 novelty distance; orthogonal vector has ~1.0 novelty distance
    d_same = compute_novelty_distance(medoids[0], medoids)
    assert d_same == pytest.approx(0.0, abs=1e-4)
    z_low = compute_novelty_z(d_same)
    z_high = compute_novelty_z(0.85)
    assert z_high > z_low


def test_eval_script_and_judge_panel_ews_alert_safety_guards():
    """Eval script enforces hard read-only Postgres, <= $1.50 spend cap, exact Wilson LB math,
    and judge_panel registers ews_alert with >= 30 anchors (>= 10 failing).
    """
    jp_script = _load_module("scripts/judge_panel.py", "judge_panel_sys330_test")
    eval_script = _load_module("scripts/eval_ews_precision.py", "eval_ews_sys330_test")

    from newscrawler.core import judge_panel as jp

    assert "ews_alert" in jp.TASKS
    task = jp.TASKS["ews_alert"]
    assert (ROOT / task.guide).exists()

    anchor_items, anchors = jp_script.ews_alert_anchors()
    assert len(anchors) >= 30
    assert len(anchor_items) == len(anchors)
    failing_n = sum(a.label == task.failing for a in anchors)
    assert failing_n >= 10

    # Exact Wilson LB checks from AC3: 135/150 -> 0.8524 >= 0.85; 134/150 -> 0.8447 < 0.85
    assert eval_script.wilson_lower(135, 150) >= 0.85
    assert eval_script.wilson_lower(134, 150) < 0.85

    # Read-only guard rejects non-read-only connections
    class _FakeCursor:
        def __init__(self, ro_val):
            self._ro_val = ro_val

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql):
            self.last_sql = sql

        def fetchone(self):
            return (self._ro_val,)

    class _FakeConn:
        def __init__(self, ro_val):
            self.ro_val = ro_val
            self.calls = []

        def set_session(self, **kw):
            self.calls.append(kw)

        def cursor(self):
            return _FakeCursor(self.ro_val)

    good = _FakeConn("on")
    eval_script.enforce_readonly_connection(good)
    assert good.calls == [{"readonly": True, "autocommit": True}]

    bad = _FakeConn("off")
    with pytest.raises(RuntimeError):
        eval_script.enforce_readonly_connection(bad)

    # Spend cap > $1.50 exits with code 2
    rc = eval_script.main(["--dry-run", "--max-usd", "2.00"])
    assert rc == 2
