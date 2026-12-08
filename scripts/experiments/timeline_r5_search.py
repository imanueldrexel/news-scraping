"""SYS-249 (#534): ADR-036 dev method search after SYS-241 R5 FAIL.

Sweeps time-bounded atoms (<= 72 h), `evorg2` template exclusion (dropping market_movement, commodity_price,
economic_data), and tighter atom cuts (including <= 0.05 and a 0.00 singleton-atoms baseline) over the frozen
R0 30-entity dev draw, selects the winning method, and evaluates all 5 frozen R5 bars without lowering any bar.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r5_search.py --dev

Read-only on prod tables (`SET TRANSACTION READ ONLY`); spend logged only as `eval:<model>` and capped at
MAX_USD ($3.00). Never overwrites SYS-241's frozen reports or caches. Writes reports/timeline_eval/r5_search_dev.json.
"""
import argparse
import hashlib
import json
import os
import random
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta, timezone
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r4_judge as r4  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402

SEED = 20261124
MAX_USD = 3.00
PURITY_SAMPLE = 100
LABEL_SAMPLE = 118
WIB = timezone(timedelta(hours=7))
CORPUS_TOP_ENTITIES = 101       # ADR-036 landscape: >= 1,000 mentions
CORPUS_MID_ENTITIES = 359       # ADR-036 landscape: 242-999 mentions (460 active total)

FROZEN_SYS241_FILES = (
    "r4_judge_cache.jsonl",
    "r5_gates_dev.json",
    "r5_gates_judge_cache.jsonl",
    "r5_labels_cache.jsonl",
)

SEARCH_REPORT = "r5_search_dev.json"
SEARCH_JUDGE_CACHE = "r5_search_judge_cache.jsonl"
SEARCH_LABEL_CACHE = "r5_search_labels_cache.jsonl"

SWEEP_ARMS = [
    {"name": "tb72_noev_c007",   "max_span_hours": 72.0, "evorg2": False, "cut": 0.07},
    {"name": "tb72_evorg2_c007", "max_span_hours": 72.0, "evorg2": True,  "cut": 0.07},
    {"name": "tb72_evorg2_c005", "max_span_hours": 72.0, "evorg2": True,  "cut": 0.05},
    {"name": "tb72_evorg2_c003", "max_span_hours": 72.0, "evorg2": True,  "cut": 0.03},
    {"name": "tb72_evorg2_c000", "max_span_hours": 72.0, "evorg2": True,  "cut": 0.00},
]


# ---------------------------------------------------------------------------------------------- spend guard & helpers

class SpendTracker:
    """Thread-safe global spend cap across pair judge, panels, and labeler."""

    def __init__(self, max_usd: float = MAX_USD):
        self.max_usd = float(max_usd)
        self.spent = 0.0
        self.reserved = 0.0
        self.lock = threading.Lock()

    def try_reserve(self, est_usd: float, cap_limit: Optional[float] = None) -> bool:
        with self.lock:
            limit = self.max_usd if cap_limit is None else min(self.max_usd, float(cap_limit))
            if self.spent + self.reserved + est_usd > limit + 1e-12:
                return False
            self.reserved += est_usd
            return True

    def settle(self, est_usd: float, actual_usd: float) -> None:
        with self.lock:
            self.reserved = max(0.0, self.reserved - est_usd)
            self.spent += float(actual_usd)

    def remaining(self) -> float:
        with self.lock:
            return max(0.0, self.max_usd - self.spent - self.reserved)


class _BudgetPanel:
    """Wraps a JudgePanel to route uncached calls through SpendTracker without mutating frozen caches."""

    def __init__(self, inner, tracker: SpendTracker, est_per_call: float = 0.002):
        self._inner = inner
        self._tracker = tracker
        self._est = est_per_call
        self._tls = threading.local()
        orig_log = inner.log_usage

        def _wrapped_log(model_key: str, inp: int, out: int, usd: float) -> None:
            if not model_key.startswith("eval:"):
                raise ValueError(f"SYS-249: refusing non-eval usage key {model_key!r}")
            self._tls.call_usd = getattr(self._tls, "call_usd", 0.0) + float(usd)
            orig_log(model_key, inp, out, usd)

        inner.log_usage = _wrapped_log

    @property
    def judges(self):
        return self._inner.judges

    @property
    def cache(self):
        return self._inner.cache

    @property
    def spent(self):
        return self._inner.spent

    @property
    def _lock(self):
        return getattr(self._inner, "_lock", None)

    def judge(self, item: dict, key: str = ""):
        from newscrawler.core.extraction_provider import ProviderQuotaExhausted
        cached = all((j.name, key or self._inner.task.prompt(self._inner.guide_text, item)) in self._inner.cache
                     for j in self._inner.judges)
        if cached:
            return self._inner.judge(item, key=key)
        if not self._tracker.try_reserve(self._est):
            raise ProviderQuotaExhausted("budget_cap")
        self._tls.call_usd = 0.0
        try:
            return self._inner.judge(item, key=key)
        finally:
            self._tracker.settle(self._est, getattr(self._tls, "call_usd", 0.0))


