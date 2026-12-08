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


# B1 (#481, QA round 2, AC4): ANTARANEWS's _scrape override read <pubDate> for the
# timestamp but never set published_at, so 0/39 rows were filled in production.
_ANTARA_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss><channel>
  <item>
    <title>Test Headline</title>
    <guid>https://www.antaranews.com/berita/123/test</guid>
    <pubDate>Fri, 19 Sep 2026 10:50:29 +0700</pubDate>
  </item>
</channel></rss>"""


def _antara_rows(parser):
    from bs4 import BeautifulSoup
    from newscrawler.infrastructure.datasource.scrapers.antara_news.antara_news_crawler import (
        AntaraNewsCrawler,
    )

    crawler = AntaraNewsCrawler()
    crawler.page_loader = type("P", (), {"get_soup": staticmethod(lambda url: BeautifulSoup(_ANTARA_RSS, parser))})()
    return crawler._scrape(branch_link="https://x", branch_name="Bursa")


def test_ac4_b1_antaranews_rss_pubdate_time_reaches_published_at():
    rows = _antara_rows("xml")
    assert len(rows) == 1
    assert rows[0].get("published_at") == datetime(2026, 9, 19, 10, 50, 29, tzinfo=WIB)


def test_ac4_b1_antaranews_published_at_under_the_loaders_html_parser():
    # RequestsPageLoader parses with html.parser, which lowercases <pubDate>.
    rows = _antara_rows("html.parser")
    assert len(rows) == 1
    assert rows[0].get("published_at") == datetime(2026, 9, 19, 10, 50, 29, tzinfo=WIB)
