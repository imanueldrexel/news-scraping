"""SYS-225 (#497, ADR-034 §3, §6): merge batch 1 groups the top persons and organisations with their variants by a
shared QID or ticker, or by a deterministic name rule, and the survivor is the member with the most mentions.
A single-word PERSON is never merged globally ("Prabowo" is also Listyo Sigit Prabowo's)."""
import pytest

import newscrawler.core as core
from newscrawler.core.entity_normalizer import EntityNormalizer

_normalize = EntityNormalizer().normalize


def _rules():
    try:
        from newscrawler.core import entity_merge_rules
    except ImportError:
        entity_merge_rules = None
    assert entity_merge_rules is not None, f"SYS-225: {core.__name__}.entity_merge_rules does not exist"
    return entity_merge_rules


def _entity(entity_id, name, mentions, entity_type="ORGANIZATION", ticker=None):
    return _rules().Entity(entity_id, name, _normalize(name), entity_type, ticker, mentions)


def _groups(entities, qids=None):
    """{survivor id: set of member ids} with every entity an anchor of the batch."""
    plan = _rules().build_batch_plan(entities, anchors={e.entity_id for e in entities}, qids=qids or {})
    return {g.survivor.entity_id: {g.survivor.entity_id} | {m.entity_id for m in g.merged} for g in plan}


@pytest.mark.parametrize("case, entities, qids, survivor, members", [
    ("qid", [("Sri Mulyani Indrawati", 500, "PERSON"), ("Sri Mulyani", 900, "PERSON"),
             ("Sri Wahyuni", 300, "PERSON")],
     {1: "Q1", 2: "Q1"}, 2, {1, 2}),
    ("ticker", [("Bank Rakyat Indonesia", 300, "ORGANIZATION", "BBRI"), ("BRI", 100, "ORGANIZATION", "BBRI"),
                ("Bank Negara Indonesia", 200, "ORGANIZATION", "BBNI")],
     {}, 1, {1, 2}),
    ("name (acr)", [("Komisi Pemberantasan Korupsi (KPK)", 1013), ("KPK", 753),
                    ("Komisi Pemberantasan Korupsi", 2664), ("Komisi Yudisial", 400)],
     {}, 3, {1, 2, 3}),
    ("honorific", [("Bapak Joko Widodo", 5, "PERSON"), ("Joko Widodo", 400, "PERSON"),
                   ("Dr. Ir. Joko Widodo", 3, "PERSON"), ("Joko Anwar", 50, "PERSON")],
     {}, 2, {1, 2, 3}),
    ("ri suffix", [("DPR RI", 5602), ("DPR", 3060), ("DPR Republik Indonesia", 20), ("Komisi III DPR RI", 900)],
     {}, 1, {1, 2, 3}),
    ("edit distance", [("Purbaya Yudhi Sadewa", 1955, "PERSON"), ("Purbaya Yudi Sadewa", 8, "PERSON"),
                       ("Purbaya Sadewo", 2, "PERSON")],
     {}, 1, {1, 2}),
])
def test_ac1_keys_and_rules_form_one_group_and_the_survivor_has_most_mentions(case, entities, qids, survivor, members):
    rows = [_entity(i, *e) for i, e in enumerate(entities, start=1)]
    groups = _groups(rows, qids)
    assert groups.get(survivor) == members, f"{case}: groups {groups}"
    assert all(g == members or not (g & members) for g in groups.values()), f"{case}: groups {groups}"


def test_ac2_a_single_word_person_is_in_no_group():
    rows = [_entity(1, "Prabowo", 1614, "PERSON"), _entity(2, "Prabowo Subianto", 20793, "PERSON"),
            _entity(3, "Listyo Sigit Prabowo", 2153, "PERSON"), _entity(4, "Pak Prabowo", 12, "PERSON"),
            _entity(5, "Prabowo Subianto Djojohadikusumo", 40, "PERSON")]
    groups = _groups(rows, qids={2: "Q2107268", 5: "Q2107268"})
    assert groups, "the QID pair should still form a group"
    assert all(1 not in g for g in groups.values()), f"'Prabowo' was grouped: {groups}"
