"""OPS-52 (#493): a source is STALE only when every finance-matching branch is, not when the first one is
(OKEZONE's dormant `economy/inspirasibisnis` made it STALE every day)."""
import importlib.util
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO

_SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       "scripts", "check_crawlers.py")


def _load():
    spec = importlib.util.spec_from_file_location("check_crawlers", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = ["check_crawlers.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


cc = _load()
NOW = datetime.now(timezone.utc)
OLD = NOW - timedelta(days=cc.HEALTH_STALE_LISTING_DAYS + 3)


def _crawler(newest_by_branch):
    """A crawler listing `news` (soft-free, not finance) plus the given finance branches, each listing two
    entries whose newest is the given timestamp."""
    c = MagicMock()
    c.website_url = "http://example.com/sitemap.xml"
    c.page_loader.get_soup_with_reason.return_value = ("SOUP", None)
    branches = {"news": "http://e.com/news.xml"}
    branches.update({name: "http://e.com/%s.xml" % name for name in newest_by_branch})
    c._get_branches.return_value = branches
    c.extra_index_branches.return_value = {}
    c.PRIMARY_EXTRACTOR = "site"
    c.drop_soft_branches.side_effect = lambda b: dict(b)
    c.out_of_scope_reason.return_value = None

    def scrape(branch_link=None, branch_name=None):
        newest = newest_by_branch.get(branch_name, NOW)
        return [{"link": "http://e.com/%s/%d" % (branch_name, k), "timestamp": newest - timedelta(days=k)}
                for k in range(2)]
    c._scrape.side_effect = scrape
    c.batch_crawling_sitemap.return_value = [SitemapDTO(headline="h", link="http://e.com/a", sources="OKEZONE")]
    c.batch_crawling_details.return_value = [SimpleNamespace(extracted_text=["body text here"],
                                                             meta_data={"extractor": "site"})]
    return c


def test_ac1_a_fresh_second_finance_branch_keeps_the_source_out_of_stale():
    c = _crawler({"economy/inspirasibisnis": OLD, "economy/bisnis": NOW})
    r = cc.check_one("OKEZONE", c, sample_size=2)
    assert r["status"] != cc.STATUS_STALE, r


def test_ac2_every_finance_branch_old_is_stale():
    c = _crawler({"economy/inspirasibisnis": OLD, "economy/bisnis": OLD})
    r = cc.check_one("OKEZONE", c, sample_size=2)
    assert r["status"] == cc.STATUS_STALE, r
