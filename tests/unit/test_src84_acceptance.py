"""SRC-84 (#651): RRI, 36 top-level section sitemaps (26 kept) of rri.co.id.

Fixtures (tests/fixtures/rri/) were saved from the live site on 2026-12-16 with
NewsAggregatorBot/1.0:
- sitemap.xml: the full sitemap index, unchanged.
- sitemap_news_{nasional,internasional,bisnis}.xml: section news sitemaps, unchanged.
- {nasional,internasional,bisnis}.html: one article per sitemap, with scripts
  (JSON-LD kept), styles, svg and iframes removed.
"""
import dataclasses
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES
from newscrawler.core.newsletter_copy import OUTLET_NAMES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
    validate_website_name,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "rri"
SITE = "https://rri.co.id"
INDEX_URL = f"{SITE}/sitemap.xml"
NAME = "RRI"

KEPT = {
    "nasional", "internasional", "regional", "makro", "bisnis", "keuangan",
    "umkm", "hukum", "kriminalitas", "anti-korupsi", "iptek", "kesehatan",
    "budaya", "asta-cita", "info-pemda", "info-parlemen", "info-kementerian",
    "info-haji", "nataru", "arus-mudikbalik", "features", "daerah-3t",
    "ramadan", "berita-lain", "bintang-radio", "kaleidoskop",
}
SOURCE_DENIED = {"olimpik", "otosport", "hobi", "sudut-pandang"}
VOCAB_DENIED = {"sepak-bola", "hiburan", "kuliner", "wisata", "piala-dunia-2026", "advertorial"}
DROPPED = SOURCE_DENIED | VOCAB_DENIED

PAGES = {
    "nasional": (
        f"{SITE}/nasional/2983566/dinkes-bogor-kerusakan-gigi-anak-dipicu-tingginya-konsumsi-gula",
        "Fajar Sidhi Nugroho",
        "Bunaiya",
    ),
    "internasional": (
        f"{SITE}/internasional/2983701/wayang-pukau-penonton-chicago-fadli-zon-beri-penghargaan-komunitas-amerika",
        "Syariful Alam",
        "Waddi Armi",
    ),
    "bisnis": (
        f"{SITE}/ekonomi/bisnis/2983571/pertamina-patra-niaga-siagakan-150-spbu-24-jam-untuk-natal-sulawesi",
        "Danang Sundoro",
        "Nugroho",
    ),
}


def _soup(name):
    return BeautifulSoup((FIXTURES / name).read_bytes(), "html.parser")


def _news_url(section):
    return f"{SITE}/{section}/sitemap_news.xml"


class _Fixtures:
    def get_soup(self, url):
        if url == INDEX_URL:
            return _soup("sitemap.xml")
        leaf = re.fullmatch(rf"{SITE}/([a-z0-9-]+)/sitemap_news\.xml", url)
        if leaf:
            return _soup(f"sitemap_news_{leaf.group(1)}.xml")
        for page, (link, _, _) in PAGES.items():
            if url == link:
                return _soup(f"{page}.html")
        raise AssertionError(f"unexpected fetch: {url}")


@pytest.fixture
def crawler(monkeypatch):
    c = CRAWLER_DICT[NAME]
    monkeypatch.setattr(c, "page_loader", _Fixtures())
    return c


def _entries(crawler, section):
    return crawler._scrape(_news_url(section), section)


def _details(crawler, page):
    link = PAGES[page][0]
    dtos = crawler.batch_crawling_sitemap(_entries(crawler, page), NAME)
    sitemap = dataclasses.replace(next(d for d in dtos if d.link == link), sitemap_id=1)
    details, reason = crawler._fetch_news_details(sitemap)
    assert details is not None, reason
    return sitemap, details


def test_ac1_index_lists_36_top_level_news_sections_only(crawler):
    index = _soup("sitemap.xml")
    assert len(index.find_all("sitemap")) >= 5886
    listed = crawler._get_branches(index)
    assert len(listed) == 36
    assert set(listed) == KEPT | DROPPED
    assert listed == {section: _news_url(section) for section in KEPT | DROPPED}
    assert not any(key.startswith("http") for key in listed)
    assert not any("/" in key for key in listed)
    assert not any("sitemap_web" in link or "/en/" in link for link in listed.values())


