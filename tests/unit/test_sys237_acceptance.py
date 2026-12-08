"""SYS-237 (#517, ADR-036, guardrails spec §2): the code-built branch card. The medoid atom's article gives the
headline, the lead (<= 300 characters) and all of its facts; other facts join only when >= 2 distinct atoms state
them (<= 6 entities, 4 dates, 5 numbers, most frequent first). Entities match by entity_id, numbers by value (the
SYS-87 parser), dates only when absolute. Branch vetoes read the cards' facts."""
from datetime import datetime, timezone

import newscrawler.core as core

T0 = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
TARGET = 1                       # the timeline's own entity
TOKEN_CHARS = 3.5                # the extractor's token estimate (~3.5 chars a token, knowledge-extraction-provider.md)


def _ec():
    try:
        from newscrawler.core import event_card
    except ImportError:
        event_card = None
    assert event_card is not None, f"SYS-237: {core.__name__}.event_card does not exist"
    return event_card


def _atom(atom_id, lead, entities, centroid, headline=None, sitemap_id=None):
    ec = _ec()
    article = ec.Article(sitemap_id=sitemap_id or hash(atom_id) % 10_000, published_at=T0,
                         headline=headline or f"Judul {atom_id}", lead=lead, entities=entities)
    return ec.Atom(atom_id=atom_id, articles=[article], centroid=centroid)


def _entity_ids(card):
    return [e[0] for e in card.entities]


def _day_months(card):
    return [(d[0], d[1]) for d in card.dates]


def _number_values(card):
    return [(n[0], n[1]) for n in card.numbers]


MEDOID_LEAD = ("Komisi Pemberantasan Korupsi menahan Andi Wijaya pada 20 November 2026 terkait dugaan suap proyek "
               "jalan senilai Rp 45 miliar. " + "Penyidik masih mendalami aliran dana kepada pihak lain. " * 8)


def test_ac1_the_card_holds_the_medoids_article_and_all_its_facts_plus_facts_seen_in_two_atoms_only():
    medoid = _atom("m", MEDOID_LEAD, {TARGET: "KPK", 2: "Andi Wijaya"}, [0.8, 0.6], headline="KPK tahan Andi Wijaya")
    a = _atom("a", "Budi Santoso juga diperiksa; 3 tersangka sejak 14 Agustus 2025.", {TARGET: "KPK", 3: "Budi"},
              [1.0, 0.0])
    b = _atom("b", "Tiga pejabat: 3 tersangka, diperiksa sejak 14 Agustus 2025. Mengingat 17 Mei 1998, 7 kali.",
              {3: "Budi Santoso", 4: "Jokowi"}, [0.6, 0.8])
    card = _ec().build_card([a, medoid, b])
    assert card.headline == "KPK tahan Andi Wijaya"
    assert len(card.lead) <= 300 and MEDOID_LEAD.startswith(card.lead) and card.lead
    assert {TARGET, 2} <= set(_entity_ids(card)), "every one of the medoid's entities"
    assert (20, 11) in _day_months(card) and ("45", "miliar") in _number_values(card), "the medoid's date and number"
    assert 3 in _entity_ids(card) and (14, 8) in _day_months(card) and ("3", "tersangka") in _number_values(card)
    assert 4 not in _entity_ids(card) and (17, 5) not in _day_months(card) and ("7", "kali") not in _number_values(card)
    assert len(_entity_ids(card)) == len(set(_entity_ids(card))), "a medoid fact is never repeated as an extra"


def test_ac1_extras_are_capped_at_6_entities_4_dates_5_numbers_most_frequent_first():
    months = ["Januari", "Februari", "Maret", "April", "Mei"]
    in_three = ("; ".join([f"{d} {months[d - 1]} 2026" for d in range(1, 5)] + [f"{n} unit" for n in range(11, 16)]),
                {e: f"Tokoh {e}" for e in range(10, 16)})
    in_two = ("5 Mei 2026; 16 unit", {16: "Tokoh 16", 17: "Tokoh 17"})
    # the medoid sits between the three others; x0 and x1 also carry the facts seen in only 2 atoms
    atoms = [_atom("m", "Pernyataan resmi.", {TARGET: "KPK"}, [1.0, 0.0])]
    for k, centroid in enumerate(([0.8, 0.6], [0.8, -0.6], [0.6, 0.8])):
        lead, entities = in_three
        if k < 2:
            lead, entities = f"{lead}; {in_two[0]}.", {**entities, **in_two[1]}
        atoms.append(_atom(f"x{k}", lead, entities, centroid))
    card = _ec().build_card(atoms)
    assert card.headline == "Judul m"
    assert set(_entity_ids(card)) - {TARGET} == set(range(10, 16)), "6 extra entities, the most frequent"
    assert set(_day_months(card)) == {(1, 1), (2, 2), (3, 3), (4, 4)}, "4 extra dates, the most frequent"
    assert set(_number_values(card)) == {(str(n), "unit") for n in range(11, 16)}, "5 extra numbers"
    assert card.card_truncation is True


