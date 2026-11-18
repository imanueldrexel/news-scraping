"""SRC-63 (#480): OKEZONE's news:publication_date is the sitemap render time (SRC-51),
so it must not be stored as sitemaps.published_at. Recorded <urlset> shape from
tests/unit/test_okezone_dates.py: every <url> carries the same publication_date."""
from unittest.mock import MagicMock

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


def _scrape(monkeypatch, name, url):
    c = CRAWLER_DICT[name]
    loader = MagicMock()
    loader.get_soup = lambda u: BeautifulSoup(URLSET, "xml")
    monkeypatch.setattr(c, "page_loader", loader)
    return c._scrape(url, "news")


def test_ac1_okezone_published_at_is_none(monkeypatch):
    rows = _scrape(monkeypatch, "OKEZONE", "https://news.okezone.com/nasional/sitemap.xml")
    assert len(rows) == 2
    assert [r["published_at"] for r in rows] == [None, None]


def test_ac2_base_crawler_keeps_sitemap_time(monkeypatch):
    rows = _scrape(monkeypatch, "KOMPAS", "https://example.test/sitemap.xml")
    assert len(rows) == 2
    assert all(r["published_at"] is not None and (r["published_at"].hour, r["published_at"].minute) == (13, 40)
               for r in rows)