def test_ac1_en_and_station_and_web_children_are_skipped(crawler):
    xml = BeautifulSoup(
        "<sitemapindex>"
        f"<sitemap><loc>{SITE}/nasional/sitemap_news.xml</loc></sitemap>"
        f"<sitemap><loc>{SITE}/nasional/sitemap_web.xml</loc></sitemap>"
        f"<sitemap><loc>{SITE}/medan/nasional/sitemap_news.xml</loc></sitemap>"
        f"<sitemap><loc>{SITE}/en/sitemap_news.xml</loc></sitemap>"
        f"<sitemap><loc>{SITE}/en/nasional/sitemap_news.xml</loc></sitemap>"
        "</sitemapindex>",
        "html.parser",
    )
    assert crawler._get_branches(xml) == {"nasional": _news_url("nasional")}


def test_ac1_26_kept_and_10_dropped_as_soft(crawler):
    listed = crawler._get_branches(_soup("sitemap.xml"))
    kept = crawler.drop_soft_branches(listed)
    assert len(kept) == 26
    assert set(kept) == KEPT
    assert {key for key in listed if crawler.is_soft_branch(key)} == DROPPED


def test_ac1_four_source_soft_leaves_are_registered(crawler):
    assert SOURCE_SOFT_LEAVES[NAME] == SOURCE_DENIED
    assert crawler.SOFT_BRANCH_DENY == SOURCE_SOFT_LEAVES[NAME]


def test_ac1_source_is_registered_everywhere():
    import runpy

    healthy = runpy.run_path(str(ROOT / "__main__.py"), run_name="src84")["HEALTHY"]
    assert WebsiteName(NAME).value == NAME
    assert URL[NAME].value == INDEX_URL
    assert CRAWLER_DICT[NAME].website_name == NAME and CRAWLER_DICT[NAME].website_url == INDEX_URL
    assert NAME in healthy
    assert OUTLET_NAMES[NAME] == "RRI"
    assert validate_website_name(NAME) == NAME


@pytest.mark.parametrize("page", PAGES)
def test_ac2_body_starts_with_lede_and_excludes_chrome(crawler, page):
    raw_text = _soup(f"{page}.html").get_text(" ")
    assert "Pusat Pemberitaan" in raw_text
    assert "Poin Utama" in raw_text
    assert "Kata Kunci" in raw_text

    _, details = _details(crawler, page)
    assert details.extracted_text
    assert details.extracted_text[0].startswith("RRI.CO.ID,")
    body = "\n".join(details.extracted_text)
    assert len(body) > 1000
    assert "Pusat Pemberitaan" not in body
    assert "Poin Utama" not in body
    assert "Kata Kunci" not in body
    assert "Rekomendasi Berita" not in body
    assert "Memuat berita terbaru" not in body
    assert not re.search(r"\b\d{1,2}\s+\w+\s+20\d{2}\s+\d{2}:\d{2}\s+WIB\b", details.extracted_text[0])
    assert details.meta_data["extractor"] == "site"


@pytest.mark.parametrize("page", PAGES)
def test_ac2_reporter_from_saved_pages_excludes_editor(crawler, page):
    _, reporter, editor = PAGES[page]
    assert crawler._get_reporter_from_text(_soup(f"{page}.html")) == [reporter]
    assert editor not in crawler._get_reporter_from_text(_soup(f"{page}.html"))


def test_ac2_reporter_aditya_prabowo_excludes_editor(crawler):
    soup = BeautifulSoup(
        '<ul>'
        '<li class="author">Oleh - Aditya Prabowo,</li>'
        '<li class="author">Editor - Budi Santoso</li>'
        '</ul>',
        "html.parser",
    )
    assert crawler._get_reporter_from_text(soup) == ["Aditya Prabowo"]


@pytest.mark.parametrize("page", PAGES)
def test_ac2_published_at_equals_sitemap_instant_wib(crawler, page):
    sitemap, details = _details(crawler, page)
    link, reporter, _ = PAGES[page]
    url = next(
        u for u in _soup(f"sitemap_news_{page}.xml").find_all("url")
        if u.find("loc").get_text(strip=True) == link
    )
    stated = url.find("news:publication_date").get_text(strip=True)
    assert stated.endswith("+07:00")
    assert sitemap.published_at.isoformat() == stated
    assert details.reporter == [reporter]
