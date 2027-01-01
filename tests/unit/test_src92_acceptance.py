"""SRC-92 (#660): an old-layout longform body starts at the lede and comes from the site extractor.
The fixture is the live /longform/janji-transisi-energi-para-capres-basa-basi-atau-urgensi/
saved 2026-12-25 (scripts and styles stripped). No network."""
from pathlib import Path

from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

NAME = "BLOOMBERGTECHNOZ"
PAGE = Path(__file__).resolve().parents[1] / "fixtures" / "src92_bloombergtechnoz" / "longform_old.html"
ARTICLE = "https://www.bloombergtechnoz.com/longform/janji-transisi-energi-para-capres-basa-basi-atau-urgensi/"


class _Loader:
    def get_soup(self, url):
        return BeautifulSoup(PAGE.read_bytes(), "html.parser") if url == f"{ARTICLE}?page=all" else None


def _detail(monkeypatch):
    crawler = CRAWLER_DICT[NAME]
    monkeypatch.setattr(crawler, "page_loader", _Loader())
    monkeypatch.setattr(crawler, "parallelize", False)
    listed = [{"link": f"{ARTICLE}?page=all", "headline": "Janji Transisi Energi Para Capres",
               "timestamp": crawler.default_time, "category": "longform", "sources": NAME}]
    dto = list(crawler.batch_crawling_sitemap(listed, NAME))[0]
    object.__setattr__(dto, "sitemap_id", 1)
    return crawler.batch_crawling_details([dto], NAME)[0]


def test_ac1_the_first_paragraph_is_the_lede(monkeypatch):
    first = _detail(monkeypatch).extracted_text[0]
    assert first.startswith("Keberdayaan energi merupakan salah satu kepentingan"), first[:200]
    assert "Bloomberg Technoz, Jakarta" not in first
    assert "Basa-basi atau Urgensi?" not in first


def test_ac2_the_extractor_is_the_site_one(monkeypatch):
    assert _detail(monkeypatch).meta_data["extractor"] == "site"
