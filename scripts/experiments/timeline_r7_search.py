"""SYS-254 (#541): ADR-036 dev method search, round 3 after SYS-252's purity FAIL.

Every arm reads central articles only, 72 h atoms, `evorg2` on, SYS-251's label pre-check and cut 0.07, and sweeps
the merge rule {strict prompt, strict prompt + edge check} over the frozen R0 dev draw. The strict prompt asks the
pair judge the question the panel grades with: `event_pair_guide.md` verbatim, then the two branch cards. The edge
check also judges the pair (one atom from each branch) with the largest cosine distance after a medoid `same`; a
`different`/`unsure` refuses the merge as a cannot-link. Also reports the strict prompt's recall on R4's 150 silver
positives, its mixing on the 150 hard negatives, and the duplicate-moment rate. Scores the 5 frozen R5 bars on the
winning arm without lowering any bar.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r7_search.py --dev

Read-only on prod tables (`SET TRANSACTION READ ONLY`); spend logged only as `eval:<model>` and capped at MAX_USD
($3.00). Reads, never writes, SYS-241's, SYS-249's and SYS-252's reports and caches. Writes
reports/timeline_eval/r7_search_dev.json and exits 1 when any arm or gate stage was not fully judged.
"""
import argparse
import json
import os
import random
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from typing import Callable, Dict, List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r4_judge as r4  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402
import timeline_r5_search as r5s  # noqa: E402
import timeline_r6_search as r6  # noqa: E402

SEED = r5s.SEED
MAX_USD = 3.00
PURITY_SAMPLE = r5s.PURITY_SAMPLE
LABEL_SAMPLE = r5s.LABEL_SAMPLE
PAIR_RETRIES = r6.PAIR_RETRIES
GUIDE_PATH = os.path.join(te.ROOT, "data", "timeline_eval", "event_pair_guide.md")
GUIDE = open(GUIDE_PATH, encoding="utf-8").read().strip()

SEARCH_REPORT = "r7_search_dev.json"
SEARCH_JUDGE_CACHE = "r7_search_judge_cache.jsonl"
SEARCH_LABEL_CACHE = "r7_search_labels_cache.jsonl"
# read to seed the labeler, never written (SYS-249, SYS-252); the pair judge starts cold: its prompt is new
SEED_LABEL_CACHES = (r5s.SEARCH_LABEL_CACHE, r6.SEARCH_LABEL_CACHE)
R4_CACHE = "r4_judge_cache.jsonl"       # its `r4_in|card|ab|a|b` keys are R4's 150 + 150 silver sample

SWEEP_ARMS = [
    {"name": "central_strict_c007", "max_span_hours": 72.0, "evorg2": True, "cut": 0.07, "edge_check": False},
    {"name": "central_strict_edge_c007", "max_span_hours": 72.0, "evorg2": True, "cut": 0.07, "edge_check": True},
]

load_dev_dataset = r5s.load_dev_dataset
eval_usage = r6.eval_usage
exit_status = r6.exit_status


# ---------------------------------------------------------------------------------------------- strict merge rule

def strict_card_pair_prompt(card_a, card_b) -> str:
    """The panel's own pair rubric, verbatim, over the two branch cards (`card_pair_prompt` stays as it was, so the
    SYS-241/249/252 caches keep answering it)."""
    from newscrawler.core import event_card
    return (
        f"{GUIDE}\n\n"
        "Here A and B are branch cards: each stands for one or more articles (its angles), shown by its central "
        "article's headline and lead and the facts its articles state. Apply the guide to the two branches.\n\n"
        f"{event_card.render(card_a, 'A')}\n\n{event_card.render(card_b, 'B')}\n\n"
        'Answer JSON only: {"label": "same" | "different" | "unsure", "why": "<= 15 words"}'
    )


def worst_pair(x, y):
    """The (atom of x, atom of y) pair with the largest cosine distance."""
    from newscrawler.core import event_moments as em
    return max(((1.0 - float(em._centroid((a,)) @ em._centroid((b,))), a, b) for a in x for b in y),
               key=lambda t: t[0])[1:]


