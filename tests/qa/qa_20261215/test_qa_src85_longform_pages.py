"""QA of SRC-85 round 1: the older longform layout is cut into `?page=N` pages.

Markup copied from the live /longform/menghitung-anggaran-janji-kampanye-capres-bisa-dibiayai-apbn/
(2026-12-15): <main class="cd-main-content"> <article class="details"> <div class="container"> <p>,
then <ul class="pagging centerpos"> with absolute ?page=N links. No network."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

NAME = "BLOOMBERGTECHNOZ"
SITE = "https://www.bloombergtechnoz.com"
ARTICLE = f"{SITE}/longform/menghitung-anggaran-janji-kampanye-capres/"

PAGE_ONE = [
    "Tahun ini, Indonesia akan memilih presiden dan wakil presiden baru yang memimpin lima tahun ke depan.",
    "Komisi Pemilihan Umum menetapkan tiga pasangan calon yang bersaing memperebutkan suara para pemilih.",
    "Dalam berbagai kesempatan, ketiga pasangan itu mengumbar janji program yang menelan anggaran besar.",
    "Belanja negara dalam anggaran pendapatan dan belanja negara memang terus meningkat setiap tahunnya.",
]
PAGE_TWO = [
    "Program makan siang gratis diperkirakan membutuhkan ratusan triliun rupiah pada tahun pertamanya.",
    "Pembangunan jaringan internet gratis di sekolah juga diperhitungkan sebagai tambahan belanja modal.",
]


def _page(paragraphs, pager):
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    links = "".join(f'<li><a href="{ARTICLE}{q}">{n}</a></li>' for n, q in pager)
    nav = f'<ul class="pagging centerpos">{links}</ul>' if pager else ""
    return (f'<html><head><title>Menghitung Anggaran</title></head><body><main class="cd-main-content overflow">'
            f'<article class="details"><div class="container smaller padding-top-lg">{body}</div></article>'
            f"{nav}</main></body></html>")


SITEMAP = (f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
           f"<url><loc>{ARTICLE}</loc><news:news><news:publication_date>2024-01-10T23:30:00+07:00"
           f"</news:publication_date><news:title>Menghitung Anggaran Janji Kampanye Capres</news:title>"
           f"</news:news></url></urlset>")


class _Loader:
    def __init__(self, pages):
        self.pages = pages

    def get_soup(self, url):
        doc = self.pages.get(url)
        if doc is None:
            return None
        return BeautifulSoup(doc, "xml" if url.endswith(".xml") else "html.parser")


def _extract(monkeypatch, pages):
    """The production path: list the branch, build the DTO, fetch and extract. Returns the body or None."""
    crawler = CRAWLER_DICT[NAME]
    sitemap = f"{SITE}/sitemap-longform.xml"
    monkeypatch.setattr(crawler, "page_loader", _Loader({sitemap: SITEMAP, **pages}))
    monkeypatch.setattr(crawler, "parallelize", False)
    dto = list(crawler.batch_crawling_sitemap(crawler._scrape(sitemap, "longform"), NAME))[0]
    object.__setattr__(dto, "sitemap_id", 1)
    details = crawler.batch_crawling_details([dto], NAME)
    return "\n".join(details[0].extracted_text) if details else None


def test_control_the_same_article_on_one_page_is_stored_whole(monkeypatch):
    body = _extract(monkeypatch, {f"{ARTICLE}?page=all": _page(PAGE_ONE + PAGE_TWO, [])})
    assert body is not None
    for paragraph in PAGE_ONE + PAGE_TWO:
        assert paragraph in body


def test_an_old_layout_longform_is_not_stored_cut_at_page_one(monkeypatch):
    pager = [(1, ""), (2, "?page=2")]
    body = _extract(monkeypatch, {f"{ARTICLE}?page=all": _page(PAGE_ONE, pager),
                                  f"{ARTICLE}?page=2": _page(PAGE_TWO, pager)})
    # either every page is in the body, or nothing is stored and the row stays retryable
    assert body is None or all(p in body for p in PAGE_TWO), body
