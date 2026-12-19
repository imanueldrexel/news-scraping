"""SRC-86 (#653): INFOBANKNEWS -- news-sitemap.xml only, Poin Penting box stripped.

AC1 and AC2, offline, on pages captured from infobanknews.com on 2026-12-14. The Yoast
sitemap.xml fixture is what /sitemap.xml serves (a redirect to sitemap_index.xml).
The crawler is taken from CRAWLER_DICT, so every test fails on its own while the source
is unregistered.
"""
import importlib.util
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import requests
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.newsletter_copy import OUTLET_NAMES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
    validate_website_name,
)

SOURCE = "INFOBANKNEWS"
NEWS_URL = "https://infobanknews.com/news-sitemap.xml"
ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
WIB = timedelta(hours=7)

ARTICLES = {
    "bni": {
        "url": "https://infobanknews.com/bni-siapkan-uang-tunai-rp1988-triliun-untuk-kebutuhan-libur-nataru",
        "lede": "Jakarta – PT Bank Negara Indonesia (Persero) Tbk atau BNI menyiapkan uang tunai",
        "ending": "tegas Okki.",
        "authors": ["Irawati"],
        "published": "2026-12-14T09:57:31+07:00",
    },
    "ihsg": {
        "url": "https://infobanknews.com/ihsg-dibuka-di-zona-hijau-naik-041-persen-ke-5-215",
        "lede": "Jakarta – Pada pembukaan perdagangan hari ini (14/12)",
        "ending": "PT Indosat Tbk (ISAT).",
        "authors": ["Khoirifa Argisa Putri"],
        "published": "2026-12-14T09:18:39+07:00",
    },
    # ends "... pungkasnya. (*) <strong>Alfi Salima Puteri</strong>": the tail carries a name
    "jkn": {
        "url": "https://infobanknews.com/jaga-dana-jkn-bpjs-kesehatan-perketat-pengawasan-fraud-dan-gratifikasi",
        "lede": "Jakarta – Pengelolaan dana jaminan sosial kesehatan membutuhkan pengawasan ketat.",
        "ending": "pungkasnya.",
        "authors": ["Yulian Saputra"],
        "published": "2026-12-12T16:19:00+07:00",
    },
}


def _soup(filename):
    return BeautifulSoup((FIXTURES / filename).read_bytes(), "html.parser")


def _news_sitemap():
    return _soup("infobanknews_news_sitemap_2026-12-14.xml")


def _yoast_index():
    return _soup("infobanknews_sitemap_index_2026-12-14.xml")


def _article(name):
    return _soup(f"infobanknews_article_{name}_2026-12-14.html")


def _locs(soup):
    return [loc.get_text().strip() for loc in soup.find_all("loc")]


def _squash(text):
    return "".join(text.split())


class _SavedPages:
    """A page loader over the fixtures; records what was asked for."""

    def __init__(self):
        self.requested = []

    def get_soup(self, url):
        self.requested.append(url)
        url = url.split("?")[0]
        if url == NEWS_URL:
            return _news_sitemap()
        if url.endswith(("/sitemap.xml", "/sitemap_index.xml")):
            return _yoast_index()
        for name, article in ARTICLES.items():
            if url == article["url"]:
                return _article(name)
        return None


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("SRC-86 acceptance tests are offline")

    monkeypatch.setattr(requests, "get", refuse)
    monkeypatch.setattr(requests.Session, "request", refuse)


@pytest.fixture
def crawler():
    instance = type(CRAWLER_DICT[SOURCE])()
    instance.page_loader = _SavedPages()
    instance._newspaper_fallback = lambda url: None
    return instance


