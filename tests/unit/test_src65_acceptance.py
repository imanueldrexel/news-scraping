"""SRC-65 (#501): DETIK's `ramadan` branch is food.detik.com/ramadan (recipes,
kuliner), so it is denied for DETIK alone; SRC-42's SINDONEWS `kalam` and JPNN
`ramadan` stay with the probe."""
import pytest

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.core.importance_filter import category_gate


def test_ac1_detik_ramadan_is_denied_and_dropped():
    assert category_gate("ramadan", "DETIK") == "deny"
    branches = {"ramadan": "https://food.detik.com/ramadan/sitemap_news.xml",
                "finance": "https://finance.detik.com/sitemap_news.xml"}
    assert CRAWLER_DICT["DETIK"].drop_soft_branches(branches) == {
        "finance": "https://finance.detik.com/sitemap_news.xml"}


@pytest.mark.parametrize("category, source", [("kalam", "SINDONEWS"), ("ramadan", "JPNN")])
def test_ac2_src42_names_stay_with_the_probe(category, source):
    assert category_gate(category, source) != "deny"
