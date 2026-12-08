"""QA 2026-11-21: does today's code already meet SYS-210 (#476) and SYS-211 (#477), as the PM's close
recommendation says? Each test is one AC clause, run against the shipped SYS-151 code. Not a dev test."""
import logging
from datetime import date

from newscrawler.core.newsletter_edition import match_previous
from tests.unit.newsletter_fakes import FakeNewsroom, arc_answer
from tests.unit.test_sys151_acceptance import LATAR, NEW_SENTENCE, _gen


class _T:
    def __init__(self, sitemap_id):
        self.sitemap_id = sitemap_id


# SYS-211 AC1 (refusal clause): already covered by SYS-151's test_ac2_one_repeated_sentence_... ; control here.
def test_sys211_ac1_one_repeated_sentence_is_refused_as_repeat(monkeypatch):
    s = FakeNewsroom(arc=[lambda p: arc_answer(p, latar=LATAR + " " + NEW_SENTENCE)] * 8)
    gen, plan = _gen(monkeypatch, s)
    edition = gen.build_edition(plan, arcs=True)
    assert edition.arcs["refusals"].get("repeat", 0) >= 2


# SYS-211 AC1 (message clause): "the retry message names that sentence".
def test_sys211_ac1_the_retry_message_names_the_repeated_sentence(monkeypatch):
    s = FakeNewsroom(arc=[lambda p: arc_answer(p, latar=LATAR + " " + NEW_SENTENCE)] * 8)
    gen, plan = _gen(monkeypatch, s)
    gen.build_edition(plan, arcs=True)
    retry = s.prompts["arc"][1]
    feedback = retry.split("latar mengulang", 1)[1] if "latar mengulang" in retry else retry
    assert LATAR.rstrip(".") in feedback[:400], feedback[:400]


# SYS-210 AC3 (rule clause): a story that fell back (latar "") is skipped by memory, so it is never shown.
def test_sys210_ac3_a_fallback_story_is_skipped_by_memory():
    past = [{"day": date(2026, 11, 11), "stories": [{"judul": "Gibran", "terkait_ids": [1], "cluster_ids": [1, 2],
                                                     "latar": "", "arc": False}]}]
    assert match_previous([_T(2)], past) is None


# SYS-210 AC3 ("skip it with a named reason"): the log says why memory skipped a matching story.
def test_sys210_ac3_the_skip_has_a_named_reason_in_the_log(monkeypatch, caplog):
    past = [{"day": date(2026, 9, 28), "stories": [{"judul": "Aturan kredit usaha", "terkait_ids": [901],
                                                    "cluster_ids": [901], "alur_ids": [], "latar": "", "arc": False}]}]
    gen, plan = _gen(monkeypatch, FakeNewsroom(), past=past)
    with caplog.at_level(logging.INFO):
        gen.build_edition(plan, arcs=True)
    lines = [r.getMessage() for r in caplog.records if "Story memory for" in r.getMessage()]
    assert lines and all("no match" not in line for line in lines), lines
