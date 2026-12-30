"""SRC-107 (#760): a premium preview whose subscription block is not in the extracted text. No network."""
import pytest
from bs4 import BeautifulSoup

from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.infrastructure.datasource.scrapers.investor_id.investorid_crawler import InvestorIDCrawler

LINK = "https://investor.id/market/467128/ptba-menambang-nilai-tambah?page=all"
TITLE = "PTBA Menambang Nilai Tambah"
BODY = [
    "JAKARTA, investor.id - PT Bukit Asam Tbk menyiapkan proyek hilirisasi batu bara untuk menambah "
    "pendapatan di luar penjualan komoditas mentah dalam beberapa tahun mendatang.",
    "Manajemen perseroan menyebut studi kelayakan proyek tersebut masih berjalan bersama mitra dan "
    "ditargetkan selesai sebelum akhir tahun depan sesuai rencana kerja perusahaan.",
]
# The block as served on the live preview pages (2026-12-30): a heading with a <br> inside the phrase.
BLOCK = """<div class="row">
  <div class="col-12 col-md-6 text-end"><img src="/img/premium/paket1.webp" alt="Premium Content Blocker"></div>
  <div class="col-12 col-md-6">
    <h3 class="h5" style="line-height:unset">
      Akses konten premium dari <br>
      Investor.ID dengan cara bergabung bersama kami
    </h3>
    <button type="button">Masuk</button><button type="button">Daftar</button>
  </div>
</div>"""


def _page(extra="", container="col-10"):
    paragraphs = "".join(f"<p>{p}</p>" for p in BODY)
    return (f'<html><head><meta property="og:title" content="{TITLE}"></head><body>'
            f'<a href="https://investor.id/premium"><img alt="Logo Premium Content" src="/l.webp"></a>'
            f'<div class="{container}">{paragraphs}</div>{extra}</body></html>')


class _Loader:
    def __init__(self, html):
        self.html = html

    def get_soup(self, url):
        return BeautifulSoup(self.html, "html.parser")


def _fetch(html, fallback=None):
    crawler = InvestorIDCrawler()
    crawler.page_loader = _Loader(html)
    crawler._newspaper_fallback = lambda url: None
    if fallback is not None:
        crawler._trafilatura_fallback = lambda soup: list(fallback)
    dto, reason = crawler._fetch_news_details(
        SitemapDTO(headline="Ptba Menambang Nilai Tambah", link=LINK, sources="INVESTORID", sitemap_id=7))
    assert reason is None, reason
    return dto


def test_ac1_a_block_left_out_of_the_fallback_text_flags_the_page():
    dto = _fetch(_page(BLOCK), fallback=BODY)
    assert dto.meta_data.get("premium") is True
    assert dto.extracted_text == []
    assert dto.meta_data["extractor"] is None
    assert dto.meta_data["title"] == TITLE


def test_ac2_a_site_extracted_article_is_unchanged():
    dto = _fetch(_page(container="body-content"))
    assert not dto.meta_data.get("premium")
    assert dto.extracted_text == BODY
    assert dto.meta_data["extractor"] == "site"


def test_ac2_a_fallback_extracted_article_is_unchanged():
    dto = _fetch(_page(), fallback=BODY)
    assert not dto.meta_data.get("premium")
    assert dto.extracted_text == BODY
    assert dto.meta_data["extractor"] == "trafilatura"


@pytest.mark.parametrize("extra", [
    "<h3>Akses konten premium dari Investor.ID kini lebih murah</h3>",
    "<h4>Frequently Asked Questions (FAQ)</h4><p>Premium content adalah artikel pilihan.</p>",
    "<!-- Akses konten premium dari Investor.ID dengan cara bergabung -->",
    '<script>var t = "Akses konten premium dari Investor.ID dengan cara bergabung";</script>',
])
def test_ac2_a_page_without_the_subscription_block_is_not_flagged(extra):
    dto = _fetch(_page(extra, container="body-content"))
    assert not dto.meta_data.get("premium")
    assert dto.extracted_text == BODY
    assert dto.meta_data["extractor"] == "site"