def edge_judge(judge: Callable, counts: Counter) -> Callable:
    """After a medoid `same`, the branches' most distant members must be `same` too: the medoid card hides the member
    that drifted (8 of SYS-252's 13 mixed moments have >= 5 atoms)."""
    from newscrawler.core import event_card

    def _edge(x, y) -> str:
        if len(x) == 1 and len(y) == 1:
            return "same"       # the medoid cards were these two atoms
        a, b = worst_pair(x, y)
        counts["edge_checked"] += 1
        verdict = judge(event_card.build_card([a]), event_card.build_card([b]))
        if verdict != "same":
            counts["edge_refused"] += 1
        return verdict
    return _edge


def form_moments(atoms, judge: Callable, target_id: int, *, edge_check: bool, counts: Counter):
    return r4.form_moments_topk(atoms, judge, target_id, k=r4.TOPK, max_dist=r4.PROPOSAL_MAX_DIST,
                                edge_judge=edge_judge(judge, counts) if edge_check else None)


# ---------------------------------------------------------------------------------------------- reads

def load_rows_by_ids(db_client, sids: Sequence[int]) -> Dict[int, te.Row]:
    """The silver pairs' articles by sitemap_id (R4 drew them before the central-only rule), read-only."""
    from sqlalchemy import text
    out: Dict[int, te.Row] = {}
    with db_client.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        rows = session.execute(text(
            "SELECT s.sitemap_id, s.sources, COALESCE(s.published_at, to_timestamp(CAST(s.posted_at AS text) "
            "|| ' +07', 'YYYYMMDD TZH')) AS published_at, s.headline, a.extracted_text FROM sitemaps s "
            "JOIN articles a ON a.sitemap_id = s.sitemap_id WHERE s.sitemap_id = ANY(:ids)"),
            {"ids": list(sids)}).fetchall()
        ids = [r.sitemap_id for r in rows]
        entities: Dict[int, Dict[int, str]] = {}
        if ids:
            for sid, eid, name in session.execute(text(
                    "SELECT DISTINCT m.sitemap_id, m.entity_id, e.name FROM entity_mentions m "
                    "JOIN entities e USING (entity_id) WHERE m.sitemap_id = ANY(:ids)"), {"ids": ids}):
                entities.setdefault(sid, {})[eid] = name
    for r in rows:
        out[r.sitemap_id] = te.Row(r.sitemap_id, r.sources, r.published_at, r.headline or "", r.extracted_text or "",
                                   te.lead_of(r.extracted_text), entities.get(r.sitemap_id, {}))
    return out


def r4_silver_sample(out_dir: str):
    """R4's 150 silver positives and 150 hard negatives, as (a, b) sitemap ids in its `ab` order."""
    r2 = json.load(open(os.path.join(out_dir, "r2_encoders.json"), encoding="utf-8"))
    pos = {(a, b) for _, a, b in r2["silver"]["pos"]}
    neg = {(a, b) for _, a, b in r2["silver"]["neg"]}
    pairs = []
    with open(os.path.join(out_dir, R4_CACHE), encoding="utf-8") as f:
        for line in f:
            key = json.loads(line)["key"]
            if key.startswith("r4_in|card|ab|"):
                pairs.append(tuple(int(v) for v in key.split("|")[3:5]))
    return sorted(p for p in pairs if p in pos), sorted(p for p in pairs if p in neg)


# ---------------------------------------------------------------------------------------------- one arm

