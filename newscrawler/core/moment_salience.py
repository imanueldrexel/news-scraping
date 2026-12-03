"""SYS-261 (#551, ADR-036 build lane 3/5): moment salience scoring and deterministic display selection.

Formula and display rules from `reports/Entity timeline event salience.md`:
  S = ln(1 + V) * F_div * F_burst * F_ret
  Display: <= 1 moment per entity per day; keep top 3 per ISO week + >= p90, capped at <= 12 per calendar month.
"""
import math
from datetime import date
from typing import Dict, List, Mapping, NamedTuple, Sequence, Set, Tuple

import numpy as np

OUTLET_CAP = 3
ALPHA = 2000.0
BURST_RATIO = 2.0
BASELINE_DAYS = 28
WEEK_TOP_K = 3
P90_QUANTILE = 0.90
MONTH_CAP = 12


class Candidate(NamedTuple):
    event_id: int
    event_date: date
    salience: float


def volume(outlet_counts: Mapping[str, int]) -> int:
    """Canonical article volume capped at OUTLET_CAP per outlet."""
    return sum(min(int(c), OUTLET_CAP) for _, c in sorted(outlet_counts.items()) if c > 0)


def diversity_factor(outlet_counts: Mapping[str, int]) -> float:
    """Effective outlet diversity factor D_eff / (D_eff + 1); 1 outlet -> 0.5, 3 equal -> 0.75."""
    counts = [int(c) for _, c in sorted(outlet_counts.items()) if c > 0]
    total = sum(counts)
    if total <= 0:
        return 0.0
    entropy = -sum((c / total) * math.log(c / total) for c in counts)
    d_eff = math.exp(entropy)
    return d_eff / (d_eff + 1.0)


def burst_factor(cluster_days: Sequence[Tuple[int, int]], baseline_r: int, baseline_d: int, p_global: float) -> float:
    """Kleinberg binomial burst F_burst = 1 + ln(1 + B) against the entity's shrunk 28-day baseline."""
    if not cluster_days:
        return 1.0
    p_hat = (max(0, baseline_r) + ALPHA * max(0.0, p_global)) / (max(0, baseline_d) + ALPHA)
    if p_hat <= 0.0:
        return 1.0
    p0 = min(max(p_hat, 1e-12), 1.0 - 1e-12)
    p1 = min(max(BURST_RATIO * p_hat, 1e-12), 1.0 - 1e-12)
    if p1 <= p0:
        return 1.0
    log_odds_1 = math.log(p1 / p0)
    log_odds_0 = math.log((1.0 - p1) / (1.0 - p0))
    b = 0.0
    for r, d in cluster_days:
        if d <= 0:
            continue
        rc = min(max(0, int(r)), int(d))
        ll_diff = rc * log_odds_1 + (int(d) - rc) * log_odds_0
        if ll_diff > 0.0:
            b += ll_diff
    return 1.0 + math.log1p(b)


def retrospective_factor(refer_back_outlets: int = 0) -> float:
    """Retrospective factor F_ret = 1 + ln(1 + M)."""
    return 1.0 + math.log1p(max(0, int(refer_back_outlets)))


def score(outlet_counts: Mapping[str, int], *, cluster_days: Sequence[Tuple[int, int]] = (),
          baseline_r: int = 0, baseline_d: int = 0, p_global: float = 0.0, refer_back_outlets: int = 0) -> float:
    """Multiplicative event salience S = ln(1 + V) * F_div * F_burst * F_ret."""
    v = volume(outlet_counts)
    if v <= 0:
        return 0.0
    return (
        math.log1p(v)
        * diversity_factor(outlet_counts)
        * burst_factor(cluster_days, baseline_r, baseline_d, p_global)
        * retrospective_factor(refer_back_outlets)
    )


def select_shown(candidates: Sequence[Candidate], *, week_top_k: int = WEEK_TOP_K,
                 p90_quantile: float = P90_QUANTILE, month_cap: int = MONTH_CAP) -> Set[int]:
    """Deterministic display selection: <= 1/day, top `week_top_k`/ISO week + >= p90, <= `month_cap`/month."""
    if not candidates:
        return set()

    by_day: Dict[date, List[Candidate]] = {}
    for c in candidates:
        by_day.setdefault(c.event_date, []).append(c)
    day_winners = [min(group, key=lambda c: (-c.salience, c.event_id)) for _, group in sorted(by_day.items())]

    p90 = float(np.percentile([c.salience for c in day_winners], p90_quantile * 100.0))

    by_week: Dict[Tuple[int, int], List[Candidate]] = {}
    for c in day_winners:
        iso = c.event_date.isocalendar()
        by_week.setdefault((iso[0], iso[1]), []).append(c)

    kept_week: List[Candidate] = []
    for _, group in sorted(by_week.items()):
        ranked = sorted(group, key=lambda c: (-c.salience, c.event_id))
        top_ids = {c.event_id for c in ranked[:week_top_k]}
        for c in ranked:
            if c.event_id in top_ids or c.salience >= p90:
                kept_week.append(c)

    by_month: Dict[Tuple[int, int], List[Candidate]] = {}
    for c in kept_week:
        by_month.setdefault((c.event_date.year, c.event_date.month), []).append(c)

    shown: Set[int] = set()
    for _, group in sorted(by_month.items()):
        ranked = sorted(group, key=lambda c: (-c.salience, c.event_id))
        for c in ranked[:month_cap]:
            shown.add(c.event_id)
    return shown
