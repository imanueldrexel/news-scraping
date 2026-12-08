"""SYS-238 (#518, ADR-036 decision 3): moments as judge-approved parents of atoms; the tree proposes, the judge
approves.

Every atom starts as a branch. In rounds, every branch proposes its single nearest offered merge (cosine distance of
the branches' centroids, the mean of their atoms' centroids); the round's proposals are judged nearest-first, then
recomputed. A branch merged in a round waits for the next. The injected judge reads the two branch cards
(`event_card.build_card`); a branch-level veto on those cards refuses without a call. Only "same" builds a parent;
"different", "unsure" or a veto is a cannot-link between every atom of the two branches, so they are never joined
later and the next-nearest merge is tried. Nothing is joined by transitive closure: each parent is one approved
branch-vs-branch comparison.

A merge is offered only when the later branch starts within GAP_HOURS of the earlier one's latest article and the
parent would span at most SPAN_DAYS. A judge that raises (BudgetSpent for a spent budget) stops the run: its
untried merges stay separate moments, over-split but never mixed, and `proposals_left` counts them.

SYS-260 (#550, ADR-036 build lane 2/5): the production formation is SYS-252's arm `central_anchor_c000`
(`form_moments_topk`): each atom proposes its TOPK nearest offered atoms within PROPOSAL_MAX_DIST, the edges are
judged nearest-first over branch cards, and a pair with no shared anchor or a card veto is refused without a call.
Its judge reads the two branches (it builds their cards and keys its cache by them). Event ids carry forward by a
Hungarian match on member Jaccard (`carry_ids`); a moment with no new member for FREEZE_DAYS is frozen (`frozen`)."""
from datetime import date, timedelta
from typing import Callable, Dict, FrozenSet, List, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np

from newscrawler.core import event_card

GAP_HOURS = 72
SPAN_DAYS = 7
VERDICTS = ("same", "different", "unsure")
TOPK = 8                        # SYS-241 R4: top-k = 8 halves moment mixing against the tree
PROPOSAL_MAX_DIST = 0.095       # SYS-241 R2 e5_large: positives p95 0.0876 < 0.095 < hard negatives p01 0.0958
FREEZE_DAYS = 3                 # ADR-036: a moment with no new member for 3 days is frozen
_EDGE_BLOCK = 1024              # distance-matrix rows computed at once (a corpus-level window runs to ~6k atoms)


class BudgetSpent(Exception):
    """Raised by the judge when the day's timeline budget is spent."""


class Judgment(NamedTuple):
    left: Tuple[str, ...]               # atom ids
    right: Tuple[str, ...]
    verdict: str                        # one of VERDICTS, or "veto:<reason>"


class Run(NamedTuple):
    moments: List[Tuple[event_card.Atom, ...]]      # each moment's atoms are its angles; earliest moment first
    judgments: List[Judgment]
    cannot_links: Set[FrozenSet[str]]               # atom-id pairs never in one moment
    proposals_left: int                             # the stopped round's proposals never judged
    stopped: Optional[str]                          # None when every offered merge was judged


def _span(atoms: Sequence[event_card.Atom]):
    times = [a.published_at for atom in atoms for a in atom.articles]
    return min(times), max(times)


def _offered(x: Sequence[event_card.Atom], y: Sequence[event_card.Atom]) -> bool:
    (sx, ex), (sy, ey) = _span(x), _span(y)
    gap = max(sy - ex, sx - ey)
    return gap <= timedelta(hours=GAP_HOURS) and max(ex, ey) - min(sx, sy) <= timedelta(days=SPAN_DAYS)


def _centroid(atoms: Sequence[event_card.Atom]) -> np.ndarray:
    c = np.mean([np.asarray(a.centroid, dtype=float) for a in atoms], axis=0)
    return c / (np.linalg.norm(c) or 1.0)


def _order(atoms: Sequence[event_card.Atom]) -> Tuple[event_card.Atom, ...]:
    return tuple(sorted(atoms, key=lambda a: (min(x.published_at for x in a.articles), a.atom_id)))


