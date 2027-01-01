"""SRC-85 (#652): register bloombergtechnoz.com. Fixtures in tests/fixtures/src85_bloombergtechnoz/
are live pages saved 2026-12-15 (scripts and styles stripped, sitemaps cut to the entries used)."""
import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate
from newscrawler.core.newsletter_copy import OUTLET_NAMES
from newscrawler.domain.entities.extraction.url_data import URL
from newscrawler.domain.entities.extraction.website_name import WebsiteName
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
    validate_website_name,
)

NAME = "BLOOMBERGTECHNOZ"
ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "src85_bloombergtechnoz"
SITE = "https://www.bloombergtechnoz.com"
WIB = timezone(timedelta(hours=7))

NADJWA = f"{SITE}/detail-news/130644/pemerintah-bangun-rusun-untuk-mbr-lokasi-di-ikn"
REDAKSI = f"{SITE}/detail-news/130656/kemenkeu-pastikan-bantuan-subsidi-upah-tak-kena-pajak"
WIRE = f"{SITE}/detail-news/130657/produksi-minyak-serpih-china-akan-segera-lampaui-10-juta-ton"
LONGFORM = f"{SITE}/longform/konsolidasi-bumn-karya-membangun-indonesia-yang-tangguh-efisien-dan-berkelanjutan/"
REFERENSI = f"{SITE}/detail-referensi/276/pt-pma-jadi-kunci-strategi-masuk-investor-asing-ke-indonesia"

PAGES = {
    f"{NADJWA}?page=all": "nadjwa_1.html", f"{NADJWA}/2": "nadjwa_2.html",
    f"{REDAKSI}?page=all": "redaksi_1.html", f"{REDAKSI}/2": "redaksi_2.html",
    f"{WIRE}?page=all": "wire_1.html", f"{WIRE}/2": "wire_2.html",
    f"{LONGFORM}?page=all": "longform.html",
    f"{REFERENSI}?page=all": "referensi.html",
    f"{SITE}/sitemap-news.xml": "news.xml",
    f"{SITE}/sitemap-longform.xml": "longform.xml",
}


class _Loader:
    """A page loader over the saved pages; a URL it does not hold does not load."""

    def get_soup(self, url):
        name = PAGES.get(url)
        if name is None:
            return None
        return BeautifulSoup((FIXTURES / name).read_bytes(), "xml" if name.endswith(".xml") else "html.parser")


def _crawler(monkeypatch):
    crawler = CRAWLER_DICT[NAME]
    monkeypatch.setattr(crawler, "page_loader", _Loader())
    monkeypatch.setattr(crawler, "parallelize", False)
    return crawler


def _soup(name):
    return BeautifulSoup((FIXTURES / name).read_bytes(), "html.parser")


def _index():
    return BeautifulSoup((FIXTURES / "index.xml").read_bytes(), "xml")


def _extract(crawler, branch):
    """The production path: list the branch sitemap, build the DTOs, fetch and extract each page."""
    listed = crawler._scrape(branch_link=f"{SITE}/sitemap-{branch}.xml", branch_name=branch)
    dtos = list(crawler.batch_crawling_sitemap(listed, NAME))
    for i, dto in enumerate(dtos, 1):
        object.__setattr__(dto, "sitemap_id", i)
    details = crawler.batch_crawling_details(dtos, NAME)
    by_id = {d.sitemap_id: d for d in details}
    return {dto.link.split("?")[0]: (dto, by_id.get(dto.sitemap_id)) for dto in dtos}


# -- AC1 ---------------------------------------------------------------------

def test_ac1_listed_keys_are_the_eight_content_children():
    branches = CRAWLER_DICT[NAME]._get_branches(_index())
    assert set(branches) == {"news", "green", "referensi", "z_zone", "longform", "foto", "video", "infografis"}
    assert branches["news"] == f"{SITE}/sitemap-news.xml"
    assert not [k for k in branches if k.lower().startswith("http") or "://" in k]
    assert not {"web", "images", "tag"} & set(branches)


def test_ac1_kept_keys_are_exactly_four(monkeypatch):
    crawler = _crawler(monkeypatch)
    kept = crawler.drop_soft_branches(crawler._get_branches(_index()))
    assert set(kept) == {"news", "green", "referensi", "longform"}


def test_ac1_z_zone_and_infografis_are_denied_for_this_source_only():
    for leaf in ("z_zone", "infografis"):
        assert category_gate(leaf, NAME) == "deny"
        assert category_gate(leaf, "KOMPAS") != "deny"
    for leaf in ("news", "green", "referensi", "longform"):
        assert category_gate(leaf, NAME) != "deny"


