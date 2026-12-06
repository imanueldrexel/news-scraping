"""SYS-289 (#600): acceptance tests for entity attachment gate evaluation and frozen stratified draws."""
from datetime import date
import importlib.util
import json
from pathlib import Path
import sys

import pytest

from newscrawler.core import moment_salience


ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts" / "experiments" / "entity_attachment_eval.py"


def _load_module(name: str, path: Path):
    assert path.exists(), f"{path} is not built"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _synthetic_fixtures(mod):
    """Build the three synthetic (entity_id, event_id) fixtures required by AC1."""
    event_outlets_11093 = {
        "CNBC": 6,
        "CNN": 6,
        "DETIK": 5,
        "KOMPAS": 5,
        "KONTAN": 4,
        "IDXCHANNEL": 4,
        "INVESTORID": 4,
        "BISNIS": 3,
        "TEMPO": 3,
        "ANTARANEWS": 3,
        "KUMPARAN": 3,
        "LIPUTAN6": 2,
        "OKEZONE": 2,
        "SUARA": 1,
        "BERITASATU": 1,
    }  # 52 canonical across 15 outlets (n_articles=54)
    sal_ev_11093 = moment_salience.score(event_outlets_11093)
    sal_ptro_scoped = moment_salience.score({"CNBC": 1})
    sal_ltk_scoped = moment_salience.score(
        {
            "CNBC": 4,
            "CNN": 4,
            "DETIK": 3,
            "KOMPAS": 3,
            "KONTAN": 2,
            "IDXCHANNEL": 2,
            "INVESTORID": 2,
            "BISNIS": 2,
            "TEMPO": 1,
            "ANTARANEWS": 1,
            "KUMPARAN": 1,
            "LIPUTAN6": 1,
        }
    )

    roundup_leak = mod.AttachmentRecord(
        entity_id=3965,
        entity_name="PT Petrosea Tbk",
        entity_type="ORGANIZATION",
        event_id=11093,
        event_date=date(2026, 11, 24),
        n_articles=54,
        n_canonical=52,
        n_outlets=15,
        event_outlet_counts=event_outlets_11093,
        central_count=1,
        central_canonical=1,
        central_outlets=1,
        entity_outlet_counts={"CNBC": 1},
        headline_central_count=1,
        salience_baseline=sal_ev_11093,
        salience_entity_scoped=sal_ptro_scoped,
        shown_baseline=True,
        shown_entity_scoped=False,  # competing same-day real event outranks it under entity-scoped salience
        central_articles=(
            mod.CentralArticleInfo(
                sitemap_id=481518,
                canonical_sitemap_id=481518,
                source="CNBC",
                headline="Jadwal RUPS Hari Ini: BYAN Rombak Pengurus, PTRO Bahas Rights Issue",
                lead="Sejumlah emiten menggelar RUPS hari ini termasuk BYAN dan PTRO.",
                in_headline=True,
                n_central_entities=5,
                n_unique_event_entities=3,
            ),
        ),
        stratum="multi_cc1",
    )

    co_protagonist = mod.AttachmentRecord(
        entity_id=2592,
        entity_name="Low Tuck Kwong",
        entity_type="PERSON",
        event_id=11093,
        event_date=date(2026, 11, 24),
        n_articles=54,
        n_canonical=52,
        n_outlets=15,
        event_outlet_counts=event_outlets_11093,
        central_count=27,
        central_canonical=26,
        central_outlets=12,
        entity_outlet_counts={
            "CNBC": 4,
            "CNN": 4,
            "DETIK": 3,
            "KOMPAS": 3,
            "KONTAN": 2,
            "IDXCHANNEL": 2,
            "INVESTORID": 2,
            "BISNIS": 2,
            "TEMPO": 1,
            "ANTARANEWS": 1,
            "KUMPARAN": 1,
            "LIPUTAN6": 1,
        },
        headline_central_count=20,
        salience_baseline=sal_ev_11093,
        salience_entity_scoped=sal_ltk_scoped,
        shown_baseline=True,
        shown_entity_scoped=True,
        central_articles=(
            mod.CentralArticleInfo(
                sitemap_id=481478,
                canonical_sitemap_id=481478,
                source="CNBC",
                headline="Profil Ary Bastari, Dirut Baru Bayan Pengganti Low Tuck Kwong",
                lead="RUPSLB PT Bayan Resources Tbk menunjuk dirut baru menggantikan Low Tuck Kwong.",
                in_headline=True,
                n_central_entities=3,
                n_unique_event_entities=1,
            ),
            mod.CentralArticleInfo(
                sitemap_id=481770,
                canonical_sitemap_id=481770,
                source="CNN",
                headline="Ary Bastari Jadi Dirut Baru Bayan Resources Gantikan Low Tuck Kwong",
                lead="Pemegang saham Bayan Resources menyetujui pergantian kepemimpinan.",
                in_headline=True,
                n_central_entities=3,
                n_unique_event_entities=1,
            ),
        ),
        stratum="multi_high_share",
    )

    sal_single = moment_salience.score({"KONTAN": 1})
    genuine_singleton = mod.AttachmentRecord(
        entity_id=5001,
        entity_name="PT Contoh Tbk",
        entity_type="ORGANIZATION",
        event_id=20001,
        event_date=date(2026, 11, 25),
        n_articles=1,
        n_canonical=1,
        n_outlets=1,
        event_outlet_counts={"KONTAN": 1},
        central_count=1,
        central_canonical=1,
        central_outlets=1,
        entity_outlet_counts={"KONTAN": 1},
        headline_central_count=1,
        salience_baseline=sal_single,
        salience_entity_scoped=sal_single,
        shown_baseline=True,
        shown_entity_scoped=True,
        central_articles=(
            mod.CentralArticleInfo(
                sitemap_id=500001,
                canonical_sitemap_id=500001,
                source="KONTAN",
                headline="PT Contoh Tbk Umumkan Pembagian Dividen Interim Rp50 per Saham",
                lead="Direksi PT Contoh Tbk menetapkan jadwal pembagian dividen interim tahun buku 2026.",
                in_headline=True,
                n_central_entities=1,
                n_unique_event_entities=1,
            ),
        ),
        stratum="singleton",
    )

    return [roundup_leak, co_protagonist, genuine_singleton]


