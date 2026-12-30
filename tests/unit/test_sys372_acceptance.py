"""SYS-372 (#772): a month-first English date range that the Indonesian source states is not refused.

AC1  "December 18-23, 2026" and "from December 18 to 23" against "18-23 Desember 2026": nothing is flagged.
AC2  "December 17-23" against the same source: a figure is flagged.
"""
import pytest

from newscrawler.core.source_check import unsupported_english_number

SOURCE = "18-23 Desember 2026"


@pytest.mark.parametrize("text", ["December 18-23, 2026", "from December 18 to 23"])
def test_ac1_month_first_range_of_the_source_is_not_flagged(text):
    assert unsupported_english_number(text, SOURCE) is None


@pytest.mark.parametrize("text", ["December 17-23", "December 17-23, 2026", "from December 17 to 23"])
def test_ac2_a_range_starting_on_another_day_is_flagged(text):
    assert unsupported_english_number(text, SOURCE) == "December 17"
