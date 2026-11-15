"""SYS-201 (#455): a source that denies an end ('belum diselesaikan / tidak selesai pada <time>') backs no prose end."""
import pytest

import newscrawler.core.source_check as sc

PROSE = "Kasus itu diselesaikan pada Oktober 2026."


@pytest.mark.parametrize("source", ["Kasus itu belum diselesaikan pada Oktober 2026.",
                                    "Kasus itu tidak selesai pada Oktober 2026.",
                                    "Kasus itu gagal rampung pada Oktober 2026."])
def test_ac1_a_negated_source_end_is_refused(source):
    assert sc.unbacked_end_times(PROSE, source) == ["diselesaikan pada Oktober 2026"]


@pytest.mark.parametrize("source", ["Kasus itu diselesaikan pada Oktober 2026.",
                                    "Kasus itu selesai pada Oktober 2026.",
                                    "Kasus itu ditargetkan selesai pada Oktober 2026."])
def test_ac1_an_affirmed_source_end_still_backs(source):
    assert sc.unbacked_end_times(PROSE, source) == []
