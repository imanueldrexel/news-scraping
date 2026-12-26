"""SRC-105 round 2 (#754, #755): more address forms of one article, and an ItemPage keeps live behaviour. No network."""
import json

import pytest
from bs4 import BeautifulSoup

from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

BASE = "https://outlet.example"
LINK = "/news/judul-berita-hari-ini"


def _premium(link, *nodes):
    html = "".join('<script type="application/ld+json">%s</script>' % json.dumps(n) for n in nodes)
    return Crawler._declares_premium(BeautifulSoup(html, "html.parser"), BASE + link)


def _page(path, kind="WebPage"):
    return {"@type": kind, "url": BASE + path}


def _article(path, free=False):
    return {"@type": "NewsArticle", "url": BASE + path, "isAccessibleForFree": free}


@pytest.mark.parametrize("link, other", [
    (LINK, LINK + "/amp"),
    (LINK, LINK + "?amp=1"),
    (LINK, LINK + "?amp"),
    (LINK, "/?p=123456"),
    ("/news/harga-emas", "/amp/harga-emas"),
    ("/amp/harga-emas", "/news/harga-emas"),
])
def test_754_another_address_form_that_is_not_free(link, other):
    assert _premium(link, _page(link), _article(other))


@pytest.mark.parametrize("link, others", [
    ("/news/harga-emas", ["/foto/harga-emas"]),
    ("/news/emas", ["/amp/emas"]),
    (LINK, ["/amp/judul-berita-lain-sekali"]),
    ("/news/123456/harga-emas", ["/amp/654321/harga-emas"]),
    (LINK, ["/?p=12", "/foto/berita-lain"]),
    ("/?p=5", ["/?p=6"]),
    (LINK, ["/arsip?p=12"]),
])
def test_754_guard_another_article_stays_free(link, others):
    assert not _premium(link, _page(link), *[_article(o) for o in others])


@pytest.mark.parametrize("other", ["/?p=99", "/read/kode-lain", "/news/judul-lain"])
def test_755_an_item_page_keeps_the_only_article_node(other):
    assert _premium(LINK, _page(LINK, "ItemPage"), _article(other))


def test_755_an_item_page_still_finds_the_article_listed_second():
    assert _premium(LINK, _page(LINK, "ItemPage"), _article("/news/berita-lain", free=True), _article(LINK + "/amp"))


def test_755_guard_a_web_page_node_still_stops_the_first_article_step():
    assert not _premium(LINK, _page(LINK), _page(LINK, "ItemPage"), _article("/news/berita-lain"))