def _sid_hash(sids: Sequence[int]) -> str:
    payload = ",".join(str(s) for s in sorted(sids)).encode("utf-8")
    return hashlib.sha1(payload).hexdigest()[:12]


def _moment_key(prefix: str, entity_id: int, sids: Sequence[int]) -> str:
    return f"{prefix}|{entity_id}|{_sid_hash(sids)}"


def _label_prompt(entity_name: str, articles: Sequence[te.Row]) -> str:
    """Grounded Indonesian label prompt avoiding metadata tags that caused unstated year/outlet leaks in R5."""
    from newscrawler.core import event_card
    lines = "\n".join(
        f"  {k}. {r.title}\n     {' '.join((r.lead or '').split())[:event_card.LEAD_CHARS]}"
        for k, r in enumerate(articles[:8], 1)
    )
    return (
        f"Write ONE short Indonesian timeline label (<= 14 words) naming the single real-world occurrence reported "
        f"by these articles about {entity_name}.\n"
        "Rules: use ONLY names, numbers, dates, and claims explicitly written in the headlines/leads below. "
        "Never invent a year, date, or fact; never name news portals; match the exact verbs/scope stated "
        "(do not exaggerate or extrapolate). Be specific about the event, not a vague topic.\n\n"
        f"Articles:\n{lines}\n\n"
        'Answer JSON only: {"label": "<short Indonesian event label>"}'
    )


