"""SYS-238 (#518, ADR-036 decision 3): pure complete-linkage atoms, then a judge-gated merge tree. Atoms never join
two articles further apart than the cut or with a hard veto (dates, numbers, disjoint non-target entities). The tree
runs in rounds: every branch proposes its nearest offered merge, the round's proposals are judged nearest-first on
branch cards, a "same" builds a parent, anything else is a cannot-link. No transitive closure; an unjudged merge
stays split; a merge is offered only within a 72 h gap and a 7-day span."""
import itertools
import math
import random
from datetime import datetime, timedelta, timezone

import pytest

import newscrawler.core as core
from newscrawler.core import event_card as ec

T0 = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
TARGET = 1


def _module(name):
    try:
        module = __import__(f"newscrawler.core.{name}", fromlist=[name])
    except ImportError:
        module = None
    assert module is not None, f"SYS-238: {core.__name__}.{name} does not exist"
    return module


def _article(sitemap_id, lead="", entities=None, hours=0.0, headline=None):
    return ec.Article(sitemap_id=sitemap_id, published_at=T0 + timedelta(hours=hours),
                      headline=headline or f"Judul {sitemap_id}", lead=lead, entities=entities or {TARGET: "KPK"})


def _unit(degrees):
    return [math.cos(math.radians(degrees)), math.sin(math.radians(degrees))]


def _atom(name, degrees, hours=0.0):
    return ec.Atom(atom_id=name, articles=[_article(abs(hash(name)) % 100_000, hours=hours, headline=name)],
                   centroid=_unit(degrees))


