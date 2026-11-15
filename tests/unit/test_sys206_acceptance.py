"""SYS-206 (#464): a hedged completion in a source ('diperkirakan selesai pada <time>') backs no stated prose end."""
import newscrawler.core.source_check as sc


def test_ac1_hedged_source_completion_does_not_back_stated_prose_end():
    source = "Proyek itu diperkirakan selesai pada Desember 2026."
    assert sc.unbacked_end_times("Proyek itu diselesaikan pada Desember 2026.", source) == [
        "diselesaikan pada Desember 2026"]


def test_ac1_unhedged_source_completion_still_backs():
    source = "Proyek itu rampung pada Desember 2026."
    assert sc.unbacked_end_times("Proyek itu diselesaikan pada Desember 2026.", source) == []


def test_ac1_hedged_prose_is_backed_by_hedged_source():
    source = "Proyek itu diperkirakan selesai pada Desember 2026."
    assert sc.unbacked_end_times("Proyek itu diperkirakan selesai pada Desember 2026.", source) == []


def test_ac2_mutant_without_hedge_check_is_killed(monkeypatch):
    """With the hedge check removed the false fact passes; the AC1 assertion must then fail."""
    monkeypatch.setattr(sc, "_hedged", lambda before: False, raising=False)
    source = "Proyek itu diperkirakan selesai pada Desember 2026."
    assert sc.unbacked_end_times("Proyek itu diselesaikan pada Desember 2026.", source) == []