def generate_label_tracked(labeler: r4.CachedSingleJudge, tracker: SpendTracker, key: str,
                           entity_name: str, articles: Sequence[te.Row]) -> Tuple[str, bool, Optional[str]]:
    """Generate a moment label with SpendTracker + SYS-241 deterministic fact precheck."""
    fallback = articles[0].title
    with labeler.lock:
        rec = labeler.cache.get(key)
    if rec is None:
        from newscrawler.core import judge_panel as jp
        est = 0.0005
        if not tracker.try_reserve(est):
            return fallback, True, "budget_spent"
        prompt = _label_prompt(entity_name, articles)
        reply = None
        last_err = None
        actual_usd = 0.0
        try:
            for _ in range(2):
                try:
                    reply = labeler.provider.complete(prompt)
                    break
                except Exception as e:
                    last_err = e
            if reply is None:
                return fallback, True, f"error:{type(last_err).__name__}"
            actual_usd = jp._cost(labeler.provider.name, reply.input_tokens, reply.output_tokens)
            raw_label = r5g._extract_label(reply.text)
            rec = {"key": key, "model": labeler.provider.name, "label": raw_label, "cost_usd": actual_usd,
                   "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens}
            with labeler.lock:
                labeler.spent += actual_usd
                labeler.calls += 1
                labeler.log_usage(f"eval:{labeler.provider.name}", reply.input_tokens, reply.output_tokens, actual_usd)
                labeler.cache[key] = rec
                os.makedirs(os.path.dirname(labeler.cache_path), exist_ok=True)
                with open(labeler.cache_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        finally:
            tracker.settle(est, actual_usd)
    cand = rec.get("label", "")
    texts = [f"{r.title}. {r.lead}" for r in articles]
    reason = r5g.label_precheck(cand, texts)
    if reason is not None:
        return fallback, True, reason
    return cand, False, None


# ---------------------------------------------------------------------------------------------- read-only DB load

def load_dev_dataset(db_client, entities: Sequence[dict], vecs: Dict[int, Sequence[float]]):
    """Load R0 dev entity rows and sitemap event_types inside a strictly READ ONLY transaction."""
    from sqlalchemy import text
    rows_by_entity = {}
    rows_by_id = {}
    event_types: Dict[int, Optional[str]] = {}
    with db_client.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for e in entities:
            rows = [r for r in te.load_rows(session, e["entity_id"]) if r.sitemap_id in vecs]
            rows_by_entity[e["entity_id"]] = (e, rows)
            for r in rows:
                rows_by_id[r.sitemap_id] = r
        sids = sorted(rows_by_id)
        if sids:
            for sid, et in session.execute(
                text("SELECT sitemap_id, min(event_type) FROM entity_mentions "
                     "WHERE sitemap_id = ANY(:ids) GROUP BY sitemap_id"),
                {"ids": sids},
            ):
                event_types[int(sid)] = et
    return rows_by_entity, rows_by_id, event_types


# ---------------------------------------------------------------------------------------------- failure breakdown

def _entity_in_lead_ratio(entity_name: str, articles: Sequence[te.Row]) -> float:
    tokens = [w.lower() for w in entity_name.split() if len(w) >= 3]
    if not articles or not tokens:
        return 1.0
    hits = 0
    for r in articles:
        txt = f"{r.title} {r.lead}".lower()
        if any(tok in txt for tok in tokens):
            hits += 1
    return hits / len(articles)


def _panel_reasons(panel, key: str) -> Dict[str, str]:
    out = {}
    for j in panel.judges:
        raw = panel.cache.get((j.name, key))
        if raw:
            try:
                parsed = json.loads(raw)
                out[j.name] = f"{parsed.get('label', '?')}: {parsed.get('why', '')}"
            except ValueError:
                out[j.name] = str(raw)[:120]
    return out


def _purity_breakdown(pur_sample, pur_verdicts, m_panel) -> dict:
    from newscrawler.core import judge_panel as jp
    details = []
    buckets = Counter()
    for m, arts in pur_sample:
        key = _moment_key("r5s_pur", m["entity_id"], m["sids"])
        v = pur_verdicts.get(key)
        if v is None or v.label == "pure":
            continue
        origin = "single_atom" if m["n_atoms"] == 1 else "multi_atom_merge"
        reasons = _panel_reasons(m_panel, key)
        both_mixed = sum(
            jp.parse_answer(jp.MOMENT, m_panel.cache.get((j.name, key))) == "mixed" for j in m_panel.judges
        ) == len(m_panel.judges)
        agreement = "both_mixed" if both_mixed else "judge_split"
        lead_ratio = _entity_in_lead_ratio(m["entity_name"], arts)
        buckets[f"origin:{origin}"] += 1
        buckets[f"agreement:{agreement}"] += 1
        if lead_ratio < 0.5:
            buckets["peripheral_entity_lt50pct"] += 1
        details.append({
            "key": key,
            "entity_name": m["entity_name"],
            "tier": m["tier"],
            "n_atoms": m["n_atoms"],
            "n_articles": m["n_articles"],
            "span_days": m["span_days"],
            "origin": origin,
            "agreement": agreement,
            "entity_in_lead_ratio": round(lead_ratio, 3),
            "reasons": reasons,
        })
    return {"total_mixed": len(details), "buckets": dict(buckets), "cases": details}


def _label_breakdown(labels_out, lbl_verdicts, lbl_panel) -> dict:
    from newscrawler.core import judge_panel as jp
    details = []
    buckets = Counter()
    for key, (m, arts, lbl, ref, why) in labels_out.items():
        v = lbl_verdicts.get(key)
        if v is None or v.label == "supported":
            continue
        reasons = _panel_reasons(lbl_panel, key)
        both_unsup = sum(
            jp.parse_answer(jp.MOMENT_LABEL, lbl_panel.cache.get((j.name, key))) == "unsupported"
            for j in lbl_panel.judges
        ) == len(lbl_panel.judges)
        agreement = "both_unsupported" if both_unsup else "judge_split"
        lead_ratio = _entity_in_lead_ratio(m["entity_name"], arts)
        buckets[f"precheck_refused:{bool(ref)}"] += 1
        buckets[f"agreement:{agreement}"] += 1
        if lead_ratio < 0.5:
            buckets["peripheral_entity_lt50pct"] += 1
        details.append({
            "key": key,
            "entity_name": m["entity_name"],
            "tier": m["tier"],
            "n_articles": m["n_articles"],
            "label": lbl,
            "precheck_refused": bool(ref),
            "refusal_reason": why,
            "agreement": agreement,
            "entity_in_lead_ratio": round(lead_ratio, 3),
            "reasons": reasons,
        })
    return {"total_unsupported": len(details), "buckets": dict(buckets), "cases": details}


# ---------------------------------------------------------------------------------------------- core search runner

def _connected_components(atoms, k: int = r4.TOPK, max_dist: float = r4.PROPOSAL_MAX_DIST):
    """Partition atoms into connected components of the top-k candidate edge graph (exact for form_moments_topk)."""
    from newscrawler.core import event_moments as em
    ordered = em._order(atoms)
    n = len(ordered)
    if n <= 1:
        return [[a] for a in ordered]
    mat = np.asarray([em._centroid((a,)) for a in ordered], dtype=float)
    dmat = np.clip(1.0 - mat @ mat.T, 0.0, 2.0)
    spans = [em._span((a,)) for a in ordered]
    adj = [[] for _ in range(n)]
    for i in range(n):
        sx, ex = spans[i]
        cand_js = np.where((dmat[i] <= max_dist) & (np.arange(n) != i))[0]
        nbrs = []
        for j in cand_js:
            j = int(j)
            sy, ey = spans[j]
            if max(sy - ex, sx - ey) <= timedelta(hours=em.GAP_HOURS) and max(ex, ey) - min(sx, sy) <= timedelta(days=em.SPAN_DAYS):
                nbrs.append((float(dmat[i, j]), j))
        nbrs.sort()
        for _, j in nbrs[:k]:
            adj[i].append(j)
            adj[j].append(i)
    seen = [False] * n
    comps = []
    for start in range(n):
        if seen[start]:
            continue
        stack = [start]
        seen[start] = True
        comp = []
        while stack:
            u = stack.pop()
            comp.append(ordered[u])
            for v in adj[u]:
                if not seen[v]:
                    seen[v] = True
                    stack.append(v)
        comps.append(comp)
    return comps


def _evaluate_arm(arm: dict, rows_by_entity: dict, rows_by_id: dict, event_types: dict, vecs: dict,
                  pair_judge_factory: Callable, m_panel, tracker: SpendTracker,
                  log_usage: Callable, seed: int, purity_sample: int,
                  pair_cap_limit: Optional[float]) -> Tuple[dict, List[dict], List[Tuple[dict, List[te.Row]]]]:
    from datetime import date
    from newscrawler.core import event_atoms, event_moments as em, syndication

    arm_lock = threading.Lock()
    judge_fn, get_pair_spent = pair_judge_factory(tracker, log_usage)
    pair_spent_start = get_pair_spent()
    tier_sim_usd = {"top": 0.0, "mid": 0.0, "tail": 0.0}
    tier_calls = {"top": 0, "mid": 0, "tail": 0}
    max_atom_span_h = 0.0
    total_atoms = sing_atoms = 0

    all_moments = []
    non_singleton = []
    multi_jobs = []
    merge_stopped = 0
    merge_unjudged = 0
    merge_stop_reasons = Counter()

    def _record_moment(eid: int, e: dict, m):
        arts = sorted({art.sitemap_id: rows_by_id[art.sitemap_id] for atom in m for art in atom.articles}.values(),
                      key=lambda r: (r.published_at, r.sitemap_id))
        ds = [r.published_at.astimezone(WIB).date().isoformat() if r.published_at.tzinfo else r.published_at.date().isoformat()
              for r in arts]
        d1, d2 = min(ds), max(ds)
        mrec = {
            "entity_id": eid,
            "entity_name": e["name"],
            "tier": e["tier"],
            "atom_id": m[0].atom_id,
            "n_atoms": len(m),
            "n_articles": len(arts),
            "first_date": d1,
            "last_date": d2,
            "span_days": (date.fromisoformat(d2) - date.fromisoformat(d1)).days,
            "event_date": r5g.compute_event_date(ds),
            "sids": [r.sitemap_id for r in arts],
        }
        all_moments.append(mrec)
        if len(arts) >= 2:
            non_singleton.append((mrec, arts))

    for eid in sorted(rows_by_entity):
        e, rows = rows_by_entity[eid]
        if arm["evorg2"]:
            rows = event_atoms.filter_evorg2(rows, event_types)
        if not rows:
            continue
        groups = syndication.collapse([te.syndication_article(r) for r in rows], rule="minhash")
        canon_ids = {g.canonical.sitemap_id for g in groups}
        crows = [r for r in rows if r.sitemap_id in canon_ids]
        atoms = event_atoms.build_atoms(
            [te.card_article(r) for r in crows],
            [vecs[r.sitemap_id] for r in crows],
            arm["cut"],
            eid,
            max_span_hours=arm["max_span_hours"],
        )
        total_atoms += len(atoms)
        sing_atoms += sum(len(a.articles) == 1 for a in atoms)
        for atom in atoms:
            if len(atom.articles) >= 2:
                times = [a.published_at for a in atom.articles]
                max_atom_span_h = max(max_atom_span_h, (max(times) - min(times)).total_seconds() / 3600.0)
        for comp in _connected_components(atoms, k=r4.TOPK, max_dist=r4.PROPOSAL_MAX_DIST):
            if len(comp) == 1:
                _record_moment(eid, e, tuple(comp))
            else:
                multi_jobs.append((eid, e, comp))

    # Run largest components first across 20 workers to avoid single-entity stragglers
    multi_jobs.sort(key=lambda item: (-len(item[2]), item[0]))

    def _run_component(eid: int, e: dict, comp):
        def _tier_judge(card_a, card_b) -> str:
            if pair_cap_limit is not None and (get_pair_spent() - pair_spent_start) >= pair_cap_limit:
                raise em.BudgetSpent(f"arm cap ${pair_cap_limit:.2f}")
            verdict = judge_fn(card_a, card_b)
            with arm_lock:
                tier_calls[e["tier"]] += 1
            return verdict

        run = r4.form_moments_topk(comp, _tier_judge, eid, k=r4.TOPK, max_dist=r4.PROPOSAL_MAX_DIST)
        return eid, e, run

    if multi_jobs:
        with ThreadPoolExecutor(max_workers=20) as pool:
            futs = [pool.submit(_run_component, eid, e, comp) for eid, e, comp in multi_jobs]
            done = 0
            for fut in as_completed(futs):
                eid, e, run = fut.result()
                for m in run.moments:
                    _record_moment(eid, e, m)
                # a stopped component left its atoms unmerged: count it so the arm is not scored as complete (SYS-253)
                if run.stopped:
                    merge_stopped += 1
                    merge_unjudged += run.proposals_left
                    merge_stop_reasons[run.stopped.split(":")[0]] += 1
                done += 1
                if done % 200 == 0 or done == len(multi_jobs):
                    print(
                        f"    [{arm['name']}] components {done}/{len(multi_jobs)} "
                        f"(arm_new=${max(0.0, get_pair_spent() - pair_spent_start):.4f}, total=${tracker.spent:.4f})",
                        flush=True,
                    )

    non_singleton.sort(key=lambda x: (x[0]["entity_id"], x[0]["sids"]))
    date_ok = r5g.check_date_sanity(all_moments)

    rng = random.Random(seed)
    pur_sample = rng.sample(non_singleton, min(purity_sample, len(non_singleton)))
    pur_items = {
        _moment_key("r5s_pur", m["entity_id"], m["sids"]): {
            "entity": m["entity_name"], "members": [te.panel_article(r) for r in arts[:8]]
        }
        for m, arts in pur_sample
    }
    panel_cap = m_panel.spent + tracker.remaining()
    pur_verdicts, pur_unjudged, pur_stopped = te.judge_all_parallel(m_panel, pur_items, panel_cap)
    pure_ok = sum(v.label == "pure" for v in pur_verdicts.values())
    n_pur = len(pur_verdicts)
    pur_lb = r5g.wilson_lower(pure_ok, n_pur)
    plain_mix = (n_pur - pure_ok) / n_pur if n_pur else 1.0

    # Simulate 60-day cost from call counts * measured average pair-judge cost ($0.000114/call)
    avg_pair_cost = 0.000114
    for tier in ("top", "mid", "tail"):
        tier_sim_usd[tier] = tier_calls[tier] * avg_pair_cost
    arm_new_usd = max(0.0, get_pair_spent() - pair_spent_start)
    dev30_daily = sum(tier_sim_usd.values()) / 60.0
    # Tier-scaled daily judge spend across corpus active entities (101 top + 359 mid)
    proj_daily = (tier_sim_usd["top"] / 60.0) * (CORPUS_TOP_ENTITIES / 10.0) + (
        tier_sim_usd["mid"] / 60.0
    ) * (CORPUS_MID_ENTITIES / 10.0)

    summary = {
        **arm,
        "atoms_total": total_atoms,
        "atom_singleton_share": (sing_atoms / total_atoms) if total_atoms else 0.0,
        "max_atom_span_hours": round(max_atom_span_h, 3),
        "moments_total": len(all_moments),
        "moments_non_singleton": len(non_singleton),
        "date_valid": date_ok[0],
        "date_total": date_ok[1],
        "purity_pure": pure_ok,
        "purity_n": n_pur,
        "purity_unjudged": len(pur_unjudged),
        "purity_stopped": pur_stopped,
        "merge_stopped_components": merge_stopped,
        "merge_unjudged_proposals": merge_unjudged,
        "merge_stop_reasons": dict(merge_stop_reasons),
        "purity_wilson_lower": pur_lb,
        "plain_mixing_rate": plain_mix,
        "judge_calls_60d": sum(tier_calls.values()),
        "judge_new_spend_usd": round(arm_new_usd, 6),
        "dev30_daily_judge_usd": round(dev30_daily, 6),
        "projected_daily_judge_usd": round(proj_daily, 6),
    }
    extra = {
        "pur_sample": pur_sample,
        "pur_verdicts": pur_verdicts,
        "date_ok": date_ok,
        "purity_ok": (pure_ok, n_pur),
    }
    return summary, all_moments, non_singleton, extra


def run_search(rows_by_entity: dict, rows_by_id: dict, event_types: dict, vecs: dict, *,
               out_dir: str, make_pair_judge: Callable, make_panels: Callable, label_fn: Callable,
               anchors: Sequence, anchor_items: dict, log_usage: Callable,
               arms: Optional[Sequence[dict]] = None, max_usd: float = MAX_USD,
               purity_sample: int = PURITY_SAMPLE, label_sample: int = LABEL_SAMPLE,
               seed: int = SEED, prior_spend_usd: float = 0.0) -> dict:
    """Execute the full dev method search and return the report dict (also written to r5_search_dev.json)."""
    from newscrawler.core import judge_panel as jp

    arms = list(arms or SWEEP_ARMS)
    tracker = SpendTracker(max_usd=max_usd)
    m_panel, lbl_panel = make_panels(tracker, log_usage)

    gate_reserve = min(0.45, 0.25 * max_usd)

    arm_summaries = []
    arm_artifacts = {}
    for idx, arm in enumerate(arms):
        remaining_arms = len(arms) - idx
        panel_reserve = 0.05 * remaining_arms if max_usd >= 1.0 else 0.0
        allowed_pair_new = max(0.0, (tracker.remaining() - gate_reserve - panel_reserve) / remaining_arms)
        if arm["name"] == "tb72_noev_c007" and len(arms) > 1:
            allowed_pair_new = min(allowed_pair_new, 0.15)
        summary, all_moments, non_singleton, extra = _evaluate_arm(
            arm, rows_by_entity, rows_by_id, event_types, vecs,
            make_pair_judge, m_panel, tracker, log_usage, seed, purity_sample,
            pair_cap_limit=allowed_pair_new,
        )
        arm_summaries.append(summary)
        arm_artifacts[arm["name"]] = (all_moments, non_singleton, extra)
        print(
            f"  arm {arm['name']:<18s}: atoms={summary['atoms_total']:5d} "
            f"moments={summary['moments_total']:5d} (ns={summary['moments_non_singleton']:4d}) "
            f"date={summary['date_valid']}/{summary['date_total']} "
            f"purity={summary['purity_pure']}/{summary['purity_n']} (LB {summary['purity_wilson_lower']:.3f}) "
            f"mix={summary['plain_mixing_rate']:.3f} proj/day=${summary['projected_daily_judge_usd']:.4f} "
            f"spend=${tracker.spent:.4f}",
            flush=True,
        )

    winner = max(
        arm_summaries,
        key=lambda s: (
            # an arm whose merges or purity sample were not fully judged has no comparable LB (SYS-249, SYS-253)
            s["merge_stopped_components"] == 0,
            s["purity_unjudged"] == 0 and s["purity_stopped"] is None,
            s["date_total"] > 0 and s["date_valid"] == s["date_total"],
            s["purity_wilson_lower"],
            -s["plain_mixing_rate"],
            -s["projected_daily_judge_usd"],
            s["moments_non_singleton"],
        ),
    )
    w_all_moments, w_non_sing, w_extra = arm_artifacts[winner["name"]]

    # Gate 1: moment calibration
    cal_verdicts, cal_unjudged, cal_stopped = te.judge_all_parallel(
        m_panel, anchor_items, m_panel.spent + tracker.remaining()
    )
    cal = jp.calibrate(jp.MOMENT, cal_verdicts, anchors)
    splices = [a for a in anchors if a.label == "mixed"]
    pures = [a for a in anchors if a.label == "pure"]
    splices_flagged = sum(cal_verdicts[a.item_id].label == "mixed" for a in splices if a.item_id in cal_verdicts)
    pure_flagged = sum(cal_verdicts[a.item_id].label != "pure" for a in pures if a.item_id in cal_verdicts)

    # Gate 3: label support on winning arm
    rng = random.Random(seed)
    lab_sample = rng.sample(w_non_sing, min(label_sample, len(w_non_sing)))
    labels_out = {}
    refused = 0
    refusal_reasons = Counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {}
        for m, arts in lab_sample:
            key = _moment_key("r5s_lbl", m["entity_id"], m["sids"])
            futs[pool.submit(label_fn, tracker, key, m["entity_name"], arts, log_usage)] = (key, m, arts)
        for fut in as_completed(futs):
            key, m, arts = futs[fut]
            lbl, ref, why = fut.result()
            refused += int(ref)
            if ref:
                refusal_reasons[why] += 1
            labels_out[key] = (m, arts, lbl, ref, why)

    lbl_items = {
        key: {"entity": m["entity_name"], "label": lbl, "members": [te.panel_article(r) for r in arts[:8]]}
        for key, (m, arts, lbl, _, _) in labels_out.items()
    }
    lbl_verdicts, lbl_unjudged, lbl_stopped = te.judge_all_parallel(
        lbl_panel, lbl_items, lbl_panel.spent + tracker.remaining()
    )
    lbl_ok = sum(v.label == "supported" for v in lbl_verdicts.values())

    # A gate measured on a partly judged sample is not a verdict: name the stage instead (SYS-249)
    incomplete = []
    for s in arm_summaries:
        if s["merge_stopped_components"]:
            incomplete.append(f"pair merges, arm {s['name']}: {s['merge_stopped_components']} components stopped, "
                              f"{s['merge_unjudged_proposals']} proposals unjudged {s['merge_stop_reasons']}")
    if winner["purity_unjudged"] or winner["purity_stopped"]:
        incomplete.append(f"purity: {winner['purity_unjudged']} unjudged, stopped={winner['purity_stopped']}")
    if len(cal_verdicts) < len(anchor_items):
        incomplete.append(f"moment_calibration: {len(cal_verdicts)}/{len(anchor_items)} judged "
                          f"({len(cal_unjudged)} unjudged, stopped={cal_stopped})")
    not_generated = {w: n for w, n in refusal_reasons.items() if w == "budget_spent" or w.startswith("error:")}
    if not_generated:
        incomplete.append(f"label generation: {sum(not_generated.values())}/{len(labels_out)} not generated "
                          f"{dict(not_generated)}")
    if len(lbl_verdicts) < len(lbl_items):
        incomplete.append(f"label_support: {len(lbl_verdicts)}/{len(lbl_items)} judged "
                          f"({len(lbl_unjudged)} unjudged, stopped={lbl_stopped})")

    gates = r5g.evaluate_gates(
        cal_splices=(splices_flagged, len(splices)),
        cal_pure_flagged=(pure_flagged, len(pures)),
        purity_ok=w_extra["purity_ok"],
        label_ok=(lbl_ok, len(lbl_verdicts)),
        date_ok=w_extra["date_ok"],
    )

    failure_breakdown = {
        "purity": _purity_breakdown(w_extra["pur_sample"], w_extra["pur_verdicts"], m_panel),
        "label_support": _label_breakdown(labels_out, lbl_verdicts, lbl_panel),
    }

    report = {
        "seed": seed,
        "max_usd": max_usd,
        "arms": arm_summaries,
        "winner": winner,
        "label_precheck_refused": refused,
        "label_refusal_reasons": dict(refusal_reasons),
        "incomplete": incomplete,
        "label_unjudged": len(lbl_unjudged),
        "label_stopped": lbl_stopped,
        "gates": gates,
        "kappa": cal.kappa,
        "failure_breakdown": failure_breakdown,
        "spend_usd": {
            "total": round(prior_spend_usd + tracker.spent, 6),
            "run_new_spend_usd": round(tracker.spent, 6),
            "prior_cache_spend_usd": round(prior_spend_usd, 6),
            "moment_panel": round(m_panel.spent, 6),
            "label_panel": round(lbl_panel.spent, 6),
        },
    }

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, SEARCH_REPORT)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=str)
        f.write("\n")

    print("\n=== SYS-249 WINNING METHOD & R5 DEV GATES ===", flush=True)
    print(f"winner: {winner['name']} (max_span_hours={winner['max_span_hours']}, evorg2={winner['evorg2']}, "
          f"cut={winner['cut']})", flush=True)
    mc = gates["moment_calibration"]
    print(f"moment_calibration: {mc['status']} "
          f"(splices {mc['splices_flagged'][0]}/{mc['splices_flagged'][1]} = {mc['splices_rate']:.3f} [>= 0.95], "
          f"pure_flagged {mc['pure_flagged'][0]}/{mc['pure_flagged'][1]} = {mc['pure_flagged_rate']:.3f} [<= 0.03], "
          f"kappa {jp.kappa_text(cal.kappa)})", flush=True)
    pg = gates["purity"]
    print(f"purity:             {pg['status']} "
          f"({pg['pure']}/{pg['n']} pure, Wilson 95% LB {pg['wilson_lower']:.3f} [>= {pg['bar']:.2f}])", flush=True)
    lg = gates["label_support"]
    print(f"label_support:      {lg['status']} "
          f"({lg['supported']}/{lg['n']} supported, Wilson 95% LB {lg['wilson_lower']:.3f} [>= {lg['bar']:.2f}]; "
          f"precheck refused {refused}/{len(labels_out)})", flush=True)
    dg = gates["date_sanity"]
    print(f"date_sanity:        {dg['status']} ({dg['valid']}/{dg['total']} valid [100%])", flush=True)
    pm = gates["plain_mixing_rate"]
    print(f"plain_mixing_rate:  {pm['status']} ({pm['mixed']}/{pm['n']} = {pm['value']:.3f} [<= {pm['ref_bar']:.3f}])",
          flush=True)
    for stage in incomplete:
        print(f"INCOMPLETE {stage}", flush=True)
    print(f"projected daily judge spend: ${winner['projected_daily_judge_usd']:.4f}/day "
          f"(dev30 ${winner['dev30_daily_judge_usd']:.4f}/day)", flush=True)
    print(f"total eval spend (this run): ${tracker.spent:.4f} (cumulative SYS-249 ${prior_spend_usd + tracker.spent:.4f} "
          f"of <= ${MAX_USD:.2f}); wrote {out_path}", flush=True)
    return report


