"""SYS-309 (#664) acceptance tests: future-date modality & slashed-entity merge guards."""
import json
from datetime import date

import pytest

from newscrawler.core import source_check as sc
from newscrawler.core import story_arc as sa
from newscrawler.core import story_summary as ss
from newscrawler.core.llm_json import Rejected


BRI_DIGEST_DATE = date(2026, 12, 11)
BRI_SOURCES = [
    "BRI Siap Salurkan KUR Perumahan Rp1 Triliun\n"
    "BRI bakal menyalurkan KUR Perumahan Rp1 triliun ke 4.265 nasabah yang dijadwalkan 23 Desember 2026.",
    "BRI Siapkan Penyaluran KUR Perumahan\n"
    "BRI menyiapkan penyaluran KUR Perumahan Rp1 triliun bagi 4.265 nasabah, dijadwalkan berlangsung pada 23 Desember 2026.",
]

WAPRES_SOURCES = [
    "Amran Sulaiman Jadi Wapres, Ini Harapan Netizen\n"
    "Sebanyak 715 anggota MPR menyetujui Amran/Sugiono menjadi Wapres pada Jumat (11/12/2026).",
    "Andi Amran Sulaiman Resmi Jadi Wapres\n"
    "MPR menetapkan Andi Amran Sulaiman sebagai Wapres; Sugiono mempersilakan Amran menduduki jabatan itu.",
    "Amran Sulaiman Terpilih Jadi Wapres\n"
    "Sidang MPR pada Jumat (11/12/2026) menyetujui Amran Sulaiman menjadi Wapres.",
    "MPR Tetapkan Amran Jadi Wapres\n"
    "Amran Sulaiman disetujui MPR untuk menjabat Wapres menggantikan posisi sebelumnya.",
    "Amran Sulaiman Jadi Wapres RI\n"
    "Sidang paripurna MPR memutuskan Amran Sulaiman sebagai Wapres baru.",
]


def _summary_json(**override):
    data = {
        "judul": "BRI siapkan KUR Perumahan Rp1 triliun bagi 4.265 nasabah",
        "inti": "BRI bakal menyalurkan KUR Perumahan Rp1 triliun ke 4.265 nasabah pada 23 Desember 2026.",
        "poin": [],
        "mengapa_penting": "",
        "sekilas": "BRI bakal salurkan KUR Perumahan Rp1 triliun pada 23 Desember 2026.",
        "terkait": [0, 1],
        "tidak_terkait": [],
    }
    data.update(override)
    return json.dumps(data)


def _wapres_summary_json(**override):
    data = {
        "judul": "MPR setujui Amran Sulaiman jadi Wapres",
        "inti": "Sebanyak 715 anggota MPR menyetujui Amran menjadi Wapres pada Jumat (11/12/2026).",
        "poin": [],
        "mengapa_penting": "",
        "sekilas": "MPR menyetujui Amran menjadi Wapres.",
        "terkait": [0, 1, 2, 3, 4],
        "tidak_terkait": [],
    }
    data.update(override)
    return json.dumps(data)


def _wapres_arc_json(**override):
    data = {
        "sebab": [],
        "judul": "MPR setujui Amran Sulaiman jadi Wapres",
        "hari_ini": "Sebanyak 715 anggota MPR menyetujui Amran menjadi Wapres pada Jumat (11/12/2026).",
        "latar": "",
        "agenda": "",
        "sekilas": "MPR menyetujui Amran menjadi Wapres.",
        "terkait": [0, 1, 2, 3, 4],
        "tidak_terkait": [],
        "alur": [],
    }
    data.update(override)
    return json.dumps(data)


class TestAC1FutureDateModality:
    def test_unhedged_future_date_in_sekilas_is_rejected(self):
        answer = _summary_json(
            sekilas="BRI salurkan KUR Perumahan Rp1 triliun ke 4.265 nasabah pada 23 Desember 2026."
        )
        with pytest.raises(Rejected) as exc:
            ss.parse(answer, len(BRI_SOURCES), BRI_SOURCES, digest_date=BRI_DIGEST_DATE)
        assert exc.value.reason == "date"
        assert "23 Desember 2026" in exc.value.detail

    def test_hedged_future_date_in_sekilas_passes(self):
        answer = _summary_json(
            sekilas="BRI bakal salurkan KUR Perumahan Rp1 triliun pada 23 Desember 2026."
        )
        story = ss.parse(answer, len(BRI_SOURCES), BRI_SOURCES, digest_date=BRI_DIGEST_DATE)
        assert story.sekilas == "BRI bakal salurkan KUR Perumahan Rp1 triliun pada 23 Desember 2026."

    def test_unhedged_future_dates_helper(self):
        assert sc.unhedged_future_dates(
            "BRI salurkan KUR Perumahan Rp1 triliun ke 4.265 nasabah pada 23 Desember 2026.",
            BRI_DIGEST_DATE,
        ) == ["23 Desember 2026"]
        assert sc.unhedged_future_dates(
            "BRI bakal salurkan KUR Perumahan Rp1 triliun pada 23 Desember 2026.",
            BRI_DIGEST_DATE,
        ) == []


class TestAC2SlashedEntityMerge:
    def test_story_summary_rejects_uncorroborated_entity_slash(self):
        answer = _wapres_summary_json(
            inti="Sebanyak 715 anggota MPR menyetujui Amran/Sugiono menjadi Wapres pada Jumat (11/12/2026)."
        )
        with pytest.raises(Rejected) as exc:
            ss.parse(answer, len(WAPRES_SOURCES), WAPRES_SOURCES, digest_date=BRI_DIGEST_DATE)
        assert exc.value.reason == "entity"
        assert "Amran/Sugiono" in exc.value.detail

    def test_story_arc_rejects_uncorroborated_entity_slash(self):
        answer = _wapres_arc_json(
            hari_ini="Sebanyak 715 anggota MPR menyetujui Amran/Sugiono menjadi Wapres pada Jumat (11/12/2026)."
        )
        with pytest.raises(Rejected) as exc:
            sa.parse(answer, WAPRES_SOURCES, [], BRI_DIGEST_DATE)
        assert exc.value.reason == "entity"
        assert "Amran/Sugiono" in exc.value.detail

    def test_clean_entity_prose_passes_both_parsers(self):
        assert ss.parse(_wapres_summary_json(), len(WAPRES_SOURCES), WAPRES_SOURCES, digest_date=BRI_DIGEST_DATE)
        assert sa.parse(_wapres_arc_json(), WAPRES_SOURCES, [], BRI_DIGEST_DATE)


class TestAC3CorroboratedAndAllowlistedSlashes:
    def test_allowlisted_corroborated_and_date_slashes_return_empty(self):
        sources = [
            "Konflik AS/Israel memanas pada 11/12/2026, anggaran 2026/2027 dibahas.",
            "Serangan AS/Israel memicu reaksi dunia dan aparat TNI/Polri siaga.",
        ]
        assert sc.suspicious_entity_slashes("Personel TNI/Polri dikerahkan menjaga lokasi.", sources[:1]) == []
        assert sc.suspicious_entity_slashes("Konflik AS/Israel menekan pasar global.", sources) == []
        assert sc.suspicious_entity_slashes("Rapat berlangsung pada 11/12/2026 untuk tahun ajaran 2026/2027.", sources) == []
        assert sc.suspicious_entity_slashes(
            "TNI/Polri memantau dampak konflik AS/Israel pada 11/12/2026 hingga periode 2026/2027.",
            sources,
        ) == []
