"""SRC-99 (#735): a dead longform URL serves the home page; its menu text is not an article. No network."""
import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO

NAME = "BLOOMBERGTECHNOZ"
ROOT = "https://www.bloombergtechnoz.com"
LINK = f"{ROOT}/longform/konsolidasi/?page=all"
MENU = "".join(f"<p>Jadwal Lengkap RDG Bank Indonesia Sepanjang 2027, berita pasar nomor {n} hari ini.</p>"
               for n in range(8))
ARTICLE = "".join(f"<p>Pemerintah menyiapkan kebijakan energi nomor {n} untuk dibahas bersama parlemen.</p>"
                  for n in range(8))


class _Loader:
    def __init__(self, html):
        self.html = html

    def get_soup(self, url):
        return BeautifulSoup(self.html, "html.parser")


def _fetch(monkeypatch, canonical, body):
    crawler = CRAWLER_DICT[NAME]
    html = (f'<html><head><title>Bloomberg Technoz</title><link rel="canonical" href="{canonical}"></head>'
            f"<body><main>{body}</main></body></html>")
    monkeypatch.setattr(crawler, "page_loader", _Loader(html))
    monkeypatch.setattr(crawler, "_newspaper_fallback", lambda url: None)
    return crawler._fetch_news_details(SitemapDTO(headline="Konsolidasi BUMN Karya", link=LINK,
                                                  sources=NAME, sitemap_id=1))


@pytest.mark.parametrize("canonical", [ROOT, f"{ROOT}/"])
def test_ac1_the_home_page_served_for_a_longform_url_carries_no_body(monkeypatch, canonical):
    dto, reason = _fetch(monkeypatch, canonical, f'<div class="home">{MENU}</div>')
    assert dto is None or not dto.extracted_text
    assert reason


def test_ac2_a_longform_page_whose_canonical_is_the_article_is_read_by_the_site_extractor(monkeypatch):
    dto, reason = _fetch(monkeypatch, f"{ROOT}/longform/konsolidasi/",
                         f'<article class="detail-artikel">{ARTICLE}</article>')
    assert reason is None, reason
    assert dto.meta_data["extractor"] == "site" and dto.extracted_text
