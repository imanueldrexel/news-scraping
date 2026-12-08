"""SYS-238 (#518, ADR-036 decision 2) & SYS-249 (#534): an entity's articles as atoms, pure by construction.

Complete linkage over the articles' cosine distances, cut at `cut`, so every pair inside an atom is within the cut
and no bridge article can chain two events. A pair that a hard veto refuses (more than `max_span_hours` apart,
conflicting absolute dates, a key number that conflicts by value, disjoint non-target entities; `event_card.veto` on
each article's full facts) is placed further apart than any cut, so no atom holds both. `filter_evorg2` excludes
market-wrap / commodity-price / economic-data template articles (SYS-234 rule). Both helpers are pure."""
from typing import List, Mapping, Optional, Sequence

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from newscrawler.core import event_card

_VETOED = 4.0                   # beyond the largest cosine distance (2), so beyond every cut
DEFAULT_MAX_SPAN_HOURS = 72.0   # ADR-036: atoms never span > 72 h (SYS-249)
EXCLUDED_EVENT_TYPES = frozenset({"market_movement", "commodity_price", "economic_data"})


def is_evorg2_excluded(event_type: Optional[str]) -> bool:
    """True when `event_type` is a recurring market-wrap / commodity-price / data-release template (SYS-249)."""
    return event_type in EXCLUDED_EVENT_TYPES


def filter_evorg2(articles: Sequence, event_types: Optional[Mapping[int, Optional[str]]] = None) -> List:
    """Exclude articles whose event_type is in EXCLUDED_EVENT_TYPES (`evorg2` rule, SYS-234/SYS-249)."""
    out = []
    for article in articles:
        et = event_types.get(article.sitemap_id) if event_types is not None else getattr(article, "event_type", None)
        if not is_evorg2_excluded(et):
            out.append(article)
    return out


def pairwise_distances(articles: Sequence[event_card.Article], vectors: Sequence[Sequence[float]], cut: float,
                       target_id: int, max_span_hours: Optional[float] = DEFAULT_MAX_SPAN_HOURS) -> np.ndarray:
    """Pairwise cosine distances with time-span (> max_span_hours) and fact-vetoed pairs set to `_VETOED`."""
    if len(articles) != len(vectors):
        raise ValueError(f"{len(articles)} articles but {len(vectors)} vectors")
    if not 0 <= cut < 2:
        raise ValueError(f"a cosine-distance cut is in [0, 2), not {cut}")
    if max_span_hours is not None and max_span_hours < 0:
        raise ValueError(f"max_span_hours must be >= 0 or None, not {max_span_hours}")
    if not articles:
        return np.zeros((0, 0), dtype=float)
    matrix = np.asarray(vectors, dtype=float)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not norms.all():
        raise ValueError("an article has a zero vector")
    unit = matrix / norms
    distance = np.clip(1.0 - unit @ unit.T, 0.0, 2.0)
    if max_span_hours is not None and len(articles) > 1:
        times = np.fromiter((a.published_at.timestamp() for a in articles), dtype=float, count=len(articles))
        distance[np.abs(times[:, None] - times[None, :]) > max_span_hours * 3600.0] = _VETOED
    # Only pairs within `cut` can merge under complete linkage, so skip expensive card vetoes on distant pairs
    ii, jj = np.where(np.triu(distance <= cut, k=1))
    cards = {}
    for i, j in zip(ii.tolist(), jj.tolist()):
        if i not in cards:
            cards[i] = event_card.build_card([event_card.Atom(str(articles[i].sitemap_id), [articles[i]], vectors[i])])
        if j not in cards:
            cards[j] = event_card.build_card([event_card.Atom(str(articles[j].sitemap_id), [articles[j]], vectors[j])])
        if event_card.veto(cards[i], cards[j], target_id):
            distance[i, j] = distance[j, i] = _VETOED
    distance = (distance + distance.T) / 2
    np.fill_diagonal(distance, 0.0)
    return distance


def build_atoms(articles: Sequence[event_card.Article], vectors: Sequence[Sequence[float]], cut: float,
                target_id: int, max_span_hours: Optional[float] = DEFAULT_MAX_SPAN_HOURS) -> List[event_card.Atom]:
    """The articles' atoms, ordered by their earliest article; an atom's id is its earliest article's sitemap_id."""
    if len(articles) != len(vectors):
        raise ValueError(f"{len(articles)} articles but {len(vectors)} vectors")
    if not 0 <= cut < 2:
        raise ValueError(f"a cosine-distance cut is in [0, 2), not {cut}")
    if max_span_hours is not None and max_span_hours < 0:
        raise ValueError(f"max_span_hours must be >= 0 or None, not {max_span_hours}")
    if not articles:
        return []
    matrix = np.asarray(vectors, dtype=float)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not norms.all():
        raise ValueError("an article has a zero vector")
    if cut == 0.0:
        # scipy fcluster(t=0.0) merges exact-0-distance pairs; cut=0.0 is the strict singleton-atoms baseline
        atoms = [event_card.Atom(atom_id=f"atom-{a.sitemap_id}", articles=[a], centroid=v.tolist())
                 for a, v in zip(articles, matrix)]
        return sorted(atoms, key=lambda a: (a.articles[0].published_at, a.articles[0].sitemap_id))
    distance = pairwise_distances(articles, vectors, cut, target_id, max_span_hours=max_span_hours)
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