def _evaluate_arm(arm: dict, rows_by_entity: dict, rows_by_id: dict, event_types: dict, vecs: dict,
                  pair_judge_factory: Callable, m_panel, tracker: r5s.SpendTracker, log_usage: Callable,
                  seed: int, purity_sample: int, pair_cap_limit: Optional[float]):
    from newscrawler.core import event_atoms, event_moments as em, syndication

    arm_lock = threading.Lock()
    judge_fn, get_pair_spent, get_served_usd = pair_judge_factory(tracker, log_usage)
    pair_spent_start, served_start = get_pair_spent(), get_served_usd()
    tier_calls = {"top": 0, "mid": 0, "tail": 0}
    gate_counts: Counter = Counter()
    stops: List[str] = []
    proposals_left = 0
    total_atoms = sing_atoms = 0
    all_moments, non_singleton, multi_jobs = [], [], []
    moments_by_entity: Dict[int, list] = {}

    def _record_moment(eid: int, e: dict, m):
        moments_by_entity.setdefault(eid, []).append(m)
        arts = sorted({art.sitemap_id: rows_by_id[art.sitemap_id] for atom in m for art in atom.articles}.values(),
                      key=lambda r: (r.published_at, r.sitemap_id))
        ds = [r.published_at.astimezone(r5s.WIB).date().isoformat() if r.published_at.tzinfo
              else r.published_at.date().isoformat() for r in arts]
        d1, d2 = min(ds), max(ds)
        mrec = {
            "entity_id": eid, "entity_name": e["name"], "tier": e["tier"], "atom_id": m[0].atom_id,
            "n_atoms": len(m), "n_articles": len(arts), "first_date": d1, "last_date": d2,
            "span_days": (date.fromisoformat(d2) - date.fromisoformat(d1)).days,
            "event_date": r5g.compute_event_date(ds), "sids": [r.sitemap_id for r in arts],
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
        atoms = event_atoms.build_atoms([te.card_article(r) for r in crows], [vecs[r.sitemap_id] for r in crows],
                                        arm["cut"], eid, max_span_hours=arm["max_span_hours"])
        total_atoms += len(atoms)
        sing_atoms += sum(len(a.articles) == 1 for a in atoms)
        for comp in r5s._connected_components(atoms, k=r4.TOPK, max_dist=r4.PROPOSAL_MAX_DIST):
            if len(comp) == 1:
                _record_moment(eid, e, tuple(comp))
            else:
                multi_jobs.append((eid, e, comp))
    multi_jobs.sort(key=lambda item: (-len(item[2]), item[0]))

    def _run_component(eid: int, e: dict, comp):
        def _tier_judge(card_a, card_b) -> str:
            if pair_cap_limit is not None and (get_pair_spent() - pair_spent_start) >= pair_cap_limit:
                raise em.BudgetSpent(f"arm cap ${pair_cap_limit:.2f}")
            verdict = judge_fn(card_a, card_b)
            with arm_lock:
                tier_calls[e["tier"]] += 1
            return verdict

        counts: Counter = Counter()
        run = form_moments(comp, _tier_judge, eid, edge_check=arm["edge_check"], counts=counts)
        return eid, e, run, counts

    if multi_jobs:
        with ThreadPoolExecutor(max_workers=20) as pool:
            futs = [pool.submit(_run_component, eid, e, comp) for eid, e, comp in multi_jobs]
            for done, fut in enumerate(as_completed(futs), 1):
                eid, e, run, counts = fut.result()
                gate_counts.update(counts)
                if run.stopped is not None:
                    stops.append(run.stopped)
                    proposals_left += run.proposals_left
                for m in run.moments:
                    _record_moment(eid, e, m)
                if done % 200 == 0 or done == len(multi_jobs):
                    print(f"    [{arm['name']}] components {done}/{len(multi_jobs)} "
                          f"(arm_new=${max(0.0, get_pair_spent() - pair_spent_start):.4f}, total=${tracker.spent:.4f})",
                          flush=True)

    non_singleton.sort(key=lambda x: (x[0]["entity_id"], x[0]["sids"]))
    date_ok = r5g.check_date_sanity(all_moments)
    dup_moments = sum(round(r4.duplicate_rate(ms) * len(ms)) for ms in moments_by_entity.values())

    # an arm whose merges were not all judged has no comparable moments: it is not scored (SYS-252)
    pur_sample, pur_verdicts, pur_unjudged, pur_stopped = [], {}, [], None
    if not stops:
        rng = random.Random(seed)
        pur_sample = rng.sample(non_singleton, min(purity_sample, len(non_singleton)))
        pur_items = {
            # SYS-249's key: the same moment is the same panel item, so the shared panel cache answers it
            r5s._moment_key("r5s_pur", m["entity_id"], m["sids"]): {
                "entity": m["entity_name"], "members": [te.panel_article(r) for r in arts[:8]]}
            for m, arts in pur_sample
        }
        pur_verdicts, pur_unjudged, pur_stopped = te.judge_all_parallel(
            m_panel, pur_items, m_panel.spent + tracker.remaining())
    pure_ok = sum(v.label == "pure" for v in pur_verdicts.values())
    n_pur = len(pur_verdicts)

    # 60-day call counts x the strict prompt's measured cost per served verdict, scaled to the corpus's entities
    calls = sum(tier_calls.values())
    per_call = (get_served_usd() - served_start) / calls if calls else 0.0
    tier_sim_usd = {tier: n * per_call for tier, n in tier_calls.items()}
    proj_daily = ((tier_sim_usd["top"] / 60.0) * (r5s.CORPUS_TOP_ENTITIES / 10.0)
                  + (tier_sim_usd["mid"] / 60.0) * (r5s.CORPUS_MID_ENTITIES / 10.0))
    summary = {
        **arm,
        "atoms_total": total_atoms,
        "atom_singleton_share": (sing_atoms / total_atoms) if total_atoms else 0.0,
        "moments_total": len(all_moments),
        "moments_non_singleton": len(non_singleton),
        "edge_checked": gate_counts["edge_checked"],
        "edge_refused": gate_counts["edge_refused"],
        "duplicate_moments": dup_moments,
        "duplicate_moment_rate": dup_moments / len(all_moments) if all_moments else 0.0,
        "merge_stopped_components": len(stops),
        "merge_proposals_unjudged": proposals_left,
        "merge_stop_reasons": dict(Counter(stops)),
        "date_valid": date_ok[0],
        "date_total": date_ok[1],
        "purity_pure": pure_ok,
        "purity_n": n_pur,
        "purity_unjudged": len(pur_unjudged),
        "purity_stopped": pur_stopped,
        "purity_wilson_lower": r5g.wilson_lower(pure_ok, n_pur),
        "plain_mixing_rate": (n_pur - pure_ok) / n_pur if n_pur else 1.0,
        "judge_calls_60d": calls,
        "judge_usd_per_call": round(per_call, 8),
        "judge_new_spend_usd": round(max(0.0, get_pair_spent() - pair_spent_start), 6),
        "dev30_daily_judge_usd": round(sum(tier_sim_usd.values()) / 60.0, 6),
        "projected_daily_judge_usd": round(proj_daily, 6),
    }
    extra = {"pur_sample": pur_sample, "pur_verdicts": pur_verdicts, "date_ok": date_ok, "purity_ok": (pure_ok, n_pur)}
    return summary, non_singleton, extra


# ---------------------------------------------------------------------------------------------- the search

def run_search(rows_by_entity: dict, rows_by_id: dict, event_types: dict, vecs: dict, *,
               out_dir: str, make_pair_judge: Callable, make_panels: Callable, label_fn: Callable,
               anchors: Sequence, anchor_items: dict, log_usage: Callable,
               arms: Optional[Sequence[dict]] = None, max_usd: float = MAX_USD,
               purity_sample: int = PURITY_SAMPLE, label_sample: int = LABEL_SAMPLE,
               seed: int = SEED, prior_spend_usd: float = 0.0, silver_fn: Optional[Callable] = None) -> dict:
    """Run the round-3 sweep and the R5 gates on its winner; returns the report (also written to r7_search_dev.json).
    `silver_fn(tracker)` measures the strict prompt on R4's silver sample first, inside the same cap."""
    arms = list(arms or SWEEP_ARMS)
    log_usage = eval_usage(log_usage)
    tracker = r5s.SpendTracker(max_usd=max_usd)
    m_panel, lbl_panel = (r6._UnjudgedOnError(p) for p in make_panels(tracker, log_usage))
    gate_reserve = min(0.45, 0.25 * max_usd)

    incomplete: List[str] = []
    silver = silver_fn(tracker) if silver_fn is not None else None
    if silver is not None and silver["unjudged"]:
        incomplete.append(f"silver: {silver['unjudged']} pairs unjudged ({silver['stop_reasons']})")
    arm_summaries, arm_artifacts = [], {}
    for idx, arm in enumerate(arms):
        remaining_arms = len(arms) - idx
        panel_reserve = 0.05 * remaining_arms if max_usd >= 1.0 else 0.0
        allowed_pair_new = max(0.0, (tracker.remaining() - gate_reserve - panel_reserve) / remaining_arms)
        summary, non_singleton, extra = _evaluate_arm(
            arm, rows_by_entity, rows_by_id, event_types, vecs, make_pair_judge, m_panel, tracker, log_usage,
            seed, purity_sample, pair_cap_limit=allowed_pair_new)
        arm_summaries.append(summary)
        arm_artifacts[arm["name"]] = (non_singleton, extra)
        if summary["merge_stopped_components"]:
            incomplete.append(f"arm {arm['name']}: {summary['merge_stopped_components']} component(s) stopped, "
                              f"{summary['merge_proposals_unjudged']} merge proposals unjudged "
                              f"{summary['merge_stop_reasons']} (not scored)")
        print(f"  arm {arm['name']:<26s}: atoms={summary['atoms_total']:5d} "
              f"moments={summary['moments_total']:5d} (ns={summary['moments_non_singleton']:4d}) "
              f"edge={summary['edge_refused']}/{summary['edge_checked']} calls={summary['judge_calls_60d']:5d} "
              f"purity={summary['purity_pure']}/{summary['purity_n']} (LB {summary['purity_wilson_lower']:.3f}) "
              f"dup={summary['duplicate_moment_rate']:.3f} proj/day=${summary['projected_daily_judge_usd']:.4f} "
              f"spend=${tracker.spent:.4f}", flush=True)

    scored = [s for s in arm_summaries if not s["merge_stopped_components"]]
    winner = max(scored, key=lambda s: (
        s["purity_unjudged"] == 0 and s["purity_stopped"] is None,
        s["date_total"] > 0 and s["date_valid"] == s["date_total"],
        s["purity_wilson_lower"],
        -s["plain_mixing_rate"],
        -s["projected_daily_judge_usd"],
        s["moments_non_singleton"],
    )) if scored else None

    report = {"seed": seed, "max_usd": max_usd, "silver": silver, "arms": arm_summaries, "winner": winner,
              "incomplete": incomplete, "gates": {}, "failure_breakdown": {}}
    if winner is not None:
        report.update(r6._gate_winner(winner, arm_artifacts[winner["name"]], m_panel, lbl_panel, tracker, label_fn,
                                      log_usage, anchors, anchor_items, seed, label_sample, incomplete))
    report["spend_usd"] = {
        "total": round(prior_spend_usd + tracker.spent, 6),
        "run_new_spend_usd": round(tracker.spent, 6),
        "prior_cache_spend_usd": round(prior_spend_usd, 6),
        "moment_panel": round(m_panel.spent, 6),
        "label_panel": round(lbl_panel.spent, 6),
    }

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, SEARCH_REPORT)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=str)
        f.write("\n")
    _print_report(report, out_path, prior_spend_usd, tracker.spent)
    return report


