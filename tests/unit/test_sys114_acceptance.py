"""SYS-114 (#291) acceptance: parse_published_at keeps the time of day the sitemap carries."""
from datetime import datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7))


def test_ac1_parse_published_at_reads_offset_utc_and_naive_as_wib_and_refuses_a_date():
    from newscrawler.domain.utils.date_time_reader import parse_published_at

    first = parse_published_at("2026-11-16T15:59:00+07:00")
    second = parse_published_at("2026-11-16T09:10:00Z")
    third = parse_published_at("2026-11-16 16:01:00")

    assert first == datetime(2026, 11, 16, 15, 59, tzinfo=WIB) and first.utcoffset() is not None
    assert second == datetime(2026, 11, 16, 16, 10, tzinfo=WIB) and second.utcoffset() is not None
    assert third == datetime(2026, 11, 16, 16, 1, tzinfo=WIB) and third.utcoffset() == timedelta(hours=7)
    assert parse_published_at("2026-11-16") is None
