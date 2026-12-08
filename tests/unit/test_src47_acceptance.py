"""SRC-47 (#157): OKEZONE's kept feeds (`www/news`, `www/headline`, `ototekno/*`)
list articles from soft hosts. Such an entry is stored under its host label, so
the category gate denies it; every other entry keeps the branch name."""
from unittest.mock import MagicMock

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate


def _url(loc):
    return (f"<url><loc>{loc}</loc><news:news><news:publication>"
            f"<news:name>Okezone</news:name><news:language>id</news:language></news:publication>"
            f"<news:publication_date>2026-11-21T10:00:00+07:00</news:publication_date>"
            f"<news:title>Judul</news:title></news:news></url>")


def _scrape(monkeypatch, branch_name, loc):
    urlset = ('<?xml version="1.0" encoding="UTF-8"?>'
              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
              'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
              + _url(loc) + "</urlset>")
    crawler = CRAWLER_DICT["OKEZONE"]
    loader = MagicMock()
    loader.get_soup = lambda u: BeautifulSoup(urlset, "xml")
    monkeypatch.setattr(crawler, "page_loader", loader)
    rows = crawler._scrape("https://www.okezone.com/news/sitemap.xml", branch_name)
    assert len(rows) == 1
    return rows[0]


@pytest.mark.parametrize("host", ["bola", "sports", "women", "celebrity"])
def test_ac1_soft_host_entry_is_stored_under_its_host_and_denied(monkeypatch, host):
    row = _scrape(monkeypatch, "www/news", f"https://{host}.okezone.com/read/2026/11/21/51/3300001/judul-artikel")
    assert row["category"] == host
    assert category_gate(row["category"], "OKEZONE") == "deny"


@pytest.mark.parametrize("host", ["news", "economy", "www"])
def test_ac2_news_hosts_keep_the_branch_name(monkeypatch, host):
    row = _scrape(monkeypatch, "www/news", f"https://{host}.okezone.com/read/2026/11/21/320/3300002/judul-artikel")
    assert row["category"] == "www/news"
