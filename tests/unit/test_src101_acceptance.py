"""SRC-101 (#740): Merdeka article pages are fetched without ?page=all, the stored link keeps it,
and the last fallback reads the page already fetched instead of downloading it again."""
import socket

import pytest
import requests
from bs4 import BeautifulSoup

from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.infrastructure.datasource.scrapers.merdeka.merdeka_crawler import MerdekaCrawler

ARTICLE = "https://www.merdeka.com/uang/harga-emas-hari-ini-naik-123-mvk.html"
PARAGRAPH = ("Harga emas batangan pada perdagangan hari ini naik dibandingkan posisi kemarin, "
             "seiring penguatan harga di pasar global dan pelemahan nilai tukar rupiah terhadap dolar.")
PAGE = ("<html lang=\"id\"><head><title>Harga Emas</title></head><body><article>"
        + "".join(f"<p>{PARAGRAPH} Bagian {i}.</p>" for i in range(1, 5))
        + "</article></body></html>")


class _Loader:
    def __init__(self):
        self.requested = []

    def get_soup(self, url):
        self.requested.append(url)
        return BeautifulSoup(PAGE, "html.parser")


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        raise AssertionError("SRC-101 acceptance tests are offline")

    monkeypatch.setattr(requests, "get", refuse)
    monkeypatch.setattr(requests.Session, "request", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    return attempts


@pytest.fixture
def crawler():
    c = MerdekaCrawler()
    c.page_loader = _Loader()
    return c


def _sitemap():
    return SitemapDTO(headline="Harga Emas Hari Ini Naik", link=ARTICLE + "?page=all",
                      sources="MERDEKA", sitemap_id=1)


def test_ac1_the_article_is_requested_without_a_query_string(crawler):
    sitemap = _sitemap()
    dto, reason = crawler._fetch_news_details(sitemap)
    assert reason is None, reason
    assert crawler.page_loader.requested == [ARTICLE]
    assert sitemap.link == ARTICLE + "?page=all"


def test_ac2_the_listed_link_keeps_the_stored_form(crawler):
    entry = BeautifulSoup(f"<url><loc>{ARTICLE}</loc></url>", "html.parser")
    assert crawler._get_link(entry) == ARTICLE + "?page=all"


def test_ac3_the_last_fallback_reads_the_fetched_page(crawler, _offline):
    crawler._trafilatura_fallback = lambda soup: None
    dto, reason = crawler._fetch_news_details(_sitemap())
    assert reason is None, reason
    assert dto.meta_data["extractor"] == "newspaper"
    assert "Bagian 4" in "\n".join(dto.extracted_text)
    assert len(crawler.page_loader.requested) == 1
    assert _offline == []
