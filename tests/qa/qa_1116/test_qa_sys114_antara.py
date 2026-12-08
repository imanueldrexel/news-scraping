"""QA of SYS-114 (#291) AC4: ANTARANEWS's RSS <pubDate> carries a time, but its
_scrape override never sets published_at, so every row it saves is NULL.
Production, 19:00 WIB crawl of 2026-11-16: ANTARANEWS 0/39 new rows filled.
The control (base Crawler._scrape on a news:publication_date sitemap) fills it.
"""
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

from newscrawler.infrastructure.datasource.scrapers.antara_news.antara_news_crawler import (
    AntaraNewsCrawler,
)
from newscrawler.infrastructure.datasource.scrapers.kompas.kompas_crawler import KompasCrawler

WIB = timezone(timedelta(hours=7))

_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss><channel>
  <item>
    <title>Test Headline</title>
    <guid>https://www.antaranews.com/berita/123/test</guid>
    <pubDate>Fri, 19 Sep 2026 10:50:29 +0700</pubDate>
  </item>
</channel></rss>"""

_SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc>https://money.kompas.com/read/2026/09/19/105029/test</loc>
    <news:news>
      <news:publication_date>2026-09-19T10:50:29+07:00</news:publication_date>
      <news:title>Test Headline</news:title>
    </news:news>
  </url>
</urlset>"""


def _with_soup(crawler, xml):
    crawler.page_loader = type("P", (), {"get_soup": staticmethod(lambda url: BeautifulSoup(xml, "xml"))})()
    return crawler


def test_antaranews_rss_pubdate_time_reaches_published_at():
    rows = _with_soup(AntaraNewsCrawler(), _RSS)._scrape(branch_link="https://x", branch_name="Bursa")
    assert len(rows) == 1
    assert rows[0].get("published_at") == datetime(2026, 9, 19, 10, 50, 29, tzinfo=WIB)


def test_control_base_scrape_fills_published_at():
    rows = _with_soup(KompasCrawler(), _SITEMAP)._scrape(branch_link="https://x", branch_name="money")
    assert len(rows) == 1
    assert rows[0].get("published_at") == datetime(2026, 9, 19, 10, 50, 29, tzinfo=WIB)
