"""SYS-239 (#519, ADR-036 "Budget and rationing"; guardrails spec §1, as amended): the timeline judge's fair-share
daily budget, "any-uncapped gate + primary-entity debit".

The tree proposes merges in rounds (`event_moments`); each round's proposals go to `Scheduler.run_round`, taken by
pair salience (the max of the two branches). A proposal is judged while any of its gate entities -- a central
PERSON or ORGANIZATION with a timeline, never a LOCATION -- has spent under `share` x `cap`; the call's actual cost
is debited once, to the most prominent eligible gate entity (a cache hit costs $0). Otherwise it waits in the
deferred queue, which is drained after the round in salience order, share ignored, so a quiet day wastes nothing.
Once spend reaches the cap no call is made; the run stops and the rest stays split. A capped mega-entity's pairs
still go ahead when charged to an uncapped co-entity: measured by `tail_entity_coverage`, not fixed (ADR-036)."""
from collections import defaultdict
from typing import Callable, Dict, NamedTuple, Optional, Sequence, Set

from newscrawler.core.constants import TIMELINE_DAILY_COST_LIMIT_USD, TIMELINE_ENTITY_SHARE

GATE_TYPES = ("PERSON", "ORGANIZATION")
TAIL_MENTIONS = 1000            # an entity under this many mentions is a tail page (tail_entity_coverage)


class PairEntity(NamedTuple):
    entity_id: int
    entity_type: str
    central: bool               # central to either branch
    has_timeline: bool          # at or above the timeline floor
    prominence: float           # its salience within the two branches
    mentions: int


class Proposal(NamedTuple):
    pair_id: str
    left_salience: float
    right_salience: float
    entities: Sequence[PairEntity]

    @property
    def salience(self) -> float:
        return max(self.left_salience, self.right_salience)


class JudgeCall(NamedTuple):
    verdict: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    cached: bool                # a cache hit: no call was made


class Report(NamedTuple):
    spend: float
    cap_deferrals_count: int
    tail_entity_coverage: Optional[float]       # None when no tail entity had queued work
    deferred_drain_ratio: Optional[float]       # None when nothing was deferred
    stopped: Optional[str]                      # None while spend is under the cap


def gate_entities(proposal: Proposal):
    gate = [e for e in proposal.entities if e.central and e.has_timeline and e.entity_type in GATE_TYPES]
    if not gate:
        raise ValueError(f"proposal {proposal.pair_id} has no gate entity (a central PERSON/ORGANIZATION "
                         f"with a timeline)")
    return gate


class Scheduler:
    """One run's budget across its rounds. `log_usage(model_key, input_tokens, output_tokens, usd)`."""

    def __init__(self, log_usage: Callable, cap: float = TIMELINE_DAILY_COST_LIMIT_USD,
                 share: float = TIMELINE_ENTITY_SHARE):
        self.cap, self.share, self.log_usage = cap, share, log_usage
        self.spent = 0.0
        self.entity_spent: Dict[int, float] = defaultdict(float)
        self.deferrals = self.drained = 0
        self.tail_queued: Set[int] = set()
        self.tail_judged: Set[int] = set()
        self.stopped: Optional[str] = None

    def _judge(self, proposal: Proposal, pool, judge: Callable[[Proposal], JudgeCall]) -> str:
        call = judge(proposal)
        if not call.cached:
            self.spent += call.cost_usd
            primary = max(pool, key=lambda e: (e.prominence, -e.entity_id))
            self.entity_spent[primary.entity_id] += call.cost_usd
            self.log_usage(f"timeline:{call.model}", call.input_tokens, call.output_tokens, call.cost_usd)
        self.tail_judged |= {e.entity_id for e in gate_entities(proposal) if e.mentions < TAIL_MENTIONS}
        return call.verdict

    def _at_cap(self) -> bool:
        if self.spent >= self.cap:
            self.stopped = f"daily cap reached: ${self.spent:.4f} of ${self.cap:.2f}"
        return self.stopped is not None

    def run_round(self, proposals: Sequence[Proposal], judge: Callable[[Proposal], JudgeCall]) -> Dict[str, str]:
        """The verdict of each proposal judged this round, by pair_id; an unjudged one is absent."""
        ranked = sorted(proposals, key=lambda p: (-p.salience, p.pair_id))
        gates = {p.pair_id: gate_entities(p) for p in ranked}
        self.tail_queued |= {e.entity_id for g in gates.values() for e in g if e.mentions < TAIL_MENTIONS}
        share_usd = self.share * self.cap
        verdicts: Dict[str, str] = {}
        deferred = []
        for p in ranked:
            if self._at_cap():
                return verdicts
            eligible = [e for e in gates[p.pair_id] if self.entity_spent.get(e.entity_id, 0.0) < share_usd]
            if not eligible:
                deferred.append(p)
                self.deferrals += 1
                continue
            verdicts[p.pair_id] = self._judge(p, eligible, judge)
        for p in deferred:
            if self._at_cap():
                return verdicts
            verdicts[p.pair_id] = self._judge(p, gates[p.pair_id], judge)
            self.drained += 1
        return verdicts

    def report(self) -> Report:
        return Report(
            spend=self.spent,
            cap_deferrals_count=self.deferrals,
            tail_entity_coverage=len(self.tail_judged & self.tail_queued) / len(self.tail_queued)
            if self.tail_queued else None,
            deferred_drain_ratio=self.drained / self.deferrals if self.deferrals else None,
            stopped=self.stopped,
        )