def _distance(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    return 1.0 - dot / ((sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5)


class FakeJudge:
    """'same' for the listed pairs of single-atom headlines, else `default`; records every call's two cards."""

    def __init__(self, same=(), default="different", raise_on=None, error=None):
        self.same = {frozenset(p) for p in same}
        self.default, self.raise_on, self.error = default, raise_on, error
        self.calls = []

    def __call__(self, a, b):
        self.calls.append((a, b))
        if self.raise_on is not None and len(self.calls) >= self.raise_on:
            raise self.error
        if a.atom_count == 1 and b.atom_count == 1 and frozenset((a.headline, b.headline)) in self.same:
            return "same"
        return self.default


def _names(moments):
    return sorted(sorted(atom.atom_id for atom in moment) for moment in moments)


def _call_atoms(call):
    return tuple((card.atom_count, card.headline) for card in call)


# AC1 ---------------------------------------------------------------------------------------------------------------

def test_ac1_every_pair_inside_an_atom_is_within_the_cut_complete_not_single_linkage():
    rng = random.Random(238)
    articles, vectors = [], []
    for i in range(30):
        centre = rng.choice([0, 60, 200])
        articles.append(_article(1000 + i))
        vectors.append(_unit(centre + rng.uniform(-25, 25)))
    # a chain: 0-20 and 20-40 are within the cut, 0-40 is not; single linkage would join all three
    for i, degrees in enumerate((300, 320, 340)):
        articles.append(_article(2000 + i))
        vectors.append(_unit(degrees))
    cut = 1 - math.cos(math.radians(25))
    atoms = _module("event_atoms").build_atoms(articles, vectors, cut, TARGET)
    by_id = {a.sitemap_id: v for a, v in zip(articles, vectors)}
    assert sorted(a.sitemap_id for atom in atoms for a in atom.articles) == sorted(by_id), "every article, once"
    assert any(len(atom.articles) >= 2 for atom in atoms), "the cut joins near articles"
    for atom in atoms:
        for x, y in itertools.combinations(atom.articles, 2):
            assert _distance(by_id[x.sitemap_id], by_id[y.sitemap_id]) <= cut + 1e-9, (atom.atom_id, x, y)
    home = {a.sitemap_id: atom.atom_id for atom in atoms for a in atom.articles}
    assert home[2000] != home[2002], "complete linkage: 0 and 40 degrees never share an atom"


def test_ac1_no_atom_joins_a_conflicting_date_a_conflicting_number_or_disjoint_non_target_entities():
    pairs = {
        "date": (_article(1, "KPK menahan tersangka pada 20 November 2026.", {TARGET: "KPK", 2: "Andi"}),
                 _article(2, "KPK menahan tersangka pada 3 Desember 2026.", {TARGET: "KPK", 2: "Andi"})),
        "number": (_article(3, "Suap proyek jalan senilai Rp 45 miliar.", {TARGET: "KPK", 2: "Andi"}),
                   _article(4, "Suap proyek jalan senilai Rp 80 miliar.", {TARGET: "KPK", 2: "Andi"})),
        "entities": (_article(5, "KPK memeriksa saksi.", {TARGET: "KPK", 2: "Andi"}),
                     _article(6, "KPK memeriksa saksi.", {TARGET: "KPK", 3: "Budi"})),
        "control": (_article(7, "Suap Rp 45 miliar pada 20 November 2026.", {TARGET: "KPK", 2: "Andi"}),
                    _article(8, "Suap Rp 45 miliar pada 20 November 2026.", {TARGET: "KPK", 2: "Andi"})),
    }
    articles, vectors = [], []
    for k, pair in enumerate(pairs.values()):
        direction = [1.0 if d == k else 0.0 for d in range(len(pairs))]
        for article in pair:
            articles.append(article)
            vectors.append(direction)                   # identical vectors: only a veto can keep them apart
    atoms = _module("event_atoms").build_atoms(articles, vectors, 0.3, TARGET)
    home = {a.sitemap_id: atom.atom_id for atom in atoms for a in atom.articles}
    for name in ("date", "number", "entities"):
        x, y = pairs[name]
        assert home[x.sitemap_id] != home[y.sitemap_id], f"the {name} veto"
    assert home[7] == home[8], "the same facts at distance 0 share an atom"


# AC2 ---------------------------------------------------------------------------------------------------------------

def test_ac2_a_parent_is_built_only_on_same_and_proposals_run_nearest_first_then_are_recomputed():
    # A-B 10 degrees apart, C 15 from B: round 1 proposes A-B and C-B; A-B is "same", so C-B waits (B is merged)
    # and round 2 proposes the parent A+B against C, judged on the parent's card
    atoms = [_atom("A", 0), _atom("B", 10), _atom("C", 25), _atom("X", 180), _atom("Y", 185)]
    judge = FakeJudge(same=[("A", "B"), ("X", "Y")])
    run = _module("event_moments").form_moments(atoms, judge, TARGET)
    calls = [_call_atoms(c) for c in judge.calls]
    assert set(calls[0]) == {(1, "X"), (1, "Y")}, "the nearest proposal (5 degrees) is judged first"
    assert set(calls[1]) == {(1, "A"), (1, "B")}
    assert all({(1, "B"), (1, "C")} != set(c) for c in calls), "B, merged in round 1, is not merged again in it"
    assert any((2, "A") in c or (2, "B") in c for c in calls[2:] if (1, "C") in c), "round 2: the parent vs C"
    assert _names(run.moments) == [["A", "B"], ["C"], ["X", "Y"]]


@pytest.mark.parametrize("verdict", ["different", "unsure"])
def test_ac2_different_or_unsure_records_a_cannot_link_and_the_next_nearest_merge_is_tried(verdict):
    # A's nearest is B (10), then C (30); B-C is 20 apart, nearer than A-C
    atoms = [_atom("A", 0), _atom("B", 10), _atom("C", 30)]
    judge = FakeJudge(same=[("A", "C")], default=verdict)
    run = _module("event_moments").form_moments(atoms, judge, TARGET)
    calls = [set(_call_atoms(c)) for c in judge.calls]
    assert calls[0] == {(1, "A"), (1, "B")}
    assert frozenset(("A", "B")) in run.cannot_links and frozenset(("B", "C")) in run.cannot_links
    assert {(1, "A"), (1, "C")} in calls, "after A-B is refused, A's next-nearest merge is tried"
    assert _names(run.moments) == [["A", "C"], ["B"]]
    assert [j.verdict for j in run.judgments].count("same") == 1


def test_ac2_a_refused_branch_merge_cannot_links_every_atom_of_one_branch_with_every_atom_of_the_other():
    atoms = [_atom("A", 0), _atom("B", 10), _atom("C", 25)]
    run = _module("event_moments").form_moments(atoms, FakeJudge(same=[("A", "B")]), TARGET)
    assert _names(run.moments) == [["A", "B"], ["C"]]
    assert {frozenset(("A", "C")), frozenset(("B", "C"))} <= run.cannot_links


# AC3 ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("degrees", [(0, 10, 25), (0, 20, 30)])
def test_ac3_a_b_and_b_c_same_never_makes_a_b_c_without_comparing_branch_cards(degrees):
    atoms = [_atom(n, d) for n, d in zip("ABC", degrees)]
    judge = FakeJudge(same=[("A", "B"), ("B", "C")])          # any card of 2 atoms vs another: "different"
    run = _module("event_moments").form_moments(atoms, judge, TARGET)
    assert ["A", "B", "C"] not in _names(run.moments), "no transitive closure"
    assert {(1, "A"), (1, "C")} not in [set(_call_atoms(c)) for c in judge.calls], "A vs C as single atoms, never"
    assert any(c[0].atom_count + c[1].atom_count == 3 for c in judge.calls), "the parent's card was compared with C"
    for j in run.judgments:
        if j.verdict == "same":
            assert any(set(moment_ids) >= set(j.left) | set(j.right) for moment_ids in _names(run.moments))


# AC4 ---------------------------------------------------------------------------------------------------------------

def test_ac4_a_judge_that_raises_leaves_untried_merges_split_and_reports_the_proposals_left():
    atoms = [_atom("A", 0), _atom("B", 10), _atom("C", 180), _atom("D", 192)]
    judge = FakeJudge(same=[("A", "B"), ("C", "D")], raise_on=2, error=RuntimeError("SumoPod 503"))
    run = _module("event_moments").form_moments(atoms, judge, TARGET)
    assert _names(run.moments) == [["A", "B"], ["C"], ["D"]], "C-D was never approved, so it stays split"
    assert run.proposals_left == 1
    assert "RuntimeError" in run.stopped and "SumoPod 503" in run.stopped


def test_ac4_a_spent_budget_leaves_every_merge_split():
    em = _module("event_moments")
    atoms = [_atom("A", 0), _atom("B", 10), _atom("C", 180), _atom("D", 192)]
    judge = FakeJudge(same=[("A", "B"), ("C", "D")], raise_on=1, error=em.BudgetSpent("timeline cap $0.50"))
    run = em.form_moments(atoms, judge, TARGET)
    assert _names(run.moments) == [["A"], ["B"], ["C"], ["D"]]
    assert run.proposals_left == 2
    assert run.stopped.startswith("budget_spent")


# AC5 ---------------------------------------------------------------------------------------------------------------

def test_ac5_an_atom_80h_after_the_branchs_latest_atom_is_not_offered():
    em = _module("event_moments")
    late = FakeJudge(default="same")
    run = em.form_moments([_atom("A", 0, hours=0), _atom("B", 1, hours=80)], late, TARGET)
    assert late.calls == [] and _names(run.moments) == [["A"], ["B"]]
    near = FakeJudge(default="same")
    em.form_moments([_atom("A", 0, hours=0), _atom("B", 1, hours=70)], near, TARGET)
    assert len(near.calls) == 1, "within 72 h the merge is offered"


def test_ac5_a_merge_that_would_span_more_than_7_days_is_not_offered():
    atoms = [_atom("A", 0, hours=0), _atom("B", 1, hours=60), _atom("C", 2, hours=120), _atom("D", 3, hours=170)]
    judge = FakeJudge(default="same")
    run = _module("event_moments").form_moments(atoms, judge, TARGET)
    for moment in run.moments:
        times = [a.published_at for atom in moment for a in atom.articles]
        assert max(times) - min(times) <= timedelta(days=7), _names([moment])
    home = {atom.atom_id: i for i, moment in enumerate(run.moments) for atom in moment}
    assert home["A"] != home["D"]
    assert len(run.moments) == 2, "every merge inside the span was offered and approved"
