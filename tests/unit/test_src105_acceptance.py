"""SRC-105 (#753): a locked article stays premium when its JSON-LD address or type differs. No network."""
import json

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler
from newscrawler.infrastructure.datasource.scrapers.investor_id.investorid_crawler import InvestorIDCrawler

SITE = "https://investor.id"
LINK = f"{SITE}/macroeconomy/467094/mengelola-dilema-harga-bbm?page=all"
OWN = f"{SITE}/macroeconomy/467094/mengelola-dilema-harga-bbm"
BAD = "http://[x"
PARAGRAPH = ("JAKARTA, investor.id - Mempertahankan harga bahan bakar minyak bersubsidi hingga akhir "
             "kuartal pertama masih menjadi pilihan yang relatif kecil ongkos ekonomi dan sosialnya.")
BODY = [PARAGRAPH, PARAGRAPH + " Kedua."]


class _Loader:
    def __init__(self, html):
        self.html = html

    def get_soup(self, url):
        return BeautifulSoup(self.html, "html.parser")


def _fetch(ld, link=LINK):
    html = (f'<html><head><script type="application/ld+json">{json.dumps(ld)}</script></head><body>'
            f'<div class="body-content"><p>{BODY[0]}</p><p>{BODY[1]}</p></div></body></html>')
    crawler = InvestorIDCrawler()
    crawler.page_loader = _Loader(html)
    crawler._newspaper_fallback = lambda url: None
    dto, reason = crawler._fetch_news_details(
        SitemapDTO(headline="Mengelola Dilema", link=link, sources="INVESTORID", sitemap_id=7))
    assert reason is None, reason
    return dto


def _assert_locked(ld, link=LINK):
    dto = _fetch(ld, link)
    assert dto.meta_data.get("premium") is True
    assert dto.extracted_text == []


def _assert_free(ld, link=LINK):
    dto = _fetch(ld, link)
    assert not dto.meta_data.get("premium")
    assert dto.extracted_text == BODY


@pytest.mark.parametrize("address", [
    f"{SITE}/read/467094",
    f"{SITE}/amp/macroeconomy/467094/mengelola-dilema-harga-bbm",
    f"{SITE}/amp/mengelola-dilema-harga-bbm.html",
    OWN + "?page=0",
    OWN + "?utm_source=feed",
])
def test_ac1_the_only_article_under_another_address_form_is_this_page(address):
    page = {"@type": "WebPage", "url": OWN}
    locked = {"@type": "NewsArticle", "url": address, "isAccessibleForFree": False}
    _assert_locked([page, locked])
    _assert_locked({"@graph": [locked, page]})


@pytest.mark.parametrize("address", [
    f"{SITE}/macroeconomy/400000/berita-lain",
    f"{SITE}/macroeconomy/400000/mengelola-dilema-harga-bbm",
    f"{SITE}/macroeconomy/20261226/berita-lain",
    f"{SITE}/premium",
    f"{SITE}/",
    OWN.replace("467094/mengelola-dilema-harga-bbm", "berita-lain?page=0"),
])
def test_ac1_guard_a_lone_locked_article_of_another_page_keeps_the_free_body(address):
    _assert_free([{"@type": "WebPage", "url": OWN},
                  {"@type": "NewsArticle", "url": address, "isAccessibleForFree": False}])


def test_ac1_guard_a_shared_date_folder_is_not_a_shared_article():
    link = f"{SITE}/read/20261226/harga-emas-naik-lagi"
    _assert_free([{"@type": "WebPage", "url": link},
                  {"@type": "NewsArticle", "url": f"{SITE}/read/20261226/kurs-rupiah-melemah-tipis",
                   "isAccessibleForFree": False}], link=link)


def test_ac1_guard_an_article_of_this_page_is_not_overruled():
    _assert_free([{"@type": "WebPage", "url": OWN}, {"@type": "NewsArticle", "url": OWN},
                  {"@type": "NewsArticle", "url": f"{SITE}/read/467094", "isAccessibleForFree": False}])


@pytest.mark.parametrize("node", [
    {"@type": "ItemPage", "url": OWN, "isAccessibleForFree": False},
    {"@type": "ItemPage", "isAccessibleForFree": "False"},
    {"@type": ["ItemPage"], "@id": OWN, "hasPart": {"@type": "WebPageElement", "isAccessibleForFree": False}},
])
def test_ac2_an_item_page_that_is_not_free_is_premium(node):
    _assert_locked(node)


def test_ac2_guard_an_item_page_of_another_page_keeps_the_free_body():
    _assert_free([{"@type": "NewsArticle", "url": OWN},
                  {"@type": "ItemPage", "url": f"{SITE}/macroeconomy/400000/berita-lain",
                   "isAccessibleForFree": False}])


@pytest.mark.parametrize("ld", [
    [{"@type": "NewsArticle", "isAccessibleForFree": True}, {"@type": "WebPage", "@id": BAD}],
    [{"@type": "WebPage", "url": OWN}, {"@type": "NewsArticle", "url": BAD}],
    {"@type": "NewsArticle", "url": BAD},
])
def test_ac3_an_address_that_cannot_be_parsed_keeps_the_free_body(ld):
    _assert_free(ld)


TECHNOZ = "https://www.bloombergtechnoz.com/detail-news/1/judul"


def test_the_technoz_home_page_check_reads_past_an_unparseable_canonical(monkeypatch):
    crawler = CRAWLER_DICT["BLOOMBERGTECHNOZ"]
    monkeypatch.setattr(crawler, "page_loader", _Loader(f'<link rel="canonical" href="{BAD}">'))
    soup, reason = crawler._load_page(TECHNOZ)
    assert soup is not None and reason is None