def test_ac1_registered_everywhere():
    assert WebsiteName[NAME].value == NAME
    assert URL[NAME].value == f"{SITE}/sitemap.xml"
    assert CRAWLER_DICT[NAME].website_name == NAME and CRAWLER_DICT[NAME].website_url == URL[NAME].value
    assert OUTLET_NAMES[NAME]
    assert validate_website_name(NAME) == NAME
    tree = ast.parse((ROOT / "__main__.py").read_text(encoding="utf-8"))
    healthy = next(ast.literal_eval(node.value) for node in tree.body
                   if isinstance(node, ast.Assign) and node.targets[0].id == "HEALTHY")
    assert NAME in healthy


# -- AC2 ---------------------------------------------------------------------

def _assert_clean_body(paragraphs, lede, byline):
    assert paragraphs and paragraphs[0].startswith(lede), paragraphs[:2]
    body = "\n".join(paragraphs)
    assert "Bloomberg Technoz, Jakarta" not in body
    assert "14 December 2026" not in body
    assert byline not in body
    assert "Baca Juga" not in body


def test_ac2_news_page_with_a_reporter(monkeypatch):
    crawler = _crawler(monkeypatch)
    dto, detail = _extract(crawler, "news")[NADJWA]
    assert detail is not None
    _assert_clean_body(detail.extracted_text, "Pemerintah mulai menyiapkan hunian", "Nadjwa Dwi Yulianita")
    assert crawler._get_reporter_from_text(_soup("nadjwa_1.html")) == ["Nadjwa Dwi Yulianita"]
    assert detail.reporter == ["Nadjwa Dwi Yulianita"]
    assert dto.published_at == datetime(2026, 12, 14, 16, 40, tzinfo=WIB)
    assert dto.published_at.utcoffset() == timedelta(hours=7)


def test_ac2_news_page_signed_redaksi_has_no_reporter(monkeypatch):
    crawler = _crawler(monkeypatch)
    dto, detail = _extract(crawler, "news")[REDAKSI]
    assert detail is not None
    _assert_clean_body(detail.extracted_text, "Kementerian Keuangan (Kemenkeu) memastikan", "Redaksi")
    assert crawler._get_reporter_from_text(_soup("redaksi_1.html")) == []
    assert detail.reporter == []
    assert dto.published_at == datetime(2026, 12, 14, 20, 21, 48, tzinfo=WIB)
    assert dto.published_at.utcoffset() == timedelta(hours=7)


def test_ac2_longform_page(monkeypatch):
    crawler = _crawler(monkeypatch)
    dto, detail = _extract(crawler, "longform")[LONGFORM]
    assert detail is not None and detail.meta_data["extractor"] == "site"
    _assert_clean_body(detail.extracted_text, "Pemerintahan Presiden Prabowo Subianto", "Arie Pratama")
    assert detail.reporter == []
    assert dto.published_at == datetime(2026, 12, 11, 23, 41, 26, tzinfo=WIB)
    assert dto.published_at.utcoffset() == timedelta(hours=7)


# -- guards beyond the ACs: what the live pages do ---------------------------

def test_guard_a_paginated_article_is_stored_whole(monkeypatch):
    """The site cuts an article into pages of a few paragraphs (/2, /3...); `?page=all` is ignored."""
    crawler = _crawler(monkeypatch)
    _, detail = _extract(crawler, "news")[REDAKSI]
    body = "\n".join(detail.extracted_text)
    assert "BSU sudah kita lakukan pencairan untuk 11.912.363 orang" in body   # page 2
    assert "Sebelumnya, nominal Rp900.000 diberikan" in body                   # page 2, last paragraph
    assert "(lav)" not in body


def test_guard_a_page_that_does_not_load_fails_the_fetch(monkeypatch):
    """A body cut at page 1 is not saved: the row stays retryable."""
    crawler = _crawler(monkeypatch)
    monkeypatch.delitem(PAGES, f"{NADJWA}/2")
    dto, detail = _extract(crawler, "news")[NADJWA]
    assert detail is None


def test_guard_wire_copy_has_no_byline_line_and_no_desk_reporter(monkeypatch):
    crawler = _crawler(monkeypatch)
    _, detail = _extract(crawler, "news")[WIRE]
    assert detail.extracted_text[0].startswith("Produksi tahunan minyak serpih China")
    assert "Bloomberg News" not in "\n".join(detail.extracted_text)
    assert detail.reporter == []


def test_guard_referensi_body_nested_in_divs_is_kept(monkeypatch):
    crawler = _crawler(monkeypatch)
    paragraphs = crawler._get_whole_text(_soup("referensi.html"))
    assert paragraphs[0].startswith("Indonesia terus memantapkan posisinya")
    assert any(p.startswith("Capaian tersebut memperlihatkan") for p in paragraphs)
    assert "(tim)" not in paragraphs
