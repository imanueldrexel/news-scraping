"""SYS-241 (#521) AC1, ADR-036 R4: judge input arms (raw title+lead vs branch card), position bias (both-order flip
rate), branch false-reject rate (>= 3 atoms), and moment-formation arms (tree + judge vs top-k=8 + medoid join, plus
tie-shuffled tree order dependence).

    venv\\Scripts\\python.exe scripts/experiments/timeline_r4_judge.py

Uses R1-R3 frozen choices (minhash syndication, e5_large cached vectors, atom cut 0.07). Read-only on prod tables
(`SET TRANSACTION READ ONLY`); spend logged only as `eval:<model>`, capped at MAX_USD. Writes
reports/timeline_eval/r4_judge.json.
"""
import json
import os
import random
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402

SEED = 20261124
MAX_USD = 0.60                  # cap on NEW calls in this run (total SYS-241 <= $4.00)
SAMPLE_EACH = 150               # 150 silver pos + 150 silver hard neg -> 1,200 single-model calls across 2 arms x 2 orders
TOPK = 8
PROPOSAL_MAX_DIST = 0.095       # R2 e5_large: pos p95=0.0876 < 0.095 < neg p01=0.0958 (prevents 93% wasted distant calls)
MAX_REJECTS_PER_BRANCH = 3      # stop probing distant neighbors once a branch's top 3 within 0.095 are rejected
WEEK_START = datetime(2026, 11, 15, 0, 0, tzinfo=timezone(timedelta(hours=7)))
WEEK_END = WEEK_START + timedelta(days=7)
FLIP_DROP_BAR = 0.03            # ADR-036 R4: drop reverse pass when flip rate < 3%
DUP_COSINE = 0.90               # near-duplicate split-moment cosine threshold within 72h
MOMENT_SAMPLE = 60              # non-singleton moments judged per formation arm for mixing rate
BRANCH_REJECT_SAMPLE = 50       # max rejected merges (>= 3 atoms) sent to panel for false-reject rate
R4_CACHE = os.path.join(te.OUT_DIR, "r4_judge_cache.jsonl")
R2_REPORT = os.path.join(te.OUT_DIR, "r2_encoders.json")
R3_REPORT = os.path.join(te.OUT_DIR, "r3_atom_cut.json")


# ---------------------------------------------------------------------------------------------- pure measures & arms

def _is_same(verdict: Optional[str]) -> bool:
    return (verdict or "").strip().lower() == "same"


def arm_metrics(pos_ab: Sequence[str], pos_ba: Sequence[str], neg_ab: Sequence[str], neg_ba: Sequence[str],
                spend_usd: float) -> Dict[str, float]:
    """Input-arm metrics: unsure counts as different (not same)."""
    n_pos, n_neg = len(pos_ab), len(neg_ab)
    true_pos = sum(_is_same(v) for v in pos_ab)
    false_pos = sum(_is_same(v) for v in neg_ab)
    flips = (sum(_is_same(a) != _is_same(b) for a, b in zip(pos_ab, pos_ba))
             + sum(_is_same(a) != _is_same(b) for a, b in zip(neg_ab, neg_ba)))
    total_pairs = n_pos + n_neg
    return {
        "mixing_rate": false_pos / n_neg if n_neg else 0.0,
        "recall": true_pos / n_pos if n_pos else 0.0,
        "flip_rate": flips / total_pairs if total_pairs else 0.0,
        "approved_true_pos": true_pos,
        "false_pos": false_pos,
        "precision_per_dollar": true_pos / spend_usd if spend_usd > 0 else 0.0,
        "spend_usd": spend_usd,
    }


