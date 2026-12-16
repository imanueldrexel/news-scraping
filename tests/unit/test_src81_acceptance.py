"""SRC-81 (#648): METROTVNEWS, metrotvnews.com hard-news leaves.

Fixtures (tests/fixtures/metrotvnews/) were saved from the live site on 2026-12-16 ~08:36 WIB with
NewsAggregatorBot/1.0:
- sitemap.xml: the 7-child index, unchanged.
- sitemap-{nasional,internasional,ekonomi}.xml: the three kept leaf sitemaps, unchanged.
- {nasional,internasional,ekonomi}.html: one article from each kept leaf, with non-LD+JSON scripts,
  styles, svg and iframes removed.
"""
import dataclasses
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.core.newsletter_copy import OUTLET_NAMES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
    validate_website_name,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "metrotvnews"
SITE = "https://www.metrotvnews.com"
INDEX_URL = f"{SITE}/sitemap/sitemap.xml"
NAME = "METROTVNEWS"
KEPT = {"nasional", "internasional", "ekonomi"}
DROPPED = {"play", "mtvn-corner"}
AGGREGATES = {"read", "news"}

PAGES = {
    "nasional": (
        f"{SITE}/read/kELCy1jJ-asdp-perkuat-kesiapan-angkutan-nataru-di-18-lintasan-pantauan-nasional",
        "Anggi Tondi",
        "Jakarta: PT ASDP Indonesia Ferry (Persero)",
        "memberi keterangan kepada awak media",
        "ASDP Perkuat Kesiapan Angkutan Nataru di 18 Lintasan Pantauan Nasional",
    ),
    "internasional": (
        f"{SITE}/read/N6GCX8wY-pesawat-el-al-dan-delta-connection-tabrakan-di-landasan-bandara-jfk-as",
        "Fajar Nugraha",
        "New York: Dua pesawat penumpang bertabrakan",
        "Foto: Vior",
        "Pesawat El Al dan Delta Connection Tabrakan di Landasan Bandara JFK, AS",
    ),
    "ekonomi": (
        f"{SITE}/read/NG9Cw5Yg-pertumbuhan-ekonomi-ri-menguat-pekerjaan-rumah-kelas-menengah-menanti",
        "Gervin Nathaniel Purba",
        "Jakarta: Pertumbuhan ekonomi Indonesia sepanjang 2026",
        "Foto: tangkapan layar YouTube Metro TV.",
        "Pertumbuhan Ekonomi RI Menguat, Pekerjaan Rumah Kelas Menengah Menanti",
    ),
}


def _soup(name):
    return BeautifulSoup((FIXTURES / name).read_bytes(), "html.parser")


def _leaf_url(leaf):
    return f"{SITE}/sitemap/sitemap-{leaf}.xml"


class _Fixtures:
    def get_soup(self, url):
        if url == INDEX_URL:
            return _soup("sitemap.xml")
        leaf = re.fullmatch(rf"{SITE}/sitemap/sitemap-([a-z-]+)\.xml", url)
        if leaf:
            return _soup(f"sitemap-{leaf.group(1)}.xml")
        for page, (link, *_rest) in PAGES.items():
            if url == link:
                return _soup(f"{page}.html")
        raise AssertionError(f"unexpected fetch: {url}")


@pytest.fixture
def crawler(monkeypatch):
    c = CRAWLER_DICT[NAME]
    monkeypatch.setattr(c, "page_loader", _Fixtures())
    return c


def _details(crawler, page):
    link = PAGES[page][0]
    entries = crawler._scrape(_leaf_url(page), page)
    dtos = crawler.batch_crawling_sitemap(entries, NAME)
    sitemap = dataclasses.replace(next(d for d in dtos if d.link == link), sitemap_id=1)
    details, reason = crawler._fetch_news_details(sitemap)
    assert details is not None, reason
    return sitemap, details


def test_ac1_index_skips_aggregates_and_has_no_url_keys(crawler):
    index = _soup("sitemap.xml")
    assert len(index.find_all("sitemap")) == 7
    listed = crawler._get_branches(index)
    assert set(listed) == KEPT | DROPPED
    assert listed == {leaf: _leaf_url(leaf) for leaf in KEPT | DROPPED}
    assert AGGREGATES.isdisjoint(listed)
    assert not any(key.startswith("http") for key in listed)


def test_ac1_kept_and_soft_dropped_leaves(crawler):
    listed = crawler._get_branches(_soup("sitemap.xml"))
    kept = crawler.drop_soft_branches(listed)
    assert set(kept) == KEPT
    assert {key for key in listed if crawler.is_soft_branch(key)} == DROPPED


def test_ac1_soft_leaves_match_source_deny_table(crawler):
    assert SOURCE_SOFT_LEAVES[NAME] == DROPPED
    assert crawler.SOFT_BRANCH_DENY == SOURCE_SOFT_LEAVES[NAME]


def test_ac1_source_registered_everywhere():
    import runpy

    healthy = runpy.run_path(str(ROOT / "__main__.py"), run_name="src81")["HEALTHY"]
    assert WebsiteName(NAME).value == NAME
    assert URL[NAME].value == INDEX_URL
    assert CRAWLER_DICT[NAME].website_name == NAME and CRAWLER_DICT[NAME].website_url == INDEX_URL
    assert NAME in healthy
    assert OUTLET_NAMES[NAME] == "Metrotvnews.com"
    assert validate_website_name(NAME) == NAME


@pytest.mark.parametrize("page", PAGES)
def test_ac2_reporter_from_author_div_without_parentheses(crawler, page):
    soup = _soup(f"{page}.html")
    raw_author = soup.find("div", id="author").get_text(strip=True)
    assert raw_author.startswith("(") and raw_author.endswith(")")
    assert crawler._get_reporter_from_text(soup) == [PAGES[page][1]]


@pytest.mark.parametrize("page", PAGES)
def test_ac2_body_starts_with_lede_without_chrome(crawler, page):
    _, details = _details(crawler, page)
    _, _, lede_prefix, caption_snippet, headline = PAGES[page]
    first_para = details.extracted_text[0]
    full_text = "\n".join(details.extracted_text)
    assert first_para.startswith(lede_prefix)
    assert caption_snippet not in full_text
    assert headline not in full_text
    assert "•" not in full_text
    assert "Baca Juga" not in full_text
    assert "Jadikan Metrotvnews.com" not in full_text
    assert len(full_text) > 1000


@pytest.mark.parametrize("page", PAGES)
def test_ac2_published_at_equals_sitemap_instant_in_wib(crawler, page):
    sitemap, details = _details(crawler, page)
    link, expected_reporter, *_ = PAGES[page]
    url = next(
        u for u in _soup(f"sitemap-{page}.xml").find_all("url")
        if u.find("loc").get_text(strip=True) == link
    )
    stated = url.find("news:publication_date").get_text(strip=True)
    assert stated.endswith("+07:00")
    assert sitemap.published_at.isoformat() == stated
    assert details.reporter == [expected_reporter]
