"""SRC-74 (#572): SUARA lists every hard-news section's sitemap-news.xml, not only
bisnis, and drops the soft ones by name (live index sampled 2026-12-03)."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES, category_gate

WWW = "https://www.suara.com"
HARD = ["news", "bisnis", "tekno", "health", "wawancara", "kotaksuara"]
SOFT = ["bola", "entertainment", "foto", "lifestyle", "opini", "religi", "sport", "video"]
UNDECIDED = ["otomotif", "bri"]
SECTIONS = HARD + SOFT + UNDECIDED
LOCS = [f"{WWW}/{s}/sitemap-{kind}.xml" for s in SECTIONS for kind in ("news", "web", "image")]
INDEX = (
    '<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    + "".join(f"<sitemap><loc>{loc}</loc></sitemap>" for loc in LOCS)
    + "</sitemapindex>"
)
# otomotif: industry coverage (VinFast plant, Kemenperin EV policy, Isuzu sales) -> in;
# bri: BRI's sponsored channel (promos, BRILink stories) -> out.
EXPECTED = {s: f"{WWW}/{s}/sitemap-news.xml" for s in HARD + ["otomotif"]}


def _branches():
    return CRAWLER_DICT["SUARA"]._get_branches(BeautifulSoup(INDEX, "xml"))


def test_ac1_key_set_is_exactly_the_hard_news_news_leaves():
    branches = _branches()
    assert branches == EXPECTED
    assert not [v for v in branches.values() if "-web" in v or "-image" in v]
    assert not [k for k in branches if k.lower().startswith("http") or "://" in k]


def test_ac2_no_widened_key_is_soft_and_exceptions_are_not_category_denied():
    crawler = CRAWLER_DICT["SUARA"]
    branches = _branches()
    assert len(branches) > 1
    assert not [k for k in branches if crawler.is_soft_branch(k)]
    assert not [k for k in branches if k in SOURCE_SOFT_LEAVES.get("SUARA", ())]
    assert crawler.drop_soft_branches(branches) == branches
    assert "bri" in SOURCE_SOFT_LEAVES["SUARA"] and category_gate("bri", "SUARA") == "deny"
    assert not [e for e in crawler.SOFT_BRANCH_EXCEPTIONS if category_gate(e, "SUARA") == "deny"]
