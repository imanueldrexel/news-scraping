"""SYS-240 (#520, ADR-036 R1-R3). AC2-AC4 are live runs (scripts/experiments/timeline_r{1,2,3}_*.py); AC1 moved to
SYS-243. These tests hold the pure measures those runs print, on hand-built inputs: no DB, no model, no panel."""
import importlib.util
import os
from datetime import datetime, timedelta, timezone

import pytest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "experiments", "timeline_eval.py")
T0 = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)


def _te():
    spec = importlib.util.spec_from_file_location("timeline_eval", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _article(sid, hours, source, body, title="Judul"):
    from newscrawler.core import syndication
    return syndication.Article(sid, source, T0 + timedelta(hours=hours), title, body)


def test_syndication_rate_is_the_share_of_articles_that_copy_an_earlier_one():
    from newscrawler.core import syndication
    te = _te()
    copy = "KPK menahan Andi Wijaya pada Kamis terkait suap proyek jalan di Kabupaten Bogor senilai miliaran rupiah"
    groups = syndication.collapse([_article(1, 0, "KOMPAS", copy), _article(2, 2, "DETIK", copy),
                                   _article(3, 3, "TEMPO", copy), _article(4, 5, "CNBC", "Harga emas naik hari ini")])
    assert te.syndication_stats(groups) == (2, 4, 1, 0.5)
    assert te.syndication_stats([]) == (0, 0, 0, 0.0)


def test_sample_multi_groups_is_seeded_and_skips_singletons():
    from newscrawler.core import syndication
    te = _te()
    copy = "Menteri Keuangan mengumumkan defisit anggaran negara sebesar tiga persen dari produk domestik bruto"
    groups = syndication.collapse([_article(i * 10 + k, i * 30 + k, f"S{k}", f"{copy} bagian {i}")
                                   for i in range(5) for k in range(2)] + [_article(999, 400, "X", "lain")])
    by_entity = {(1, "Kemenkeu"): groups}
    first = te.sample_multi_groups(by_entity, 3, seed=7)
    assert first == te.sample_multi_groups(by_entity, 3, seed=7)
    assert len(first) == 3 and all(g.n_articles >= 2 for _, _, g in first)
    assert len(te.sample_multi_groups(by_entity, 100, seed=7)) == 5


def test_auc_counts_ties_half_and_refuses_an_empty_side():
    te = _te()
    assert te.auc([0.9, 0.8], [0.1, 0.2]) == 1.0
    assert te.auc([0.1], [0.9]) == 0.0
    assert te.auc([0.5, 0.9], [0.5, 0.1]) == pytest.approx(0.875)        # 3 wins and 1 tie of 4
    with pytest.raises(ValueError):
        te.auc([], [0.1])


def test_auc_ci_brackets_the_auc_and_is_seeded():
    te = _te()
    pos = [0.6 + 0.01 * i for i in range(30)]
    neg = [0.5 + 0.01 * i for i in range(30)]
    lo, hi = te.auc_ci(pos, neg, seed=1, n_boot=300)
    assert lo <= te.auc(pos, neg) <= hi and 0 <= lo < hi <= 1
    assert (lo, hi) == te.auc_ci(pos, neg, seed=1, n_boot=300)


def test_choose_encoder_adopts_the_candidate_only_beyond_the_ci_of_every_incumbent():
    te = _te()
    neg = [0.1 * (i % 10) for i in range(100)]
    perfect = ([1.0 + 0.001 * i for i in range(100)], neg)
    weak = ([0.1 * (i % 10) + 0.05 for i in range(100)], neg)
    weaker = ([0.1 * (i % 10) + 0.01 for i in range(100)], neg)
    choice, why = te.choose_encoder({"instruct": perfect, "minilm": weak, "e5": weaker}, "instruct", ["minilm", "e5"],
                                    seed=1)
    assert choice == "instruct", why
    choice, why = te.choose_encoder({"instruct": weak, "minilm": weak, "e5": weaker}, "instruct", ["minilm", "e5"],
                                    seed=1)
    assert choice == "minilm" and "does not beat" in why, why


def _card(lead, entities):
    from newscrawler.core import event_card
    article = event_card.Article(1, T0, "Judul", lead, entities)
    return event_card.build_card([event_card.Atom("a", [article], [1.0, 0.0])])


def test_veto_kinds_reports_every_veto_that_refuses_on_its_own():
    te = _te()
    a = _card("KPK menetapkan 3 tersangka pada 20 November 2026.", {1: "KPK", 2: "Andi"})
    b = _card("KPK menetapkan 5 tersangka pada 14 Agustus 2025.", {1: "KPK", 3: "Budi"})
    assert te.veto_kinds(a, b, 1) == {"conflicting_date", "conflicting_number", "disjoint_entities"}
    c = _card("KPK menetapkan 3 tersangka pada 20 November 2026.", {1: "KPK", 2: "Andi"})
    assert te.veto_kinds(a, c, 1) == set()


def test_loosest_cut_stays_below_every_hard_negative():
    te = _te()
    grid = [round(0.05 * k, 2) for k in range(1, 21)]
    assert te.loosest_cut(grid, [0.42, 0.61]) == 0.4
    assert te.loosest_cut(grid, [0.40]) == 0.35
    assert te.loosest_cut(grid, [0.01]) is None
    assert te.loosest_cut(grid, []) == 1.0


def test_lead_is_the_first_two_paragraphs():
    te = _te()
    assert te.lead_of("Satu.\n\nDua.\nTiga.") == "Satu. Dua."
    assert te.lead_of("") == ""