def form_moments(atoms: Sequence[event_card.Atom], judge: Callable[[event_card.Card, event_card.Card], str],
                 target_id: int) -> Run:
    branches: List[Tuple[event_card.Atom, ...]] = [(a,) for a in _order(atoms)]
    cannot: Set[FrozenSet[str]] = set()
    judgments: List[Judgment] = []

    def linked(x, y) -> bool:
        return any(frozenset((a.atom_id, b.atom_id)) in cannot for a in x for b in y)

    while True:
        centroids = [_centroid(b) for b in branches]
        proposals = {}
        for i, x in enumerate(branches):
            best = None
            for j, y in enumerate(branches):
                if i == j or linked(x, y) or not _offered(x, y):
                    continue
                d = 1.0 - float(centroids[i] @ centroids[j])
                if best is None or d < best[0]:
                    best = (d, j)
            if best is not None:
                key = (min(i, best[1]), max(i, best[1]))
                proposals[key] = best[0]
        if not proposals:
            break
        merged: Set[int] = set()
        new: List[Tuple[event_card.Atom, ...]] = []
        ranked = sorted(proposals, key=lambda k: (proposals[k], k))
        for n, (i, j) in enumerate(ranked):
            if i in merged or j in merged:
                continue                                    # recomputed next round
            x, y = branches[i], branches[j]
            ids = (tuple(a.atom_id for a in x), tuple(a.atom_id for a in y))
            card_x, card_y = event_card.build_card(x), event_card.build_card(y)
            reason = event_card.veto(card_x, card_y, target_id)
            if reason is None:
                try:
                    verdict = judge(card_x, card_y)
                    if verdict not in VERDICTS:
                        raise ValueError(f"the judge returned {verdict!r}, not one of {VERDICTS}")
                except BudgetSpent as e:
                    stopped = f"budget_spent: {e}"
                except Exception as e:  # the judge is down: stop, leave the rest split
                    stopped = f"judge_error: {type(e).__name__}: {e}"
                else:
                    stopped = None
                if stopped:
                    rest = [b for k, b in enumerate(branches) if k not in merged]
                    return Run(_moments(rest + new), judgments, cannot, len(ranked) - n, stopped)
            else:
                verdict = f"veto:{reason}"
            judgments.append(Judgment(*ids, verdict))
            if verdict == "same":
                merged |= {i, j}
                new.append(_order(x + y))
            else:
                cannot |= {frozenset((a.atom_id, b.atom_id)) for a in x for b in y}
        branches = _moments([b for k, b in enumerate(branches) if k not in merged] + new)
    return Run(_moments(branches), judgments, cannot, 0, None)


def _moments(branches) -> List[Tuple[event_card.Atom, ...]]:
    return sorted(branches, key=lambda b: (_span(b)[0], b[0].atom_id))


# ---------------------------------------------------------------------------------------------- SYS-260: production

def shared_anchor(card_a: event_card.Card, card_b: event_card.Card, target_id: int) -> bool:
    """True when the cards share a non-target entity or a headline content word (SYS-252's rule). The target's own
    name is no anchor: central-only membership puts it in nearly every headline."""
    from newscrawler.core import story_words
    if ({e for e, _ in card_a.entities} & {e for e, _ in card_b.entities}) - {target_id}:
        return True
    target_words = {w for card in (card_a, card_b) for e, name in card.entities if e == target_id
                    for w in story_words.content_words(name)}
    return bool((set(story_words.content_words(card_a.headline)) - target_words)
                & (set(story_words.content_words(card_b.headline)) - target_words))


def proposal_edges(ordered: Sequence[event_card.Atom], k: int = TOPK,
                   max_dist: float = PROPOSAL_MAX_DIST) -> Dict[Tuple[int, int], float]:
    """(i, j) -> cosine distance for each atom's k nearest offered atoms within `max_dist`, both directions kept."""
    n = len(ordered)
    if n < 2:
        return {}
    mat = np.asarray([_centroid((a,)) for a in ordered], dtype=float)
    spans = [_span((a,)) for a in ordered]
    start = np.asarray([s.timestamp() for s, _ in spans])
    end = np.asarray([e.timestamp() for _, e in spans])
    gap, width = GAP_HOURS * 3600.0, SPAN_DAYS * 86400.0
    edges: Dict[Tuple[int, int], float] = {}
    for lo in range(0, n, _EDGE_BLOCK):
        dist = np.clip(1.0 - mat[lo:lo + _EDGE_BLOCK] @ mat.T, 0.0, 2.0)
        for r in range(dist.shape[0]):
            i = lo + r
            near = dist[r] <= max_dist
            near[i] = False
            js = np.nonzero(near)[0]
            if not len(js):
                continue
            offered = ((np.maximum(start[js] - end[i], start[i] - end[js]) <= gap)
                       & (np.maximum(end[js], end[i]) - np.minimum(start[js], start[i]) <= width))
            for d, j in sorted((float(dist[r, j]), int(j)) for j in js[offered])[:k]:
                key = (min(i, j), max(i, j))
                if key not in edges or d < edges[key]:
                    edges[key] = d
    return edges


