"""SRC-100 (#736): a longform timeline keeps its years. No network."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT


def _chapter(inner):
    soup = BeautifulSoup(f'<article class="detail-artikel">{inner}</article>', "html.parser")
    return CRAWLER_DICT["BLOOMBERGTECHNOZ"]._get_whole_text(soup)


def test_ac1_a_timeline_year_comes_before_its_description():
    text = _chapter('<div><ul class="row-list list-timeline">'
                    "<li><h3>1982-1983</h3><p>PLTP Kamojang Unit 1 resmi beroperasi.</p></li>"
                    "<li><h3>2006</h3><p>Anak perusahaan dibentuk.</p></li></ul></div>")
    assert text == ["1982-1983", "PLTP Kamojang Unit 1 resmi beroperasi.", "2006", "Anak perusahaan dibentuk."]


def test_ac2_a_section_heading_in_a_chapter_is_not_returned():
    assert _chapter("<h2>Sejarah Panjang</h2><p>Isi bab.</p>"
                    '<div><h2>Judul Lain</h2><ul class="list-bullet"><li>Butir.</li></ul></div>') == ["Isi bab.", "Butir."]


def test_ac2_an_h3_outside_a_timeline_is_not_returned():
    assert _chapter("<h3>Subjudul</h3><p>Isi bab.</p>"
                    '<div><h3>Judul Kotak</h3><ul class="list-bullet"><li><h3>Judul Butir</h3><p>Butir.</p></li></ul>'
                    '<ul class="list-timeline"><li><h3>2006</h3><p>Dibentuk.</p></li></ul></div>') == [
        "Isi bab.", "Butir.", "2006", "Dibentuk."]
