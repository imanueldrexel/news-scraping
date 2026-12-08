"""SYS-252 (#537): ADR-036 dev method search, round 2 after SYS-249's FAIL.

Every arm reads central articles only (SYS-250's `load_rows`), 72 h atoms, `evorg2` on and SYS-251's label pre-check,
and sweeps the merge rule {SYS-249's single pass, shared anchor} x atom cut {0.00, 0.07} over the frozen R0 dev draw.
The shared-anchor rule refuses a merge before the pair judge is asked unless the two cards share a non-target entity
or a headline content word (scope B's rule, `.10x/decisions/product-manager/entity-timeline.md`). Scores the 5
frozen R5 bars on the winning arm without lowering any bar.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r6_search.py --dev

Read-only on prod tables (`SET TRANSACTION READ ONLY`); spend logged only as `eval:<model>` and capped at MAX_USD
($3.00). Reads, never writes, SYS-241's and SYS-249's reports and caches. Writes reports/timeline_eval/r6_search_dev.json
and exits 1 when any arm or gate stage was not fully judged.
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
from typing import Callable, List, Optional, Sequence, Set

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r4_judge as r4  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402
import timeline_r5_search as r5s  # noqa: E402

SEED = r5s.SEED
MAX_USD = 3.00
PURITY_SAMPLE = r5s.PURITY_SAMPLE
LABEL_SAMPLE = r5s.LABEL_SAMPLE
PAIR_RETRIES = 4                # backoff 2, 4, 8, 16 s on a dropped connection

SEARCH_REPORT = "r6_search_dev.json"
SEARCH_JUDGE_CACHE = "r6_search_judge_cache.jsonl"
SEARCH_LABEL_CACHE = "r6_search_labels_cache.jsonl"
# read to seed the pair judge and the labeler, never written (SYS-241, SYS-249)
SEED_JUDGE_CACHES = ("r4_judge_cache.jsonl", "r5_week_cache.jsonl", "r5_gates_judge_cache.jsonl",
                     r5s.SEARCH_JUDGE_CACHE)
SEED_LABEL_CACHE = r5s.SEARCH_LABEL_CACHE

SWEEP_ARMS = [
    {"name": f"central_{merge}_c{int(cut * 100):03d}", "max_span_hours": 72.0, "evorg2": True, "cut": cut,
     "merge": merge}
    for merge in ("single", "anchor") for cut in (0.00, 0.07)
]

load_dev_dataset = r5s.load_dev_dataset


# ---------------------------------------------------------------------------------------------- shared-anchor rule

def _headline_words(card, target_names: Set[str]) -> Set[str]:
    from newscrawler.core import story_words
    return set(story_words.content_words(card.headline)) - target_names


def shared_anchor(card_a, card_b, target_id: int) -> bool:
    """True when the cards share a non-target entity or a headline content word. The target's own name is no anchor:
    central-only membership puts it in nearly every headline."""
    from newscrawler.core import story_words
    if ({e for e, _ in card_a.entities} & {e for e, _ in card_b.entities}) - {target_id}:
        return True
    target_names = {w for card in (card_a, card_b) for e, name in card.entities if e == target_id
                    for w in story_words.content_words(name)}
    return bool(_headline_words(card_a, target_names) & _headline_words(card_b, target_names))


def anchor_gate(judge: Callable, target_id: int, counts: Counter) -> Callable:
    """`judge` behind the shared-anchor rule: a pair with no anchor is "different" without a judge call."""
    def _gated(card_a, card_b) -> str:
        if not shared_anchor(card_a, card_b, target_id):
            counts["no_shared_anchor"] += 1
            return "different"
        return judge(card_a, card_b)
    return _gated


def eval_usage(log_usage: Callable) -> Callable:
    def _log(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-252: refusing non-eval usage key {model_key!r}")
        log_usage(model_key, inp, out, usd)
    return _log


class _UnjudgedOnError:
    """A panel whose provider error leaves the item unjudged (listed in `incomplete`) instead of ending the run."""

    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def judge(self, item: dict, key: str = ""):
        from newscrawler.core import judge_panel as jp
        from newscrawler.core.extraction_provider import ProviderQuotaExhausted
        try:
            return self._inner.judge(item, key=key)
        except (jp.NoAnswer, ProviderQuotaExhausted):
            raise
        except Exception as e:
            raise jp.NoAnswer(f"{type(e).__name__}: {e}") from e


def exit_status(report: dict) -> int:
    return 1 if report["incomplete"] else 0


# ---------------------------------------------------------------------------------------------- one arm

def _evaluate_arm(arm: dict, rows_by_entity: dict, rows_by_id: dict, event_types: dict, vecs: dict,
                  pair_judge_factory: Callable, m_panel, tracker: r5s.SpendTracker, log_usage: Callable,
                  seed: int, purity_sample: int, pair_cap_limit: Optional[float]):
    from newscrawler.core import event_atoms, event_moments as em, syndication

    arm_lock = threading.Lock()
    judge_fn, get_pair_spent = pair_judge_factory(tracker, log_usage)
    pair_spent_start = get_pair_spent()
    tier_calls = {"top": 0, "mid": 0, "tail": 0}
    gate_counts: Counter = Counter()
    stops: List[str] = []
    proposals_left = 0
    total_atoms = sing_atoms = 0
    all_moments, non_singleton, multi_jobs = [], [], []

    def _record_moment(eid: int, e: dict, m):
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
        judge = anchor_gate(_tier_judge, eid, counts) if arm["merge"] == "anchor" else _tier_judge
        run = r4.form_moments_topk(comp, judge, eid, k=r4.TOPK, max_dist=r4.PROPOSAL_MAX_DIST)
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

    # 60-day call counts x the measured pair-judge cost ($0.000114/call), scaled to the corpus's active entities
    tier_sim_usd = {tier: n * 0.000114 for tier, n in tier_calls.items()}
    proj_daily = ((tier_sim_usd["top"] / 60.0) * (r5s.CORPUS_TOP_ENTITIES / 10.0)
                  + (tier_sim_usd["mid"] / 60.0) * (r5s.CORPUS_MID_ENTITIES / 10.0))
    summary = {
        **arm,
        "atoms_total": total_atoms,
        "atom_singleton_share": (sing_atoms / total_atoms) if total_atoms else 0.0,
        "moments_total": len(all_moments),
        "moments_non_singleton": len(non_singleton),
        "no_shared_anchor": gate_counts["no_shared_anchor"],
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
        "judge_calls_60d": sum(tier_calls.values()),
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
               seed: int = SEED, prior_spend_usd: float = 0.0) -> dict:
    """Run the round-2 sweep and the R5 gates on its winner; returns the report (also written to r6_search_dev.json)."""
    from newscrawler.core import judge_panel as jp

    arms = list(arms or SWEEP_ARMS)
    log_usage = eval_usage(log_usage)
    tracker = r5s.SpendTracker(max_usd=max_usd)
    m_panel, lbl_panel = (_UnjudgedOnError(p) for p in make_panels(tracker, log_usage))
    gate_reserve = min(0.45, 0.25 * max_usd)

    incomplete: List[str] = []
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
        print(f"  arm {arm['name']:<20s}: atoms={summary['atoms_total']:5d} "
              f"moments={summary['moments_total']:5d} (ns={summary['moments_non_singleton']:4d}) "
              f"no_anchor={summary['no_shared_anchor']:5d} calls={summary['judge_calls_60d']:5d} "
              f"purity={summary['purity_pure']}/{summary['purity_n']} (LB {summary['purity_wilson_lower']:.3f}) "
              f"proj/day=${summary['projected_daily_judge_usd']:.4f} spend=${tracker.spent:.4f}", flush=True)

    scored = [s for s in arm_summaries if not s["merge_stopped_components"]]
    winner = max(scored, key=lambda s: (
        s["purity_unjudged"] == 0 and s["purity_stopped"] is None,
        s["date_total"] > 0 and s["date_valid"] == s["date_total"],
        s["purity_wilson_lower"],
        -s["plain_mixing_rate"],
        -s["projected_daily_judge_usd"],
        s["moments_non_singleton"],
    )) if scored else None

    report = {"seed": seed, "max_usd": max_usd, "arms": arm_summaries, "winner": winner, "incomplete": incomplete,
              "gates": {}, "failure_breakdown": {}}
    if winner is not None:
        report.update(_gate_winner(winner, arm_artifacts[winner["name"]], m_panel, lbl_panel, tracker, label_fn,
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


def _gate_winner(winner: dict, artifacts, m_panel, lbl_panel, tracker, label_fn: Callable, log_usage: Callable,
                 anchors: Sequence, anchor_items: dict, seed: int, label_sample: int, incomplete: List[str]) -> dict:
    """The 5 frozen R5 bars on the winning arm, as SYS-249 measured them; a partly judged stage goes to `incomplete`."""
    from newscrawler.core import judge_panel as jp

    w_non_sing, w_extra = artifacts
    cal_verdicts, cal_unjudged, cal_stopped = te.judge_all_parallel(
        m_panel, anchor_items, m_panel.spent + tracker.remaining())
    cal = jp.calibrate(jp.MOMENT, cal_verdicts, anchors)
    splices = [a for a in anchors if a.label == "mixed"]
    pures = [a for a in anchors if a.label == "pure"]
    splices_flagged = sum(cal_verdicts[a.item_id].label == "mixed" for a in splices if a.item_id in cal_verdicts)
    pure_flagged = sum(cal_verdicts[a.item_id].label != "pure" for a in pures if a.item_id in cal_verdicts)

    rng = random.Random(seed)
    lab_sample = rng.sample(w_non_sing, min(label_sample, len(w_non_sing)))
    labels_out, refused, refusal_reasons = {}, 0, Counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {}
        for m, arts in lab_sample:
            key = r5s._moment_key("r5s_lbl", m["entity_id"], m["sids"])
            futs[pool.submit(label_fn, tracker, key, m["entity_name"], arts, log_usage)] = (key, m, arts)
        for fut in as_completed(futs):
            key, m, arts = futs[fut]
            lbl, ref, why = fut.result()
            refused += int(ref)
            if ref:
                refusal_reasons[why] += 1
            labels_out[key] = (m, arts, lbl, ref, why)
    lbl_items = {key: {"entity": m["entity_name"], "label": lbl, "members": [te.panel_article(r) for r in arts[:8]]}
                 for key, (m, arts, lbl, _, _) in labels_out.items()}
    lbl_verdicts, lbl_unjudged, lbl_stopped = te.judge_all_parallel(
        lbl_panel, lbl_items, lbl_panel.spent + tracker.remaining())
    lbl_ok = sum(v.label == "supported" for v in lbl_verdicts.values())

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
    return {
        "gates": gates,
        "kappa": cal.kappa,
        "label_precheck_refused": refused,
        "label_n": len(labels_out),
        "label_refusal_reasons": dict(refusal_reasons),
        "failure_breakdown": {
            "purity": r5s._purity_breakdown(w_extra["pur_sample"], w_extra["pur_verdicts"], m_panel),
            "label_support": r5s._label_breakdown(labels_out, lbl_verdicts, lbl_panel),
        },
    }


def _print_report(report: dict, out_path: str, prior_spend_usd: float, run_spend: float) -> None:
    from newscrawler.core import judge_panel as jp
    winner, gates = report["winner"], report["gates"]
    print("\n=== SYS-252 WINNING METHOD & R5 DEV GATES ===", flush=True)
    if winner is None:
        print("winner: none (no arm had every merge proposal judged)", flush=True)
    else:
        print(f"winner: {winner['name']} (merge={winner['merge']}, cut={winner['cut']}, central-only, "
              f"72 h atoms, evorg2)", flush=True)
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
        print(f"projected daily judge spend: ${winner['projected_daily_judge_usd']:.4f}/day "
              f"(dev30 ${winner['dev30_daily_judge_usd']:.4f}/day)", flush=True)
    for stage in report["incomplete"]:
        print(f"INCOMPLETE {stage}", flush=True)
    print(f"total eval spend (this run): ${run_spend:.4f} (cumulative SYS-252 ${prior_spend_usd + run_spend:.4f} "
          f"of <= ${MAX_USD:.2f}); wrote {out_path}", flush=True)


# ---------------------------------------------------------------------------------------------- live CLI

def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-252: ADR-036 round-2 dev method search.")
    parser.add_argument("--dev", action="store_true", help="Run the search on the frozen R0 dev entities")
    args = parser.parse_args()
    if not args.dev:
        raise SystemExit("pass --dev (the held-out gate run is out of scope for SYS-252)")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from sqlalchemy import text
    from newscrawler.core import event_moments as em, judge_panel as jp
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

    usage_ds = SQLAlchemyKnowledgeDataSource(db)
    usage_lock = threading.Lock()

    def safe_log_usage(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-252: refusing non-eval usage key {model_key!r}")
        with usage_lock:
            usage_ds.increment_api_call_count(model_key, inp, out, usd)

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    model = os.environ.get("OPENAI_MODEL") or OPENAI_MODEL
    if not api_key:
        raise SystemExit("SYS-252 requires OPENAI_API_KEY for SumoPod")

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
    for name in SEED_JUDGE_CACHES:
        path = os.path.join(te.OUT_DIR, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    pair_judge.cache.setdefault(row["key"], row)

    def make_pair_judge(tracker, _log_fn):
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
                # SumoPod drops connections under 20 workers; one drop would leave a whole component unjudged
                for attempt in range(PAIR_RETRIES + 1):
                    try:
                        rec = pair_judge.ask(key, r4.card_pair_prompt(card_a, card_b))
                        break
                    except em.BudgetSpent:
                        raise
                    except Exception:
                        if attempt == PAIR_RETRIES:
                            raise
                        time.sleep(2.0 * 2 ** attempt)
                actual = float(rec.get("cost_usd", 0.0))
                return rec["verdict"]
            finally:
                tracker.settle(est, actual)

        return _ask, (lambda: pair_judge.spent)

    def make_panels(tracker, _log_fn):
        m_raw, _ = te.panel(jp.MOMENT, db)
        l_raw, _ = te.panel(jp.MOMENT_LABEL, db)
        return r5s._BudgetPanel(m_raw, tracker), r5s._BudgetPanel(l_raw, tracker)

    script = te.panel_script()
    lbl_provider = OpenAICompatProvider(script.GLM_JUDGE, api_key, base_url, reasoning_effort="low")
    labeler = r4.CachedSingleJudge(lbl_provider, safe_log_usage, lbl_cache, run_cap_usd)
    seed_lbl = os.path.join(te.OUT_DIR, SEED_LABEL_CACHE)
    if os.path.exists(seed_lbl):        # same moment, same prompt: SYS-249's label; SYS-251's pre-check re-reads it
        with open(seed_lbl, encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                labeler.cache.setdefault(row["key"], row)

    def label_fn(tracker, key: str, entity_name: str, arts, _log_fn):
        return r5s.generate_label_tracked(labeler, tracker, key, entity_name, arts)

    with db.get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        anchor_items, anchors = script.moment_anchors(session, SEED)

    print(f"SYS-252 round-2 dev search across {len(SWEEP_ARMS)} arms (30 dev entities, central-only, 60 days, "
          f"run cap ${run_cap_usd:.4f} of <= ${MAX_USD:.2f}, prior ${prior_usd:.4f})...", flush=True)
    report = run_search(rows_by_entity, rows_by_id, event_types, vecs, out_dir=te.OUT_DIR,
                        make_pair_judge=make_pair_judge, make_panels=make_panels, label_fn=label_fn,
                        anchors=anchors, anchor_items=anchor_items, log_usage=safe_log_usage,
                        arms=SWEEP_ARMS, max_usd=run_cap_usd, prior_spend_usd=prior_usd)
    return exit_status(report)


if __name__ == "__main__":
    sys.exit(main())
