"""SYS-276 (#584): acceptance tests for E2 sitemap listing-lag verdict and undated published_at join."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest


def _load_module():
    path = Path(__file__).resolve().parents[2] / "scripts" / "experiments" / "e2_freshness_verdict.py"
    assert path.exists(), f"{path} does not exist yet"
    spec = importlib.util.spec_from_file_location("e2_freshness_verdict", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_ac1_verdict_requires_both_days_le_30_treats_unmeasured_as_fail_and_gates_80pct():
    mod = _load_module()

    p90s = {
        "BOUNDARY_PASS": (30.0, 30.0),
        "FAST_PASS": (10.0, 12.5),
        "DAY2_FAIL": (29.9, 30.1),
        "DAY1_FAIL": (30.1, 10.0),
        "UNMEASURED_DAY2": (10.0, None),
        "UNMEASURED_DAY1": (None, 12.0),
        "UNMEASURED_BOTH": (None, None),
    }

    # Passing sum = 0.79 (even though passing + unmeasured = 0.94 >= 0.80) -> FAIL
    shares_79 = {
        "BOUNDARY_PASS": 0.40,
        "FAST_PASS": 0.39,
        "DAY2_FAIL": 0.03,
        "DAY1_FAIL": 0.03,
        "UNMEASURED_DAY2": 0.05,
        "UNMEASURED_DAY1": 0.05,
        "UNMEASURED_BOTH": 0.05,
    }
    res_79 = mod.verdict(p90s, shares_79)
    assert res_79.status == "FAIL"
    assert res_79.passing_share == pytest.approx(0.79)
    assert res_79.per_source == {
        "BOUNDARY_PASS": "PASS",
        "FAST_PASS": "PASS",
        "DAY2_FAIL": "FAIL",
        "DAY1_FAIL": "FAIL",
        "UNMEASURED_DAY2": "UNMEASURED",
        "UNMEASURED_DAY1": "UNMEASURED",
        "UNMEASURED_BOTH": "UNMEASURED",
    }

    # Passing sum = 0.7999 -> FAIL
    shares_7999 = {**shares_79, "FAST_PASS": 0.3999}
    res_7999 = mod.verdict(p90s, shares_7999)
    assert res_7999.status == "FAIL"
    assert res_7999.passing_share == pytest.approx(0.7999)

    # Passing sum = 0.80 (with float addition 0.7 + 0.1 = 0.7999999999999999) -> PASS
    shares_80 = {**shares_79, "BOUNDARY_PASS": 0.7, "FAST_PASS": 0.1}
    res_80 = mod.verdict(p90s, shares_80)
    assert res_80.status == "PASS"
    assert res_80.passing_share == pytest.approx(0.80)


def test_ac2_undated_sightings_join_published_at_and_never_zero_unjoined():
    mod = _load_module()
    wib = timezone(timedelta(hours=7))

    # Case 1: mixed undated (1 joined, 1 DB-NULL, 1 absent from DB)
    items_mixed = [
        ["https://example.com/a", "2026-11-30T00:12:30+00:00", 2, "None"],
        ["https://example.com/b", "2026-11-30T00:20:00+00:00", 3, "None"],
        ["https://example.com/c", "2026-11-30T00:25:00+00:00", 4, "None"],
    ]
    db_pub_mixed = {
        "https://example.com/a": datetime(2026, 11, 30, 0, 0, 0, tzinfo=timezone.utc),
        "https://example.com/b": None,
    }
    res_mixed = mod.compute_source_lags(items_mixed, db_published_at=db_pub_mixed)
    assert res_mixed.undated == 3
    assert res_mixed.joined == 1
    assert res_mixed.unjoined == 2
    assert res_mixed.n == 1
    assert res_mixed.p50 == pytest.approx(12.5)
    assert res_mixed.p90 == pytest.approx(12.5)
    assert len(res_mixed.lags) == 1
    assert res_mixed.lags[0] == pytest.approx(12.5)

    # Case 2: timezone conversion (UTC seen minus WIB +07:00 published_at)
    items_tz = [
        ["https://example.com/tz", "2026-11-30T00:15:00+00:00", 2, "None"],
    ]
    db_pub_tz = {
        "https://example.com/tz": datetime(2026, 11, 30, 7, 0, 0, tzinfo=wib),
    }
    res_tz = mod.compute_source_lags(items_tz, db_published_at=db_pub_tz)
    assert res_tz.undated == 1
    assert res_tz.joined == 1
    assert res_tz.unjoined == 0
    assert res_tz.n == 1
    assert res_tz.p50 == pytest.approx(15.0)
    assert res_tz.p90 == pytest.approx(15.0)

    # Case 3: all undated and unjoined -> n=0, p50=None, p90=None, lags=()
    items_unjoined = [
        ["https://example.com/u1", "2026-11-30T01:00:00+00:00", 2, "None"],
        ["https://example.com/u2", "2026-11-30T01:05:00+00:00", 3, "None"],
    ]
    res_unjoined = mod.compute_source_lags(items_unjoined, db_published_at={})
    assert res_unjoined.undated == 2
    assert res_unjoined.joined == 0
    assert res_unjoined.unjoined == 2
    assert res_unjoined.n == 0
    assert res_unjoined.p50 is None
    assert res_unjoined.p90 is None
    assert res_unjoined.lags == ()

    # Case 4: dated item alongside undated item + relisted > 24h excluded
    items_combo = [
        ["https://example.com/dated", "2026-11-30T00:10:00+00:00", 2, "2026-11-30T00:04:00+00:00"],
        ["https://example.com/undated_joined", "2026-11-30T00:20:00+00:00", 3, "None"],
        ["https://example.com/relisted", "2026-11-30T00:30:00+00:00", 4, "None"],
    ]
    db_pub_combo = {
        "https://example.com/undated_joined": datetime(2026, 11, 30, 0, 10, 0, tzinfo=timezone.utc),
        "https://example.com/relisted": datetime(2026, 11, 28, 0, 0, 0, tzinfo=timezone.utc),
    }
    res_combo = mod.compute_source_lags(items_combo, db_published_at=db_pub_combo)
    assert res_combo.undated == 2
    assert res_combo.joined == 2
    assert res_combo.unjoined == 0
    assert res_combo.relisted_over_24h == 1
    assert res_combo.n == 2
    assert sorted(res_combo.lags) == pytest.approx([6.0, 10.0])
