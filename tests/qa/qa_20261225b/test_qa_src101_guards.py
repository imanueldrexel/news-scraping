"""QA guards for SRC-101 (#740): conditions the acceptance tests leave open (surviving mutants)."""
import socket

import pytest
import requests
from bs4 import BeautifulSoup

from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler, _FetchedUrl
from newscrawler.infrastructure.datasource.scrapers.investor_id.investorid_crawler import InvestorIDCrawler


@pytest.fixture(autouse=True)
def attempts(monkeypatch):
    seen = []

    def refuse(*args, **kwargs):
        seen.append(args)
        raise OSError("offline")

    monkeypatch.setattr(requests, "get", refuse)
    monkeypatch.setattr(requests.Session, "request", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    return seen


def test_parsing_the_fetched_page_requests_no_image(attempts):
    paragraph = ("Harga emas batangan pada perdagangan hari ini naik dibandingkan posisi kemarin, "
                 "seiring penguatan harga di pasar global dan pelemahan nilai tukar rupiah.")
    html = ('<html lang="id"><head></head><body><article>'
            '<div>' + f"<p>{paragraph}</p><img src=\"https://img.test/b.jpg\">" * 6 + "</div></article></body></html>")
    Crawler._newspaper_fallback(_FetchedUrl("https://www.merdeka.com/uang/a", html))
    assert attempts == []


@pytest.mark.parametrize("html", ["", "   ", "<<<>>>\x00", "<html></html>"])
def test_an_empty_or_broken_fetched_page_gives_none_without_a_download(attempts, html):
    assert Crawler._newspaper_fallback(_FetchedUrl("https://www.merdeka.com/uang/a", html)) is None
    assert attempts == []


def test_another_outlet_is_still_requested_with_its_query():
    link = "https://investor.id/market/1/a?page=all"
    crawler = InvestorIDCrawler()
    requested = []

    class _Loader:
        def get_soup(self, url):
            requested.append(url)
            return BeautifulSoup("<html><body><p>x</p></body></html>", "html.parser")

    crawler.page_loader = _Loader()
    crawler._newspaper_fallback = lambda url: None
    crawler._fetch_news_details(SitemapDTO(headline="A", link=link, sources="INVESTORID", sitemap_id=1))
    assert requested == [link]
