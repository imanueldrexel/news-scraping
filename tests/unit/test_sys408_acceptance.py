"""SYS-408 (#818) acceptance tests: dates written 18/12/2026 and Rp amounts written in ribu or juta."""
import json
from datetime import date

import pytest

from newscrawler.core import source_check as sc
from newscrawler.core import story_arc as sa
from newscrawler.core.llm_json import Rejected
from newscrawler.web import answer as a

SOURCE_DATE = "Konser digelar pada 18 Desember 2026."


class TestAC1ShortDateWithYear:
    def test_the_stated_date_passes(self):
        assert sc.unsupported_number("(18/12/2026)", SOURCE_DATE) is None

    def test_another_year_is_refused_as_the_whole_date(self):
        assert sc.unsupported_number("(18/12/2026)", "18 Desember 2025") == "18/12/2026"

    def test_another_day_is_refused_as_the_whole_date(self):
        assert sc.unsupported_number("(19/12/2026)", SOURCE_DATE) == "19/12/2026"

    def test_a_source_without_a_year_accepts_it(self):
        assert sc.unsupported_number("(18/12/2026)", "Konser pada 18 Desember.") is None


class TestAC2RupiahScale:
    @pytest.mark.parametrize("text,source", [
        ("Rp140 Ribu", "Tiket Rp140.000."), ("Rp140.000", "Tiket Rp140 Ribu."),
        ("Rp1,5 juta", "Tiket Rp1.500.000."), ("Rp1.500.000", "Tiket Rp1,5 juta.")])
    def test_the_same_amount_matches(self, text, source):
        assert sc.unsupported_number(text, source) is None

    @pytest.mark.parametrize("text,written", [("Rp140 juta", "140"), ("Rp14 ribu", "14"), ("140 ribu orang", "140")])
    def test_another_amount_is_still_refused(self, text, written):
        assert sc.unsupported_number(text, "Tiket Rp140.000.") == written

    def test_a_non_rupiah_amount_is_not_scaled(self):
        assert sc.unsupported_number("Rp140.000", "Sebanyak 140 ribu orang hadir.") == "140.000"

    def test_a_miliar_amount_is_not_read_as_unscaled(self):
        assert sc.unsupported_number("Rp1,5 ribu", "Proyek Rp1.500 miliar.") == "1,5"


class TestAC3DatesInUnchanged:
    def test_dates_in_still_skips_a_date_with_a_year(self):
        assert sc.dates_in("(18/12/2026)") == []


ARTS = [{"source": "KONTAN", "headline": "Konser Natal digelar di Jakarta",
         "l1_text": "Konser Natal digelar di Jakarta pada 11 Desember 2026."}]
TEXTS = [sa.guard_text(x) for x in ARTS]


def _arc(written):
    return json.dumps({"sebab": [], "judul": "Konser Natal digelar di Jakarta",
                       "hari_ini": f"Konser Natal digelar di Jakarta ({written}).", "latar": "", "agenda": "",
                       "sekilas": "Konser Natal digelar di Jakarta.", "terkait": [0], "tidak_terkait": [], "alur": []})


class TestAC4Arc:
    def test_a_stated_date_is_accepted(self):
        arc = sa.parse(_arc("11/12/2026"), TEXTS, [], date(2026, 12, 11))
        assert "11/12/2026" in arc.hari_ini

    def test_an_unstated_date_is_refused(self):
        with pytest.raises(Rejected) as e:
            sa.parse(_arc("12/12/2026"), TEXTS, [], date(2026, 12, 11))
        assert "12/12/2026" in e.value.detail


def _hit():
    return {"source": "KONTAN", "posted_date": date(2026, 12, 10), "title": "Tiket Konser Dijual",
            "text_content": "Tiket dijual Rp140.000 untuk konser 18 Desember 2026.", "l1_text": ""}


class TestAC5TanyaBerita:
    def test_the_rewritten_amount_and_date_pass(self):
        assert a.unverified_number("Tiket Rp140 ribu dijual (18/12/2026)", [_hit()], [1], date(2026, 12, 11)) is None

    def test_another_amount_is_named(self):
        assert a.unverified_number("Tiket Rp150 ribu dijual (18/12/2026)", [_hit()], [1], date(2026, 12, 11)) == "150"