def raw_pair_prompt(a: te.Row, b: te.Row) -> str:
    """Raw title + lead prompt (~700 tokens/pair)."""
    a_lead = " ".join((a.lead or "").split())[:600]
    b_lead = " ".join((b.lead or "").split())[:600]
    return (
        "Do these two Indonesian news articles report the SAME real-world occurrence (one event, ruling, visit, "
        "announcement, or incident, possibly from different angles on the same days)?\n"
        "Compare argument by argument: who, what, where, when, and key numbers. "
        "Two separate occurrences of the same entity or topic are different. "
        "Answer unsure if the text does not settle it (unsure is treated as different).\n\n"
        f"[ARTICLE A] ({a.published_at.strftime('%Y-%m-%d')}, {a.source})\n"
        f"Headline: {a.title}\nLead: {a_lead}\n\n"
        f"[ARTICLE B] ({b.published_at.strftime('%Y-%m-%d')}, {b.source})\n"
        f"Headline: {b.title}\nLead: {b_lead}\n\n"
        'Answer JSON only: {"label": "same" | "different" | "unsure", "why": "<= 15 words"}'
    )


def card_pair_prompt(card_a, card_b) -> str:
    """Code-built branch-card prompt (~300 tokens/pair, SYS-237)."""
    from newscrawler.core import event_card
    return (
        "Do these two news branches report the SAME real-world occurrence (one event, ruling, visit, announcement, "
        "or incident, possibly from different angles on the same days)?\n"
        "Compare argument by argument: who, what, where, when, and key numbers. "
        "Two separate occurrences of the same entity or topic are different. "
        "Answer unsure if the cards do not settle it (unsure is treated as different).\n\n"
        f"{event_card.render(card_a, 'A')}\n\n{event_card.render(card_b, 'B')}\n\n"
        'Answer JSON only: {"label": "same" | "different" | "unsure", "why": "<= 15 words"}'
    )


def form_moments_gated(atoms, judge: Callable, target_id: int, max_dist: float = PROPOSAL_MAX_DIST,
                       max_rejects: int = MAX_REJECTS_PER_BRANCH, shuffle_seed: Optional[int] = None):
    """Tree-proposes, judge-approves (same algorithm as event_moments.form_moments) with a cosine ceiling
    (`max_dist`) and per-branch rejection bound (`max_rejects`) so burst entities do not exhaustively query
    unrelated pairs within 72 h. Pass `shuffle_seed` to randomize tied merges (rounded to 3 decimals)."""
    from newscrawler.core import event_card, event_moments as em

    rng = random.Random(shuffle_seed) if shuffle_seed is not None else None
    branches = [(a,) for a in em._order(atoms)]
    if len(branches) <= 1:
        return em.Run(branches, [], set(), 0, None)
    cannot: Set[FrozenSet[str]] = set()
    rejects: Dict[str, int] = Counter()
    judgments: List[em.Judgment] = []

    def linked(x, y) -> bool:
        return any(frozenset((a.atom_id, b.atom_id)) in cannot for a in x for b in y)

    while True:
        mat = np.asarray([em._centroid(b) for b in branches], dtype=float)
        dmat = np.clip(1.0 - mat @ mat.T, 0.0, 2.0)
        spans = [em._span(b) for b in branches]
        proposals = {}
        for i, x in enumerate(branches):
            if max(rejects[a.atom_id] for a in x) >= max_rejects:
                continue
            sx, ex = spans[i]
            cand_js = np.where((dmat[i] <= max_dist) & (np.arange(len(branches)) != i))[0]
            best = None
            for j in cand_js:
                j = int(j)
                y = branches[j]
                if max(rejects[a.atom_id] for a in y) >= max_rejects:
                    continue
                sy, ey = spans[j]
                if max(sy - ex, sx - ey) > timedelta(hours=em.GAP_HOURS):
                    continue
                if max(ex, ey) - min(sx, sy) > timedelta(days=em.SPAN_DAYS):
                    continue
                if linked(x, y):
                    continue
                d = float(dmat[i, j])
                if best is None or d < best[0]:
                    best = (d, j)
            if best is not None:
                key = (min(i, best[1]), max(i, best[1]))
                if key not in proposals or best[0] < proposals[key]:
                    proposals[key] = best[0]
        if not proposals:
            break
        merged: Set[int] = set()
        new = []
        if rng is not None:
            tie_keys = {k: rng.random() for k in proposals}
            ranked = sorted(proposals, key=lambda k: (round(proposals[k], 3), tie_keys[k]))
        else:
            ranked = sorted(proposals, key=lambda k: (proposals[k], k))
        for n, (i, j) in enumerate(ranked):
            if i in merged or j in merged:
                continue
            x, y = branches[i], branches[j]
            ids = (tuple(a.atom_id for a in x), tuple(a.atom_id for a in y))
            card_x, card_y = event_card.build_card(x), event_card.build_card(y)
            reason = event_card.veto(card_x, card_y, target_id)
            if reason is None:
                try:
                    verdict = judge(card_x, card_y)
                    if verdict not in em.VERDICTS:
                        raise ValueError(f"bad verdict {verdict!r}")
                except em.BudgetSpent as e:
                    rest = [b for k, b in enumerate(branches) if k not in merged]
                    return em.Run(em._moments(rest + new), judgments, cannot, len(ranked) - n, f"budget_spent: {e}")
                except Exception as e:
                    rest = [b for k, b in enumerate(branches) if k not in merged]
                    return em.Run(em._moments(rest + new), judgments, cannot, len(ranked) - n, f"judge_error: {e}")
            else:
                verdict = f"veto:{reason}"
            judgments.append(em.Judgment(*ids, verdict))
            if verdict == "same":
                merged |= {i, j}
                new.append(em._order(x + y))
            else:
                cannot |= {frozenset((a.atom_id, b.atom_id)) for a in x for b in y}
                if reason is None:
                    for a in x:
                        rejects[a.atom_id] += 1
                    for a in y:
                        rejects[a.atom_id] += 1
        branches = em._moments([b for k, b in enumerate(branches) if k not in merged] + new)
    return em.Run(em._moments(branches), judgments, cannot, 0, None)


