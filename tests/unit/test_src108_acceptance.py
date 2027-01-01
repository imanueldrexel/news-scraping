"""SRC-108 (#762): an author line and a "Bloomberg, " dateline in separate paragraphs are not body text. No network."""
import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

LEDE = "Presiden Donald Trump mengatakan akan mengenakan tarif baru atas barang impor."
NEXT = "Kebijakan itu berlaku mulai bulan depan."


def _body(*paragraphs):
    html = "".join(f"<p>{p}</p>" for p in paragraphs)
    soup = BeautifulSoup(f'<div class="detail-in">{html}</div>', "html.parser")
    return CRAWLER_DICT["BLOOMBERGTECHNOZ"]._get_whole_text(soup)


def test_ac1_a_single_author_line_and_the_dateline_prefix_are_removed():
    assert _body("Hadriana Lowenkron", f"Bloomberg, {LEDE}", NEXT) == [LEDE, NEXT]


@pytest.mark.parametrize("authors", ["Muyao Shen dan Sidhartha Shukla",
                                     "Yash Roy, Alicia Diaz, dan Jeff Mason"])
def test_ac2_a_multi_author_line_and_the_dateline_prefix_are_removed(authors):
    assert _body(authors, f"Bloomberg, {LEDE}", NEXT) == [LEDE, NEXT]


@pytest.mark.parametrize("first", [LEDE, "Harga emas hari ini"])
@pytest.mark.parametrize("second", [NEXT, "Bloomberg News melaporkan hal tersebut."])
def test_ac3_paragraphs_without_a_bloomberg_dateline_are_unchanged(first, second):
    assert _body(first, second) == [first, second]


def test_ac4_a_short_first_sentence_is_kept():
    first = "Pasar kembali bergejolak."
    assert _body(first, f"Bloomberg, {LEDE}")[0] == first
