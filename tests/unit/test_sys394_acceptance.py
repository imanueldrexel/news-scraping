"""SYS-394 (#801): bracketed former markers and an office that NER tagged as a person."""
import pytest

from newscrawler.core.person_affiliations import EntityNode, MentionInput, build_affiliations


def _rows(person, role, org):
    return build_affiliations(
        entities=[EntityNode(1, person, "PERSON"), EntityNode(2, org, "ORGANIZATION")],
        mentions=[MentionInput(10, 1, role), MentionInput(10, 2)],
    )


@pytest.mark.parametrize("role,org,former", [
    ("Direktur Utama Telkom (mantan)", "Telkom Indonesia", True),                              # AC1
    ("Kabid TIK Polda Gorontalo (mantan Kapolresta Tangerang)", "Polda Gorontalo", False),     # AC2
])
def test_a_bracketed_former_marker(role, org, former):
    rows = _rows("Darmawan Junaidi", role, org)
    assert [(r.org_entity_id, r.is_former) for r in rows] == [(2, former)]


def test_ac3_an_office_is_not_a_person():
    assert _rows("Menteri Pertahanan", "Ketua Tim Pengarah Satgas PKH", "Satgas PKH") == []
