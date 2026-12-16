"""SRC-89 (#656): FORTUNEIDN, seven sections of fortuneidn.com; c-timmy denied and -00-k4c38- skipped.

Fixtures (tests/fixtures/fortuneidn/) were saved from the live site on 2026-12-16 ~08:40 WIB with
NewsAggregatorBot/1.0:
- sitemap.xml: the 30-child index, unchanged.
- sitemap_news_{market,news,finance,luxury}.xml: those sections' news sitemaps, unchanged.
- {news,finance,luxury}.html: one article of each of those sitemaps, with non-JSON-LD scripts,
  styles, svg, iframes, templates and sidebar asides removed.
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
FIXTURES = ROOT / "tests" / "fixtures" / "fortuneidn"
SITE = "https://www.fortuneidn.com"
INDEX_URL = f"{SITE}/sitemap.xml"
NAME = "FORTUNEIDN"
KEPT = {"news", "business", "market", "finance", "tech", "luxury", "sharia"}
SOURCE_DENIED = {"c-timmy"}
DROPPED = SOURCE_DENIED | {"english"}
ROBOT_AUTHOR_CODE = "-00-k4c38-"

PAGES = {
    "news": (
        f"{SITE}/news/transformasi-administrasi-perpajakan-melalui-implementasi-coretax-00-6cmtl-xqmsbz",
        "Yuswialdyth Ardelia Almira",
    ),
    "finance": (
        f"{SITE}/finance/kredit-perbankan-diproyeksikan-melandai-jadi-10-pada-2027-00-5mjpg-hrrdpn",
        "Nova Betriani Sinambela",
    ),
    "luxury": (
        f"{SITE}/luxury/clarence-chua-gantikan-sunny-medalla-jadi-bos-bmw-indonesia-00-4pj81-n61grg",
        "Ekarina",
    ),
}


def _soup(name):
    return BeautifulSoup((FIXTURES / name).read_bytes(), "html.parser")


def _news_url(section):
    return f"{SITE}/{section}/sitemap-news.xml"


class _Fixtures:
    def get_soup(self, url):
        if url == INDEX_URL:
            return _soup("sitemap.xml")
        leaf = re.fullmatch(rf"{re.escape(SITE)}/([a-z0-9-]+)/sitemap-news\.xml", url)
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
    link = PAGES[page][0]
    dtos = crawler.batch_crawling_sitemap(_entries(crawler, page), NAME)
    sitemap = dataclasses.replace(next(d for d in dtos if d.link == link), sitemap_id=1)
    details, reason = crawler._fetch_news_details(sitemap)
    assert details is not None, reason
    return sitemap, details


def test_ac1_the_index_lists_the_9_news_sections_and_no_other_child(crawler):
    index = _soup("sitemap.xml")
    assert len(index.find_all("sitemap")) == 30
    listed = crawler._get_branches(index)
    assert set(listed) == KEPT | DROPPED
    assert listed == {section: _news_url(section) for section in KEPT | DROPPED}
    assert not any(key.startswith("http") for key in listed)
    assert "polls" not in listed
    assert not any(
        re.search(r"sitemap-(web|image|post|categories|tag)\.xml", link)
        for link in listed.values()
    )


def test_ac1_seven_sections_are_kept_and_two_are_dropped_as_soft(crawler):
    listed = crawler._get_branches(_soup("sitemap.xml"))
    kept = crawler.drop_soft_branches(listed)
    assert set(kept) == KEPT
    assert {key for key in listed if crawler.is_soft_branch(key)} == DROPPED


def test_ac1_c_timmy_is_in_source_soft_leaves_and_category_gate_denies_it(crawler):
    assert SOURCE_SOFT_LEAVES[NAME] == SOURCE_DENIED
    assert crawler.SOFT_BRANCH_DENY is SOURCE_SOFT_LEAVES[NAME]
    assert category_gate("c-timmy", NAME) == "deny"
    assert category_gate("english", NAME) == "deny"


def test_ac1_the_source_is_registered_everywhere():
    import runpy

    healthy = runpy.run_path(str(ROOT / "__main__.py"), run_name="src89")["HEALTHY"]
    assert WebsiteName(NAME).value == NAME
    assert URL[NAME].value == INDEX_URL
    assert CRAWLER_DICT[NAME].website_name == NAME and CRAWLER_DICT[NAME].website_url == INDEX_URL
    assert NAME in healthy
    assert OUTLET_NAMES[NAME] == "Fortune Indonesia"
    assert validate_website_name(NAME) == NAME


def test_ac2_market_out_of_scope_reason_skips_robot_urls_and_keeps_others(crawler):
    links = [entry["link"] for entry in _entries(crawler, "market")]
    assert not any("?page=all" in link for link in links)
    robot = [link for link in links if ROBOT_AUTHOR_CODE in link]
    human = [link for link in links if ROBOT_AUTHOR_CODE not in link]
    assert len(robot) == 16
    assert len(human) == 15
    assert all(crawler.out_of_scope_reason(link) for link in robot)
    assert all(crawler.out_of_scope_reason(link) is None for link in human)


def test_ac2_get_news_in_bulk_drops_robot_urls_from_market(crawler, monkeypatch):
    monkeypatch.setattr(crawler, "list_branches", lambda: {"market": _news_url("market")})
    monkeypatch.setattr(crawler, "drop_unreachable_branches", lambda branches: (branches, []))
    listing = crawler.get_news_in_bulk()
    assert len(listing) == 15
    assert not any(ROBOT_AUTHOR_CODE in entry["link"] for entry in listing)
    assert sum(listing.urls_out_of_scope.values()) == 16


@pytest.mark.parametrize("page", PAGES)
def test_ac2_reporter_strips_trailing_dot_and_reads_author(crawler, page):
    soup = _soup(f"{page}.html")
    if page == "luxury":
        assert soup.find("meta", attrs={"name": "author"})["content"] == "Ekarina ."
    assert crawler._get_reporter_from_text(soup) == [PAGES[page][1]]


def test_ac2_reporter_strips_trailing_dot_from_meta_fallback(crawler):
    soup = BeautifulSoup('<html><head><meta name="author" content="Suheriadi ."></head></html>', "html.parser")
    assert crawler._get_reporter_from_text(soup) == ["Suheriadi"]


@pytest.mark.parametrize("page", PAGES)
def test_ac2_published_at_is_the_sitemap_instant_in_wib(crawler, page):
    sitemap, details = _details(crawler, page)
    link = PAGES[page][0]
    url = next(
        u for u in _soup(f"sitemap_news_{page}.xml").find_all("url")
        if u.find("loc").get_text(strip=True) == link
    )
    stated = url.find("news:publication_date").get_text(strip=True)
    assert stated.endswith("+07:00")
    assert sitemap.published_at.isoformat() == stated
    assert details.reporter == [PAGES[page][1]]


@pytest.mark.parametrize("page", PAGES)
def test_ac2_body_has_no_repeated_headline_and_is_clean(crawler, page):
    sitemap, details = _details(crawler, page)
    text = "\n".join(details.extracted_text)
    assert len(text) > 1000
    assert details.extracted_text[0] != sitemap.headline
    assert sitemap.headline not in details.extracted_text
    assert details.meta_data["extractor"] == "site"
