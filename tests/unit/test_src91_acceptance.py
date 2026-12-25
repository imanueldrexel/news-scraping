"""SRC-91 (#659): a multi-author wire byline is not the first body paragraph. No network."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

LEDE = "Vietnam bersiap menghapus bea masuk untuk sejumlah barang industri asal Amerika Serikat."
# live 2026-12-15: /detail-news/130638/vietnam-bersiap-hapus-bea-masuk-barang-industri-as
BYLINE = "Francesca Stevens, Nguyen Dieu Tu Uyen dan Nguyen Kieu Giang - Bloomberg News"


def _body(*paragraphs):
    html = "".join(f"<p>{p}</p>" for p in paragraphs)
    soup = BeautifulSoup(f'<div class="detail-in">{html}</div>', "html.parser")
    return CRAWLER_DICT["BLOOMBERGTECHNOZ"]._get_whole_text(soup)


def test_ac1_a_three_author_wire_byline_is_not_body_text():
    assert _body(BYLINE, LEDE) == [LEDE]


def test_ac2_a_lede_sentence_ending_in_bloomberg_news_is_kept():
    for lede in ("Pemerintah Vietnam menolak berkomentar, demikian dilaporkan Bloomberg News.",
                 "Pemerintah Vietnam bersiap menghapus bea masuk untuk sejumlah barang industri asal Amerika "
                 "Serikat menjelang perundingan dagang bulan depan, menurut sumber yang dikutip Bloomberg News."):
        assert _body(lede, LEDE) == [lede, LEDE]


def test_guard_a_long_first_paragraph_without_a_byline_dash_is_kept():
    lede = ("Pemerintah Vietnam bersiap menghapus bea masuk untuk sejumlah barang industri asal Amerika "
            "Serikat, menurut sumber yang dikutip Bloomberg News")
    assert _body(lede, LEDE) == [lede, LEDE]
