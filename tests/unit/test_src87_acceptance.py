"""SRC-87 (#654): IDNFINANCIALS, the Indonesian sitemap only.

Fixtures (tests/fixtures/idnfinancials/) were saved from the live site on 2026-12-14 ~23:00 WIB
with the crawler's own User-Agent:
- sitemap.xml: the 63-child index, unchanged.
- sitemap-news-id.xml: the live file held 77 entries by then; trimmed to the newest 45, the count
  of the ticket's 10:30 probe.
- 73160, 73154, 73162: /id/news/ pages by Ramdhani Pratama (AC2). 73160 splits its body over two
  `div.article-page` blocks.
- 73205 ("(KR)" tail) and 73213 (lists, then a "Klik di sini" promo): extra body cases.
"""
import dataclasses
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.newsletter_copy import OUTLET_NAMES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
    validate_website_name,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "idnfinancials"
SITE = "https://www.idnfinancials.com"
INDEX_URL = f"{SITE}/sitemap.xml"
NEWS_URL = f"{SITE}/sitemap-news-id.xml"
NAME = "IDNFINANCIALS"
AC2_PAGES = ["73160", "73154", "73162"]
TAIL_PAGES = AC2_PAGES + ["73205", "73213"]


def _soup(name):
    return BeautifulSoup((FIXTURES / name).read_bytes(), "html.parser")


class _Fixtures:
    """get_soup over the saved files, parsed as RequestsPageLoader parses them."""

    def get_soup(self, url):
        if url == INDEX_URL:
            return _soup("sitemap.xml")
        if url == NEWS_URL:
            return _soup("sitemap-news-id.xml")
        article = re.search(r"/id/news/(\d+)/", url)
        if article:
            return _soup(f"{article.group(1)}.html")
        raise AssertionError(f"unexpected fetch: {url}")


@pytest.fixture
def crawler(monkeypatch):
    c = CRAWLER_DICT[NAME]
    monkeypatch.setattr(c, "page_loader", _Fixtures())
    return c


def _sitemap_dtos(crawler):
    entries = crawler._scrape(NEWS_URL, "news")
    return crawler.batch_crawling_sitemap(entries, NAME)


def _details(crawler, article_id):
    """(SitemapDTO, NewsDetailsDTO) for one saved page, through the production path."""
    sitemap = next(d for d in _sitemap_dtos(crawler) if f"/{article_id}/" in d.link)
    sitemap = dataclasses.replace(sitemap, sitemap_id=int(article_id))
    details, reason = crawler._fetch_news_details(sitemap)
    assert details is not None, reason
    return sitemap, details


def _lines(details):
    return [line.strip() for p in details.extracted_text for line in p.split("\n") if line.strip()]


def test_ac1_the_only_branch_is_the_indonesian_news_sitemap(crawler):
    index = _soup("sitemap.xml")
    assert len(index.find_all("sitemap")) == 63
    assert crawler.drop_soft_branches(crawler._get_branches(index)) == {"news": NEWS_URL}


def test_ac1_the_indonesian_sitemap_lists_45_id_articles(crawler):
    entries = crawler._scrape(NEWS_URL, "news")
    assert len(entries) == 45
    assert all("/id/" in e["link"] for e in entries)


def test_ac1_the_source_is_registered_everywhere(monkeypatch):
    import runpy

    healthy = runpy.run_path(str(ROOT / "__main__.py"), run_name="src87")["HEALTHY"]
    assert WebsiteName(NAME).value == NAME
    assert URL[NAME].value == INDEX_URL
    assert CRAWLER_DICT[NAME].website_name == NAME and CRAWLER_DICT[NAME].website_url == INDEX_URL
    assert NAME in healthy
    assert OUTLET_NAMES[NAME] == "IDNFinancials"
    assert validate_website_name(NAME) == NAME


@pytest.mark.parametrize("article_id", AC2_PAGES)
def test_ac2_the_body_has_no_repeated_headline(crawler, article_id):
    sitemap, details = _details(crawler, article_id)
    lines = _lines(details)
    assert len(" ".join(lines)) > 700
    assert sitemap.headline not in lines
    assert not lines[0].startswith(sitemap.headline)
    assert details.meta_data["extractor"] == "site"


@pytest.mark.parametrize("article_id", TAIL_PAGES)
def test_ac2_the_last_line_ends_at_the_sentence(crawler, article_id):
    _, details = _details(crawler, article_id)
    last = _lines(details)[-1]
    assert not re.search(r"\([A-Z]{2,4}\)\s*$", last), last
    assert last.endswith((".", '"', "”", "?", "!")), last
    assert "Klik di sini" not in last


def test_ac2_both_body_blocks_of_a_split_article_are_read(crawler):
    _, details = _details(crawler, "73160")
    lines = _lines(details)
    assert lines[0].startswith("JAKARTA - Perang Iran")
    assert lines[-1].endswith("ujarnya.")


def test_ac2_list_items_are_body_text(crawler):
    _, details = _details(crawler, "73213")
    text = "\n".join(_lines(details))
    assert "PT Telkom Indonesia (Persero) Tbk (TLKM) memimpin daftar top buy" in text
    assert "Baca Juga" not in text


@pytest.mark.parametrize("article_id", AC2_PAGES)
def test_ac2_the_reporter_is_the_json_ld_author(crawler, article_id):
    _, details = _details(crawler, article_id)
    assert details.reporter == ["Ramdhani Pratama"]


@pytest.mark.parametrize("article_id", AC2_PAGES)
def test_ac2_published_at_is_the_sitemap_instant_in_wib(crawler, article_id):
    sitemap, _ = _details(crawler, article_id)
    url = next(u for u in _soup("sitemap-news-id.xml").find_all("url") if f"/{article_id}/" in u.find("loc").get_text())
    stated = url.find("news:publication_date").get_text(strip=True)
    assert stated.endswith("+07:00")
    assert sitemap.published_at.isoformat() == stated
