"""SYS-232 (#505): a ticker alias that is also a common word or brand (meta, bank, mega)
must only resolve when written as the uppercase ticker, not in ordinary/title case."""
import pytest

from newscrawler.core.entity_resolution import resolve

ANCHORS = {
    "meta": "META",
    "meta jk": "META",
    "bank": "BANK",
    "mega": "MEGA",
    "nusantara infrastructure": "META",
}


@pytest.mark.parametrize("name", ["Meta", "Bank", "Mega", "meta", "Bank Cabang Jakarta"])
def test_ac1_common_word_or_brand_matching_ticker_alias_returns_no_ticker(name):
    result = resolve(name, None, ANCHORS)
    assert result.ticker is None
    assert result.tier == 3


@pytest.mark.parametrize("name,expected", [
    ("META", "META"),
    ("META.JK", "META"),
    ("PT Nusantara Infrastructure Tbk", "META"),
    ("PT Nusantara Infrastructure Tbk (META)", "META"),
])
def test_ac2_uppercase_ticker_and_legal_alias_resolve_to_ticker(name, expected):
    result = resolve(name, None, ANCHORS)
    assert result.ticker == expected
    assert result.tier == 1
