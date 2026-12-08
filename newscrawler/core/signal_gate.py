"""ADR-009 gate (architecture, "Gate computation"). Pure.

Candidates of one trigger move together, so the gate counts trigger events, not candidates (ADR-009 R4)."""
from collections import OrderedDict
from math import comb
from typing import Hashable, List, NamedTuple, Optional, Sequence

import numpy as np

MIN_RATIO = 1.2
MIN_EVENTS = 50
MAX_P = 0.0125              # 0.05 over the four windows
DIRECTION_MAX_P = 0.05
RESAMPLES = 10_000
SEED = 0
_CHUNK = 1_000              # resamples drawn at a time, so a long history does not hold n x 10,000 indices


class Observation(NamedTuple):
    event: Hashable         # (trigger entity, trading day)
    ret: float              # the candidate's signed window return
    base: float             # its matched baseline: the mean |window return| of the baseline stocks
    hint: int               # -1, 0, +1


class Event(NamedTuple):
    key: Hashable
    value: float            # mean |ret| of its candidates
    baseline: float         # mean |base| of its candidates
    signed: float           # mean ret
    hint: int


class GateResult(NamedTuple):
    events: int
    statistic: Optional[float]
    p: Optional[float]
    passed: bool
    direction_events: int
    direction_accuracy: Optional[float]
    direction_p: Optional[float]


def events(observations: Sequence[Observation]) -> List[Event]:
    grouped: "OrderedDict[Hashable, List[Observation]]" = OrderedDict()
    for o in observations:
        grouped.setdefault(o.event, []).append(o)
    return [Event(key, float(np.mean([abs(o.ret) for o in obs])), float(np.mean([abs(o.base) for o in obs])),
                  float(np.mean([o.ret for o in obs])), obs[0].hint) for key, obs in grouped.items()]


def _bootstrap_p(values: np.ndarray, baselines: np.ndarray, resamples: int, seed: int) -> float:
    """One-sided: the share of event resamples whose statistic is not above 1 (no effect)."""
    rng = np.random.default_rng(seed)
    n, at_most_one, done = len(values), 0, 0
    while done < resamples:
        k = min(_CHUNK, resamples - done)
        idx = rng.integers(0, n, size=(k, n))
        at_most_one += int(np.sum(values[idx].mean(axis=1) <= baselines[idx].mean(axis=1)))
        done += k
    return (at_most_one + 1) / (resamples + 1)


def gate(evts: Sequence[Event], resamples: int = RESAMPLES, seed: int = SEED) -> GateResult:
    """Statistic = mean event value / mean event baseline; passes at >= MIN_RATIO, >= MIN_EVENTS events and a
    bootstrap p < MAX_P. Direction: the share of hinted events whose mean signed return has the hint's sign,
    one-sided binomial against 0.5."""
    n = len(evts)
    if n == 0:
        return GateResult(0, None, None, False, 0, None, None)
    values = np.array([e.value for e in evts])
    baselines = np.array([e.baseline for e in evts])
    statistic = float(values.mean() / baselines.mean())
    p = _bootstrap_p(values, baselines, resamples, seed)
    hinted = [e for e in evts if e.hint and e.signed]
    hits = sum(1 for e in hinted if (e.signed > 0) == (e.hint > 0))
    m = len(hinted)
    direction_p = sum(comb(m, k) for k in range(hits, m + 1)) / 2 ** m if m else None
    return GateResult(n, statistic, p, statistic >= MIN_RATIO and n >= MIN_EVENTS and p < MAX_P,
                      m, hits / m if m else None, direction_p)