def test_ac1_candidate_gates_on_synthetic_fixtures_and_overwrite_refusal(tmp_path):
    mod = _load_module("entity_attachment_eval", SCRIPT_PATH)
    fixtures = _synthetic_fixtures(mod)

    # Sanity check on entity-scoped salience drop for the 1-of-54 leak
    leak = fixtures[0]
    assert leak.salience_entity_scoped / leak.salience_baseline < 0.35

    res1 = mod.evaluate_arms(fixtures)
    res2 = mod.evaluate_arms(fixtures)
    assert res1 == res2

    assert res1["baseline"]["total"] == 3
    assert res1["baseline"]["kept"] == 3
    assert res1["baseline"]["dropped"] == 0

    required_arms = (
        "min_cc2_multi",
        "min_share_10",
        "min_share_15",
        "min_cc2_and_share_10",
        "min_cc2_and_share_20",
        "min_cc2_and_outlets2_multi",
        "entity_salience_rescore",
        "entity_salience_ratio_35",
        "entity_salience_ratio_50",
        "roundup_bridge_filter",
        "combo_cc2_share10_roundup",
        "combo_salience_ratio35_roundup",
        "combo_cc2_outlets2_roundup",
    )
    for arm in required_arms:
        assert arm in res1, f"missing candidate arm {arm}"
        assert res1[arm]["total"] == 3, arm
        assert res1[arm]["kept"] == 2, arm
        assert res1[arm]["dropped"] == 1, arm
        assert res1[arm]["dropped_keys"] == [(3965, 11093)], arm
        assert set(res1[arm]["kept_keys"]) == {(2592, 11093), (5001, 20001)}, arm

    # Overwrite refusal on existing draw file unless --out is passed
    pool = [
        mod.PoolRow(entity_id=100 + i, event_id=1000 + i, n_articles=1, central_count=1)
        for i in range(10)
    ]
    targets = {"singleton": 4, "small_2_4": 0, "multi_cc1": 0, "multi_low_share": 0, "multi_high_share": 0}
    draw_path = tmp_path / "draw.json"
    mod.write_draw_file(draw_path, pool, seed=20261206, targets=targets)
    assert draw_path.exists()
    raw_before = draw_path.read_text(encoding="utf-8")

    with pytest.raises(SystemExit) as exc:
        mod.write_draw_file(draw_path, pool, seed=20261206, targets=targets)
    assert exc.value.code == 2
    assert draw_path.read_text(encoding="utf-8") == raw_before

    with pytest.raises(SystemExit) as cli_exc:
        mod.main(["--freeze-draw", str(draw_path)])
    assert cli_exc.value.code == 2
    assert draw_path.read_text(encoding="utf-8") == raw_before

    other_path = tmp_path / "draw_v2.json"
    mod.write_draw_file(draw_path, pool, seed=20261206, targets=targets, out=other_path)
    assert other_path.exists()
    assert draw_path.read_text(encoding="utf-8") == raw_before