class TestAC1Registration:
    def test_website_name(self):
        assert WebsiteName[SOURCE].value == SOURCE

    def test_url_is_the_news_sitemap(self):
        assert URL[SOURCE].value == NEWS_URL

    def test_crawler_dict(self):
        instance = CRAWLER_DICT[SOURCE]
        assert instance.website_name == SOURCE
        assert instance.website_url == NEWS_URL

    def test_healthy(self):
        spec = importlib.util.spec_from_file_location("src86_main", ROOT / "__main__.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert module.HEALTHY.count(SOURCE) == 1

    def test_outlet_name(self):
        assert OUTLET_NAMES[SOURCE] == "Infobanknews"

    def test_validate_website_name(self):
        assert validate_website_name(SOURCE) == SOURCE


class TestAC1Listing:
    def test_the_news_sitemap_yields_the_one_branch(self, crawler):
        assert crawler._get_branches(_news_sitemap()) == {"news": NEWS_URL}

    def test_no_yoast_child_is_a_branch_and_no_key_is_a_url(self, crawler):
        children = _locs(_yoast_index())
        assert len(children) == 128
        branches = crawler._get_branches(_yoast_index())
        assert branches == {"news": NEWS_URL}
        assert not set(children) & (set(branches) | set(branches.values()))
        assert not [key for key in branches if key.startswith("http")]

    def test_scrape_parses_all_32_entries_with_title_and_wib_timestamp(self, crawler):
        entries = crawler._scrape(branch_link=NEWS_URL, branch_name="news")
        assert len(entries) == 32
        assert [e["link"].split("?")[0] for e in entries] == _locs(_news_sitemap())
        for entry in entries:
            assert entry["headline"]
            assert entry["timestamp"].utcoffset() == WIB
            assert entry["published_at"].utcoffset() == WIB
            assert entry["category"] == "news"
            assert entry["sources"] == SOURCE

    def test_a_bulk_listing_fetches_only_the_news_sitemap(self, crawler):
        listing = crawler.get_news_in_bulk()
        assert len(listing) == 32
        assert listing.branches_tried == 1
        assert listing.branch_failures == []
        assert set(crawler.page_loader.requested) == {NEWS_URL}
        assert len(crawler.batch_crawling_sitemap(listing, SOURCE)) == 32


def _extract(crawler, name):
    """The production path: listed entry -> SitemapDTO -> article fetch and extraction."""
    url = ARTICLES[name]["url"]
    entries = crawler._scrape(branch_link=NEWS_URL, branch_name="news")
    entry = next(e for e in entries if e["link"].split("?")[0] == url)
    sitemap = crawler._get_sitemap(entry)
    object.__setattr__(sitemap, "sitemap_id", 1)
    details, reason = crawler._fetch_news_details(sitemap)
    assert details is not None, reason
    return sitemap, details


@pytest.mark.parametrize("name", sorted(ARTICLES))
class TestAC2Extraction:
    def test_the_body_starts_with_the_lede(self, crawler, name):
        _, details = _extract(crawler, name)
        assert details.meta_data["extractor"] == "site"
        assert details.extracted_text[0].startswith(ARTICLES[name]["lede"])

    def test_no_poin_penting_heading_or_bullets(self, crawler, name):
        heading = next(p for p in _article(name).find_all("p") if p.get_text().strip() == "Poin Penting")
        bullets = [li.get_text() for li in heading.find_next_sibling("ul").find_all("li")]
        assert len(bullets) == 3
        _, details = _extract(crawler, name)
        body = _squash(" ".join(details.extracted_text))
        assert "PoinPenting" not in body
        for bullet in bullets:
            assert _squash(bullet) not in body

    def test_no_end_marker_or_editor_tail(self, crawler, name):
        _, details = _extract(crawler, name)
        body = " ".join(details.extracted_text)
        assert "(*)" not in body
        assert "Editor:" not in body
        assert details.extracted_text[-1].endswith(ARTICLES[name]["ending"])

    def test_no_prose_paragraph_is_lost(self, crawler, name):
        container = _article(name).find("div", class_="article-content")
        prose = [p.get_text() for p in container.find_all("p")]
        prose = [p.split("(*)")[0] for p in prose
                 if p.strip() != "Poin Penting" and not p.startswith("Editor:")]
        assert len(prose) > 5
        _, details = _extract(crawler, name)
        body = _squash(" ".join(details.extracted_text))
        for paragraph in prose:
            assert _squash(paragraph) in body

    def test_reporter_is_the_json_ld_author(self, crawler, name):
        assert crawler._get_reporter_from_text(_article(name)) == ARTICLES[name]["authors"]
        _, details = _extract(crawler, name)
        assert details.reporter == ARTICLES[name]["authors"]

    def test_published_at_is_the_sitemap_instant(self, crawler, name):
        expected = datetime.fromisoformat(ARTICLES[name]["published"])
        page_ld = json.loads(_article(name).find("script", type="application/ld+json").string)
        assert datetime.fromisoformat(page_ld["datePublished"]) == expected
        sitemap, _ = _extract(crawler, name)
        assert sitemap.published_at == expected
        assert sitemap.published_at.utcoffset() == WIB
        assert sitemap.timestamp == expected
