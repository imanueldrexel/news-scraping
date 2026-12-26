"""QA round 2, lane A (SRC-100, SRC-103): guards for behaviour no other test pins. No network."""
import json

from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

PAGE = "https://www.site.test/news/1/judul"


def _chapter(inner):
    soup = BeautifulSoup(f'<article class="detail-artikel">{inner}</article>', "html.parser")
    return CRAWLER_DICT["BLOOMBERGTECHNOZ"]._get_whole_text(soup)


def test_a_timeline_entry_without_a_description_gives_its_year_once():
    assert _chapter('<div><ul class="list-timeline"><li><h3>2001</h3></li></ul></div>') == ["2001"]


def test_an_h3_inside_a_timeline_entry_box_is_not_a_year():
    assert _chapter('<div><ul class="list-timeline"><li><div class="box"><h3>Judul</h3><p>Isi.</p></div></li></ul>'
                    "</div>") == ["Isi."]


def _premium(nodes, link=PAGE, canonical=None):
    head = "" if canonical is None else f'<link rel="canonical" href="{canonical}">'
    html = f'{head}<script type="application/ld+json">{json.dumps(nodes)}</script>'
    return Crawler._declares_premium(BeautifulSoup(html, "html.parser"), link)


def test_a_locked_article_with_an_unparseable_address_is_read_as_this_page():
    assert _premium([{"@type": "WebPage", "url": PAGE},
                     {"@type": "NewsArticle", "url": "http://[x", "isAccessibleForFree": False}])


def test_an_empty_canonical_does_not_make_a_home_page_address_this_page():
    assert not _premium([{"@type": "NewsArticle", "url": PAGE},
                         {"@type": "NewsArticle", "url": "https://other.test", "isAccessibleForFree": False}],
                        canonical="")
