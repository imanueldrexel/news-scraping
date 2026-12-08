"""SRC-42 (#145): SINDONEWS `kalam` and JPNN `ramadan` carry haji operations and
mudik logistics, so the names come off the global deny lists; `ramadan` stays
denied per source where it is soft (MEDIAINDONESIA, INEWS), and `religi` stays
denied everywhere."""
import pytest

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate
from newscrawler.infrastructure.datasource.scrapers.crawler import Crawler


@pytest.mark.parametrize("key", ["kalam", "ramadan"])
def test_ac1_kalam_and_ramadan_are_not_soft_branches(key):
    assert Crawler.is_soft_branch(key) is False


@pytest.mark.parametrize("category, source", [("kalam", "SINDONEWS"), ("ramadan", "JPNN")])
def test_ac1_kalam_and_ramadan_are_not_category_denied(category, source):
    assert category_gate(category, source) != "deny"


@pytest.mark.parametrize("source", ["MEDIAINDONESIA", "INEWS"])
def test_ac2_ramadan_stays_denied_where_it_is_soft(source):
    assert category_gate("ramadan", source) == "deny"
    assert CRAWLER_DICT[source].is_soft_branch("ramadan") is True


@pytest.mark.parametrize("source", sorted(CRAWLER_DICT))
def test_ac2_religi_is_denied_for_every_source(source):
    assert category_gate("religi", source) == "deny"
