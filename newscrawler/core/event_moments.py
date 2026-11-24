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
untried merges stay separate moments, over-split but never mixed, and `proposals_left` counts them."""
from datetime import timedelta
from typing import Callable, FrozenSet, List, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np

from newscrawler.core import event_card

GAP_HOURS = 72
SPAN_DAYS = 7
VERDICTS = ("same", "different", "unsure")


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
