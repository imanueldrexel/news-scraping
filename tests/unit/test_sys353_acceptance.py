"""SYS-353 (#727, ADR-056 amendment) frozen unit acceptance tests: title stripping and nickname bridging in the
/jaringan alias map (AC1-AC3) and the `--compare` report of scripts/build_entity_canon.py. No DB, no network.
AC4 and AC5 are the live runs. Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import importlib.util
import random
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from newscrawler.core import entity_canon as ec

REPO = Path(__file__).resolve().parents[2]
BUILDER_PATH = REPO / "scripts" / "build_general_network.py"
CANON_SCRIPT = REPO / "scripts" / "build_entity_canon.py"


def E(i, name, typ="PERSON", m=0, ticker=None):
    return ec.Entity(i, name, typ, m, ticker)


def _build(entities, aliases=(), ksei=None, **kw):
    return ec.build_canon(list(entities), list(aliases), ksei, **kw)


def _same(got, *ids):
    canon = {got.get(i, i) for i in ids}
    assert len(canon) == 1, {i: got.get(i, i) for i in ids}


def _apart(got, *ids):
    canon = [got.get(i, i) for i in ids]
    assert len(set(canon)) == len(canon), dict(zip(ids, canon))


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------------------------------- AC1
class TestAC1Titles:
    def test_the_named_sets_each_have_one_canonical_id(self):
        ents = [E(100, "Low Tuck Kwong", m=50), E(101, "Dato' Low Tuck Kwong", m=10),
                E(102, "Dato' Dr Low Tuck Kwong", m=5),
                E(110, "Shamsul Azri Abu Bakar", m=20), E(111, "Tan Sri Shamsul Azri Abu Bakar", m=8)]
        got = _build(ents)
        _same(got, 100, 101, 102)
        _same(got, 110, 111)
        assert got[101] == got[102] == 100 and got[111] == 110       # the most mentioned member is canonical
        _apart(got, 100, 110)

    def test_bare_tan_and_sri_are_names_so_the_listed_pairs_stay_apart(self):
        ents = [E(120, "Tan Liok Ton", m=5), E(121, "Liok Ton", m=9),
                E(130, "Sri Mulyani Indrawati", m=5), E(131, "Mulyani Indrawati", m=9)]
        got = _build(ents)
        _apart(got, 120, 121)
        _apart(got, 130, 131)

    @pytest.mark.parametrize("title", [
        "Dato", "Datuk", "Datin", "Tun", "TGH", "Gus", "Kiai", "Kyai", "Nyai", "Sheikh", "Syekh", "Syeikh", "Pdt",
        "drg", "drh", "Tan Sri", "Dato Sri", "Dato Seri", "Datuk Sri", "Datuk Seri", "K H", "K.H.", "Dato' Sri",
        "Tan Sri Dato' Sri Dr", "Datuk Haji", "Gus Dr"])
    def test_every_listed_leading_title_is_stripped(self, title):
        got = _build([E(1, "Bambang Wijaya Kusuma", m=5), E(2, "%s Bambang Wijaya Kusuma" % title, m=2)])
        _same(got, 1, 2)
        assert got[2] == 1

    @pytest.mark.parametrize("name", [
        "Habib Bambang Wijaya Kusuma", "Tan Bambang Wijaya Kusuma", "Sri Bambang Wijaya Kusuma",
        "Bambang Dato Wijaya Kusuma", "Bambang Wijaya Kusuma Datuk"])
    def test_bare_habib_tan_sri_and_a_title_in_the_middle_or_end_stay_part_of_the_name(self, name):
        _apart(_build([E(1, "Bambang Wijaya Kusuma", m=5), E(2, name, m=2)]), 1, 2)

    def test_the_current_guards_still_apply_to_a_title_stripped_name(self):
        # two-word result, digits, rank or office first word after the title, and a KSEI homonym
        _apart(_build([E(1, "Budi Santoso", m=5), E(2, "Dato Budi Santoso", m=9)]), 1, 2)
        _apart(_build([E(1, "Ahmad Fauzi 007", m=5), E(2, "Datuk Ahmad Fauzi 007", m=9)]), 1, 2)
        _apart(_build([E(1, "Jenderal Ahmad Budi Santoso", m=5), E(2, "Dato Jenderal Ahmad Budi Santoso", m=9)]), 1, 2)
        ents = [E(1, "Low Tuck Kwong", m=5), E(2, "Dato' Low Tuck Kwong", m=9)]
        _same(_build(ents), 1, 2)
        _apart(_build(ents, homonyms=frozenset({"low tuck kwong"})), 1, 2)

    def test_both_sides_holding_ksei_rows_of_one_issuer_are_never_merged_across_a_title(self):
        ents = [E(1, "Low Tuck Kwong", m=5), E(2, "Dato' Low Tuck Kwong", m=9)]
        _apart(_build(ents, ksei={1: {900}, 2: {900}}), 1, 2)
        _same(_build(ents, ksei={1: {900}, 2: {901}}), 1, 2)

    def test_a_title_never_joins_two_types(self):
        ents = [E(1, "Low Tuck Kwong", "PERSON", 5), E(2, "Dato' Low Tuck Kwong", "ORGANIZATION", 9)]
        _apart(_build(ents), 1, 2)

    def test_the_current_rules_still_fold_what_they_folded(self):
        got = _build([E(40, "Prof. Dr. Sri Mulyani Indrawati", m=100), E(41, "Sri Mulyani Indrawati", m=500),
                      E(42, "Basuki Tjahaja (Ahok) Purnama", m=100), E(43, "Basuki Tjahaja Purnama", m=300),
                      E(4, "Andi Syamsuddin Arsyad", m=50), E(5, "Haji Isam", m=80)])
        assert got[40] == got[41] == 41 and got[42] == got[43] == 43 and got[4] == got[5] == 5


# --------------------------------------------------------------------------------------------------- AC2
OWN_DATE = date(2026, 11, 30)
HAJI_ISAM = [
    E(289, "Andi Syamsuddin Arsyad (Haji Isam)", m=900), E(6195, "Haji Isam", m=300),
    E(336629, "Andi Syamsuddin Arsyad", m=5), E(8567, "Samsudin Andi Arsyad (Haji Isam)", m=100),
    E(834518, "Samsudin Andi Arsyad", m=3), E(900001, "Syamsudin Andi Arsyad", m=1),
]
HAJI_KSEI = {8567: {291, 36067}}


def _canon_of(mapping):
    items = sorted(mapping.items())
    return ec.Canon(np.array([a for a, _ in items], dtype=np.int64), np.array([c for _, c in items], dtype=np.int64))


class TestAC2HajiIsam:
    def test_all_six_map_to_289(self):
        got = _build(HAJI_ISAM, ksei=HAJI_KSEI)
        for i in (289, 6195, 336629, 8567, 834518, 900001):
            assert got[i] == 289, (i, got.get(i))

    def test_ksei_rows_move_onto_289_and_none_is_left_on_8567(self):
        b = _load(BUILDER_PATH, "build_general_network")
        got = _build(HAJI_ISAM, ksei=HAJI_KSEI)
        rows = [(8567, 291, 20.02, OWN_DATE, "controller"), (8567, 36067, 1.4, OWN_DATE, "holder")]
        types = {289: "PERSON", 8567: "PERSON", 291: "ORGANIZATION", 36067: "ORGANIZATION"}
        names = {289: "Andi Syamsuddin Arsyad", 8567: "Samsudin Andi Arsyad"}
        own = b.build_ownership(rows, types, names, canon=_canon_of(got))
        pairs = {(int(h), int(i)): float(s) for h, i, s in zip(own.holder, own.issuer, own.stake)}
        assert set(pairs) == {(289, 291), (289, 36067)}
        assert pairs[(289, 291)] == pytest.approx(20.02, abs=0.01)
        assert pairs[(289, 36067)] == pytest.approx(1.4, abs=0.01)
        assert 8567 not in {int(h) for h in own.holder}

    def test_shuffled_input_gives_a_byte_identical_canon_file(self, tmp_path):
        first = _build(HAJI_ISAM, ksei=HAJI_KSEI)
        assert first[8567] == 289
        ec.write_canon(tmp_path / "a" / "canon.npz", first)
        for seed in (1, 2, 3, 4):
            ents = HAJI_ISAM[:]
            random.Random(seed).shuffle(ents)
            again = _build(ents, ksei=HAJI_KSEI)
            assert again == first
            ec.write_canon(tmp_path / ("b%d" % seed) / "canon.npz", again)
            assert (tmp_path / ("b%d" % seed) / "canon.npz").read_bytes() == (tmp_path / "a" / "canon.npz").read_bytes()

    @pytest.mark.parametrize("first,second", [
        ("Haji Isam (Andi Syamsuddin Arsyad)", "Haji Isam (Samsudin Andi Arsyad)"),               # Nick (Full)
        ("Andi Syamsuddin Arsyad alias Haji Isam", "Samsudin Andi Arsyad alias Haji Isam"),       # Full alias Nick
        ("Andi Syamsuddin Arsyad (Haji Isam)", "Samsudin Andi Arsyad alias Haji Isam"),           # mixed forms
        ("Andi Syamsuddin Arsyad (HAJI ISAM)", "Arsyad Samsudin Andi (haji isam)"),               # case, any order
    ])
    def test_the_three_nickname_forms_bridge_the_same_person(self, first, second):
        ents = [E(1, first, m=9), E(2, second, m=5), E(3, "Syamsudin Andi Arsyad", m=1)]
        _same(_build(ents), 1, 2, 3)

    def test_a_nickname_attested_by_one_entity_bridges_nothing(self):
        ents = [E(1, "Andi Syamsuddin Arsyad (Haji Isam)", m=9), E(2, "Samsudin Andi Arsyad", m=5)]
        _apart(_build(ents), 1, 2)

    def test_the_untagged_name_needs_the_same_folded_words(self):
        ents = HAJI_ISAM + [E(900002, "Samsudin Andi Arsyad Junior", m=1), E(900003, "Andi Arsyad", m=1)]
        got = _build(ents, ksei=HAJI_KSEI)
        _apart(got, 289, 900002)
        _apart(got, 289, 900003)

    def test_a_shared_ksei_issuer_blocks_the_bridge(self):
        got = _build(HAJI_ISAM, ksei={289: {291}, 8567: {291, 36067}})
        assert got.get(8567, 8567) != got.get(289, 289)

    def test_a_ksei_homonym_blocks_the_bridge(self):
        ents = [E(1, "Andi Syamsuddin Arsyad (Haji Isam)", m=9), E(2, "Samsudin Andi Arsyad (Haji Isam)", m=5)]
        _apart(_build(ents, homonyms=frozenset({"samsudin andi arsyad"})), 1, 2)

    def test_organisations_and_other_types_never_bridge(self):
        ents = [E(1, "Andi Syamsuddin Arsyad (Haji Isam)", "ORGANIZATION", 9),
                E(2, "Samsudin Andi Arsyad (Haji Isam)", "ORGANIZATION", 5),
                E(3, "Andi Syamsuddin Arsyad (Haji Isam)", "PERSON", 9),
                E(4, "Samsudin Andi Arsyad (Haji Isam)", "LOCATION", 5)]
        got = _build(ents)
        _apart(got, 1, 2)
        _apart(got, 3, 4)

    def test_the_bridge_adds_no_seed_names(self):
        assert len(ec.SEED_GROUPS) == 7


# --------------------------------------------------------------------------------------------------- AC3
class TestAC3NegativeControls:
    @pytest.mark.parametrize("a,b", [
        ("Erick Thohir", "Garibaldi Thohir"), ("Budi Hartono", "Michael Hartono"),
        ("Anthoni Salim", "Sudono Salim"), ("James Riady", "Mochtar Riady"),
        ("Prajogo Pangestu", "Agus Salim Pangestu"), ("Putri Haji Isam", "Haji Isam"),
        ("David Luis Hutabarat", "Luis David Hutabarat"),
        ("Putri Haji Isam", "Andi Syamsuddin Arsyad (Haji Isam)")])
    def test_listed_pairs_stay_apart(self, a, b):
        _apart(_build([E(1, a, m=5), E(2, b, m=9)]), 1, 2)

    def test_the_haji_isam_group_leaves_putri_haji_isam_alone(self):
        got = _build(HAJI_ISAM + [E(900010, "Putri Haji Isam", m=50)], ksei=HAJI_KSEI)
        assert got[8567] == 289 and got.get(900010, 900010) != 289

    def test_two_different_full_names_sharing_one_nickname_stay_apart(self):
        ents = [E(1, "Abdul Muhaimin Iskandar (Cak Imin)", m=9), E(2, "Iskandar Abdul Muhaimin (Cak Imin)", m=5),
                E(3, "Budi Cahyo Wibowo (Cak Imin)", m=9), E(4, "Wibowo Budi Cahyo (Cak Imin)", m=5)]
        got = _build(ents)
        _same(got, 1, 2)            # each full name is attested twice, so its two orders do bridge
        _same(got, 3, 4)
        _apart(got, 1, 3)

    @pytest.mark.parametrize("nick", [
        "Abah", "Purn", "Alm", "Tersangka", "Pak Haji", "Jenderal Purn", "Aji",
        "Abdul Muhaimin Iskandar Junior", "Bos 99", "Dr", "Menteri"])
    def test_refused_nicknames_never_bridge_reordered_names(self, nick):
        ents = [E(1, "Joko Susilo Wibowo (%s)" % nick, m=9), E(2, "Wibowo Joko Susilo (%s)" % nick, m=5),
                E(3, "Joko Susilo Wibowo", m=1), E(4, "Susilo Wibowo Joko", m=1)]
        got = _build(ents)
        _apart(got, 1, 2)
        _apart(got, 3, 4)
        _apart(got, 1, 4)

    def test_without_a_nickname_reordered_names_are_never_joined(self):
        ents = [E(1, "David Luis Hutabarat", m=9), E(2, "Luis David Hutabarat", m=5),
                E(3, "Hutabarat David Luis", m=1)]
        _apart(_build(ents), 1, 2, 3)

    def test_an_accepted_nickname_still_works_next_to_the_refused_ones(self):
        ents = [E(1, "Joko Susilo Wibowo (Cak Joko)", m=9), E(2, "Wibowo Joko Susilo (Cak Joko)", m=5),
                E(3, "Rahmat Hidayat Nugroho (Abah)", m=3), E(4, "Nugroho Rahmat Hidayat (Abah)", m=3)]
        got = _build(ents)
        _same(got, 1, 2)
        _apart(got, 3, 4)


# ------------------------------------------------------------------------------------------- --compare
class TestCompareReport:
    @pytest.fixture(scope="class")
    def mod(self):
        return _load(CANON_SCRIPT, "build_entity_canon_sys353")

    def test_the_cli_takes_a_compare_argument(self):
        assert "--compare" in CANON_SCRIPT.read_text(encoding="utf-8")

    def test_a_new_map_that_keeps_every_old_group_loses_nothing_and_counts_the_new_folds(self, mod):
        old = {1: 1, 2: 1, 10: 10, 11: 10}
        new = {1: 1, 2: 1, 10: 10, 11: 10, 20: 20, 21: 20, 22: 20}
        rep = mod.compare_canons(old, new)
        assert rep["lost"] == [] and rep["lost_count"] == 0
        assert rep["folded_old"] == 2 and rep["folded_new"] == 4 and rep["folded_delta"] == 2

    def test_a_group_that_the_new_map_splits_is_a_lost_merge(self, mod):
        old = {1: 1, 2: 1, 3: 1}
        new = {1: 1, 2: 1}
        rep = mod.compare_canons(old, new)
        assert rep["lost_count"] == 1
        assert sorted(rep["lost"][0]["ids"]) == [1, 2, 3]

    def test_a_new_group_that_joins_two_old_groups_is_listed_with_its_ksei_flag(self, mod):
        old = {1: 1, 2: 1, 8: 8, 9: 8}
        new = {1: 1, 2: 1, 8: 1, 9: 1, 30: 30, 31: 30}
        rep = mod.compare_canons(old, new, ksei_holders={9})
        assert len(rep["joined"]) == 1                    # 30/31 are new folds, not a join of two old groups
        j = rep["joined"][0]
        assert sorted(j["ids"]) == [1, 2, 8, 9] and j["ksei"] is True and j["old_groups"] == 2
        assert mod.compare_canons(old, new, ksei_holders=set())["joined"][0]["ksei"] is False

    def test_an_entity_the_old_map_did_not_hold_counts_as_its_own_old_group(self, mod):
        old = {1: 1, 2: 1}
        new = {1: 1, 2: 1, 3: 1}
        j = mod.compare_canons(old, new)["joined"]
        assert len(j) == 1 and sorted(j[0]["ids"]) == [1, 2, 3] and j[0]["old_groups"] == 2

    def test_the_report_lines_name_lost_merges_the_fold_delta_and_every_joined_group(self, mod):
        old = {289: 289, 6195: 289, 8567: 8567, 834518: 8567}
        new = {289: 289, 6195: 289, 8567: 289, 834518: 289}
        lines = mod.format_compare(mod.compare_canons(old, new, ksei_holders={8567}),
                                   {289: "Andi Syamsuddin Arsyad (Haji Isam)", 8567: "Samsudin Andi Arsyad (Haji Isam)"})
        text = "\n".join(lines)
        assert "lost merges: 0" in text
        assert "folded: 2 -> 3 (+1)" in text or "+1" in text
        joined = [ln for ln in lines if "289" in ln and "8567" in ln]
        assert joined and "KSEI" in joined[0]

    def test_build_writes_the_map_and_returns_the_report(self, mod, monkeypatch, tmp_path):
        old_path = tmp_path / "old" / "canon.npz"
        ec.write_canon(old_path, {1: 1, 2: 1})

        class Cur:
            def execute(self, *a):
                pass

            def fetchone(self):
                return ("on",)

            def close(self):
                pass

        class Conn:
            def cursor(self, *a, **k):
                return Cur()

        monkeypatch.setattr(mod, "load_entities", lambda conn: [
            E(1, "Low Tuck Kwong", m=50), E(2, "Low Tuck Kwong", m=40), E(3, "Dato' Low Tuck Kwong", m=9)])
        monkeypatch.setattr(mod, "load_aliases", lambda conn: [])
        monkeypatch.setattr(mod, "load_ksei_issuers", lambda conn: {3: {5}})
        stats = mod.build(Conn(), tmp_path / "new", compare=str(old_path))
        assert (tmp_path / "new" / "canon.npz").exists()
        rep = stats["compare"]
        assert rep["lost_count"] == 0 and rep["folded_new"] == 2 and rep["folded_delta"] == 1
        assert len(rep["joined"]) == 1 and rep["joined"][0]["ksei"] is True
        assert any("KSEI" in ln for ln in stats["report_lines"])
