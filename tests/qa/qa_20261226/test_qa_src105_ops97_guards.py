"""QA of SRC-105 (#753) and OPS-97 (#751): conditions no acceptance test held. Offline."""
import json

from bs4 import BeautifulSoup

from newscrawler.core.fast_lane import repair_feed_text
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler

BASE = "https://outlet.example"


def _premium(link, *others):
    """A page node naming `link`, then article nodes at `others` as (path, free)."""
    nodes = [{"@type": "WebPage", "url": BASE + link}]
    nodes += [{"@type": "NewsArticle", "url": BASE + path, "isAccessibleForFree": free} for path, free in others]
    html = "".join('<script type="application/ld+json">%s</script>' % json.dumps(n) for n in nodes)
    return Crawler._declares_premium(BeautifulSoup(html, "html.parser"), BASE + link)


def test_another_query_is_another_article():
    assert _premium("/baca/judul-berita-hari-ini", ("/baca/judul-berita-hari-ini?id=7", False)) is False


def test_a_two_word_slug_elsewhere_is_not_this_article():
    assert _premium("/ekonomi/harga-emas", ("/foto/harga-emas", False)) is False


def test_the_same_path_with_a_page_parameter_is_this_article():
    assert _premium("/ekonomi/harga-emas", ("/ekonomi/harga-emas?page=0", False)) is True


def test_a_text_that_is_xml_already_is_returned_unchanged():
    text = '<?xml version="1.0" encoding="UTF-8"?>\n<!-- kept -->\n<urlset/>'
    assert repair_feed_text(text, text.encode("utf-8")) is text
