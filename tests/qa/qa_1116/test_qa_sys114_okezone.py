"""QA of SYS-114 (#291), 2026-11-16: OKEZONE's news:publication_date is the sitemap's
render time (SRC-51), yet the base _scrape stores it as published_at.

The <urlset> is the recorded OKEZONE shape from tests/unit/test_okezone_dates.py:
every <url> carries the same publication_date while the URLs span 08-14..09-24.
"""
from unittest.mock import MagicMock

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

RENDER_TIME = "2026-09-25T13:40:00+07:00"


def _url(loc):
    return (f"<url><loc>{loc}</loc><news:news><news:publication>"
            f"<news:name>Okezone</news:name><news:language>id</news:language></news:publication>"
            f"<news:publication_date>{RENDER_TIME}</news:publication_date>"
            f"<news:title>Judul</news:title></news:news><lastmod>{RENDER_TIME}</lastmod></url>")


URLSET = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
    'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
    + _url("https://news.okezone.com/read/2026/09/22/337/3243001/satgas-tangkap-anggota-kkb")
    + _url("https://news.okezone.com/read/2026/08/14/337/3230000/sidang-lanjutan")
    + "</urlset>"
)


def _crawler(monkeypatch, name):
    c = CRAWLER_DICT[name]
    loader = MagicMock()
    loader.get_soup = lambda url: BeautifulSoup(URLSET, "xml")
    monkeypatch.setattr(c, "page_loader", loader)
    return c


def test_okezone_does_not_store_the_render_time_as_published_at(monkeypatch):
    rows = _crawler(monkeypatch, "OKEZONE")._scrape("https://news.okezone.com/nasional/sitemap.xml", "news/nasional")
    assert len(rows) == 2
    # 08-14's article cannot have been published at 09-25 13:40.
    assert [r["published_at"] for r in rows] == [None, None]


def test_control_a_base_scrape_source_keeps_the_sitemap_time(monkeypatch):
    """Control: the same <urlset> through a crawler with no date override keeps the time."""
    rows = _crawler(monkeypatch, "KOMPAS")._scrape("https://example.test/sitemap.xml", "news")
    assert rows and all(r["published_at"] is not None and r["published_at"].hour == 13 for r in rows)
