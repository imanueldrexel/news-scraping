"""SRC-73 (#571): IDNTIMES lists every hard-news leaf -- business, news, health, the regional
desks -- not only business, and drops the soft ones by name."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate

WWW = "https://www.idntimes.com"
REGIONAL_NEWS = "https://jatim.idntimes.com/jatim/news/sitemap-news.xml"
HARD = ["business", "news", "health"]
SOFT = ["food", "hype", "korea", "fiction", "sport", "travel"]
LOCS = (
    [f"{WWW}/{s}/sitemap-news.xml" for s in HARD + SOFT]
    + [f"{WWW}/{s}/sitemap-web.xml" for s in HARD + SOFT]
    + [f"{WWW}/{s}/sitemap-image.xml" for s in HARD + SOFT]
    + [REGIONAL_NEWS, "https://jatim.idntimes.com/jatim/news/sitemap-web.xml",
       "https://jatim.idntimes.com/jatim/news/sitemap-image.xml"]
)
INDEX = (
    '<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    + "".join(f"<sitemap><loc>{loc}</loc></sitemap>" for loc in LOCS)
    + "</sitemapindex>"
)
EXPECTED = {
    "business": f"{WWW}/business/sitemap-news.xml",
    "news": f"{WWW}/news/sitemap-news.xml",
    "health": f"{WWW}/health/sitemap-news.xml",
    "jatim/news": REGIONAL_NEWS,
}


def _branches():
    return CRAWLER_DICT["IDNTIMES"]._get_branches(BeautifulSoup(INDEX, "xml"))


def test_ac1_finance_hard_news_and_regional_leaves_are_the_key_set():
    branches = _branches()
    assert branches == EXPECTED
    assert not [k for k in branches if k.lower().startswith("http") or "://" in k]


def test_ac2_no_widened_key_is_soft_and_the_drop_keeps_them_all():
    crawler = CRAWLER_DICT["IDNTIMES"]
    branches = _branches()
    assert set(branches) == set(EXPECTED)
    assert not [k for k in branches if crawler.is_soft_branch(k)]
    assert crawler.drop_soft_branches(branches) == branches
    assert not [e for e in crawler.SOFT_BRANCH_EXCEPTIONS if category_gate(e, "IDNTIMES") == "deny"]
