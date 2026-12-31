"""SYS-395 (#803): a month-first list of two days that the Indonesian source states is not refused.

AC1  "on December 18 and 23, 2026" against "Dibuka 18 dan 23 Desember 2026": nothing is flagged.
AC2  "December 17 and 23" against the same source: "December 17" is flagged.

Frozen at the Red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from newscrawler.core.source_check import unsupported_english_number

SOURCE = "Dibuka 18 dan 23 Desember 2026"


def test_ac1_a_month_first_day_list_of_the_source_is_not_flagged():
    assert unsupported_english_number("on December 18 and 23, 2026", SOURCE) is None


def test_ac2_a_list_starting_on_another_day_is_flagged():
    assert unsupported_english_number("December 17 and 23", SOURCE) == "December 17"