def form_moments_topk(atoms, judge: Callable, target_id: int, k: int = TOPK, max_dist: float = 2.0,
                      edge_judge: Optional[Callable] = None):
    """Alternative arm (b): each atom proposes up to k nearest offered neighbors (within `max_dist`); edges are
    judged nearest-first via medoid branch cards with cannot-links (no unjudged transitive closure). With
    `edge_judge`, a medoid `same` must also pass `edge_judge(x, y)` (SYS-254's worst-pair edge check)."""
    from newscrawler.core import event_card, event_moments as em

    ordered = em._order(atoms)
    if len(ordered) <= 1:
        return em.Run([(a,) for a in ordered], [], set(), 0, None)
    mat = np.asarray([em._centroid((a,)) for a in ordered], dtype=float)
    dmat = np.clip(1.0 - mat @ mat.T, 0.0, 2.0)
    spans = [em._span((a,)) for a in ordered]
    edges = {}
    for i, a in enumerate(ordered):
        sx, ex = spans[i]
        cand_js = np.where((dmat[i] <= max_dist) & (np.arange(len(ordered)) != i))[0]
        nbrs = []
        for j in cand_js:
            j = int(j)
            sy, ey = spans[j]
            if max(sy - ex, sx - ey) <= timedelta(hours=em.GAP_HOURS) and max(ex, ey) - min(sx, sy) <= timedelta(days=em.SPAN_DAYS):
                nbrs.append((float(dmat[i, j]), j))
        nbrs.sort()
        for d, j in nbrs[:k]:
            key = (min(i, j), max(i, j))
            if key not in edges or d < edges[key]:
                edges[key] = d

    branch_of = {a.atom_id: (a,) for a in ordered}
    cannot: Set[FrozenSet[str]] = set()
    judgments: List[em.Judgment] = []

    def linked(x, y) -> bool:
        return any(frozenset((u.atom_id, v.atom_id)) in cannot for u in x for v in y)

    ranked = sorted(edges, key=lambda pair: (edges[pair], pair))
    for n, (i, j) in enumerate(ranked):
        x, y = branch_of[ordered[i].atom_id], branch_of[ordered[j].atom_id]
        if x is y or linked(x, y) or not em._offered(x, y):
            continue
        card_x, card_y = event_card.build_card(x), event_card.build_card(y)
        reason = event_card.veto(card_x, card_y, target_id)
        ids = (tuple(a.atom_id for a in x), tuple(a.atom_id for a in y))
        if reason is None:
            try:
                verdict = judge(card_x, card_y)
                if verdict == "same" and edge_judge is not None:
                    verdict = edge_judge(x, y)
                if verdict not in em.VERDICTS:
                    raise ValueError(f"bad verdict {verdict!r}")
            except em.BudgetSpent as e:
                uniq = list({id(b): b for b in branch_of.values()}.values())
                return em.Run(em._moments(uniq), judgments, cannot, len(ranked) - n, f"budget_spent: {e}")
            except Exception as e:
                uniq = list({id(b): b for b in branch_of.values()}.values())
                return em.Run(em._moments(uniq), judgments, cannot, len(ranked) - n, f"judge_error: {e}")
        else:
            verdict = f"veto:{reason}"
        judgments.append(em.Judgment(*ids, verdict))
        if verdict == "same":
            merged = em._order(x + y)
            for a in merged:
                branch_of[a.atom_id] = merged
        else:
            cannot |= {frozenset((u.atom_id, v.atom_id)) for u in x for v in y}
    uniq = list({id(b): b for b in branch_of.values()}.values())
    return em.Run(em._moments(uniq), judgments, cannot, 0, None)