# ---------------------------------------------------------------------------------------------- live CLI

def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-249: ADR-036 R5 dev method search.")
    parser.add_argument("--dev", action="store_true", help="Run method search on frozen R0 dev entities")
    args = parser.parse_args()
    if not args.dev:
        raise SystemExit("pass --dev (held-out test gate run is out of scope for SYS-249)")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core import event_moments as em, judge_panel as jp
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )

    r3_rep = json.load(open(r5g.R3_REPORT, encoding="utf-8"))
    encoder = r3_rep["encoder"]
    vecs = r3.load_vec_cache(encoder)
    if not vecs:
        raise SystemExit(f"no cached {encoder} vectors: run timeline_r3_atom_cut.py first")

    db = te.client()
    entities = te.dev_entities()
    rows_by_entity, rows_by_id, event_types = load_dev_dataset(db, entities, vecs)

    usage_ds = SQLAlchemyKnowledgeDataSource(db)
    usage_lock = threading.Lock()

    def safe_log_usage(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-249: refusing non-eval usage key {model_key!r}")
        with usage_lock:
            usage_ds.increment_api_call_count(model_key, inp, out, usd)

    # Read-only seed of pair judge cache (never writing back to frozen SYS-241 files)
    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    model = os.environ.get("OPENAI_MODEL") or OPENAI_MODEL
    if not api_key:
        raise SystemExit("SYS-249 requires OPENAI_API_KEY for SumoPod")

    search_judge_cache = os.path.join(te.OUT_DIR, SEARCH_JUDGE_CACHE)
    search_lbl_cache = os.path.join(te.OUT_DIR, SEARCH_LABEL_CACHE)
    prior_cache_usd = 0.0
    for cache_file in (search_judge_cache, search_lbl_cache):
        if os.path.exists(cache_file):
            with open(cache_file, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        prior_cache_usd += float(json.loads(line).get("cost_usd", 0.0))
    # The moment/label panels cache elsewhere, so a previous run's own total also bounds what was spent (SYS-249)
    prev_report = os.path.join(te.OUT_DIR, SEARCH_REPORT)
    if os.path.exists(prev_report):
        with open(prev_report, encoding="utf-8") as f:
            prior_cache_usd = max(prior_cache_usd, float(json.load(f)["spend_usd"]["total"]))
    run_cap_usd = max(0.0, MAX_USD - prior_cache_usd)

    pair_provider = OpenAICompatProvider(model, api_key, base_url, timeout_s=30, max_tokens=200, reasoning_effort="none")
    pair_judge = r4.CachedSingleJudge(pair_provider, safe_log_usage, search_judge_cache, run_cap_usd)
    for frozen_name in ("r4_judge_cache.jsonl", "r5_week_cache.jsonl", "r5_gates_judge_cache.jsonl"):
        src_path = os.path.join(te.OUT_DIR, frozen_name)
        if os.path.exists(src_path):
            with open(src_path, encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    pair_judge.cache.setdefault(row["key"], row)

    def make_pair_judge(tracker: SpendTracker, _log_fn):
        def _ask(card_a, card_b) -> str:
            ka = f"{card_a.span}|{card_a.atom_count}|{card_a.headline[:60]}"
            kb = f"{card_b.span}|{card_b.atom_count}|{card_b.headline[:60]}"
            key = f"r4_form|branch|ab|{ka}||{kb}"
            with pair_judge.lock:
                if key in pair_judge.cache:
                    return pair_judge.cache[key]["verdict"]
            est = 0.0004
            if not tracker.try_reserve(est):
                raise em.BudgetSpent(f"global cap ${tracker.max_usd:.2f}")
            actual = 0.0
            try:
                with pair_judge.lock:
                    was_cached = key in pair_judge.cache
                rec = pair_judge.ask(key, r4.card_pair_prompt(card_a, card_b))
                actual = 0.0 if was_cached else float(rec.get("cost_usd", 0.0))
                return rec["verdict"]
            finally:
                tracker.settle(est, actual)

        return _ask, (lambda: pair_judge.spent)

    def make_panels(tracker: SpendTracker, _log_fn):
        m_raw, _ = te.panel(jp.MOMENT, db)
        l_raw, _ = te.panel(jp.MOMENT_LABEL, db)
        return _BudgetPanel(m_raw, tracker, est_per_call=0.002), _BudgetPanel(l_raw, tracker, est_per_call=0.002)

    script = te.panel_script()
    lbl_provider = OpenAICompatProvider(script.GLM_JUDGE, api_key, base_url, reasoning_effort="low")
    labeler = r4.CachedSingleJudge(lbl_provider, safe_log_usage, search_lbl_cache, run_cap_usd)

    def label_fn(tracker: SpendTracker, key: str, entity_name: str, arts, _log_fn):
        return generate_label_tracked(labeler, tracker, key, entity_name, arts)

    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        anchor_items, anchors = script.moment_anchors(session, SEED)

    print(f"SYS-249 dev method search across {len(SWEEP_ARMS)} arms (30 dev entities, 60 days, "
          f"run cap ${run_cap_usd:.4f} of <= ${MAX_USD:.2f}, prior cache ${prior_cache_usd:.4f})...",
          flush=True)
    report = run_search(
        rows_by_entity, rows_by_id, event_types, vecs,
        out_dir=te.OUT_DIR,
        make_pair_judge=make_pair_judge,
        make_panels=make_panels,
        label_fn=label_fn,
        anchors=anchors,
        anchor_items=anchor_items,
        log_usage=safe_log_usage,
        arms=SWEEP_ARMS,
        max_usd=run_cap_usd,
        prior_spend_usd=prior_cache_usd,
    )
    return 1 if report["incomplete"] else 0


if __name__ == "__main__":
    sys.exit(main())
