"""SRC-103 round 2 (#752, AC3 of #753): an address the premium check cannot read is no address. No network."""
import json
from unittest.mock import MagicMock

import pytest
from bs4 import BeautifulSoup

from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

LINK = "https://investor.id/macroeconomy/467094/mengelola-dilema?page=all"
BAD = "http://[x"
LOCKED = {"@type": "NewsArticle", "isAccessibleForFree": False}
FREE = {"@type": "NewsArticle", "isAccessibleForFree": True}


def _soup(ld, canonical=None):
    head = f'<link rel="canonical" href="{canonical}">' if canonical else ""
    return BeautifulSoup(f'<html><head>{head}<script type="application/ld+json">{json.dumps(ld)}</script>'
                         "</head><body></body></html>", "html.parser")


@pytest.mark.parametrize("ld", [
    {**FREE, "url": BAD},
    [FREE, {"@type": "WebPage", "@id": BAD}],
    [FREE, {**LOCKED, "url": "https://investor.id/lain/1/x", "mainEntityOfPage": {"@id": BAD}}],
])
def test_an_unparseable_jsonld_address_is_ignored(ld):
    assert Crawler._declares_premium(_soup(ld), LINK) is False


@pytest.mark.parametrize("canonical,link", [(BAD, LINK), (None, BAD), (None, None)])
def test_an_unreadable_page_address_still_reads_the_flag(canonical, link):
    assert Crawler._declares_premium(_soup({**LOCKED, "url": LINK}, canonical), link) is True
    assert Crawler._declares_premium(_soup(FREE, canonical), link) is False


def test_a_canonical_that_is_not_text_is_no_address():
    soup = _soup(LOCKED)
    soup.find = MagicMock(name="find")  # .get("href") gives a MagicMock
    assert Crawler._declares_premium(soup, LINK) is True
