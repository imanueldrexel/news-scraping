"""DBT-88 (#576): `event_card.medoid` in numpy returns the atom the pure-Python original returned, in time."""
import random
import time
from datetime import datetime, timedelta

import numpy as np

from newscrawler.core import event_card as ec
from newscrawler.core import event_judge

T0 = datetime(2026, 11, 20, 8, 0)


def _old_cosine_distance(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return 1.0 - (dot / norm if norm else 0.0)


def old_medoid(atoms):
    """The pre-change `event_card.medoid`, verbatim: the oracle."""
    if not atoms:
        raise ValueError("a branch card needs at least one atom")
    return min(atoms, key=lambda a: sum(_old_cosine_distance(a.centroid, o.centroid) for o in atoms if o is not a))


def _atom(i, centroid):
    art = ec.Article(i, T0 + timedelta(hours=i), f"Judul {i}", f"Lead {i}.", {i: f"E{i}"})
    return ec.Atom(f"a{i}", [art], centroid)


def _branches():
    rng = random.Random(88)
    gen = np.random.RandomState(88)
    for t in range(400):
        n = rng.randint(3, 40)
        branch = [_atom(i, gen.standard_normal(1024).tolist()) for i in range(n)]
        if t % 20 == 0:          # an exact tie (the same atom twice) and an all-zero centroid
            branch.insert(rng.randrange(len(branch)), _atom(999, [0.0] * 1024))
            branch.append(branch[rng.randrange(len(branch))])
        yield t, branch


def test_ac1_same_atom_as_the_original_on_400_random_branches():
    for t, branch in _branches():
        assert ec.medoid(branch) is old_medoid(branch), f"branch {t} ({len(branch)} atoms)"


def _six():
    """A fixed 6-atom branch whose medoid is not the first atom; facts so the card has extras."""
    vecs = [[1.0, 0.0, 0.0, 0.2], [0.9, 0.3, 0.1, 0.0], [0.8, 0.2, 0.2, 0.1],
            [0.2, 0.9, 0.1, 0.0], [0.7, 0.1, 0.6, 0.0], [0.1, 0.1, 0.1, 1.0]]
    heads = ["KPK periksa Budi soal dana Rp45 M", "KPK tahan Budi pada 20 November 2026",
             "Budi diperiksa KPK 8 jam terkait Rp 45 miliar", "Sidang Budi digelar 20 November 2026",
             "KPK sita 3 mobil milik Budi", "Pengacara Budi bantah dana Rp 45 miliar"]
    atoms = []
    for i, (vec, head) in enumerate(zip(vecs, heads)):
        art = ec.Article(100 + i, T0 + timedelta(hours=6 * i), head, f"{head}. Pemeriksaan berlangsung.",
                         {1: "KPK", 2: "Budi", 10 + i % 3: f"Saksi {i % 3}"})
        atoms.append(ec.Atom(f"1:{100 + i}", [art], vec))
    return atoms


def test_ac2_exact_ties_go_to_the_first_and_card_and_key_unchanged():
    tied = [_atom(i, v) for i, v in enumerate(([1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]))]
    assert ec.medoid(tied) is tied[0]
    assert ec.medoid(tied[::-1]) is tied[2]
    six = _six()
    assert repr(ec.build_card(six)) == GOLDEN_CARD
    key, _ = event_judge.pair_key(six[:3], six[3:])
    assert key == GOLDEN_KEY


def test_ac3_300_atoms_in_under_2_seconds():
    gen = np.random.RandomState(300)
    branch = [_atom(i, gen.standard_normal(1024).tolist()) for i in range(300)]
    start = time.perf_counter()
    ec.medoid(branch)
    assert time.perf_counter() - start < 2.0


# taken with the pre-change medoid (atom 2 of six; atoms 2 and 4 for the pair's two branches)
GOLDEN_CARD = ("Card(span='2026-11-20..2026-11-21', atom_count=6, headline='Budi diperiksa KPK 8 jam terkait Rp 45 "
               "miliar', lead='Budi diperiksa KPK 8 jam terkait Rp 45 miliar. Pemeriksaan berlangsung.', "
               "entities=[(1, 'KPK'), (2, 'Budi'), (12, 'Saksi 2'), (10, 'Saksi 0'), (11, 'Saksi 1')], "
               "dates=[(20, 11, '20 November 2026')], numbers=[('8', 'jam', '8 jam'), ('45', 'miliar', '45 miliar')], "
               "card_truncation=False)")
GOLDEN_KEY = (102, 104, "card_v1:a8c9acbe48e9")
