"""QA of SRC-85 round 1, follow-ups (non-blocking): body chrome on two inputs no AC names. No network."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

NAME = "BLOOMBERGTECHNOZ"
LEDE = "Vietnam bersiap menghapus bea masuk untuk sejumlah barang industri asal Amerika Serikat."
NEXT = "Kebijakan itu disiapkan pemerintah menjelang perundingan dagang yang berlangsung bulan depan."


def _news_body(byline):
    soup = BeautifulSoup(f'<div class="detail-in"><p>{byline}</p><p>{LEDE}</p></div>', "html.parser")
    return CRAWLER_DICT[NAME]._get_whole_text(soup)


def test_control_a_one_author_wire_byline_is_not_body_text():
    assert _news_body("Sidhartha Shukla-Bloomberg News") == [LEDE]


def test_a_three_author_wire_byline_is_not_body_text():
    # live 2026-12-15: /detail-news/130638/vietnam-bersiap-hapus-bea-masuk-barang-industri-as
    assert _news_body("Francesca Stevens, Nguyen Dieu Tu Uyen dan Nguyen Kieu Giang - Bloomberg News") == [LEDE]


class _Loader:
    def __init__(self, page):
        self.page = page

    def get_soup(self, url):
        return BeautifulSoup(self.page, "html.parser")


def _old_layout_body(monkeypatch):
    """The 2023-2024 longform layout, one page: title box, then div.container paragraphs."""
    page = ('<html><head><title>Menghitung Anggaran</title></head><body><main class="cd-main-content overflow">'
            '<article class="details"><div class="title-box fullwidth"><div class="title-details">'
            '<h1>Menghitung Anggaran Janji Kampanye Capres</h1></div></div>'
            f'<div class="container smaller padding-top-lg"><p><strong>Bloomberg Technoz, Jakarta</strong> - {LEDE}</p>'
            f'<p>{NEXT}</p><p>{NEXT.replace("bulan", "tahun")}</p></div></article></main></body></html>')
    crawler = CRAWLER_DICT[NAME]
    monkeypatch.setattr(crawler, "page_loader", _Loader(page))
    monkeypatch.setattr(crawler, "parallelize", False)
    listed = [{"link": "https://www.bloombergtechnoz.com/longform/menghitung/?page=all", "headline": "Menghitung",
               "timestamp": crawler.default_time, "category": "longform", "sources": NAME}]
    dto = list(crawler.batch_crawling_sitemap(listed, NAME))[0]
    object.__setattr__(dto, "sitemap_id", 1)
    return crawler.batch_crawling_details([dto], NAME)[0].extracted_text


def test_control_the_old_layout_page_has_its_paragraphs(monkeypatch):
    assert NEXT in "\n".join(_old_layout_body(monkeypatch))


def test_an_old_layout_longform_body_starts_with_the_lede(monkeypatch):
    body = _old_layout_body(monkeypatch)
    assert body[0].startswith(LEDE[:40]), body[:2]
