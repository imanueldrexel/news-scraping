"""SRC-83 (#650): SUARAMERDEKA, flat sitemap-news.xml with per-article category from URL section.

Fixtures (tests/fixtures/suaramerdeka/, fetched 2026-12-16 08:36 WIB with NewsAggregatorBot/1.0):
`sitemap.xml` is the index as served (3 children). `sitemap-news.xml` is trimmed to its newest
139 of 181 entries to match the count AC1 names. The three article pages (`nasional`, `ekonomi`,
`jawa-tengah`) are as served with non-JSON-LD scripts, styles, noscript and SVG removed.
"""
import datetime as dt
import importlib.util
import json
from pathlib import Path
from urllib.parse import urlparse

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate
from newscrawler.core.newsletter_copy import OUTLET_NAMES
from newscrawler.core.page_loader import requests_page_loader
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.domain.utils.date_time_reader import DateTimeReader, parse_published_at
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
    validate_website_name,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "suaramerdeka"
INDEX_URL = "https://www.suaramerdeka.com/sitemap.xml"
NEWS_URL = "https://www.suaramerdeka.com/sitemap-news.xml"
WIB = dt.timezone(dt.timedelta(hours=7))


def _soup(name):
    return BeautifulSoup((FIXTURES / name).read_bytes(), "html.parser")


class _Loader:
    pages = {INDEX_URL: "sitemap.xml", NEWS_URL: "sitemap-news.xml"}

    def get_soup(self, url):
        return _soup(self.pages[url]) if url in self.pages else None


@pytest.fixture
def crawler(monkeypatch):
    c = CRAWLER_DICT["SUARAMERDEKA"]
    monkeypatch.setattr(c, "page_loader", _Loader())
    monkeypatch.setattr(requests_page_loader, "host_resolves", lambda host: None)
    return c


def test_ac1_the_only_branch_is_the_news_sitemap(crawler):
    index = _soup("sitemap.xml")
    links = [s.loc.get_text(strip=True) for s in index.find_all("sitemap")]
    assert len(links) == 3
    assert any("sitemap-web.xml" in u for u in links)
    assert any("sitemap-image.xml" in u for u in links)

    branches = crawler._get_branches(index)

    assert branches == {"news": NEWS_URL}
    assert not any(k.startswith("http") for k in branches)
    assert crawler.drop_soft_branches(crawler.list_branches()) == {"news": NEWS_URL}


def test_ac1_news_sitemap_yields_139_entries_with_section_categories_and_wib_timestamps(crawler):
    listing = crawler.get_news_in_bulk()
    rows = crawler.batch_crawling_sitemap(listing, "SUARAMERDEKA")

    assert len(listing) == len(rows) == 139
    assert not listing.branch_failures and rows.skipped_no_date == 0
    assert all(entry["headline"] for entry in listing)
    assert all(row.headline and row.timestamp for row in rows)
    assert all(row.timestamp.utcoffset() == dt.timedelta(hours=7) for row in rows)
    assert {row.sources for row in rows} == {"SUARAMERDEKA"}

    for row in rows:
        expected_section = [p for p in urlparse(row.link).path.split("/") if p][0]
        assert row.category == expected_section

    bola_rows = [r for r in rows if "/bola/" in r.link]
    nasional_rows = [r for r in rows if "/nasional/" in r.link]
    assert bola_rows and nasional_rows
    assert all(r.category == "bola" for r in bola_rows)
    assert all(category_gate(r.category, r.sources) == "deny" for r in bola_rows)
    assert all(r.category == "nasional" for r in nasional_rows)
    assert all(category_gate(r.category, r.sources) == "allow" for r in nasional_rows)


def test_ac1_suaramerdeka_is_registered_everywhere():
    spec = importlib.util.spec_from_file_location("main_src83", ROOT / "__main__.py")
    main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(main)

    assert WebsiteName.SUARAMERDEKA.value == "SUARAMERDEKA"
    assert URL.SUARAMERDEKA.value == INDEX_URL
    assert CRAWLER_DICT["SUARAMERDEKA"].website_name == "SUARAMERDEKA"
    assert CRAWLER_DICT["SUARAMERDEKA"].website_url == INDEX_URL
    assert "SUARAMERDEKA" in main.HEALTHY
    assert OUTLET_NAMES["SUARAMERDEKA"] == "Suara Merdeka"
    assert validate_website_name("SUARAMERDEKA") == "SUARAMERDEKA"