def form_moments_tree_shuffled(atoms, judge: Callable, target_id: int, seed: int = SEED,
                               max_dist: float = PROPOSAL_MAX_DIST):
    return form_moments_gated(atoms, judge, target_id, max_dist=max_dist, shuffle_seed=seed)


def moment_partition_diff(moments_a, moments_b) -> float:
    """Share of articles whose co-moment partner set differs between two moment partitions."""
    def _partners(moments):
        out = {}
        for m in moments:
            sids = frozenset(art.sitemap_id for atom in m for art in atom.articles)
            for sid in sids:
                out[sid] = sids
        return out

    pa, pb = _partners(moments_a), _partners(moments_b)
    keys = set(pa) | set(pb)
    if not keys:
        return 0.0
    return sum(pa.get(k) != pb.get(k) for k in keys) / len(keys)


def duplicate_rate(moments) -> float:
    """Share of moments that have another moment within 72 h with centroid cosine >= DUP_COSINE."""
    from newscrawler.core import event_moments as em
    if len(moments) < 2:
        return 0.0
    centroids = [em._centroid(m) for m in moments]
    dups = 0
    for i, mi in enumerate(moments):
        for j, mj in enumerate(moments):
            if i != j and em._offered(mi, mj) and float(centroids[i] @ centroids[j]) >= DUP_COSINE:
                dups += 1
                break
    return dups / len(moments)


# ---------------------------------------------------------------------------------------------- cached single-model judge

