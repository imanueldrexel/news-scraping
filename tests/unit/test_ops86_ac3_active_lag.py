"""OPS-86 (#691) AC3 changed (owner, 2026-12-24): lag excludes the overnight pause.

lag = first_seen_at - max(published_at, start of the active window first_seen_at falls in).
Active window 06:30-20:00 WIB (AC2, unchanged). Gate unchanged: p90 <= 30 min, 0 403/429, 0 lock collisions.
"""
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

WIB = timezone(timedelta(hours=7))
REPO_ROOT = Path(__file__).resolve().parents[2]


def _item(src, pub, seen):
    return {"source": src, "published_at": pub, "first_seen_at": seen}


def test_overnight_backlog_counts_from_window_start():
    from newscrawler.core.fast_lane import active_window_lag_minutes

    pub = datetime(2026, 12, 23, 22, 0, tzinfo=WIB)
    seen = datetime(2026, 12, 24, 6, 42, tzinfo=WIB)
    assert active_window_lag_minutes(pub, seen) == 12.0


def test_in_window_item_keeps_plain_lag():
    from newscrawler.core.fast_lane import active_window_lag_minutes

    pub = datetime(2026, 12, 24, 10, 0, tzinfo=WIB)
    assert active_window_lag_minutes(pub, pub + timedelta(minutes=7)) == 7.0


def test_seen_after_close_uses_that_days_window():
    from newscrawler.core.fast_lane import active_window_lag_minutes

    pub = datetime(2026, 12, 24, 19, 50, tzinfo=WIB)
    assert active_window_lag_minutes(pub, datetime(2026, 12, 24, 20, 5, tzinfo=WIB)) == 15.0


def test_utc_timestamps_are_converted_to_wib():
    from newscrawler.core.fast_lane import active_window_lag_minutes

    pub = datetime(2026, 12, 23, 15, 0, tzinfo=timezone.utc)  # 22:00 WIB
    seen = datetime(2026, 12, 23, 23, 42, tzinfo=timezone.utc)  # 06:42 WIB next day
    assert active_window_lag_minutes(pub, seen) == 12.0


def test_report_passes_on_overnight_backlog_where_raw_fails():
    from newscrawler.core.fast_lane import compute_active_lag_report, compute_lag_report

    resume = datetime(2026, 12, 24, 6, 30, tzinfo=WIB)
    items = [
        _item("DETIK", resume - timedelta(hours=9), resume + timedelta(minutes=12)) for _ in range(5)
    ]
    day = datetime(2026, 12, 24, 10, 0, tzinfo=WIB)
    items += [_item("CNBC", day, day + timedelta(minutes=m)) for m in (2, 3, 4, 5, 6)]
    events = [{"status_code": 200}]
    raw = compute_lag_report(items, poll_events=events, lock_collisions=0)
    new = compute_active_lag_report(items, poll_events=events, lock_collisions=0)
    assert raw.passed is False and raw.p90_minutes > 30.0
    assert new.passed is True and new.p90_minutes <= 30.0
    assert new.sample_count == 10


def test_report_gate_unchanged_for_slow_blocks_and_locks():
    from newscrawler.core.fast_lane import compute_active_lag_report

    day = datetime(2026, 12, 24, 10, 0, tzinfo=WIB)
    slow = [_item("KONTAN", day, day + timedelta(minutes=45)) for _ in range(5)]
    assert compute_active_lag_report(slow, [{"status_code": 200}], 0).passed is False
    ok = [_item("KONTAN", day, day + timedelta(minutes=4))]
    assert compute_active_lag_report(ok, [{"status_code": 429}], 0).passed is False
    assert compute_active_lag_report(ok, [{"status_code": 200}], 1).passed is False
    assert compute_active_lag_report(ok, [{"status_code": 200}], 0).passed is True


def test_checker_output_prints_raw_informational_and_gates_on_active():
    from newscrawler.core.fast_lane import compute_active_lag_report, compute_lag_report
    from scripts.check_fast_lane_lag import format_report

    resume = datetime(2026, 12, 24, 6, 30, tzinfo=WIB)
    items = [_item("DETIK", resume - timedelta(hours=9), resume + timedelta(minutes=12))]
    raw = compute_lag_report(items)
    new = compute_active_lag_report(items)
    text = format_report(new, 24, raw_report=raw)
    assert text.splitlines()[0].endswith("PASS")
    assert "raw" in text.lower() and "informational" in text.lower()
    assert str(raw.p90_minutes) in text
