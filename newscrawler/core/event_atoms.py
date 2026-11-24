"""SYS-238 (#518, ADR-036 decision 2): an entity's articles as atoms, pure by construction.

Complete linkage over the articles' cosine distances, cut at `cut` (SYS-240 R3 sets it), so every pair inside an
atom is within the cut and no bridge article can chain two events. A pair that a hard veto refuses (conflicting
absolute dates, a key number that conflicts by value, disjoint non-target entities; `event_card.veto` on each
article's full facts) is placed further apart than any cut, so no atom holds both. `build_atoms` is pure."""
from typing import List, Sequence

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from newscrawler.core import event_card

_VETOED = 4.0                   # beyond the largest cosine distance (2), so beyond every cut


def build_atoms(articles: Sequence[event_card.Article], vectors: Sequence[Sequence[float]], cut: float,
                target_id: int) -> List[event_card.Atom]:
    """The articles' atoms, ordered by their earliest article; an atom's id is its earliest article's sitemap_id."""
    if len(articles) != len(vectors):
        raise ValueError(f"{len(articles)} articles but {len(vectors)} vectors")
    if not 0 <= cut < 2:
        raise ValueError(f"a cosine-distance cut is in [0, 2), not {cut}")
    if not articles:
        return []
    matrix = np.asarray(vectors, dtype=float)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not norms.all():
        raise ValueError("an article has a zero vector")
    unit = matrix / norms
    distance = np.clip(1.0 - unit @ unit.T, 0.0, 2.0)
    cards = [event_card.build_card([event_card.Atom(str(a.sitemap_id), [a], v)]) for a, v in zip(articles, vectors)]
    for i in range(len(articles)):
        for j in range(i + 1, len(articles)):
            if event_card.veto(cards[i], cards[j], target_id):
                distance[i, j] = distance[j, i] = _VETOED
    distance = (distance + distance.T) / 2
    np.fill_diagonal(distance, 0.0)
    if len(articles) == 1:
        labels = [1]
    else:
        labels = fcluster(linkage(squareform(distance, checks=False), method="complete"), t=cut, criterion="distance")

    members = {}
    for label, article, vector in zip(labels, articles, matrix):
        members.setdefault(label, []).append((article, vector))
    atoms = []
    for group in members.values():
        group.sort(key=lambda m: (m[0].published_at, m[0].sitemap_id))
        atoms.append(event_card.Atom(atom_id=f"atom-{group[0][0].sitemap_id}", articles=[a for a, _ in group],
                                     centroid=np.mean([v for _, v in group], axis=0).tolist()))
    return sorted(atoms, key=lambda a: (a.articles[0].published_at, a.articles[0].sitemap_id))