def test_ac2_stratified_draw_identical_when_newer_events_added(tmp_path):
    mod = _load_module("entity_attachment_eval", SCRIPT_PATH)

    pool = []
    # 100 events per stratum in event_id 1..500
    for idx in range(100):
        base = idx * 5 + 1
        pool.append(mod.PoolRow(entity_id=1000 + idx, event_id=base + 0, n_articles=1, central_count=1))
        pool.append(mod.PoolRow(entity_id=2000 + idx, event_id=base + 1, n_articles=3, central_count=1))
        pool.append(mod.PoolRow(entity_id=3000 + idx, event_id=base + 2, n_articles=10, central_count=1))
        pool.append(mod.PoolRow(entity_id=4000 + idx, event_id=base + 3, n_articles=20, central_count=3))
        pool.append(mod.PoolRow(entity_id=5000 + idx, event_id=base + 4, n_articles=10, central_count=8))

    targets = {s: 4 for s in mod.STRATA_ORDER}
    draw_path = tmp_path / "stratified_draw.json"
    written = mod.write_draw_file(draw_path, pool, seed=20261206, targets=targets)
    assert written["max_event_id"] == 500
    assert len(written["keys"]) == 20
    for s in mod.STRATA_ORDER:
        assert sum(1 for k in written["keys"] if k["stratum"] == s) == 4

    # Add newer events above stored max_event_id (501..750) across all 5 strata
    newer = []
    for idx in range(50):
        base = 500 + idx * 5 + 1
        newer.append(mod.PoolRow(entity_id=6000 + idx, event_id=base + 0, n_articles=1, central_count=1))
        newer.append(mod.PoolRow(entity_id=7000 + idx, event_id=base + 1, n_articles=3, central_count=1))
        newer.append(mod.PoolRow(entity_id=8000 + idx, event_id=base + 2, n_articles=10, central_count=1))
        newer.append(mod.PoolRow(entity_id=9000 + idx, event_id=base + 3, n_articles=20, central_count=3))
        newer.append(mod.PoolRow(entity_id=10000 + idx, event_id=base + 4, n_articles=10, central_count=8))
    pool_plus_new = pool + newer

    verified = mod.load_or_verify_draw(draw_path, pool_plus_new, seed=20261206)
    recomputed = mod.stratified_draw(
        pool_plus_new,
        seed=20261206,
        targets=targets,
        max_event_id=written["max_event_id"],
    )
    assert verified["keys"] == written["keys"]
    assert recomputed["keys"] == written["keys"]

    # Without max_event_id cap, the expanded pool draws a different set
    uncapped = mod.stratified_draw(pool_plus_new, seed=20261206, targets=targets)
    assert uncapped["max_event_id"] == 750
    assert uncapped["keys"] != written["keys"]
