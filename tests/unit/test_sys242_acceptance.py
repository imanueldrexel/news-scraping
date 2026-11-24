"""SYS-242 (#524): a function word after a number (di, lalu, dan) is not the number's unit, so two angles of one
event that differ only in "2 di antaranya" / "4 di antaranya" are not vetoed as conflicting_number. A counted noun
("3 tersangka" vs "5 tersangka") still conflicts. Cards are built from one hand-made atom each; no DB, no model."""
from datetime import datetime, timezone

from newscrawler.core import event_card as ec

T0 = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
TARGET = 1


def card(lead):
    article = ec.Article(sitemap_id=1, published_at=T0, headline="KPK tetapkan tersangka", lead=lead,
                         entities={TARGET: "KPK", 2: "Andi"})
    return ec.build_card([ec.Atom(atom_id="a", articles=[article], centroid=[1.0, 0.0])])


def test_ac1_two_di_antaranya_and_four_di_antaranya_do_not_conflict():
    a = card("KPK menetapkan 10 tersangka pada 20 November 2026, 2 di antaranya pejabat.")
    b = card("KPK menetapkan 10 tersangka pada 20 November 2026, 4 di antaranya pengusaha.")
    assert ec.veto(a, b, TARGET) is None, (a.numbers, b.numbers)


def test_ac1_other_function_words_after_a_number_do_not_conflict():
    for word in ("lalu", "dan", "yang", "ini"):
        a = card(f"KPK menetapkan 10 tersangka pada 20 November 2026, sejak 2023 {word} pejabat.")
        b = card(f"KPK menetapkan 10 tersangka pada 20 November 2026, sejak 2021 {word} pejabat.")
        assert ec.veto(a, b, TARGET) is None, (word, a.numbers, b.numbers)


def test_ac2_three_and_five_tersangka_still_conflict():
    a = card("KPK menetapkan 3 tersangka pada 20 November 2026.")
    b = card("KPK menetapkan 5 tersangka pada 20 November 2026.")
    assert ec.veto(a, b, TARGET) == "conflicting_number"