def components(atoms: Sequence[event_card.Atom], k: int = TOPK,
               max_dist: float = PROPOSAL_MAX_DIST) -> List[List[event_card.Atom]]:
    """The atoms split into the connected components of the top-k edge graph; `form_moments_topk` on each one gives
    the same moments as on all of them, so a night can judge the components in parallel."""
    ordered = _order(atoms)
    parent = list(range(len(ordered)))

    def root(u: int) -> int:
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u

    for i, j in proposal_edges(ordered, k, max_dist):
        parent[root(i)] = root(j)
    groups: Dict[int, List[event_card.Atom]] = {}
    for i, atom in enumerate(ordered):
        groups.setdefault(root(i), []).append(atom)
    return list(groups.values())


def _n_articles(branch: Sequence[event_card.Atom]) -> int:
    return sum(len(atom.articles) for atom in branch)


def form_moments_topk(atoms: Sequence[event_card.Atom], judge: Callable[[Tuple, Tuple], str], target_id: int,
                      k: int = TOPK, max_dist: float = PROPOSAL_MAX_DIST, max_articles: Optional[int] = None) -> Run:
    """SYS-252's arm: top-k edges judged nearest-first. A card veto or no shared anchor refuses without a call; only
    "same" joins two branches, anything else is a cannot-link. A judge that raises stops the run and leaves the
    rest split. `max_articles` (SYS-266, research only; None in production) is a hard cap on a moment's articles: a
    merge that would exceed it is neither asked nor made a cannot-link."""
    ordered = _order(atoms)
    if len(ordered) <= 1:
        return Run([(a,) for a in ordered], [], set(), 0, None)
    edges = proposal_edges(ordered, k, max_dist)
    branch_of = {a.atom_id: (a,) for a in ordered}
    cannot: Set[FrozenSet[str]] = set()
    judgments: List[Judgment] = []

    def linked(x, y) -> bool:
        return any(frozenset((u.atom_id, v.atom_id)) in cannot for u in x for v in y)

    def branches() -> List[Tuple[event_card.Atom, ...]]:
        return _moments(list({id(b): b for b in branch_of.values()}.values()))

    ranked = sorted(edges, key=lambda pair: (edges[pair], pair))
    for n, (i, j) in enumerate(ranked):
        x, y = branch_of[ordered[i].atom_id], branch_of[ordered[j].atom_id]
        if x is y or linked(x, y) or not _offered(x, y):
            continue
        if max_articles is not None and _n_articles(x) + _n_articles(y) > max_articles:
            continue
        card_x, card_y = event_card.build_card(x), event_card.build_card(y)
        reason = event_card.veto(card_x, card_y, target_id)
        if reason is None and not shared_anchor(card_x, card_y, target_id):
            reason = "no_shared_anchor"
        if reason is None:
            try:
                verdict = judge(x, y)
                if verdict not in VERDICTS:
                    raise ValueError(f"the judge returned {verdict!r}, not one of {VERDICTS}")
            except BudgetSpent as e:
                return Run(branches(), judgments, cannot, len(ranked) - n, f"budget_spent: {e}")
            except Exception as e:  # the judge is down: stop, leave the rest split
                return Run(branches(), judgments, cannot, len(ranked) - n, f"judge_error: {type(e).__name__}: {e}")
        else:
            verdict = f"veto:{reason}"
        judgments.append(Judgment(tuple(a.atom_id for a in x), tuple(a.atom_id for a in y), verdict))
        if verdict == "same":
            merged = _order(x + y)
            for a in merged:
                branch_of[a.atom_id] = merged
        else:
            cannot |= {frozenset((u.atom_id, v.atom_id)) for u in x for v in y}
    return Run(branches(), judgments, cannot, 0, None)


def carry_ids(previous: Dict[int, FrozenSet[int]], moments: Sequence[FrozenSet[int]]) -> List[Optional[int]]:
    """Each moment's event id from the events it overlaps: the assignment that maximises total member Jaccard
    (Hungarian); a moment that shares no member with an event left to it gets None (a new event)."""
    from scipy.optimize import linear_sum_assignment
    ids = sorted(previous)
    out: List[Optional[int]] = [None] * len(moments)
    if not ids or not moments:
        return out
    score = np.zeros((len(moments), len(ids)))
    for r, members in enumerate(moments):
        for c, event_id in enumerate(ids):
            union = len(members | previous[event_id])
            score[r, c] = len(members & previous[event_id]) / union if union else 0.0
    for r, c in zip(*linear_sum_assignment(score, maximize=True)):
        if score[r, c] > 0:
            out[r] = ids[c]
    return out


def frozen(last_dates: Dict[int, date], day: date) -> Set[int]:
    """The events whose latest member is FREEZE_DAYS or more before `day`: never judged or re-formed again."""
    return {event_id for event_id, last in last_dates.items() if last is not None and (day - last).days >= FREEZE_DAYS}
