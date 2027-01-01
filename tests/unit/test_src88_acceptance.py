"""SRC-88 (#655): KATADATA, seven hard-news sections of katadata.co.id.

Fixtures (tests/fixtures/katadata/) were saved from the live site on 2026-12-15 ~03:15 WIB with the
crawler's own User-Agent:
- sitemap.xml: the 40-child index, unchanged.
- sitemap_news_{berita,finansial,digital,indepth}.xml: those sections' news sitemaps, unchanged.
- {berita,finansial,digital}.html: one article of each of those sitemaps, with scripts (JSON-LD
  kept), styles, svg and iframes removed.
"""
import dataclasses
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES, category_gate
from newscrawler.core.newsletter_copy import OUTLET_NAMES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
    validate_website_name,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "katadata"
SITE = "https://katadata.co.id"
INDEX_URL = f"{SITE}/sitemap.xml"
NAME = "KATADATA"
KEPT = {"berita", "finansial", "digital", "ekonomi-hijau", "indepth", "ekonopedia", "cek-data"}
SOURCE_DENIED = {"info", "infografik", "podcast"}
DROPPED = SOURCE_DENIED | {"lifestyle", "video", "foto"}

# page -> (article URL, reporter)
PAGES = {
    "berita": (f"{SITE}/berita/energi/6b1ff48ee1ace/"
               "esdm-legalkan-45-ribu-sumur-rakyat-bidik-tambahan-produksi-minyak", "Muhamad Fajar Riyandanu"),
    "finansial": (f"{SITE}/finansial/makro/6b20379a922a7/"
                  "realisasi-belanja-pendidikan-melonjak-33-mbg-masuk-di-dalamnya", "Ade Rosman"),
    "digital": (f"{SITE}/digital/teknologi/6b1f9c3725471/"
                "microsoft-azure-down-1000-lebih-penerbangan-di-india-tertunda-dan-batal", "Leoni Susanto"),
}


def _soup(name):
    return BeautifulSoup((FIXTURES / name).read_bytes(), "html.parser")


def _news_url(section):
    return f"{SITE}/sitemap/{section}/sitemap_news.xml"


class _Fixtures:
    """get_soup over the saved files, parsed as RequestsPageLoader parses them."""

    def get_soup(self, url):
        if url == INDEX_URL:
            return _soup("sitemap.xml")
        leaf = re.fullmatch(rf"{SITE}/sitemap/([a-z-]+)/sitemap_news\.xml", url)
        if leaf:
            return _soup(f"sitemap_news_{leaf.group(1)}.xml")
        for page, (link, _) in PAGES.items():
            if url == link:
                return _soup(f"{page}.html")
        raise AssertionError(f"unexpected fetch: {url}")


@pytest.fixture
def crawler(monkeypatch):
    c = CRAWLER_DICT[NAME]
    monkeypatch.setattr(c, "page_loader", _Fixtures())
    return c


def _entries(crawler, section):
    return crawler._scrape(_news_url(section), section)


def _details(crawler, page):
    """(SitemapDTO, NewsDetailsDTO) for one saved page, through the production path."""
    link = PAGES[page][0]
    dtos = crawler.batch_crawling_sitemap(_entries(crawler, page), NAME)
    sitemap = dataclasses.replace(next(d for d in dtos if d.link == link), sitemap_id=1)
    details, reason = crawler._fetch_news_details(sitemap)
    assert details is not None, reason
    return sitemap, details


def test_ac1_the_index_lists_the_13_sections_and_no_twin_sitemap(crawler):
    index = _soup("sitemap.xml")
    assert len(index.find_all("sitemap")) == 40
    listed = crawler._get_branches(index)
    assert set(listed) == KEPT | DROPPED
    assert listed == {section: _news_url(section) for section in KEPT | DROPPED}
    assert not any(key.startswith("http") for key in listed)
    assert not any(re.search(r"_(images|web|video)\.xml", link) for link in listed.values())


def test_ac1_seven_sections_are_kept_and_six_are_dropped_as_soft(crawler):
    listed = crawler._get_branches(_soup("sitemap.xml"))
    kept = crawler.drop_soft_branches(listed)
    assert set(kept) == KEPT
    assert {key for key in listed if crawler.is_soft_branch(key)} == DROPPED


def test_ac1_the_three_denied_sections_are_the_sources_soft_leaves(crawler):
    assert SOURCE_SOFT_LEAVES[NAME] == SOURCE_DENIED
    assert crawler.SOFT_BRANCH_DENY == SOURCE_SOFT_LEAVES[NAME]


def test_ac1_the_source_is_registered_everywhere():
    import runpy

    healthy = runpy.run_path(str(ROOT / "__main__.py"), run_name="src88")["HEALTHY"]
    assert WebsiteName(NAME).value == NAME
    assert URL[NAME].value == INDEX_URL
    assert CRAWLER_DICT[NAME].website_name == NAME and CRAWLER_DICT[NAME].website_url == INDEX_URL
    assert NAME in healthy
    assert OUTLET_NAMES[NAME] == "Katadata"
    assert validate_website_name(NAME) == NAME


@pytest.mark.parametrize("page", PAGES)
def test_ac2_the_reporter_has_no_oleh(crawler, page):
    soup = _soup(f"{page}.html")
    assert soup.find("div", class_="detail-author-name").get_text(" ", strip=True).startswith("Oleh ")
    assert crawler._get_reporter_from_text(soup) == [PAGES[page][1]]


def test_ac2_a_byline_repeated_without_oleh_is_one_reporter(crawler):
    # An indepth/opini page repeats the name in the author box, without "Oleh".
    soup = BeautifulSoup(
        '<div class="detail-author-name"><span>Oleh</span> <b>Rasya Athalla Aaron</b></div>'
        '<div class="detail-author-name mb-2"><b>Rasya Athalla Aaron</b></div>', "html.parser")
    assert crawler._get_reporter_from_text(soup) == ["Rasya Athalla Aaron"]


@pytest.mark.parametrize("page", PAGES)
def test_ac2_published_at_is_the_sitemap_instant_in_wib(crawler, page):
    sitemap, details = _details(crawler, page)
    link = PAGES[page][0]
    url = next(u for u in _soup(f"sitemap_news_{page}.xml").find_all("url")
               if u.find("loc").get_text(strip=True) == link)
    stated = url.find("news:publication_date").get_text(strip=True)
    assert stated.endswith("+07:00")
    assert sitemap.published_at.isoformat() == stated
    assert details.reporter == [PAGES[page][1]]


@pytest.mark.parametrize("page", PAGES)
def test_ac2_the_page_body_is_extracted(crawler, page):
    _, details = _details(crawler, page)
    text = "\n".join(details.extracted_text)
    assert len(text) > 1000
    assert "Baca Juga" not in text
    assert details.meta_data["extractor"] == "trafilatura"


def test_ac2_indepth_opinion_is_denied_and_analysis_is_not(crawler):
    categories = {e["link"].split("/")[4]: e["category"] for e in _entries(crawler, "indepth")}
    assert categories["opini"] == "indepth/opini"
    assert categories["telaah"] == "indepth/telaah"
    assert category_gate("indepth/opini", NAME) == "deny"
    assert category_gate("indepth/telaah", NAME) != "deny"


@pytest.mark.parametrize("path, category", [
    ("berita/nasional/6b1ff0a44e0e5/judul", "berita/nasional"),
    ("cek-data/69fd4df5e76ca/judul", "cek-data"),  # cek-data has no sub-section; never the article id
])
def test_ac2_the_category_is_the_url_section(crawler, path, category):
    assert crawler._get_branch_name_from_url(f"{SITE}/{path}") == category
