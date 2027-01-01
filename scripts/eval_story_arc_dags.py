#!/usr/bin/env python3
"""SYS-340 (#706, ADR-053 / ADR-035): Read-only evaluation of 180-day Story Arc DAG edges.

Usage:
    venv\\Scripts\\python.exe scripts/eval_story_arc_dags.py --dry-run --seed 20261219 --sample 150
    venv\\Scripts\\python.exe scripts/eval_story_arc_dags.py --seed 20261219 --sample 150 --with-verifier
    venv\\Scripts\\python.exe scripts/eval_story_arc_dags.py --seed 20261220 --sample 150 --with-verifier --exclude-keys-from reports/intel_eval/story_arc_dags_run1_keys.json

Strictly read-only on production `newsaggregator` (sets `readonly=True, autocommit=True` and
asserts `SHOW transaction_read_only = on`). Total SumoPod spend across calibration + verifier +
eval is hard-capped at <= $0.50 (and borderline verifier strictly <= $0.15/day).
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
from typing import Dict, List, Optional, Sequence, Set, Tuple

import networkx as nx
import psycopg2

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.story_arc_dag import (  # noqa: E402
    DAILY_JUDGE_CAP_USD,
    HIGH_COSINE_MIN,
    MAX_WINDOW_DAYS,
    MIN_AVAILABLE_SPAN_DAYS,
    PROD_BORDERLINE_COSINE_MIN,
    PROMPT_VERSION,
    build_story_arc_dags,
    compute_entity_idf,
    is_cross_case_kpk_edge,
    is_recurring_series_headline,
)
from scripts import build_story_arc_dags as builder  # noqa: E402

MAX_TOTAL_SPEND_USD = 0.50
WILSON_LB_BAR = 0.88
DEFAULT_REPORT_PATH = ROOT / "reports" / "intel_eval" / "story_arc_dags_eval_report.json"
DEFAULT_VERIFIER_CACHE = ROOT / "reports" / "intel_eval" / "story_arc_borderline_cache.jsonl"


def _load_judge_panel_script():
    script_path = ROOT / "scripts" / "judge_panel.py"
    spec = importlib.util.spec_from_file_location("judge_panel_script", script_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wilson_lower(correct: int, n: int, z: float = jp.Z_ONE_SIDED_95) -> float:
    if n <= 0:
        return 0.0
    wrong = n - correct
    return max(0.0, 1.0 - jp.wilson_upper(wrong, n, z=z))


def open_readonly_connection():
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        row = cur.fetchone()
    if not row or str(row[0]).strip().lower() != "on":
        raise RuntimeError(f"Expected transaction_read_only=on, got {row!r}")
    return conn


class FilePairCache:
    """Read-only-DB-safe local JSONL cache for single-model borderline verifier verdicts."""

    def __init__(self, path: Path):
        self.path = path
        self._mem: Dict[Tuple[int, int, str], str] = {}
        if path.exists():
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    self._mem[(int(row["p"]), int(row["c"]), str(row["pv"]))] = str(row["verdict"])

    def get(self, key: Tuple[int, int, str]) -> Optional[str]:
        return self._mem.get(key)

    def put(self, key: Tuple[int, int, str], verdict: str, cost_usd: float) -> None:
        self._mem[key] = verdict
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(
                json.dumps(
                    {"p": key[0], "c": key[1], "pv": key[2], "verdict": verdict, "cost_usd": float(cost_usd)},
                    ensure_ascii=False,
                )
                + "\n"
            )


def _edge_to_panel_item(edge, by_id, hub_ids) -> dict:
    p = by_id[edge.parent_event_id]
    c = by_id[edge.child_event_id]
    shared_ids = sorted(set(p.entity_ids) & set(c.entity_ids))
    shared_non_hub = [p.entity_names.get(e, str(e)) for e in shared_ids if e not in hub_ids]
    shared_all = [p.entity_names.get(e, str(e)) for e in shared_ids]
    return {
        "shared_entities": shared_non_hub or shared_all,
        "parent": {
            "event_id": p.event_id,
            "date": p.event_date.isoformat(),
            "headline": p.title,
            "lead": p.lead,
        },
        "child": {
            "event_id": c.event_id,
            "date": c.event_date.isoformat(),
            "headline": c.title,
            "lead": c.lead,
        },
        "cosine_sim": round(edge.cosine_sim, 4),
        "idf_jaccard": round(edge.idf_jaccard, 4),
        "link_method": edge.link_method,
    }


def _load_excluded_keys(path_str: Optional[str]) -> Set[str]:
    if not path_str:
        return set()
    data = json.loads(Path(path_str).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {str(k) for k in data}
    if isinstance(data, dict) and "sampled_keys" in data:
        return {str(k) for k in data["sampled_keys"]}
    return set()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Story Arc DAG precision evaluation (SYS-340 AC3)")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--sample", type=int, default=150)
    parser.add_argument("--max-window-days", type=int, default=MAX_WINDOW_DAYS)
    parser.add_argument("--vec-dir", type=str, default=None)
    parser.add_argument("--max-spend-usd", type=float, default=MAX_TOTAL_SPEND_USD)
    parser.add_argument("--with-verifier", action="store_true", help="Enable cached single-model borderline verifier (<= $0.15/day)")
    parser.add_argument("--verifier-cap-usd", type=float, default=DAILY_JUDGE_CAP_USD)
    parser.add_argument("--verifier-cache", type=str, default=str(DEFAULT_VERIFIER_CACHE))
    parser.add_argument("--exclude-keys-from", type=str, default=None, help="JSON file of edge keys to exclude for disjoint held-out draw")
    parser.add_argument("--dry-run", action="store_true", help="Pre-spend check ($0.0000): verify pool size & invariants")
    parser.add_argument("--report-path", type=str, default=str(DEFAULT_REPORT_PATH))
    args = parser.parse_args(argv)

    if args.max_spend_usd > MAX_TOTAL_SPEND_USD:
        raise SystemExit(f"--max-spend-usd {args.max_spend_usd} exceeds hard cap ${MAX_TOTAL_SPEND_USD:.2f}")
    if args.verifier_cap_usd > DAILY_JUDGE_CAP_USD:
        raise SystemExit(f"--verifier-cap-usd {args.verifier_cap_usd} exceeds ADR-053 cap ${DAILY_JUDGE_CAP_USD:.2f}")

    excluded_keys = _load_excluded_keys(args.exclude_keys_from)

    vec_dir = builder.resolve_event_vec_dir(args.vec_dir)
    conn = open_readonly_connection()
    try:
        nodes, meta = builder.load_event_nodes(conn, vec_dir=vec_dir, max_window_days=args.max_window_days)
    finally:
        conn.close()

    verifier_cache = FilePairCache(Path(args.verifier_cache))
    verifier_fn = None if (args.dry_run or not args.with_verifier) else builder.make_live_borderline_judge()

    result = build_story_arc_dags(
        nodes,
        max_window_days=args.max_window_days,
        high_cosine_min=HIGH_COSINE_MIN,
        borderline_cosine_min=PROD_BORDERLINE_COSINE_MIN,
        borderline_judge=verifier_fn,
        pair_cache=verifier_cache,
        daily_cap_usd=args.verifier_cap_usd,
        prompt_version=PROMPT_VERSION,
    )
    by_id = {n.event_id: n for n in nodes}
    _, hub_ids = compute_entity_idf([n for n in nodes if n.event_id not in result.suppressed_event_ids])

    # Structural invariant audit
    g = nx.DiGraph([(e.parent_event_id, e.child_event_id) for e in result.edges])
    is_dag = nx.is_directed_acyclic_graph(g) if result.edges else True
    is_reduced = (set(nx.transitive_reduction(g).edges()) == set(g.edges())) if result.edges else True
    chronological = all(by_id[e.parent_event_id].event_date < by_id[e.child_event_id].event_date for e in result.edges)
    cross_case_kpk = [e for e in result.edges if is_cross_case_kpk_edge(by_id[e.parent_event_id], by_id[e.child_event_id], hub_ids)]
    daily_recap_edges = [
        e for e in result.edges
        if is_recurring_series_headline(by_id[e.parent_event_id].title)
        or is_recurring_series_headline(by_id[e.child_event_id].title)
    ]

    det_count = sum(1 for e in result.edges if e.link_method == "deterministic_high")
    jv_count = sum(1 for e in result.edges if e.link_method == "judge_verified")
    print(
        f"READ-ONLY PROD AUDIT: span={meta['available_span_days']}d ({meta['min_date']}..{meta['max_date']}), "
        f"events_scanned={meta['total_events_scanned']}, centroids={len(nodes)}, "
        f"suppressed_recaps={len(result.suppressed_event_ids)}, arcs={len(result.arcs)}, "
        f"reduced_edges={len(result.edges)} (deterministic_high={det_count}, judge_verified={jv_count}), "
        f"verifier_calls={result.judge_calls}, verifier_cache_hits={result.cache_hits}, "
        f"verifier_spend=${result.judge_spend_usd:.4f}, cap_reached={result.cap_reached}"
    )
    print(
        f"INVARIANTS: is_dag={is_dag}, is_reduced={is_reduced}, chronological={chronological}, "
        f"cross_case_kpk_merges={len(cross_case_kpk)}, daily_recap_edges={len(daily_recap_edges)}"
    )

    if meta["available_span_days"] < MIN_AVAILABLE_SPAN_DAYS:
        print(f"STOP: available span {meta['available_span_days']}d < {MIN_AVAILABLE_SPAN_DAYS}d")
        return 2

    pool = sorted(
        [e for e in result.edges if f"edge:{e.parent_event_id}->{e.child_event_id}" not in excluded_keys],
        key=lambda e: (e.parent_event_id, e.child_event_id),
    )
    if len(pool) < args.sample:
        print(f"STOP: eligible reduced_edges={len(pool)} (excluded={len(excluded_keys)}) < required sample={args.sample}")
        return 2

    rng = random.Random(args.seed)
    sampled = rng.sample(pool, args.sample)
    sampled_keys = [f"edge:{e.parent_event_id}->{e.child_event_id}" for e in sampled]
    overlap = len(set(sampled_keys) & excluded_keys)

    if args.dry_run:
        print(f"DRY-RUN PASS (spend=$0.0000): eligible_pool={len(pool)} >= sample={args.sample} (excluded={len(excluded_keys)}, overlap={overlap}). First 10 sampled edges:")
        for idx, edge in enumerate(sampled[:10], 1):
            p, c = by_id[edge.parent_event_id], by_id[edge.child_event_id]
            print(
                f"  {idx:>2}. [{edge.link_method}] cos={edge.cosine_sim:.3f} jac={edge.idf_jaccard:.3f} "
                f"[{p.event_date}] {p.title[:50]} -> [{c.event_date}] {c.title[:50]}"
            )
        return 0 if (is_dag and is_reduced and chronological and len(cross_case_kpk) == 0 and len(daily_recap_edges) == 0) else 1

    # Live calibrated two-family judge panel evaluation (ZERO DB writes)
    jp_script = _load_judge_panel_script()
    task = jp.TASKS["story_arc_edge"]
    guide_bytes = (ROOT / task.guide).read_bytes()
    guide_sha256 = hashlib.sha256(guide_bytes).hexdigest()
    guide = guide_bytes.decode("utf-8")

    cache_path = ROOT / "reports" / "judge_panel" / "story_arc_edge_cache.jsonl"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache: Dict = {}
    if cache_path.exists():
        with open(cache_path, encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                if row.get("guide_sha256") != guide_sha256:
                    continue
                cache[(row["judge"], row["key"])] = row["reply"]

    def remember(judge, key, reply):
        rec = {"judge": judge, "key": key, "reply": reply, "guide_sha256": guide_sha256}
        with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    panel = jp.Panel(task, jp_script.judges(), lambda *a, **kw: None, guide, cache, remember)
    remaining_budget = max(0.0, args.max_spend_usd - result.judge_spend_usd)

    # 1. Calibrate on constructed anchors (cached from Run 1 if guide unchanged)
    anchor_items, anchors = jp_script.story_arc_edge_anchors()
    cal_verdicts, cal_unjudged, cal_stopped = jp_script.judge_all(panel, anchor_items, remaining_budget)
    cal = jp.calibrate(task, cal_verdicts, anchors)
    cal_ok = jp.calibrated(cal, task) and not cal_unjudged and not cal_stopped
    print(
        f"CALIBRATION: n={cal.n}/{len(anchors)} agreement={cal.agreement:.4f} "
        f"kappa={jp.kappa_text(cal.kappa)} failing_found={cal.failing_found}/{cal.failing_n} "
        f"recall={cal.recall:.4f} calibrated={cal_ok} panel_spend=${panel.spent:.4f}"
    )
    if not cal_ok:
        return 1

    # 2. Judge n=150 sampled held-out edges
    sample_items = {
        f"edge:{e.parent_event_id}->{e.child_event_id}": _edge_to_panel_item(e, by_id, hub_ids)
        for e in sampled
    }
    eval_verdicts, eval_unjudged, eval_stopped = jp_script.judge_all(panel, sample_items, remaining_budget)
    if eval_stopped or eval_unjudged:
        print(
            f"INCOMPLETE: judged={len(eval_verdicts)}/{len(sample_items)} "
            f"unjudged={len(eval_unjudged)} stopped={eval_stopped} "
            f"total_run_spend=${result.judge_spend_usd + panel.spent:.4f}"
        )
        return 2

    n_judged = len(eval_verdicts)
    failing_items = []
    for k, v in eval_verdicts.items():
        if v.label != "same_arc":
            it = sample_items[k]
            failing_items.append({
                "key": k,
                "verdict": v.label,
                "reason": v.reason,
                "link_method": it["link_method"],
                "parent": f"[{it['parent']['date']}] {it['parent']['headline']}",
                "child": f"[{it['child']['date']}] {it['child']['headline']}",
                "shared_entities": it["shared_entities"],
                "cosine_sim": it["cosine_sim"],
                "idf_jaccard": it["idf_jaccard"],
            })

    n_errors = len(failing_items)
    n_correct = n_judged - n_errors
    precision = n_correct / n_judged if n_judged else 0.0
    wilson_lb = wilson_lower(n_correct, n_judged)
    total_run_spend = result.judge_spend_usd + panel.spent

    passed = (
        cal_ok
        and is_dag
        and is_reduced
        and chronological
        and len(cross_case_kpk) == 0
        and len(daily_recap_edges) == 0
        and wilson_lb >= WILSON_LB_BAR
        and total_run_spend <= args.max_spend_usd
    )

    report = {
        "seed": args.seed,
        "sample": args.sample,
        "excluded_count": len(excluded_keys),
        "overlap_with_excluded": overlap,
        "sampled_keys": sampled_keys,
        "available_span_days": meta["available_span_days"],
        "date_range": [str(meta["min_date"]), str(meta["max_date"])],
        "events_scanned": meta["total_events_scanned"],
        "centroids": len(nodes),
        "suppressed_recaps": len(result.suppressed_event_ids),
        "arcs": len(result.arcs),
        "reduced_edges": len(result.edges),
        "deterministic_high_edges": det_count,
        "judge_verified_edges": jv_count,
        "verifier": {
            "enabled": bool(args.with_verifier),
            "calls": result.judge_calls,
            "cache_hits": result.cache_hits,
            "spend_usd": result.judge_spend_usd,
            "cap_usd": args.verifier_cap_usd,
            "cap_reached": result.cap_reached,
        },
        "invariants": {
            "is_dag": is_dag,
            "is_reduced": is_reduced,
            "chronological": chronological,
            "cross_case_kpk_merges": len(cross_case_kpk),
            "daily_recap_edges": len(daily_recap_edges),
        },
        "calibration": {
            "guide_sha256": guide_sha256,
            "n": cal.n,
            "agreement": cal.agreement,
            "kappa": cal.kappa,
            "failing_found": cal.failing_found,
            "failing_n": cal.failing_n,
            "recall": cal.recall,
            "calibrated": cal_ok,
        },
        "eval": {
            "n_judged": n_judged,
            "n_correct": n_correct,
            "n_errors": n_errors,
            "precision": precision,
            "wilson_lb_95": wilson_lb,
            "wilson_lb_bar": WILSON_LB_BAR,
            "failing_examples": failing_items,
        },
        "panel_spend_usd": panel.spent,
        "total_run_spend_usd": total_run_spend,
        "passed": passed,
    }

    report_path = Path(args.report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(
        f"EVAL RESULT (seed={args.seed}, overlap={overlap}): judged={n_judged}, correct={n_correct}, "
        f"errors={n_errors}, precision={precision:.4f}, wilson_lb_95={wilson_lb:.4f} (bar >= {WILSON_LB_BAR:.2f}), "
        f"cross_case_kpk_merges={len(cross_case_kpk)}, verifier_spend=${result.judge_spend_usd:.4f}, "
        f"panel_spend=${panel.spent:.4f}, total_run_spend=${total_run_spend:.4f}, "
        f"VERDICT={'PASS' if passed else 'FAIL'}"
    )
    if failing_items:
        print(f"Failing edges ({len(failing_items)}):")
        for fitem in failing_items[:20]:
            print(
                f"  - [{fitem['link_method']}] {fitem['key']} cos={fitem['cosine_sim']} jac={fitem['idf_jaccard']} "
                f"shared={fitem['shared_entities']} | {fitem['parent']} -> {fitem['child']} | {fitem['reason']}"
            )
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
