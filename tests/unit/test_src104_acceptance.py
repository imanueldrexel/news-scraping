"""SRC-104 (#747): the two repair scripts request a Merdeka link without ?page=all. No network, no DB."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from repair_numeric_bylines import refetch_byline  # noqa: E402
from repair_placeholder_headlines import fetch_title  # noqa: E402

MERDEKA = "https://www.merdeka.com/peristiwa/berita-hari-ini-123456-mvk.html?page=all"
OTHER = "https://investor.id/macroeconomy/467094/mengelola-dilema-harga-bbm?page=all"


def _requested(monkeypatch, fetch, name, link):
    crawler = CRAWLER_DICT[name]
    seen = []

    def get_soup(url):
        seen.append(url)
        return BeautifulSoup("<html><head><title>Judul</title></head></html>", "html.parser")

    monkeypatch.setattr(crawler, "page_loader", SimpleNamespace(get_soup=get_soup))
    row = SimpleNamespace(link=link)
    fetch(crawler, row.link)
    assert row.link == link
    return seen


def test_ac1_the_byline_repair_requests_merdeka_without_a_query(monkeypatch):
    assert _requested(monkeypatch, refetch_byline, "MERDEKA", MERDEKA) == [MERDEKA.split("?")[0]]


def test_ac2_the_headline_repair_requests_merdeka_without_a_query(monkeypatch):
    assert _requested(monkeypatch, fetch_title, "MERDEKA", MERDEKA) == [MERDEKA.split("?")[0]]


@pytest.mark.parametrize("fetch", [refetch_byline, fetch_title])
def test_ac3_an_outlet_that_keeps_page_all_gets_the_stored_link(monkeypatch, fetch):
    assert _requested(monkeypatch, fetch, "INVESTORID", OTHER) == [OTHER]
