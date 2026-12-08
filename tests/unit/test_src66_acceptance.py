"""SRC-66 (#547): DETIK's sitemaps write WIB wall-clock time labelled +00:00 (live 2026-11-30 21:38 WIB: newest entry
`2026-11-30T21:35:00+00:00`). The DETIK crawler reads that label as WIB; an explicit +07:00, and every other crawler's
+00:00, keep the offset they state."""
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

_SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc>https://news.detik.com/berita/d-8000001/contoh-berita</loc>
    <news:news>
      <news:publication><news:name>detikcom</news:name><news:language>id</news:language></news:publication>
      <news:publication_date>{date}</news:publication_date>
      <news:title>Contoh Berita</news:title>
    </news:news>
  </url>
</urlset>"""


def _scraped(crawler, date):
    crawler.page_loader = type("P", (), {"get_soup": staticmethod(
        lambda url: BeautifulSoup(_SITEMAP.format(date=date), "html.parser"))})()
    rows = crawler._scrape(branch_link="https://news.detik.com/berita/sitemap_news.xml", branch_name="berita")
    assert len(rows) == 1
    dto = Crawler._get_sitemap(rows[0])
    return dto.published_at, int(dto.timestamp.strftime("%Y%m%d"))


def _detik():
    from newscrawler.infrastructure.datasource.scrapers.detik.detik_crawler import DetikCrawler
    return DetikCrawler()


def _kompas():
    from newscrawler.infrastructure.datasource.scrapers.kompas.kompas_crawler import KompasCrawler
    return KompasCrawler()


# ── AC1 ──────────────────────────────────────────────────────────────────────

def test_ac1_detik_plus_zero_label_is_read_as_wib():
    published_at, posted_at = _scraped(_detik(), "2026-11-29T22:04:00+00:00")
    assert published_at == datetime(2026, 11, 29, 15, 4, tzinfo=timezone.utc)
    assert posted_at == 20261129


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_detik_explicit_plus_seven_is_unchanged():
    published_at, posted_at = _scraped(_detik(), "2026-11-29T22:04:00+07:00")
    assert published_at == datetime(2026, 11, 29, 15, 4, tzinfo=timezone.utc)
    assert posted_at == 20261129


def test_ac2_another_crawlers_plus_zero_is_honoured():
    published_at, posted_at = _scraped(_kompas(), "2026-11-29T22:04:00+00:00")
    assert published_at == datetime(2026, 11, 29, 22, 4, tzinfo=timezone.utc)
    assert posted_at == 20261130