def _print_report(report: dict, out_path: str, prior_spend_usd: float, run_spend: float) -> None:
    from newscrawler.core import judge_panel as jp
    winner, gates, silver = report["winner"], report["gates"], report["silver"]
    print("\n=== SYS-254 WINNING METHOD & R5 DEV GATES ===", flush=True)
    if silver is not None:
        print(f"strict prompt on R4 silver: recall {silver['recall']:.3f} ({silver['pos_same']}/{silver['pos_n']} "
              f"positives same), hard-neg mixing {silver['mixing']:.3f} ({silver['neg_same']}/{silver['neg_n']})",
              flush=True)
    if winner is None:
        print("winner: none (no arm had every merge proposal judged)", flush=True)
    else:
        print(f"winner: {winner['name']} (edge_check={winner['edge_check']}, cut={winner['cut']}, central-only, "
              f"72 h atoms, evorg2; edge refused {winner['edge_refused']}/{winner['edge_checked']})", flush=True)
        mc = gates["moment_calibration"]
        print(f"moment_calibration: {mc['status']} "
              f"(splices {mc['splices_flagged'][0]}/{mc['splices_flagged'][1]} = {mc['splices_rate']:.3f} [>= 0.95], "
              f"pure_flagged {mc['pure_flagged'][0]}/{mc['pure_flagged'][1]} = {mc['pure_flagged_rate']:.3f} "
              f"[<= 0.03], kappa {jp.kappa_text(report['kappa'])})", flush=True)
        pg = gates["purity"]
        print(f"purity:             {pg['status']} "
              f"({pg['pure']}/{pg['n']} pure, Wilson 95% LB {pg['wilson_lower']:.3f} [>= {pg['bar']:.2f}])", flush=True)
        lg = gates["label_support"]
        print(f"label_support:      {lg['status']} "
              f"({lg['supported']}/{lg['n']} supported, Wilson 95% LB {lg['wilson_lower']:.3f} [>= {lg['bar']:.2f}]; "
              f"precheck refused {report['label_precheck_refused']}/{report['label_n']})", flush=True)
        dg = gates["date_sanity"]
        print(f"date_sanity:        {dg['status']} ({dg['valid']}/{dg['total']} valid [100%])", flush=True)
        pm = gates["plain_mixing_rate"]
        print(f"plain_mixing_rate:  {pm['status']} ({pm['mixed']}/{pm['n']} = {pm['value']:.3f} "
              f"[<= {pm['ref_bar']:.3f}])", flush=True)
        print(f"duplicate-moment rate: {winner['duplicate_moment_rate']:.3f} "
              f"({winner['duplicate_moments']}/{winner['moments_total']})", flush=True)
        print(f"projected daily judge spend: ${winner['projected_daily_judge_usd']:.4f}/day "
              f"(dev30 ${winner['dev30_daily_judge_usd']:.4f}/day, ${winner['judge_usd_per_call']:.6f}/call)",
              flush=True)
    for stage in report["incomplete"]:
        print(f"INCOMPLETE {stage}", flush=True)
    print(f"total eval spend (this run): ${run_spend:.4f} (cumulative SYS-254 ${prior_spend_usd + run_spend:.4f} "
          f"of <= ${MAX_USD:.2f}); wrote {out_path}", flush=True)


