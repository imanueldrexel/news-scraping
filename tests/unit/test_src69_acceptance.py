"""SRC-69 (#567): LIPUTAN6's index lists <section>/sitemap-news.xml (and -archive.xml); the branch pattern only
matched the old <section>/sitemap.xml, so 0 branches parsed."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT


def _index(*links):
    return BeautifulSoup(
        '<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<sitemap><loc>{link}</loc></sitemap>" for link in links)
        + "</sitemapindex>",
        "xml",
    )


def test_ac1_bisnis_news_sitemap_is_the_only_branch():
    soup = _index(
        "https://www.liputan6.com/bisnis/sitemap-news.xml",
        "https://www.liputan6.com/bisnis/sitemap-archive.xml",
        "https://www.liputan6.com/news/sitemap-news.xml",
    )
    # SRC-77 (#575) superseded this AC's bisnis-only set: `news` is a hard-news leaf now.
    assert CRAWLER_DICT["LIPUTAN6"]._get_branches(soup) == {
        "bisnis": "https://www.liputan6.com/bisnis/sitemap-news.xml",
        "news": "https://www.liputan6.com/news/sitemap-news.xml",
    }


def test_ac2_archive_only_index_has_no_branches():
    soup = _index(
        "https://www.liputan6.com/bisnis/sitemap-archive.xml",
        "https://www.liputan6.com/news/sitemap-archive.xml",
    )
    assert CRAWLER_DICT["LIPUTAN6"]._get_branches(soup) == {}
