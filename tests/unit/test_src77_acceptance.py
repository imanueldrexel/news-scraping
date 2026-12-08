"""SRC-77 (#575): LIPUTAN6 lists every hard-news section's sitemap-news.xml, not only
bisnis, and drops the soft ones by name (live index sampled 2026-12-04)."""
from bs4 import BeautifulSoup

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import SOURCE_SOFT_LEAVES, category_gate

WWW = "https://www.liputan6.com"
FINANCE = ["bisnis", "saham"]
HARD = ["news", "regional", "global"]
SOFT = ["bola", "lifestyle", "showbiz", "photo", "video", "opini"]
SECTIONS = FINANCE + HARD + SOFT


def _index(sections):
    locs = [f"{WWW}/{s}/sitemap-{kind}.xml" for s in sections for kind in ("news", "archive")]
    return BeautifulSoup(
        '<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<sitemap><loc>{loc}</loc></sitemap>" for loc in locs)
        + "</sitemapindex>",
        "xml",
    )


def _branches(sections=SECTIONS):
    return CRAWLER_DICT["LIPUTAN6"]._get_branches(_index(sections))


def test_ac1_key_set_is_exactly_the_finance_and_hard_news_leaves():
    branches = _branches()
    assert branches == {s: f"{WWW}/{s}/sitemap-news.xml" for s in FINANCE + HARD}
    assert not [v for v in branches.values() if "archive" in v]
    assert not [k for k in branches if k.lower().startswith("http") or "://" in k]


def test_ac2_no_widened_key_is_soft_and_exceptions_are_not_category_denied():
    crawler = CRAWLER_DICT["LIPUTAN6"]
    branches = _branches()
    assert len(branches) > 1
    assert not [k for k in branches if crawler.is_soft_branch(k)]
    assert crawler.drop_soft_branches(branches) == branches
    assert not [e for e in crawler.SOFT_BRANCH_EXCEPTIONS if category_gate(e, "LIPUTAN6") == "deny"]


def test_sampled_live_leaves_islami_and_citizen6_are_denied_and_cek_fakta_kept():
    # 2026-12-04 samples: islami = fiqh/khutbah/dzikir guides, citizen6 = self-help
    # listicles; cek-fakta = hoax debunks of the Kendari riots (hyphenated key).
    branches = _branches(["cek-fakta", "islami", "citizen6", "tekno", "otomotif", "disabilitas"])
    assert set(branches) == {"cek-fakta", "tekno", "otomotif", "disabilitas"}
    for leaf in ("islami", "citizen6"):
        assert leaf in SOURCE_SOFT_LEAVES["LIPUTAN6"]
        assert category_gate(leaf, "LIPUTAN6") == "deny"