def test_ac2_numbers_match_by_value_entities_by_id_and_a_relative_phrase_is_no_date():
    medoid = _atom("m", "Pernyataan resmi kejaksaan pekan lalu.", {TARGET: "Jaksa Agung"}, [0.8, 0.6])
    a = _atom("a", "Kerugian negara Rp45 M, kata penyidik pekan lalu.", {7: "Kejagung"}, [1.0, 0.0])
    b = _atom("b", "Kerugian mencapai Rp 45 miliar sejak kemarin.", {7: "Kejaksaan Agung"}, [0.6, 0.8])
    card = _ec().build_card([a, medoid, b])
    assert _number_values(card).count(("45", "miliar")) == 1, "Rp45 M and Rp 45 miliar are one fact in 2 atoms"
    assert _entity_ids(card).count(7) == 1, "two names of entity 7 are one fact in 2 atoms"
    assert card.dates == [], "'pekan lalu' / 'kemarin' are never date facts"


def _branch(lead, entities, one_off_lead=None):
    atoms = [_atom("m", lead, entities, [1.0, 0.0])]
    if one_off_lead:
        atoms.append(_atom("o", one_off_lead, {}, [0.9, 0.1]))
    return _ec().build_card(atoms)


def test_ac3_the_branch_veto_names_a_date_a_number_or_a_disjoint_entity_conflict():
    ec = _ec()
    a = _branch("KPK menahan dua orang pada 20 November 2026, 2 tersangka.", {TARGET: "KPK", 2: "Andi"})
    assert ec.veto(a, _branch("KPK menahan pada 3 Desember 2026, 2 tersangka.", {TARGET: "KPK", 2: "Andi"}),
                   TARGET) == "conflicting_date"
    assert ec.veto(a, _branch("KPK menahan pada 20 November 2026, 5 tersangka.", {TARGET: "KPK", 2: "Andi"}),
                   TARGET) == "conflicting_number"
    assert ec.veto(a, _branch("KPK menahan pada 20 November 2026, 2 tersangka.", {TARGET: "KPK", 3: "Budi"}),
                   TARGET) == "disjoint_entities"
    assert ec.veto(a, _branch("Pada 20 November 2026, 2 tersangka ditahan.", {TARGET: "KPK", 2: "Andi"}),
                   TARGET) is None


def test_ac3_a_fact_in_only_one_non_medoid_atom_never_vetoes():
    ec = _ec()
    a = _branch("KPK menahan dua orang pada 20 November 2026, 2 tersangka.", {TARGET: "KPK", 2: "Andi"})
    b = _branch("KPK menahan dua orang, 2 tersangka.", {TARGET: "KPK", 2: "Andi"},
                one_off_lead="Reaksi: sidang 3 Desember 2026, 9 tersangka lain di daerah.")
    assert ec.veto(a, b, TARGET) is None


def test_ac4_the_rendered_card_fits_240_tokens_and_reports_a_slot_cap_truncation():
    ec = _ec()
    small = _branch("KPK menahan dua orang pada 20 November 2026, 2 tersangka.", {TARGET: "KPK", 2: "Andi"})
    assert small.card_truncation is False
    assert len(ec.render(small)) / TOKEN_CHARS <= 240

    long_names = {e: f"Direktorat Jenderal Pengelolaan Pembiayaan dan Risiko Nomor {e}" for e in range(2, 14)}
    lead = ("Kementerian Keuangan mencatat 1.234 unit, 2.345 unit, 3.456 unit, 4.567 unit pada 1 Januari 2026, "
            "2 Februari 2026, 3 Maret 2026. " * 6)
    atoms = [_atom("m", lead, {**long_names, TARGET: "Kemenkeu"}, [1.0, 0.0], headline="Judul " * 30)]
    atoms += [_atom(f"x{k}", lead.replace("unit", "orang"), {e: f"Lembaga {e}" for e in range(20, 30)}, centroid)
              for k, centroid in enumerate(([0.8, 0.6], [0.8, -0.6], [0.6, 0.8]))]
    big = ec.build_card(atoms)
    assert big.headline.startswith("Judul Judul"), "m is the medoid"
    assert big.card_truncation is True
    assert len(ec.render(big)) / TOKEN_CHARS <= 240