# ---------------------------------------------------------------------------------------------- live CLI

def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-254: ADR-036 round-3 dev method search.")
    parser.add_argument("--dev", action="store_true", help="Run the search on the frozen R0 dev entities")
    args = parser.parse_args()
    if not args.dev:
        raise SystemExit("pass --dev (the held-out gate run is out of scope for SYS-254)")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core import event_card, event_moments as em, judge_panel as jp
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )

    encoder = json.load(open(r5g.R3_REPORT, encoding="utf-8"))["encoder"]
    vecs = r3.load_vec_cache(encoder)
    if not vecs:
        raise SystemExit(f"no cached {encoder} vectors: run timeline_r3_atom_cut.py first")

    db = te.client()
    rows_by_entity, rows_by_id, event_types = load_dev_dataset(db, te.dev_entities(), vecs)
    silver_pos, silver_neg = r4_silver_sample(te.OUT_DIR)
    silver_rows = load_rows_by_ids(db, sorted({s for p in silver_pos + silver_neg for s in p}))
    missing = sorted({s for p in silver_pos + silver_neg for s in p} - (set(silver_rows) & set(vecs)))
    if missing:
        raise SystemExit(f"SYS-254: {len(missing)} silver articles have no row or cached vector: {missing[:10]}")

    usage_ds = SQLAlchemyKnowledgeDataSource(db)
    usage_lock = threading.Lock()

    def safe_log_usage(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-254: refusing non-eval usage key {model_key!r}")
        with usage_lock:
            usage_ds.increment_api_call_count(model_key, inp, out, usd)

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    model = os.environ.get("OPENAI_MODEL") or OPENAI_MODEL
    if not api_key:
        raise SystemExit("SYS-254 requires OPENAI_API_KEY for SumoPod")

    judge_cache = os.path.join(te.OUT_DIR, SEARCH_JUDGE_CACHE)
    lbl_cache = os.path.join(te.OUT_DIR, SEARCH_LABEL_CACHE)
    prior_usd = 0.0
    for cache_file in (judge_cache, lbl_cache):
        if os.path.exists(cache_file):
            with open(cache_file, encoding="utf-8") as f:
                prior_usd += sum(float(json.loads(line).get("cost_usd", 0.0)) for line in f if line.strip())
    # the panels cache elsewhere, so a previous run's own total also bounds what was spent
    prev_report = os.path.join(te.OUT_DIR, SEARCH_REPORT)
    if os.path.exists(prev_report):
        with open(prev_report, encoding="utf-8") as f:
            prior_usd = max(prior_usd, float(json.load(f)["spend_usd"]["total"]))
    run_cap_usd = max(0.0, MAX_USD - prior_usd)

    pair_provider = OpenAICompatProvider(model, api_key, base_url, timeout_s=30, max_tokens=200, reasoning_effort="none")
    pair_judge = r4.CachedSingleJudge(pair_provider, safe_log_usage, judge_cache, run_cap_usd)

    def _ask_strict(tracker, key: str, card_a, card_b, served: dict) -> str:
        with pair_judge.lock:
            if key in pair_judge.cache:
                rec = pair_judge.cache[key]
                served["usd"] += float(rec.get("cost_usd", 0.0))
                return rec["verdict"]
        est = 0.0006
        if not tracker.try_reserve(est):
            raise em.BudgetSpent(f"global cap ${tracker.max_usd:.2f}")
        actual = 0.0
        try:
            # SumoPod drops connections under 20 workers; one drop would leave a whole component unjudged
            for attempt in range(PAIR_RETRIES + 1):
                try:
                    rec = pair_judge.ask(key, strict_card_pair_prompt(card_a, card_b))
                    break
                except em.BudgetSpent:
                    raise
                except Exception:
                    if attempt == PAIR_RETRIES:
                        raise
                    time.sleep(2.0 * 2 ** attempt)
            actual = float(rec.get("cost_usd", 0.0))
            with pair_judge.lock:
                served["usd"] += actual
            return rec["verdict"]
        finally:
            tracker.settle(est, actual)

    def make_pair_judge(tracker, _log_fn):
        served = {"usd": 0.0}

        def _ask(card_a, card_b) -> str:
            ka = f"{card_a.span}|{card_a.atom_count}|{card_a.headline[:60]}"
            kb = f"{card_b.span}|{card_b.atom_count}|{card_b.headline[:60]}"
            return _ask_strict(tracker, f"r7_strict|branch|ab|{ka}||{kb}", card_a, card_b, served)

        return _ask, (lambda: pair_judge.spent), (lambda: served["usd"])

    def card_of(row):
        return event_card.build_card([event_card.Atom(f"atom-{row.sitemap_id}", [te.card_article(row)],
                                                      vecs[row.sitemap_id])])

    def silver_fn(tracker) -> dict:
        served = {"usd": 0.0}
        jobs = [(kind, a, b) for kind, pairs in (("pos", silver_pos), ("neg", silver_neg)) for a, b in pairs]
        verdicts, stops = {}, Counter()
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = {pool.submit(_ask_strict, tracker, f"r7_silver|ab|{a}|{b}", card_of(silver_rows[a]),
                                card_of(silver_rows[b]), served): (kind, a, b) for kind, a, b in jobs}
            for fut in as_completed(futs):
                try:
                    verdicts[futs[fut]] = fut.result()
                except Exception as e:
                    stops[type(e).__name__] += 1
        pos_same = sum(v == "same" for (k, _, _), v in verdicts.items() if k == "pos")
        neg_same = sum(v == "same" for (k, _, _), v in verdicts.items() if k == "neg")
        pos_n = sum(k == "pos" for k, _, _ in verdicts)
        neg_n = sum(k == "neg" for k, _, _ in verdicts)
        return {"pos_n": pos_n, "pos_same": pos_same, "recall": pos_same / pos_n if pos_n else 0.0,
                "neg_n": neg_n, "neg_same": neg_same, "mixing": neg_same / neg_n if neg_n else 0.0,
                "unjudged": len(jobs) - len(verdicts), "stop_reasons": dict(stops), "usd": round(served["usd"], 6)}

    def make_panels(tracker, _log_fn):
        m_raw, _ = te.panel(jp.MOMENT, db)
        l_raw, _ = te.panel(jp.MOMENT_LABEL, db)
        return r5s._BudgetPanel(m_raw, tracker), r5s._BudgetPanel(l_raw, tracker)

    script = te.panel_script()
    lbl_provider = OpenAICompatProvider(script.GLM_JUDGE, api_key, base_url, reasoning_effort="low")
    labeler = r4.CachedSingleJudge(lbl_provider, safe_log_usage, lbl_cache, run_cap_usd)
    for name in SEED_LABEL_CACHES:     # same moment, same prompt: the earlier round's label
        path = os.path.join(te.OUT_DIR, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    labeler.cache.setdefault(row["key"], row)

    def label_fn(tracker, key: str, entity_name: str, arts, _log_fn):
        return r5s.generate_label_tracked(labeler, tracker, key, entity_name, arts)

    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        anchor_items, anchors = script.moment_anchors(session, SEED)

    print(f"SYS-254 round-3 dev search across {len(SWEEP_ARMS)} arms (30 dev entities, central-only, 60 days, "
          f"silver {len(silver_pos)}+{len(silver_neg)}, run cap ${run_cap_usd:.4f} of <= ${MAX_USD:.2f}, "
          f"prior ${prior_usd:.4f})...", flush=True)
    report = run_search(rows_by_entity, rows_by_id, event_types, vecs, out_dir=te.OUT_DIR,
                        make_pair_judge=make_pair_judge, make_panels=make_panels, label_fn=label_fn,
                        anchors=anchors, anchor_items=anchor_items, log_usage=safe_log_usage,
                        arms=SWEEP_ARMS, max_usd=run_cap_usd, prior_spend_usd=prior_usd, silver_fn=silver_fn)
    return exit_status(report)


if __name__ == "__main__":
    sys.exit(main())
