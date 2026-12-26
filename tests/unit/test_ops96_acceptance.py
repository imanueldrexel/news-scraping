"""OPS-96 (#746) acceptance tests (frozen at the red commit): premium previews in the health sample. Mocked crawler."""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_crawlers.py"


def _load():
    spec = importlib.util.spec_from_file_location("check_crawlers_ops96", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    saved, sys.argv = sys.argv, ["check_crawlers.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


cc = _load()


def _premium():
    return SimpleNamespace(extracted_text=[], meta_data={"extractor": None, "premium": True})


def _body():
    return SimpleNamespace(extracted_text=["body text here"], meta_data={"extractor": "site"})


def _empty():
    return SimpleNamespace(extracted_text=[], meta_data={"extractor": None})


def _check(details, sample=None):
    n = sample or len(details)
    c = MagicMock()
    c.website_url = "http://example.com/sitemap.xml"
    c.page_loader.get_soup_with_reason.return_value = ("SOUP", None)
    c._get_branches.return_value = {"news": "http://e.com/news.xml"}
    c.extra_index_branches.return_value = {}
    c.PRIMARY_EXTRACTOR = "site"
    c.drop_soft_branches.side_effect = lambda b: b
    c._scrape.return_value = [{"link": "http://e.com/%d" % i} for i in range(n)]
    c.out_of_scope_reason.return_value = None
    c.batch_crawling_sitemap.return_value = [
        SitemapDTO(headline="h", link="http://e.com/%d" % i, sources="INVESTORID") for i in range(n)]
    c.batch_crawling_details.return_value = details
    return cc.check_one("INVESTORID", c, sample_size=n)


# ---------------------------------------------------------------- AC1
@pytest.mark.parametrize("n", [1, 3])
def test_ac1_all_premium_is_ok_and_noted(n):
    r = _check([_premium() for _ in range(n)])
    assert r["status"] == cc.STATUS_OK
    assert "%d premium" % n in r["note"]


# ---------------------------------------------------------------- AC2
def test_ac2_premium_pages_are_not_failed_extractions():
    r = _check([_premium(), _body(), _premium()])
    assert r["status"] == cc.STATUS_OK
    assert (r["detail_ok"], r["detail_total"]) == (1, 1)
    assert "2 premium" in r["note"]


def test_ac2_premium_count_survives_another_finding():
    rescued = SimpleNamespace(extracted_text=["body"], meta_data={"extractor": "trafilatura"})
    r = _check([_premium(), rescued])
    assert r["status"] == cc.STATUS_FALLBACK
    assert "1 premium" in r["note"] and "trafilatura" in r["note"]


# ---------------------------------------------------------------- AC3
def test_ac3_an_empty_non_premium_page_stays_partial():
    r = _check([_premium(), _empty()])
    assert r["status"] == cc.STATUS_PARTIAL
    assert "extraction returned empty" in r["note"]
    assert (r["detail_ok"], r["detail_total"]) == (0, 1)


def test_ac3_a_page_that_could_not_be_fetched_stays_partial():
    r = _check([_premium()], sample=2)
    assert r["status"] == cc.STATUS_PARTIAL
