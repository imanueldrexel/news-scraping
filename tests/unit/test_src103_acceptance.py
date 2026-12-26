"""SRC-103 (#745): only the article's own data may mark a page as premium. No network."""
import json

import pytest
from bs4 import BeautifulSoup

from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.infrastructure.datasource.scrapers.investor_id.investorid_crawler import InvestorIDCrawler

SITE = "https://investor.id"
LINK = f"{SITE}/macroeconomy/467094/mengelola-dilema-harga-bbm?page=all"
OWN = f"{SITE}/macroeconomy/467094/mengelola-dilema-harga-bbm"
OTHER = f"{SITE}/macroeconomy/400000/berita-lain"
PARAGRAPH = ("JAKARTA, investor.id - Mempertahankan harga bahan bakar minyak bersubsidi hingga akhir "
             "kuartal pertama masih menjadi pilihan yang relatif kecil ongkos ekonomi dan sosialnya.")
LOCKED = {"@type": "WebPageElement", "isAccessibleForFree": False, "cssSelector": ".paywall"}


class _Loader:
    def __init__(self, html):
        self.html = html

    def get_soup(self, url):
        return BeautifulSoup(self.html, "html.parser")


def _fetch(ld):
    html = (f'<html><head><script type="application/ld+json">{json.dumps(ld)}</script></head><body>'
            f'<div class="body-content"><p>{PARAGRAPH}</p><p>{PARAGRAPH} Kedua.</p></div></body></html>')
    crawler = InvestorIDCrawler()
    crawler.page_loader = _Loader(html)
    crawler._newspaper_fallback = lambda url: None
    dto, reason = crawler._fetch_news_details(
        SitemapDTO(headline="Mengelola Dilema", link=LINK, sources="INVESTORID", sitemap_id=7))
    assert reason is None, reason
    return dto


def _assert_free(ld):
    dto = _fetch(ld)
    assert not dto.meta_data.get("premium")
    assert dto.extracted_text == [PARAGRAPH, PARAGRAPH + " Kedua."]


@pytest.mark.parametrize("flag", [{}, {"isAccessibleForFree": True}])
def test_ac1_a_false_event_node_does_not_mark_the_article(flag):
    article = {"@type": "NewsArticle", **flag}
    event = {"@type": "Event", "isAccessibleForFree": False}
    _assert_free([article, event])
    _assert_free({"@graph": [event, article]})


@pytest.mark.parametrize("main", [
    {"@type": "NewsArticle", "url": OWN},
    {"@type": "NewsArticle", "url": OWN, "isAccessibleForFree": True},
    {"@type": "NewsArticle", "mainEntityOfPage": {"@type": "WebPage", "@id": OWN}},
    {"@type": "NewsArticle"},
])
def test_ac2_a_related_article_that_is_not_free_does_not_mark_the_page(main):
    _assert_free([main, {"@type": "NewsArticle", "url": OTHER, "isAccessibleForFree": False}])
    _assert_free([main, {"@type": "NewsArticle", "url": OTHER, "hasPart": LOCKED}])


def test_ac3_an_item_list_with_a_locked_part_does_not_mark_the_page():
    _assert_free([{"@type": "NewsArticle", "url": OWN}, {"@type": "ItemList", "hasPart": [LOCKED]}])


@pytest.mark.parametrize("ld", [
    {"@type": "NewsArticle", "url": OWN, "isAccessibleForFree": False},
    {"@type": "NewsArticle", "mainEntityOfPage": OWN, "hasPart": LOCKED},
    {"@type": "NewsArticle", "hasPart": [LOCKED]},
    [{"@type": "NewsArticle", "hasPart": LOCKED}, {"@type": "WebPage"}],
    # the article names an address other than the one fetched, and no other node names this page
    {"@type": "NewsArticle", "url": f"{SITE}/read/467094", "isAccessibleForFree": False},
    [{"@type": "WebPage"}, {"@type": "NewsArticle", "url": f"{SITE}/read/467094", "isAccessibleForFree": False}],
    {"@type": ["OpinionNewsArticle"], "url": OWN + "/", "isAccessibleForFree": "False"},
])
def test_ac4_a_main_article_that_is_not_free_is_premium_with_no_body(ld):
    dto = _fetch(ld)
    assert dto.meta_data.get("premium") is True
    assert dto.extracted_text == []
