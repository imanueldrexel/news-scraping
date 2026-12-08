"""SYS-210 (#476): story memory skips a past story whose arc fell back (latar ""), and the log line says
so instead of `no match`, which QA's arc watch reads as "no past story overlaps"."""
import logging
from datetime import date

from newscrawler.core.newsletter_edition import match_previous
from tests.unit.newsletter_fakes import FakeNewsroom
from tests.unit.test_sys151_acceptance import LATAR, _gen

FELL_BACK = [{"day": date(2026, 9, 28), "stories": [{"judul": "Aturan kredit usaha", "terkait_ids": [901],
                                                     "cluster_ids": [901], "alur_ids": [], "latar": "",
                                                     "arc": False}]}]


class _T:
    def __init__(self, sitemap_id):
        self.sitemap_id = sitemap_id


def _memory_lines(monkeypatch, caplog, past):
    gen, plan = _gen(monkeypatch, FakeNewsroom(), past=past)
    with caplog.at_level(logging.INFO):
        gen.build_edition(plan, arcs=True)
    lines = [r.getMessage() for r in caplog.records if "Story memory for" in r.getMessage()]
    assert lines
    return lines


def test_ac1_a_fallen_back_story_is_not_matched():
    past = [{"day": date(2026, 11, 11), "stories": [{"judul": "Gibran", "terkait_ids": [1], "cluster_ids": [1, 2],
                                                     "latar": "", "arc": False}]}]
    assert match_previous([_T(2)], past) is None


def test_ac2_the_log_names_the_fallback_and_its_edition(monkeypatch, caplog):
    for line in _memory_lines(monkeypatch, caplog, FELL_BACK):
        assert "fell back" in line and "2026-09-28" in line, line
        assert "no match" not in line, line


def test_ac3_no_overlap_still_logs_no_match(monkeypatch, caplog):
    other = [{"day": date(2026, 9, 28), "stories": [{"judul": "x", "terkait_ids": [555], "cluster_ids": [555],
                                                     "alur_ids": [], "latar": LATAR}]}]
    assert all("no match" in line for line in _memory_lines(monkeypatch, caplog, other))


def test_ac3_an_overlapping_story_with_a_latar_logs_its_edition(monkeypatch, caplog):
    matched = [{"day": date(2026, 9, 28), "stories": [{"judul": "Aturan kredit usaha", "terkait_ids": [901],
                                                       "cluster_ids": [901], "alur_ids": [], "latar": LATAR}]}]
    assert all("edition of 2026-09-28" in line for line in _memory_lines(monkeypatch, caplog, matched))
