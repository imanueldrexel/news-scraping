"""SRC-93 (#661): a timeline and a bullet list wrapped in a div inside a longform chapter are body text.
The fixture is the live page02.php of /longform/100-tahun-panas-bumi-.../ saved 2026-12-25
(scripts and styles stripped). No network."""
from pathlib import Path

from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

PAGE = Path(__file__).resolve().parents[1] / "fixtures" / "src93_bloombergtechnoz" / "panas_bumi_page02.html"


def _text(soup):
    return CRAWLER_DICT["BLOOMBERGTECHNOZ"]._get_whole_text(soup)


def _chapter(inner):
    return _text(BeautifulSoup(f'<article class="detail-artikel">{inner}</article>', "html.parser"))


def test_ac1_timeline_and_bullets_inside_divs_are_returned_in_page_order():
    assert _chapter(
        "<p>Jejak langkah:</p>"
        '<div><ul class="row-list list-timeline"><li><h3>1974</h3><p>Penelitian dimulai.</p></li></ul>'
        "<p>Wilayah kerja bertambah.</p>"
        '<ul class="row-list list-timeline"><li><p class="bullet">Operasi sendiri 727 MW.</p></li></ul></div>'
        '<div class="container-col list_bullet"><div class="col6"><ul class="row-list list-bullet">'
        "<li>PLTP Lumut Balai Unit 3,</li></ul></div></div>"
        "<p>Penutup bab.</p>"
    ) == ["Jejak langkah:", "1974", "Penelitian dimulai.", "Wilayah kerja bertambah.", "Operasi sendiri 727 MW.",
          "PLTP Lumut Balai Unit 3,", "Penutup bab."]


def test_ac2_pull_quotes_related_boxes_and_pager_lists_are_not_returned():
    assert _chapter(
        "<p>Isi bab.</p>"
        '<div class="box-quote"><h3>Kutipan</h3><p>Kalimat kutipan.</p></div>'
        '<div class="box-baca"><ul class="list-bullet"><li>Berita terkait.</li></ul></div>'
        '<div><ul class="pagging"><li>Selanjutnya</li></ul></div>'
        '<div><ul class="list-bullet"><li>Butir.</li></ul>'
        '<div class="box-baca"><p>Baca juga ini.</p></div><ul class="pagging"><li>2</li></ul></div>'
    ) == ["Isi bab.", "Butir."]


def test_the_saved_page_keeps_its_timeline_and_project_list():
    text = _text(BeautifulSoup(PAGE.read_bytes(), "html.parser"))
    body = "\n".join(text)
    for start in ("Penelitian awal potensi panas bumi", "PLTP Kamojang Unit 1", "PGEO mengelola total 15",
                  "Own Operation", "Joint Operation Contract", "PLTP Lumut Balai Unit 3", "PLTP Bukit Daun"):
        assert start in body, start
    order = [body.index(s) for s in ("Berikut adalah jejak langkah", "Penelitian awal potensi",
                                     "PLTP Lumut Balai Unit 3", "PGEO juga terus melakukan inovasi")]
    assert order == sorted(order)
