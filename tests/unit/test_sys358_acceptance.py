"""SYS-358 (#733, ADR-056): one reviewed seed group joins the three names of Sugianto Kusuma (Aguan) on /jaringan.

Unit ACs only (AC1, AC2); AC3 and AC4 are read-only live runs of scripts/experiments/sys358_aguan.py.
"""
import pytest

from newscrawler.core import entity_canon as ec

# the six groups as they stood before SYS-358, written out so an edit to any of them fails here
PREVIOUS_SIX = (
    ("PERSON", frozenset({"garibaldi thohir", "garibaldi boy thohir", "boy thohir"})),
    ("PERSON", frozenset({"andi syamsuddin arsyad", "haji isam"})),
    ("PERSON", frozenset({"r budi hartono", "robert budi hartono"})),
    ("ORGANIZATION", frozenset({"danantara", "danantara indonesia"})),
    ("ORGANIZATION", frozenset({"pegadaian"})),
    ("ORGANIZATION", frozenset({"djarum"})),
)
PLAIN, NICK, TAGGED = 40013, 40134, 4390
THREE = [
    ec.Entity(PLAIN, "Sugianto Kusuma", "PERSON", 38),
    ec.Entity(NICK, "Aguan", "PERSON", 6),
    ec.Entity(TAGGED, "Sugianto Kusuma (Aguan)", "PERSON", 6),
]
LOOK_ALIKES = [
    ec.Entity(50001, "Budi Kusuma", "PERSON", 90),
    ec.Entity(50002, "Sugianto Wijaya", "PERSON", 90),
    ec.Entity(50003, "Aguan", "ORGANIZATION", 90),
    ec.Entity(50004, "Aguan", "LOCATION", 90),
    ec.Entity(2422, "Agung Sedayu", "ORGANIZATION", 90),
]


class TestAC1OnePerson:
    @pytest.mark.parametrize("order", [1, -1])
    def test_the_three_names_map_to_the_plain_full_name(self, order):
        got = ec.build_canon(THREE[::order])
        assert got == {PLAIN: PLAIN, NICK: PLAIN, TAGGED: PLAIN}

    def test_the_seed_list_has_seven_groups_and_the_previous_six_are_unchanged(self):
        assert len(ec.SEED_GROUPS) == 7
        assert ec.SEED_GROUPS[:6] == PREVIOUS_SIX
        assert ec.SEED_GROUPS[6] == (
            "PERSON", frozenset({"sugianto kusuma", "aguan", "sugianto kusuma aguan"}))


class TestAC2LookAlikesStayApart:
    @pytest.mark.parametrize("other", LOOK_ALIKES, ids=lambda e: "%s:%s" % (e.entity_type, e.name))
    def test_a_look_alike_never_shares_the_persons_canonical_id(self, other):
        got = ec.build_canon(THREE + LOOK_ALIKES)
        assert got.get(NICK, NICK) == got.get(TAGGED, TAGGED) == got.get(PLAIN, PLAIN) == PLAIN
        assert got.get(other.entity_id, other.entity_id) != PLAIN