class CachedSingleJudge:
    """One-model pair judge (deepseek-v4-flash) with disk JSONL cache, thread safety, eval: accounting, and spend cap."""

    def __init__(self, provider, log_usage: Callable, cache_path: str, max_usd: float):
        self.provider = provider
        self.log_usage = log_usage
        self.cache_path = cache_path
        self.max_usd = max_usd
        self.lock = threading.Lock()
        self.spent = 0.0
        self.calls = 0
        self.cache: Dict[str, dict] = {}
        if os.path.exists(cache_path):
            with open(cache_path, encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    self.cache[row["key"]] = row

    def ask(self, key: str, prompt: str) -> dict:
        from newscrawler.core import judge_panel as jp
        from newscrawler.core.event_moments import BudgetSpent
        with self.lock:
            if key in self.cache:
                return self.cache[key]
            if self.spent >= self.max_usd:
                raise BudgetSpent(f"${self.spent:.4f} >= ${self.max_usd:.2f}")
        reply = self.provider.complete(prompt)
        usd = jp._cost(self.provider.name, reply.input_tokens, reply.output_tokens) if self.provider.priced else 0.0
        parsed = jp.parse_answer(jp.EVENT_PAIR, reply.text) or "unsure"
        rec = {
            "key": key,
            "model": self.provider.name,
            "verdict": parsed,
            "input_tokens": reply.input_tokens,
            "output_tokens": reply.output_tokens,
            "cost_usd": usd,
            "raw": (reply.text or "")[:200],
        }
        with self.lock:
            self.spent += usd
            self.calls += 1
            self.log_usage(f"eval:{self.provider.name}", reply.input_tokens, reply.output_tokens, usd)
            self.cache[key] = rec
            os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
            with open(self.cache_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec


def build_single_judge(db_client, cache_path: str = R4_CACHE, max_usd: float = MAX_USD) -> CachedSingleJudge:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    model = os.environ.get("OPENAI_MODEL") or OPENAI_MODEL
    if not api_key:
        raise SystemExit("R4 requires OPENAI_API_KEY for SumoPod")
    provider = OpenAICompatProvider(model, api_key, base_url, timeout_s=30, max_tokens=200, reasoning_effort="none")
    usage = SQLAlchemyKnowledgeDataSource(db_client)
    return CachedSingleJudge(provider, usage.increment_api_call_count, cache_path, max_usd)


# ---------------------------------------------------------------------------------------------- live runner

def _run_input_arms(judge: CachedSingleJudge, pos_pairs, neg_pairs, rows_by_id, vecs):
    from newscrawler.core import event_card

    def card_of(row):
        return event_card.build_card([event_card.Atom(f"atom-{row.sitemap_id}", [te.card_article(row)],
                                                      vecs[row.sitemap_id])])

    jobs = []
    for arm in ("raw", "card"):
        for kind, pair_list in (("pos", pos_pairs), ("neg", neg_pairs)):
            for idx, (eid, a_id, b_id) in enumerate(pair_list):
                ra, rb = rows_by_id[a_id], rows_by_id[b_id]
                for order, (x, y) in (("ab", (ra, rb)), ("ba", (rb, ra))):
                    key = f"r4_in|{arm}|{order}|{x.sitemap_id}|{y.sitemap_id}"
                    prompt = raw_pair_prompt(x, y) if arm == "raw" else card_pair_prompt(card_of(x), card_of(y))
                    jobs.append((arm, kind, idx, order, key, prompt))

    results = {}
    uncached = [j for j in jobs if j[4] not in judge.cache]
    for j in jobs:
        if j[4] in judge.cache:
            results[j[4]] = judge.cache[j[4]]
    if uncached:
        print(f"R4 input arms: judging {len(uncached)} uncached of {len(jobs)} calls (8 workers)...", flush=True)
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = {pool.submit(judge.ask, j[4], j[5]): j[4] for j in uncached}
            done = 0
            for fut in as_completed(futs):
                rec = fut.result()
                results[rec["key"]] = rec
                done += 1
                if done % 200 == 0 or done == len(uncached):
                    print(f"  input arms progress: {done}/{len(uncached)} (spend ${judge.spent:.4f})", flush=True)

    out = {}
    for arm in ("raw", "card"):
        pos_ab, pos_ba, neg_ab, neg_ba = [], [], [], []
        arm_cost = 0.0
        for kind, pair_list, ab_out, ba_out in (("pos", pos_pairs, pos_ab, pos_ba),
                                                ("neg", neg_pairs, neg_ab, neg_ba)):
            for _, a_id, b_id in pair_list:
                rec_ab = results[f"r4_in|{arm}|ab|{a_id}|{b_id}"]
                rec_ba = results[f"r4_in|{arm}|ba|{b_id}|{a_id}"]
                ab_out.append(rec_ab["verdict"])
                ba_out.append(rec_ba["verdict"])
                arm_cost += rec_ab["cost_usd"]
        out[arm] = arm_metrics(pos_ab, pos_ba, neg_ab, neg_ba, arm_cost)
    return out


def _moment_item(entity_name: str, moment, rows_by_id) -> dict:
    arts = sorted({art.sitemap_id: rows_by_id[art.sitemap_id] for atom in moment for art in atom.articles}.values(),
                  key=lambda r: (r.published_at, r.sitemap_id))
    return {"entity": entity_name, "members": [te.panel_article(r) for r in arts[:8]]}


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core import event_atoms, event_card, event_moments as em, judge_panel as jp, syndication

    r2 = json.load(open(R2_REPORT, encoding="utf-8"))
    r3_rep = json.load(open(R3_REPORT, encoding="utf-8"))
    encoder, cut = r3_rep["encoder"], r3_rep["cut"]
    vecs = r3.load_vec_cache(encoder)
    if not vecs:
        raise SystemExit(f"no cached {encoder} vectors: run timeline_r3_atom_cut.py first")

    db = te.client()
    entities = te.dev_entities()
    rows_by_entity = {}
    rows_by_id = {}
    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for e in entities:
            rows = [r for r in te.load_rows(session, e["entity_id"]) if r.sitemap_id in vecs]
            rows_by_entity[e["entity_id"]] = (e, rows)
            for r in rows:
                rows_by_id[r.sitemap_id] = r

    rng = random.Random(SEED)
    pos_pool = [p for p in r2["silver"]["pos"] if p[1] in rows_by_id and p[2] in rows_by_id]
    neg_pool = [p for p in r2["silver"]["neg"] if p[1] in rows_by_id and p[2] in rows_by_id]
    pos_sample = rng.sample(pos_pool, min(SAMPLE_EACH, len(pos_pool)))
    neg_sample = rng.sample(neg_pool, min(SAMPLE_EACH, len(neg_pool)))

    judge = build_single_judge(db, R4_CACHE, MAX_USD)
    input_arms = _run_input_arms(judge, pos_sample, neg_sample, rows_by_id, vecs)
    for arm, m in input_arms.items():
        print(f"input arm {arm:<4}: hard-neg mixing {m['mixing_rate']:.3f} ({m['false_pos']}/{len(neg_sample)}), "
              f"pos recall {m['recall']:.3f} ({m['approved_true_pos']}/{len(pos_sample)}), "
              f"both-order flip {m['flip_rate']:.3f}, precision/$ {m['precision_per_dollar']:.1f} "
              f"(1-pass cost ${m['spend_usd']:.4f})", flush=True)
    # Pick winning input arm: lower mixing first, then higher precision per dollar
    winner_arm = min(("card", "raw"), key=lambda a: (input_arms[a]["mixing_rate"], -input_arms[a]["precision_per_dollar"]))
    drop_reverse = input_arms[winner_arm]["flip_rate"] < FLIP_DROP_BAR
    print(f"winning input arm: {winner_arm} (flip {input_arms[winner_arm]['flip_rate']:.3f} "
          f"{'<' if drop_reverse else '>='} {FLIP_DROP_BAR:.2f} -> "
          f"{'single pass' if drop_reverse else 'confirm reverse pass'})", flush=True)

    # Part 2 & 3: Formation arms on the busy dev week (2026-11-15..2026-11-21) across all 30 dev entities
    week_atoms = {}
    for eid, (e, rows) in rows_by_entity.items():
        wrows = [r for r in rows if WEEK_START <= r.published_at < WEEK_END]
        if not wrows:
            week_atoms[eid] = []
            continue
        groups = syndication.collapse([te.syndication_article(r) for r in wrows], rule="minhash")
        canon_ids = {g.canonical.sitemap_id for g in groups}
        crows = [r for r in wrows if r.sitemap_id in canon_ids]
        week_atoms[eid] = event_atoms.build_atoms([te.card_article(r) for r in crows],
                                                  [vecs[r.sitemap_id] for r in crows], cut, eid)

    def make_branch_judge(tag: str, confirm_reverse: bool, call_counter: list):
        def _j(card_a, card_b) -> str:
            # Stable key by medoid headline + span + atom counts
            ka = f"{card_a.span}|{card_a.atom_count}|{card_a.headline[:60]}"
            kb = f"{card_b.span}|{card_b.atom_count}|{card_b.headline[:60]}"
            k_ab = f"r4_form|{tag}|ab|{ka}||{kb}"
            call_counter[0] += 1
            rec_ab = judge.ask(k_ab, card_pair_prompt(card_a, card_b))
            v = rec_ab["verdict"]
            if v == "same" and confirm_reverse:
                k_ba = f"r4_form|{tag}|ba|{kb}||{ka}"
                call_counter[0] += 1
                rec_ba = judge.ask(k_ba, card_pair_prompt(card_b, card_a))
                if rec_ba["verdict"] != "same":
                    return "different"
            return v
        return _j

    confirm_rev = not drop_reverse
    arm_runs = {"tree": {}, "topk": {}, "tree_shuffled": {}}
    arm_calls = {arm: {"top": 0, "mid": 0, "tail": 0} for arm in ("tree", "topk")}
    branch3_rejects = []

    def _run_entity_arms(eid):
        e, _ = rows_by_entity[eid]
        atoms = week_atoms[eid]
        if not atoms:
            empty = em.Run([], [], set(), 0, None)
            return eid, e["tier"], empty, empty, empty, 0, 0, []
        atom_by_id = {a.atom_id: a for a in atoms}
        c_tree = [0]
        run_tree = form_moments_gated(atoms, make_branch_judge("branch", confirm_rev, c_tree), eid,
                                      max_dist=PROPOSAL_MAX_DIST)
        br3 = []
        for j in run_tree.judgments:
            if j.verdict in ("different", "unsure") and (len(j.left) >= 3 or len(j.right) >= 3):
                ba = [atom_by_id[aid] for aid in j.left]
                bb = [atom_by_id[aid] for aid in j.right]
                ma = min(event_card.medoid(ba).articles, key=lambda a: (a.published_at, a.sitemap_id))
                mb = min(event_card.medoid(bb).articles, key=lambda a: (a.published_at, a.sitemap_id))
                br3.append((eid, ma.sitemap_id, mb.sitemap_id))
        c_topk = [0]
        run_topk = form_moments_topk(atoms, make_branch_judge("branch", confirm_rev, c_topk), eid, k=TOPK,
                                     max_dist=PROPOSAL_MAX_DIST)
        c_shuf = [0]
        run_shuf = form_moments_tree_shuffled(atoms, make_branch_judge("branch", confirm_rev, c_shuf), eid,
                                              seed=SEED + eid, max_dist=PROPOSAL_MAX_DIST)
        return eid, e["tier"], run_tree, run_topk, run_shuf, c_tree[0], c_topk[0], br3

    print(f"R4 formation arms (max_dist={PROPOSAL_MAX_DIST}, max_rejects={MAX_REJECTS_PER_BRANCH}): running 30 dev entities across 6 workers (week {WEEK_START.date()}..{(WEEK_END - timedelta(days=1)).date()})...",
          flush=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_run_entity_arms, eid) for eid in sorted(rows_by_entity)]
        done_e = 0
        for fut in as_completed(futs):
            eid, tier, r_tree, r_topk, r_shuf, ct, ck, br3 = fut.result()
            arm_runs["tree"][eid] = r_tree
            arm_runs["topk"][eid] = r_topk
            arm_runs["tree_shuffled"][eid] = r_shuf
            arm_calls["tree"][tier] += ct
            arm_calls["topk"][tier] += ck
            branch3_rejects.extend(br3)
            done_e += 1
            print(f"  done {done_e}/{len(rows_by_entity)} eid={eid} ({tier}): tree={ct} topk={ck} "
                  f"stopped=({r_tree.stopped},{r_topk.stopped}) spend=${judge.spent:.4f}", flush=True)
    branch3_rejects.sort()

    # Panel check on rejected merges involving branches of >= 3 atoms
    ep_panel, _ = te.panel(jp.EVENT_PAIR, db)
    rej_sample = rng.sample(branch3_rejects, min(BRANCH_REJECT_SAMPLE, len(branch3_rejects)))
    false_rejects = 0
    if rej_sample:
        rej_items = {f"r4_br3|{min(a, b)}|{max(a, b)}": {"a": te.panel_article(rows_by_id[a]),
                                                          "b": te.panel_article(rows_by_id[b])}
                     for _, a, b in rej_sample}
        rej_verdicts, _, _ = te.judge_all_parallel(ep_panel, rej_items, max(0.05, MAX_USD - judge.spent))
        false_rejects = sum(v.label == "same" for v in rej_verdicts.values())
    fr_rate = false_rejects / len(rej_sample) if rej_sample else 0.0
    print(f"branch false rejects (>= 3 atoms): {false_rejects} of {len(rej_sample)} judged same by panel "
          f"({fr_rate:.3f}; total >=3-atom rejects found: {len(branch3_rejects)})", flush=True)

    # Panel mixing check on non-singleton moments of tree vs topk
    m_panel, _ = te.panel(jp.MOMENT, db)
    formation_report = {}
    for arm in ("tree", "topk"):
        non_sing = [(eid, rows_by_entity[eid][0]["name"], m) for eid, run in arm_runs[arm].items()
                    for m in run.moments if sum(len(a.articles) for a in m) >= 2]
        sample = rng.sample(non_sing, min(MOMENT_SAMPLE, len(non_sing)))
        m_items = {
            f"r4_m|{arm}|{eid}|{m[0].atom_id}|{sum(len(a.articles) for a in m)}": _moment_item(name, m, rows_by_id)
            for eid, name, m in sample
        }
        m_verdicts, _, _ = te.judge_all_parallel(m_panel, m_items, max(0.05, MAX_USD - judge.spent - ep_panel.spent))
        mixed = sum(v.label != "pure" for v in m_verdicts.values())
        mix_rate = mixed / len(m_verdicts) if m_verdicts else 0.0
        dups = [duplicate_rate(run.moments) for run in arm_runs[arm].values() if run.moments]
        avg_dup = float(np.mean(dups)) if dups else 0.0
        calls_per_day = {t: round(arm_calls[arm][t] / 7.0, 2) for t in ("top", "mid", "tail")}
        print(f"formation arm {arm:<4}: mixing {mix_rate:.3f} ({mixed}/{len(m_verdicts)}), "
              f"calls/day per tier {calls_per_day}, duplicate rate {avg_dup:.3f}, "
              f"non-singleton moments {len(non_sing)}", flush=True)
        formation_report[arm] = {
            "mixing_rate": mix_rate,
            "mixed": mixed,
            "sampled_moments": len(m_verdicts),
            "non_singleton_moments": len(non_sing),
            "calls_week_by_tier": arm_calls[arm],
            "calls_per_day_by_tier": calls_per_day,
            "duplicate_rate": avg_dup,
        }

    # Tie-shuffle order dependence
    diffs = [moment_partition_diff(arm_runs["tree"][eid].moments, arm_runs["tree_shuffled"][eid].moments)
             for eid in arm_runs["tree"] if arm_runs["tree"][eid].moments]
    shuffle_diff = float(np.mean(diffs)) if diffs else 0.0
    print(f"tree tie-shuffle partition diff: mean {shuffle_diff:.4f}, max {max(diffs) if diffs else 0.0:.4f} "
          f"across {len(diffs)} active entities", flush=True)

    total_spend = judge.spent + ep_panel.spent + m_panel.spent
    report = {
        "encoder": encoder,
        "cut": cut,
        "input_arms": input_arms,
        "winning_input_arm": winner_arm,
        "drop_reverse_pass": drop_reverse,
        "branch_ge3_false_rejects": {
            "false_rejects": false_rejects,
            "sampled": len(rej_sample),
            "total_found": len(branch3_rejects),
            "rate": fr_rate,
        },
        "formation_arms": formation_report,
        "tie_shuffle_diff": {"mean": shuffle_diff, "max": max(diffs) if diffs else 0.0, "entities": len(diffs)},
        "spend_usd": {"judge": judge.spent, "event_pair_panel": ep_panel.spent, "moment_panel": m_panel.spent,
                      "total": total_spend},
    }
    print(f"R4 total spend ${total_spend:.4f} (cap ${MAX_USD:.2f}); wrote {te.write_report('r4_judge.json', report)}",
          flush=True)
    return 0 if total_spend <= MAX_USD else 1


if __name__ == "__main__":
    sys.exit(main())
