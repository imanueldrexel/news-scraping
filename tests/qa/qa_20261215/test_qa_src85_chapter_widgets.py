"""QA of SRC-85 round 2, follow-up (non-blocking): a chaptered longform puts a timeline and a
project list in divs inside the chapter. Markup copied from the live
/longform/100-tahun-panas-bumi-indonesia-seabad-energi-bersih-untuk-negeri/page02.php
(2026-12-15). No network."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT

NAME = "BLOOMBERGTECHNOZ"
INTRO = "Berikut adalah jejak langkah singkat PGEO:"
TIMELINE = ("Penelitian awal potensi panas bumi dimulai sejak masa kolonial, tetapi pengembangan secara "
            "terencana baru bergulir pada 1974.")
BULLET = "PLTP Lumut Balai Unit 3 (55 MW),"
AFTER = "PGEO mencatatkan pertumbuhan operasional yang impresif pada tahun lalu."


def _chapter_text():
    soup = BeautifulSoup(
        f'<article class="detail-artikel"><p>{INTRO}</p>'
        f'<div><ul class="row-list row2 list-timeline" data-aos="fade-up"><li><h3>1926-1974</h3>'
        f'<p class="margin-bottom-no">{TIMELINE}</p></li></ul></div>'
        f'<div class="container-col list_bullet overflow" data-aos="fade-up"><div class="col6">'
        f'<ul class="row-list list-bullet list_satu"><li>{BULLET}</li></ul></div></div>'
        f"<p>{AFTER}</p></article>", "html.parser")
    return CRAWLER_DICT[NAME]._get_whole_text(soup)


def test_control_the_chapter_paragraphs_are_kept():
    text = _chapter_text()
    assert INTRO in text and AFTER in text


def test_a_timeline_and_a_list_inside_a_chapter_are_body_text():
    text = "\n".join(_chapter_text())
    assert TIMELINE in text and BULLET in text, text
