"""SRC-102 (#741): a premium preview is stored as headline and link only."""
import json
from unittest.mock import MagicMock, patch

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.importance_filter import FilterDecision
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.domain.services.crawler_service_impl import CrawlerServiceImpl
from newscrawler.infrastructure.datasource.scrapers.investor_id.investorid_crawler import InvestorIDCrawler

LINK = "https://investor.id/macroeconomy/467094/mengelola-dilema-harga-bbm?page=all"
TITLE = "Mengelola Dilema Harga BBM"
PARAGRAPH = ("JAKARTA, investor.id - Mempertahankan harga bahan bakar minyak bersubsidi hingga akhir "
             "kuartal pertama masih menjadi pilihan yang relatif kecil ongkos ekonomi dan sosialnya.")
MARKER = ["Akses konten premium dari<br/>Investor.ID dengan cara bergabung bersama kami",
          "Frequently Asked Questions (FAQ)",
          "Premium content adalah artikel-artikel pilihan yang diolah dengan pendekatan jurnalisme."]


def _page(paragraphs, ld=None):
    head = f'<meta property="og:title" content="{TITLE}">'
    if ld is not None:
        head += f'<script type="application/ld+json">{json.dumps(ld)}</script>'
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return (f'<html><head>{head}</head><body><div class="col small pt-1"><b>Rangga Prakoso</b></div>'
            f'<div class="body-content">{body}</div></body></html>')


class _Loader:
    def __init__(self, html):
        self.html = html

    def get_soup(self, url):
        return BeautifulSoup(self.html, "html.parser")


def _crawler(html):
    crawler = InvestorIDCrawler()
    crawler.page_loader = _Loader(html)
    crawler._newspaper_fallback = lambda url: None
    return crawler


def _sitemap():
    return SitemapDTO(headline="Mengelola Dilema Harga Bbm", link=LINK, sources="INVESTORID", sitemap_id=7)


def _fetch(html):
    dto, reason = _crawler(html)._fetch_news_details(_sitemap())
    assert reason is None, reason
    return dto


def test_ac1_the_marker_gives_no_body_and_keeps_the_page_title():
    dto = _fetch(_page([PARAGRAPH, PARAGRAPH] + MARKER))
    assert dto.meta_data.get("premium") is True
    assert dto.extracted_text == []
    assert dto.meta_data["title"] == TITLE
    assert dto.meta_data["headline_from_page"] is True


def test_ac1_a_prose_mention_is_not_flagged():
    prose = "Pelanggan dapat membayar untuk akses konten premium di berbagai layanan digital."
    dto = _fetch(_page([PARAGRAPH, prose, PARAGRAPH]))
    assert not dto.meta_data.get("premium")
    assert prose in "\n".join(dto.extracted_text)


@pytest.mark.parametrize("ld", [
    {"@type": "NewsArticle", "isAccessibleForFree": False},
    {"@type": "NewsArticle", "isAccessibleForFree": "False"},
    {"@type": "NewsArticle", "isAccessibleForFree": "false"},
    [{"@type": "BreadcrumbList"}, {"@type": "NewsArticle", "isAccessibleForFree": False}],
    {"@graph": [{"@type": "WebSite"}, {"@type": "NewsArticle", "isAccessibleForFree": False}]},
    {"@type": "NewsArticle", "hasPart": [{"@type": "WebPageElement", "isAccessibleForFree": False}]},
    [{"@type": "WebPage", "isAccessibleForFree": True}, {"@type": "NewsArticle", "isAccessibleForFree": False}],
])
def test_ac2_is_accessible_for_free_false_flags(ld):
    dto = _fetch(_page([PARAGRAPH, PARAGRAPH], ld=ld))
    assert dto.meta_data.get("premium") is True
    assert dto.extracted_text == []


@pytest.mark.parametrize("ld", [
    {"@type": "NewsArticle", "isAccessibleForFree": True},
    {"@type": "NewsArticle", "isAccessibleForFree": "True"},
    {"@graph": [{"@type": "NewsArticle", "isAccessibleForFree": "true"}]},
    {"@type": "NewsArticle", "isAccessibleForFree": True,
     "hasPart": {"@type": "WebPageElement", "isAccessibleForFree": False}},
    {"@type": "NewsArticle"},
])
def test_ac2_true_or_absent_does_not_flag(ld):
    dto = _fetch(_page([PARAGRAPH, PARAGRAPH], ld=ld))
    assert not dto.meta_data.get("premium")
    assert dto.extracted_text


def test_ac3_a_premium_row_costs_no_filter_chunk_or_article():
    with patch("newscrawler.domain.services.crawler_service_impl.SemanticImportanceFilter"):
        svc = CrawlerServiceImpl(data_flow_repo=MagicMock())
    svc.crawler_dict = {"INVESTORID": _crawler(_page([PARAGRAPH] + MARKER))}
    svc.chunker = MagicMock()
    svc.semantic_filter.classify.return_value = FilterDecision(True, "score", True)
    svc.data_flow_repo.load_sitemap_data.return_value = [_sitemap()]

    assert svc.crawl_newsdetails("INVESTORID") == 0

    svc.semantic_filter.classify.assert_not_called()
    svc.chunker.chunk.assert_not_called()
    svc.data_flow_repo.save_chunk_data.assert_not_called()
    svc.data_flow_repo.save_newsdetails_data.assert_not_called()
    svc.data_flow_repo.update_sitemap_headlines.assert_called_once_with({7: TITLE})
    svc.data_flow_repo.mark_sitemaps_premium.assert_called_once_with([7])
    svc.data_flow_repo.increment_fetch_failures.assert_not_called()


def test_ac5_a_normal_article_is_unchanged():
    dto = _fetch(_page([PARAGRAPH, PARAGRAPH + " Kedua."]))
    assert dto.extracted_text == [PARAGRAPH, PARAGRAPH + " Kedua."]
    assert dto.reporter == ["Rangga Prakoso"]
    assert dto.meta_data["extractor"] == "site"
    assert not dto.meta_data.get("premium")
