"""QA round 1, lane A (SRC-103, SRC-99, SRC-90, SRC-94): guards for behaviour no AC test pins. No network."""
import json

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.domain.services.crawler_service_impl import CrawlerServiceImpl
from newscrawler.core.page_loader.throttle import is_throttle_reason
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

SITE = "https://www.site.test"
PAGE = f"{SITE}/news/1/judul"


def _premium(nodes, link=PAGE, canonical=None):
    html = f'<script type="application/ld+json">{json.dumps(nodes)}</script>'
    if canonical:
        html += f'<link rel="canonical" href="{canonical}">'
    return Crawler._declares_premium(BeautifulSoup(html, "html.parser"), link)


@pytest.mark.parametrize("address", [
    PAGE, "/news/1/judul", "https://m.site.test/news/1/judul", "http://site.test/news/1/judul",
    PAGE + "/", PAGE + "?page=all", PAGE + "#isi",
])
@pytest.mark.parametrize("field", ["url", "mainEntityOfPage", "@id"])
def test_a_locked_article_named_by_another_spelling_of_the_page_is_premium(address, field):
    # the page node makes the address match decide: without it the first-article fallback hides a miss
    nodes = [{"@type": "WebPage", "url": PAGE}, {"@type": "NewsArticle", field: address, "isAccessibleForFree": False}]
    assert _premium(nodes)


def test_the_canonical_counts_as_the_page_when_the_link_carries_tracking():
    nodes = [{"@type": "WebPage", "url": PAGE}, {"@type": "NewsArticle", "url": PAGE, "isAccessibleForFree": False}]
    assert _premium(nodes, link=PAGE + "?utm_source=x", canonical=PAGE)


def test_a_sibling_told_apart_by_its_query_is_another_page():
    nodes = [{"@type": "NewsArticle", "url": f"{SITE}/r?id=1"},
             {"@type": "NewsArticle", "url": f"{SITE}/r?id=2", "isAccessibleForFree": False}]
    assert not _premium(nodes, link=f"{SITE}/r?id=1")


def test_a_fragment_only_id_on_the_site_root_names_no_page():
    nodes = [{"@type": "WebPage", "url": PAGE},
             {"@type": "NewsArticle", "@id": f"{SITE}/#/schema/article", "isAccessibleForFree": False}]
    assert _premium(nodes)


@pytest.mark.parametrize("link, canonical", [(PAGE, None), (PAGE + "?utm_source=x", PAGE)])
def test_a_locked_related_article_listed_first_does_not_mark_the_page(link, canonical):
    nodes = [{"@type": "NewsArticle", "url": f"{SITE}/news/2/lain", "isAccessibleForFree": False},
             {"@type": "NewsArticle", "url": PAGE}]
    assert not _premium(nodes, link=link, canonical=canonical)


def test_a_locked_article_named_as_another_page_by_an_object_is_not_read():
    nodes = [{"@type": "NewsArticle", "url": PAGE},
             {"@type": "NewsArticle", "mainEntityOfPage": {"@id": f"{SITE}/news/2/lain"}, "isAccessibleForFree": False}]
    assert not _premium(nodes)


NAME = "BLOOMBERGTECHNOZ"
TECHNOZ = "https://www.bloombergtechnoz.com"


class _Loader:
    def __init__(self, canonical):
        self.canonical = canonical

    def get_soup(self, url):
        tag = "" if self.canonical is None else f'<link rel="canonical" href="{self.canonical}">'
        return BeautifulSoup(f"<html><head>{tag}</head><body></body></html>", "html.parser")


@pytest.mark.parametrize("url, canonical", [
    (f"{TECHNOZ}/detail-news/1/judul?page=all", None),
    (f"{TECHNOZ}/detail-news/1/judul?page=all", "/detail-news/1/judul"),
    (f"{TECHNOZ}/detail-news/1/judul?page=all", "https://m.bloombergtechnoz.com/detail-news/1/judul"),
    (TECHNOZ, TECHNOZ),
    (f"{TECHNOZ}/", f"{TECHNOZ}/"),
])
def test_technoz_pages_that_are_not_a_dead_article_load(monkeypatch, url, canonical):
    crawler = CRAWLER_DICT[NAME]
    monkeypatch.setattr(crawler, "page_loader", _Loader(canonical))
    soup, reason = crawler._load_page(url)
    assert soup is not None and reason is None


@pytest.mark.parametrize("canonical", ["/", "https://m.bloombergtechnoz.com/"])
def test_technoz_soft_404_strikes_the_address_and_is_not_a_throttle(monkeypatch, canonical):
    crawler = CRAWLER_DICT[NAME]
    monkeypatch.setattr(crawler, "page_loader", _Loader(canonical))
    soup, reason = crawler._load_page(f"{TECHNOZ}/longform/x/")
    assert soup is None
    assert CrawlerServiceImpl._failure_class(reason) == CrawlerServiceImpl.FAILURE_PER_URL
    assert not is_throttle_reason(reason)


def test_idnfinancials_keeps_a_ticker_that_is_part_of_an_unfinished_sentence():
    soup = BeautifulSoup('<div class="article-page"><p>Saham operator (TLKM/EXCL)</p></div>', "html.parser")
    assert CRAWLER_DICT["IDNFINANCIALS"]._get_whole_text(soup) == ["Saham operator (TLKM/EXCL)"]


@pytest.mark.parametrize("body, expected", [
    ("Judul Berita Ini kata pemerintah\nAlinea kedua.", "Judul Berita Ini kata pemerintah\nAlinea kedua."),
    ("Judul Berita\nAlinea kedua.", "Alinea kedua."),
])
def test_katadata_drops_only_a_first_line_that_is_the_whole_headline(monkeypatch, body, expected):
    monkeypatch.setattr(Crawler, "_trafilatura_fallback", staticmethod(lambda soup: [body, "Penutup."]))
    soup = BeautifulSoup("<h1>Judul Berita</h1>", "html.parser")
    assert CRAWLER_DICT["KATADATA"]._trafilatura_fallback(soup) == [expected, "Penutup."]
