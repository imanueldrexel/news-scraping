"""SRC-90 (#657): co-authors' initials "(DH/MT)" do not stay on the last sentence. No network."""
import pytest
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT


def _text(last):
    soup = BeautifulSoup(f'<div class="article-page"><p>Alinea pertama.</p><p>{last}</p></div>', "html.parser")
    return CRAWLER_DICT["IDNFINANCIALS"]._get_whole_text(soup)


def test_ac1_co_author_initials_after_the_sentence_are_dropped():
    assert _text("Pasokan chip tetap terhambat. (DH/MT)") == ["Alinea pertama.", "Pasokan chip tetap terhambat."]


def test_ac1_a_paragraph_of_initials_only_is_dropped():
    assert _text("(DH/MT)") == ["Alinea pertama."]


@pytest.mark.parametrize("line", [
    "Suku bunga ditahan oleh Bank Indonesia (BI).",
    "Transaksi terbesar ada di saham telekomunikasi (TLKM/EXCL).",
])
def test_ac2_a_closing_abbreviation_inside_the_sentence_is_kept(line):
    assert _text(line) == ["Alinea pertama.", line]
