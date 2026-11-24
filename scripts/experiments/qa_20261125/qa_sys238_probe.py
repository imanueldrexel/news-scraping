"""QA 2026-11-25, SYS-238: probe HEAD where the acceptance tests' fixtures do not reach (the two surviving mutants).
(1) AC1 over 200 random draws: every pair inside an atom is within the cut (complete), and how often average linkage
    would break it on the same draws (is the survivor a real test gap?).
(2) AC5 with a two-atom branch: an atom 70 h after the branch's latest atom (130 h after its first) is offered; one
    80 h after the latest is not. Pure; no DB, no model.  Usage: venv\\Scripts\\python.exe <this file>"""
import math
import os
import random
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from newscrawler.core import event_card as ec  # noqa: E402
from newscrawler.core import event_atoms, event_moments  # noqa: E402

T0 = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)


def unit(deg):
    return [math.cos(math.radians(deg)), math.sin(math.radians(deg))]


def art(sid, hours=0.0):
    return ec.Article(sitemap_id=sid, published_at=T0 + timedelta(hours=hours), headline=f"J{sid}", lead="",
                      entities={1: "KPK"})


def cos_d(a, b):
    a, b = np.asarray(a), np.asarray(b)
    return 1 - a @ b / (np.linalg.norm(a) * np.linalg.norm(b))


head_bad = avg_bad = 0
for seed in range(200):
    rng = random.Random(seed)
    vecs = [unit(rng.uniform(0, 360)) for _ in range(25)]
    arts = [art(1000 + i) for i in range(25)]
    cut = 1 - math.cos(math.radians(25))
    atoms = event_atoms.build_atoms(arts, vecs, cut, 1)
    by = {a.sitemap_id: v for a, v in zip(arts, vecs)}
    if any(cos_d(by[x.sitemap_id], by[y.sitemap_id]) > cut + 1e-9 for at in atoms for x in at.articles
           for y in at.articles):
        head_bad += 1
    d = np.clip(1 - np.asarray(vecs) @ np.asarray(vecs).T, 0, 2)
    np.fill_diagonal(d, 0)
    labels = fcluster(linkage(squareform(d, checks=False), method="average"), t=cut, criterion="distance")
    if any(labels[i] == labels[j] and d[i, j] > cut + 1e-9 for i in range(25) for j in range(i + 1, 25)):
        avg_bad += 1
print(f"(1) AC1 complete linkage at HEAD: {head_bad} of 200 draws put a pair beyond the cut in one atom; "
      f"average linkage would on {avg_bad} of 200")


def atom(name, deg, hours):
    return ec.Atom(atom_id=name, articles=[art(abs(hash(name)) % 100000, hours)], centroid=unit(deg))


class Judge:
    def __init__(self):
        self.calls = []

    def __call__(self, a, b):
        self.calls.append((a.atom_count, b.atom_count))
        return "same"


for c_hours, expect in ((130, "offered"), (140, "not offered")):
    j = Judge()
    run = event_moments.form_moments([atom("A", 0, 0), atom("B", 1, 60), atom("C", 30, c_hours)], j, 1)
    names = sorted(sorted(a.atom_id for a in m) for m in run.moments)
    offered = any(set(c) == {1, 2} for c in j.calls)
    print(f"(2) AC5 C at {c_hours} h ({c_hours - 60} h after branch A+B's latest, {c_hours} h after its first): "
          f"parent-vs-C {'offered' if offered else 'not offered'} (expected {expect}); moments {names}")