ARTICLES = [
    (
        "article_nasional.html",
        "https://www.suaramerdeka.com/nasional/0418045407/sidang-lanjutan-ijazah-jokowi-jadi-saksi-rismon-sianipar-tantang-roy-suryo-adu-keahlian-bukan-framing?page=all",
        "Arif Purniawan",
        "Sidang terdakwa Roy Suryo di Pengadilan Negeri Jakarta Timur akan dimulai hari ini",
        "Rismon Sianipar Siap Jadi Saksi di Sidang Kasus Ijazah Jokowi",
    ),
    (
        "article_ekonomi.html",
        "https://www.suaramerdeka.com/ekonomi/0418045168/daftar-terbaru-harga-emas-pegadaian-rabu-16-desember-2026-usai-stabil-langsung-terjun-bebas?page=all",
        "Andika Primasiwi",
        "Harga emas UBS 500 gram: Rp 1.143.279.000.***",
        "Info Terkini Harga Emas Pegadaian, Selasa 15 Desember 2026",
    ),
    (
        "article_jawa_tengah.html",
        "https://www.suaramerdeka.com/jawa-tengah/0418044654/tekan-stunting-di-brebes-butuh-kebijakan-terpadu-sururul-pemerintah-wajib-jamin-pemenuhan-layanan-dasar?page=all",
        "Rony Yuwono",
        "Dalam fungsi pengawasan DPRD, Sururul Fuad meminta dukungan Pemprov Jateng diperkuat",
        "Stunting Grobogan 25,6 Persen, Edy Wuryanto Dorong MBG Fokus Keluarga Berisiko",
    ),
]


def _page_date_published(soup) -> str:
    for script in soup.find_all("script", type="application/ld+json"):
        data = json.loads(script.string or "{}")
        if isinstance(data, dict) and data.get("datePublished"):
            return data["datePublished"]
    raise AssertionError("No datePublished found in JSON-LD")


@pytest.mark.parametrize("page, url, author, last_para_prefix, related_headline", ARTICLES, ids=[a[0] for a in ARTICLES])
def test_ac2_body_ends_at_last_paragraph_and_reporter_strips_outlet_suffix(
    monkeypatch, crawler, page, url, author, last_para_prefix, related_headline
):
    soup = _soup(page)
    headline = soup.find("h1").get_text(" ", strip=True)
    monkeypatch.setattr(crawler, "_load_page", lambda _url: (soup, None))

    assert crawler._get_reporter_from_text(soup) == [author]
    dto, reason = crawler._fetch_news_details(
        SitemapDTO(headline=headline, link=url, sources="SUARAMERDEKA", sitemap_id=1)
    )

    assert reason is None, reason
    assert dto.meta_data["extractor"] == "site"
    assert dto.reporter == [author]
    lines = [line.strip() for p in dto.extracted_text for line in p.split("\n") if line.strip()]
    assert lines[-1].startswith(last_para_prefix), lines[-1]
    body = "\n".join(lines)
    assert related_headline not in body
    assert "Artikel Terkait" not in body


@pytest.mark.parametrize("page, url, _author, _last, _rel", ARTICLES, ids=[a[0] for a in ARTICLES])
def test_ac2_page_no_colon_offset_parses_to_same_instant_as_sitemap(crawler, page, url, _author, _last, _rel):
    soup = _soup(page)
    page_date_str = _page_date_published(soup)
    assert page_date_str.endswith("+0700")

    rows = crawler.batch_crawling_sitemap(crawler.get_news_in_bulk(), "SUARAMERDEKA")
    row = next(r for r in rows if r.link == url)

    parsed_page_dt = DateTimeReader.convert_date(page_date_str)
    parsed_page_pub = parse_published_at(page_date_str)
    assert parsed_page_dt == row.timestamp == row.published_at
    assert parsed_page_pub == row.published_at
    assert parsed_page_dt.utcoffset() == dt.timedelta(hours=7)
