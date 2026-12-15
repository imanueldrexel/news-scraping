"""SRC-82 (#649): INILAH, one rolling news sitemap; the per-category sitemaps are never branches.

Fixtures (tests/fixtures/inilah/, fetched 2026-12-15 00:49 WIB with NewsAggregatorBot/1.0):
`sitemap.xml` is the index as served (30 children). `sitemap-news.xml` is TRIMMED to its newest
228 entries, the count AC1 names: the live window held 301 by then, and the issue's 10:30 WIB
window had already rolled off. The three article pages are as served, with scripts other than
JSON-LD, styles and SVG removed.
"""
import datetime as dt
import importlib.util
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.newsletter_copy import OUTLET_NAMES
from newscrawler.core.page_loader import requests_page_loader
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
    validate_website_name,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "inilah"
INDEX_URL = "https://www.inilah.com/sitemap.xml"
NEWS_URL = "https://www.inilah.com/sitemap-news.xml"
WIB = dt.timezone(dt.timedelta(hours=7))


def _soup(name):
    return BeautifulSoup((FIXTURES / name).read_bytes(), "html.parser")


class _Loader:
    pages = {INDEX_URL: "sitemap.xml", NEWS_URL: "sitemap-news.xml"}

    def get_soup(self, url):
        return _soup(self.pages[url]) if url in self.pages else None


@pytest.fixture
def crawler(monkeypatch):
    c = CRAWLER_DICT["INILAH"]
    monkeypatch.setattr(c, "page_loader", _Loader())
    monkeypatch.setattr(requests_page_loader, "host_resolves", lambda host: None)  # no DNS in unit tests
    return c


def test_ac1_the_only_branch_is_the_news_sitemap(crawler):
    index = _soup("sitemap.xml")
    links = [s.loc.get_text(strip=True) for s in index.find_all("sitemap")]
    assert len(links) == 30
    assert any("/categories/" in u for u in links) and any("tracker" in u for u in links)

    branches = crawler._get_branches(index)

    assert branches == {"news": NEWS_URL}
    assert not any("categories/" in v or "tracker" in v for v in branches.values())
    assert not any(k.startswith("http") for k in branches)
    assert crawler.drop_soft_branches(crawler.list_branches()) == {"news": NEWS_URL}


def test_ac1_the_news_sitemap_yields_228_titled_and_dated_entries(crawler):
    listing = crawler.get_news_in_bulk()
    rows = crawler.batch_crawling_sitemap(listing, "INILAH")

    assert len(listing) == len(rows) == 228
    assert not listing.branch_failures and rows.skipped_no_date == 0
    assert all(entry["headline"] for entry in listing)  # from news:title, not the URL slug
    assert all(row.headline and row.timestamp for row in rows)
    assert {row.category for row in rows} == {"news"}
    assert {row.sources for row in rows} == {"INILAH"}


def test_ac1_inilah_is_registered_everywhere():
    spec = importlib.util.spec_from_file_location("main_src82", ROOT / "__main__.py")
    main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(main)

    assert WebsiteName.INILAH.value == "INILAH"
    assert URL.INILAH.value == INDEX_URL
    assert CRAWLER_DICT["INILAH"].website_name == "INILAH"
    assert CRAWLER_DICT["INILAH"].website_url == INDEX_URL
    assert "INILAH" in main.HEALTHY
    assert OUTLET_NAMES["INILAH"] == "Inilah.com"
    assert validate_website_name("INILAH") == "INILAH"


ARTICLES = [
    ("article_gus_ipul.html", "gus-ipul-ajak-warga-malang-raya-mutakhirkan-data-lewat-perlinsos-digital",
     "Anton Hartono", "Menteri Sosial Saifullah Yusuf atau Gus Ipul mengajak ribuan", "(Dok. Kemensos)"),
    ("article_persib.html", "persib-vs-pss-maung-bandung-pincang-tanpa-sandy-walsh-dan-peralta",
     "Harris Muda", "Persib Bandung dipastikan tampil dalam keadaan pincang", "(Foto: Instagram"),
    ("article_tol.html", "13-ruas-tol-dibuka-gratis-saat-nataru-2026-2027-ini-daftar-lengkapnya",
     "Ikhsan Suryakusumah", "Masyarakat yang hendak bepergian selama libur Natal", "(Foto: Dok Kementerian PU)"),
]


@pytest.mark.parametrize("page, slug, author, lede, credit", ARTICLES, ids=[a[0] for a in ARTICLES])
def test_ac2_the_body_starts_at_the_lede_and_the_author_is_from_json_ld(
        monkeypatch, crawler, page, slug, author, lede, credit):
    soup = _soup(page)
    headline = soup.find("h1").get_text(" ", strip=True)
    monkeypatch.setattr(crawler, "_load_page", lambda url: (soup, None))

    assert crawler._get_reporter_from_text(soup) == [author]
    dto, reason = crawler._fetch_news_details(SitemapDTO(
        headline=headline, link=f"https://www.inilah.com/{slug}?page=all", sources="INILAH", sitemap_id=1))

    assert reason is None, reason
    assert dto.meta_data["extractor"] == "site"
    assert dto.reporter == [author]
    lines = [line.strip() for p in dto.extracted_text for line in p.split("\n") if line.strip()]
    assert lines[0].startswith(lede), lines[0]
    assert headline not in lines
    body = "\n".join(lines)
    assert credit not in body
    assert "Advertisement" not in body and "WhatsApp Channel" not in body


def test_ac2_subheadings_and_lists_stay_in_the_body(monkeypatch, crawler):
    soup = _soup("article_tol.html")
    body = "\n".join(crawler._get_whole_text(soup))
    assert "Daftar 13 Ruas Tol Fungsional Gratis saat Nataru 2026–2027" in body
    assert "Jalan Tol Sigli–Banda Aceh Seksi 1" in body


def test_ac2_published_at_is_the_sitemap_instant(crawler):
    assert '"datePublished":"2026-12-14T03:01:00Z"' in (FIXTURES / "article_gus_ipul.html").read_text(encoding="utf-8")

    rows = crawler.batch_crawling_sitemap(crawler.get_news_in_bulk(), "INILAH")
    row = next(r for r in rows if ARTICLES[0][1] in r.link)

    assert row.published_at == dt.datetime(2026, 12, 14, 10, 1, tzinfo=WIB)
    assert row.published_at.utcoffset() == dt.timedelta(hours=7)
