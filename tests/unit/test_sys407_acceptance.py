"""SYS-407 (#817) acceptance tests: one bad optional line or a third bullet must not lose a summary."""
import json
from datetime import date

import pytest

from newscrawler.core import source_check as sc
from newscrawler.core import story_summary as ss

EDITION = date(2026, 12, 11)
ARTS = [{"source": "KONTAN", "headline": "BRI siapkan KUR Perumahan Rp1 triliun",
         "l1_text": "BRI bakal menyalurkan KUR Perumahan kepada 4.265 nasabah pada 23 Desember 2026.", "link": "http://k"},
        {"source": "DETIK", "headline": "BRI siapkan penyaluran KUR Perumahan",
         "l1_text": "BRI menyiapkan KUR Perumahan Rp1 triliun bagi 4.265 nasabah.", "link": "http://d"}]
SOURCES = [ss.guard_text(a) for a in ARTS]

BAD_LINES = {
    "number": "BRI menargetkan 9.999 nasabah.",
    "date": "BRI salurkan KUR pada 23 Desember 2026.",
    "entity": "BRI gandeng Amran/Sugiono untuk penyaluran.",
    "length": " ".join(["kata"] * 21),
}
GOOD_1, GOOD_2, GOOD_3 = "BRI siapkan KUR Perumahan.", "Nasabah mencapai 4.265 orang.", "Nilai KUR Rp1 triliun."


def _answer(**override):
    data = {"judul": "BRI siapkan KUR Perumahan Rp1 triliun",
            "inti": "BRI bakal menyalurkan KUR Perumahan Rp1 triliun.", "poin": [], "mengapa_penting": "",
            "sekilas": "BRI siapkan KUR Perumahan.", "terkait": [0, 1], "tidak_terkait": []}
    data.update(override)
    return json.dumps(data)


class _Script:
    name = "s"

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def summarize(self, prompt):
        self.prompts.append(prompt)
        return self.answers.pop(0)


def _summarize(*answers):
    script, rejections = _Script(*answers), []
    story = ss.summarize_story(script, ARTS, rejections, digest_date=EDITION)
    return story, rejections, script


class TestAC1MoreThanTwoBullets:
    def test_accepted_with_one_call_and_the_rest_counted(self):
        story, rejections, script = _summarize(_answer(poin=[GOOD_1, GOOD_2, GOOD_3, "Empat."]))
        assert (story.poin, story.dropped_poin) == ([GOOD_1, GOOD_2], 2)
        assert rejections == [] and len(script.prompts) == 1

    def test_the_first_two_within_20_words_are_kept_whole(self):
        story = ss.parse(_answer(poin=[BAD_LINES["length"], GOOD_1, GOOD_2]), 2, SOURCES, digest_date=EDITION)
        assert (story.poin, story.dropped_poin) == ([GOOD_1, GOOD_2], 1)

    def test_a_cut_bullet_is_not_checked(self):
        story = ss.parse(_answer(poin=[GOOD_1, GOOD_2, BAD_LINES["number"]]), 2, SOURCES, digest_date=EDITION)
        assert story.poin == [GOOD_1, GOOD_2]

    def test_the_other_checks_run_on_the_same_answer(self):
        answer = _answer(poin=[GOOD_1, GOOD_2, GOOD_3], sekilas="BRI salurkan KUR pada 23 Desember 2026.")
        with pytest.raises(ss.Rejected) as e:
            ss.parse(answer, 2, SOURCES, digest_date=EDITION)
        assert e.value.reason == "date"


class TestAC2RetryDropsOnlyTheBadLine:
    @pytest.mark.parametrize("fault", sorted(BAD_LINES))
    def test_a_bad_bullet_is_dropped_and_the_good_ones_kept_up_to_two(self, fault):
        story, rejections, _ = _summarize("bukan json", _answer(poin=[BAD_LINES[fault], GOOD_1, GOOD_2]))
        assert (story.poin, story.dropped_poin) == ([GOOD_1, GOOD_2], 1)
        assert rejections == ["json"]

    @pytest.mark.parametrize("fault", sorted(BAD_LINES))
    def test_a_bad_mengapa_penting_becomes_empty(self, fault):
        story, _, _ = _summarize("bukan json", _answer(poin=[GOOD_1], mengapa_penting=BAD_LINES[fault]))
        assert (story.poin, story.mengapa_penting) == ([GOOD_1], "")

    @pytest.mark.parametrize("field", ["judul", "inti", "sekilas"])
    @pytest.mark.parametrize("fault", sorted(BAD_LINES))
    def test_the_same_fault_in_a_required_line_is_still_refused(self, field, fault):
        bad = _answer(**{field: BAD_LINES[fault] if fault != "length" else " ".join(["kata"] * 26)})
        story, rejections, _ = _summarize("bukan json", bad)
        assert story is None and rejections == ["json", fault]

    @pytest.mark.parametrize("field", ["poin", "mengapa_penting"])
    @pytest.mark.parametrize("fault", ["number", "date"])
    def test_a_first_answer_with_a_bad_optional_line_is_refused_once(self, field, fault):
        value = [BAD_LINES[fault]] if field == "poin" else BAD_LINES[fault]
        story, rejections, script = _summarize(_answer(**{field: value}), _answer(poin=[GOOD_1]))
        assert story.poin == [GOOD_1] and rejections == [fault] and len(script.prompts) == 2


class TestAC3PromptStatesTheDateRule:
    def test_the_prompt_states_the_edition_date_and_the_rule(self):
        _, _, script = _summarize(_answer())
        prompt = script.prompts[0]
        assert "11 Desember 2026" in prompt
        rule = next(line for line in prompt.splitlines() if "11 Desember 2026" in line)
        assert all(word in rule for word in ("akan", "bakal", "dijadwalkan", "rencana"))

    def test_without_a_date_no_rule_is_written(self):
        assert "Tanggal edisi" not in ss.build_prompt(ARTS)


class TestAC4ScheduleWords:
    @pytest.mark.parametrize("cue", [
        "dibacakan", "disalurkan", "dibuka", "ditutup", "menggelar", "menyelenggarakan", "memberlakukan",
        "diberlakukan", "memperingatkan", "membatalkan", "potensi", "sebelum", "cum dividen", "ex date"])
    def test_a_clause_with_the_cue_passes(self, cue):
        assert sc.unhedged_future_dates(f"Saham BRI {cue} 22 Desember 2026.", EDITION) == []

    @pytest.mark.parametrize("sentence,written", [
        ("BRI salurkan KUR Perumahan pada 23 Desember 2026", "23 Desember 2026"),
        ("Harga emas naik 22 Desember 2026", "22 Desember 2026")])
    def test_a_plain_statement_is_still_returned(self, sentence, written):
        assert sc.unhedged_future_dates(sentence, EDITION) == [written]
