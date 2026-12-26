#!/usr/bin/env python3
"""SYS-329 (#690, ADR-044 / ADR-035): evaluate byline normalization precision via calibrated judge panel.

    venv\\Scripts\\python.exe scripts/eval_byline_normalization.py --dry-run --seed 20261219 --sample 200
    venv\\Scripts\\python.exe scripts/eval_byline_normalization.py --seed 20261219 --sample 200

Reads `articles.writer` and `sitemaps.sources` from a hard read-only Postgres connection
(`readonly=True`, `autocommit=True`, asserting `SHOW transaction_read_only = on`), computes
candidate `journalist_profiles` in-memory via `newscrawler.core.byline_normalizer.normalize_byline`
(ZERO writes to production tables), calibrates `judge_panel.py --task byline_norm` on >= 30
constructed anchors (>= 10 failing), judges `n=200` promoted individual `journalist_profiles`
rows under a hard <= $1.50 spend cap, and verifies one-sided 95% Wilson LB >= 0.90 with 0
desk/wire/initials tokens promoted.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import random
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.byline_normalizer import (  # noqa: E402
    _is_desk_or_wire_text,
    normalize_byline,
)
from newscrawler.core.clean_graph import load_credited_source_names  # noqa: E402

MAX_SPEND_USD = 1.50
PRECISION_WILSON_LB_BAR = 0.90
MAX_RAW_VARIANTS = 5
DEFAULT_REPORT_PATH = ROOT / "reports" / "intel_eval" / "byline_normalization_report.json"

_DESK_WIRE_REASON_RE = re.compile(
    r"\b(?:desk|wire|initials|team|tim|redaksi|outlet|agency|portal|media\s+brand|editorial\s+label|source\s+label)\b",
    re.IGNORECASE,
)


def _load_judge_panel_script():
    script_path = ROOT / "scripts" / "judge_panel.py"
    spec = importlib.util.spec_from_file_location("judge_panel_script", script_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wilson_lower(correct: int, n: int, z: float = jp.Z_ONE_SIDED_95) -> float:
    """One-sided 95% Wilson lower bound of precision (correct / n)."""
    if n <= 0:
        return 0.0
    wrong = n - correct
    return max(0.0, 1.0 - jp.wilson_upper(wrong, n, z=z))


def enforce_readonly_connection(conn) -> None:
    """Configure a psycopg2 connection as read-only autocommit and verify transaction_read_only=on."""
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        row = cur.fetchone()
    if not row or str(row[0]).strip().lower() != "on":
        raise RuntimeError(f"expected transaction_read_only=on, got {row!r}")


def open_readonly_connection():
    import psycopg2

    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )
    enforce_readonly_connection(conn)
    return conn


def fetch_candidate_profiles_readonly(conn) -> Tuple[List[dict], Dict[str, int]]:
    """Compute candidate journalist_profiles strictly in-memory from live newsaggregator."""
    credited_names = load_credited_source_names()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COALESCE(UPPER(TRIM(s.sources)), '') AS source,
                   a.writer,
                   COUNT(*) AS cnt
            FROM articles a
            JOIN sitemaps s ON s.sitemap_id = a.sitemap_id
            WHERE a.writer IS NOT NULL
              AND jsonb_typeof(a.writer) = 'array'
              AND jsonb_array_length(a.writer) > 0
              AND s.sources IS NOT NULL
              AND length(trim(s.sources)) > 0
            GROUP BY 1, 2
            """
        )
        rows = cur.fetchall()

    profile_is_desk: Dict[Tuple[str, str], bool] = {}
    profile_variants: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
    profile_articles: Dict[Tuple[str, str], int] = defaultdict(int)

    for src, writer, cnt in rows:
        cnt_int = int(cnt)
        normalized = normalize_byline(writer, src, credited_names=credited_names)
        for nb in normalized:
            key = (nb.outlet, nb.canonical_name)
            if key not in profile_is_desk:
                profile_is_desk[key] = nb.is_desk_or_wire
            else:
                profile_is_desk[key] = profile_is_desk[key] or nb.is_desk_or_wire
            if len(profile_variants[key]) < MAX_RAW_VARIANTS:
                profile_variants[key].add(nb.raw_variant)
            profile_articles[key] += cnt_int

    individuals: List[dict] = []
    desk_or_wire_count = 0
    programmatic_desk_leaks = 0

    for (src, canon) in sorted(profile_is_desk):
        if profile_is_desk[(src, canon)]:
            desk_or_wire_count += 1
            continue
        if _is_desk_or_wire_text(canon, credited_names=credited_names):
            programmatic_desk_leaks += 1
        individuals.append(
            {
                "profile_key": f"{src}|{canon}",
                "source": src,
                "canonical_name": canon,
                "raw_variants": sorted(profile_variants[(src, canon)]),
                "is_desk_or_wire": False,
                "articles_90d": profile_articles[(src, canon)],
            }
        )

    counts = {
        "raw_groups_scanned": len(rows),
        "total_profiles": len(profile_is_desk),
        "individual_profiles": len(individuals),
        "desk_or_wire_profiles": desk_or_wire_count,
        "programmatic_desk_leaks": programmatic_desk_leaks,
    }
    return individuals, counts


def deterministic_sample(profiles: Sequence[dict], sample_size: int, seed: int) -> List[dict]:
    """Deterministically draw up to sample_size promoted individual profiles keyed by seed."""
    ordered = sorted(profiles, key=lambda r: (r["source"], r["canonical_name"]))
    rng = random.Random(seed)
    rng.shuffle(ordered)
    chosen = ordered[: max(0, sample_size)]
    return sorted(chosen, key=lambda r: (r["source"], r["canonical_name"]))


def _load_guide(task: jp.Task) -> Tuple[str, str]:
    guide_bytes = (ROOT / task.guide).read_bytes()
    return guide_bytes.decode("utf-8"), hashlib.sha256(guide_bytes).hexdigest()


def _open_cache(task: jp.Task, guide_sha256: str) -> Tuple[dict, object, Path]:
    cache_path = ROOT / "reports" / "judge_panel" / f"{task.name}_cache.jsonl"
    cache = {}
    if cache_path.exists():
        with open(cache_path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("guide_sha256") != guide_sha256:
                    continue
                cache[(row["judge"], row["key"])] = row["reply"]
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    def remember(judge, key, reply):
        rec = {"judge": judge, "key": key, "reply": reply, "guide_sha256": guide_sha256}
        with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return cache, remember, cache_path


def _validate_dry_run(jp_script, task: jp.Task, sampled: Sequence[dict], seed: int, sample_size: int, counts: Dict[str, int]) -> int:
    anchor_items, anchors = jp_script.byline_norm_anchors()
    failing_n = sum(a.label == task.failing for a in anchors)
    if len(anchors) < jp.MIN_ANCHORS:
        print(f"DRY-RUN FAIL: need >= {jp.MIN_ANCHORS} anchors, got {len(anchors)}", file=sys.stderr)
        return 1
    if failing_n < jp.MIN_FAILING_ANCHORS:
        print(f"DRY-RUN FAIL: need >= {jp.MIN_FAILING_ANCHORS} failing anchors, got {failing_n}", file=sys.stderr)
        return 1

    perfect = {a.item_id: jp.Verdict(a.label, "dry-run") for a in anchors}
    cal_ok = jp.calibrate(task, perfect, anchors)
    rubber = {a.item_id: jp.Verdict("correct", "rubber") for a in anchors}
    cal_bad = jp.calibrate(task, rubber, anchors)
    if not jp.calibrated(cal_ok, task) or jp.calibrated(cal_bad, task):
        print("DRY-RUN FAIL: ADR-035 calibration gate self-check failed", file=sys.stderr)
        return 1

    guide_text, guide_sha256 = _load_guide(task)
    for row in sampled:
        if row.get("is_desk_or_wire") is not False:
            print(f"DRY-RUN FAIL: desk/wire row in individual sample: {row!r}", file=sys.stderr)
            return 1
        _ = task.prompt(guide_text, row)

    print(
        f"DRY-RUN OK: seed={seed} sampled={len(sampled)}/{sample_size} "
        f"pool_individual={counts.get('individual_profiles', len(sampled))} "
        f"desk_or_wire={counts.get('desk_or_wire_profiles', 0)} "
        f"programmatic_desk_leaks={counts.get('programmatic_desk_leaks', 0)} "
        f"anchors={len(anchors)} (failing={failing_n}) guide_sha256={guide_sha256[:12]} spend=$0.0000"
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate byline normalization precision via ADR-035 judge panel.")
    parser.add_argument("--seed", type=int, default=20261219, help="Deterministic seed for sampling")
    parser.add_argument("--sample", type=int, default=200, help="Target sample size of individual journalist_profiles rows")
    parser.add_argument("--dry-run", action="store_true", help="Validate schema, anchors, and sampling at $0 LLM spend")
    parser.add_argument("--max-usd", type=float, default=MAX_SPEND_USD, help="Hard eval: USD spend cap (<= $1.50)")
    parser.add_argument("--fixtures", type=str, default="", help="Optional JSON fixtures path for offline --dry-run")
    parser.add_argument("--exclude-report", type=str, default="", help="Optional prior eval report JSON whose judged (source, canonical_name) pairs are excluded for disjoint held-out eval")
    parser.add_argument("--report-out", type=str, default=str(DEFAULT_REPORT_PATH), help="Output path for detailed run report")
    args = parser.parse_args(argv)

    if args.max_usd <= 0 or args.max_usd > MAX_SPEND_USD:
        print(f"ERROR: --max-usd must be in (0, {MAX_SPEND_USD:.2f}], got {args.max_usd:.2f}", file=sys.stderr)
        return 2

    jp_script = _load_judge_panel_script()
    task = jp.TASKS["byline_norm"]

    if args.fixtures:
        with open(args.fixtures, encoding="utf-8") as f:
            candidates = json.load(f)
        counts = {
            "raw_groups_scanned": len(candidates),
            "total_profiles": len(candidates),
            "individual_profiles": len(candidates),
            "desk_or_wire_profiles": 0,
            "programmatic_desk_leaks": 0,
        }
    else:
        conn = open_readonly_connection()
        try:
            candidates, counts = fetch_candidate_profiles_readonly(conn)
        finally:
            conn.close()

    excluded_keys: Set[Tuple[str, str]] = set()
    if args.exclude_report:
        with open(args.exclude_report, encoding="utf-8") as f:
            prior = json.load(f)
        for it in prior.get("items", []):
            excluded_keys.add((str(it.get("source", "")).strip().upper(), str(it.get("canonical_name", "")).strip()))
        candidates = [
            c for c in candidates
            if (c["source"].strip().upper(), c["canonical_name"].strip()) not in excluded_keys
        ]
        counts["excluded_prior_items"] = len(excluded_keys)
        counts["eligible_after_exclusion"] = len(candidates)

    sampled = deterministic_sample(candidates, sample_size=args.sample, seed=args.seed)
    if args.dry_run:
        return _validate_dry_run(jp_script, task, sampled, args.seed, args.sample, counts)

    print(
        f"scan: total_profiles={counts['total_profiles']} individual={counts['individual_profiles']} "
        f"desk_or_wire={counts['desk_or_wire_profiles']} programmatic_desk_leaks={counts['programmatic_desk_leaks']}"
    )

    guide_text, guide_sha256 = _load_guide(task)
    cache, remember, cache_path = _open_cache(task, guide_sha256)

    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    usage = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())
    panel = jp.Panel(task, jp_script.judges(), usage.increment_api_call_count, guide_text, cache, remember)

    anchor_items, anchors = jp_script.byline_norm_anchors()
    anchor_verdicts, anchor_unjudged, anchor_stopped = jp_script.judge_all(panel, anchor_items, args.max_usd)
    cal = jp.calibrate(task, anchor_verdicts, anchors)
    cal_ok = jp.calibrated(cal, task)
    print(
        f"calibration: {jp.calibration_text(task, cal)} -> "
        f"{'CALIBRATED' if cal_ok else 'UNCALIBRATED'} (spend=${panel.spent:.4f}){jp.anchor_tag(cal)}"
    )
    jp.report_calibration(task, anchor_verdicts, anchors)
    if anchor_stopped or anchor_unjudged:
        print(
            f"ERROR: calibration incomplete ({len(anchor_unjudged)} unjudged, stopped={anchor_stopped}); "
            f"spend=${panel.spent:.4f}; cache={cache_path}",
            file=sys.stderr,
        )
        return 2
    if not cal_ok:
        print(f"ERROR: panel failed calibration ({jp.GATE_TEXT}{jp.missing_text(task, cal)}); aborting", file=sys.stderr)
        return 1

    sample_items = {f"prof|{r['source']}|{r['canonical_name']}": r for r in sampled}
    verdicts, unjudged, stopped = jp_script.judge_all(panel, sample_items, args.max_usd)
    if stopped or unjudged:
        print(
            f"ERROR: evaluation incomplete ({len(verdicts)}/{len(sample_items)} judged, "
            f"{len(unjudged)} unjudged, stopped={stopped}); spend=${panel.spent:.4f}; cache={cache_path}",
            file=sys.stderr,
        )
        return 2

    correct = 0
    panel_desk_wire_leaks = 0
    item_rows = []
    for row in sampled:
        key = f"prof|{row['source']}|{row['canonical_name']}"
        verdict = verdicts[key]
        is_ok = verdict.label == "correct"
        is_dw_leak = (not is_ok) and bool(_DESK_WIRE_REASON_RE.search(verdict.reason or ""))
        if is_ok:
            correct += 1
        elif is_dw_leak:
            panel_desk_wire_leaks += 1
        item_rows.append(
            {
                "key": key,
                "source": row["source"],
                "canonical_name": row["canonical_name"],
                "raw_variants": row["raw_variants"],
                "articles_90d": row["articles_90d"],
                "verdict": verdict.label,
                "reason": verdict.reason,
                "desk_wire_leak": is_dw_leak,
            }
        )

    n = len(sampled)
    precision = (correct / n) if n else 0.0
    lb = wilson_lower(correct, n)
    total_desk_wire_leaks = counts["programmatic_desk_leaks"] + panel_desk_wire_leaks
    bar_passed = (n >= args.sample) and (lb >= PRECISION_WILSON_LB_BAR) and (total_desk_wire_leaks == 0)

    cal_summary = {
        "calibrated": cal_ok,
        "agreement": round(cal.agreement, 4),
        "kappa": round(cal.kappa, 4) if cal.kappa is not None else None,
        "recall": round(cal.recall, 4),
        "n": cal.n,
        "failing_n": cal.failing_n,
        "failing_found": cal.failing_found,
        "constructed_only": cal.constructed_only,
    }

    report = {
        "schema_version": 1,
        "ticket": "SYS-329",
        "issue": 690,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": args.seed,
        "target_sample_size": args.sample,
        "sample_size": n,
        "guide": task.guide,
        "guide_sha256": guide_sha256,
        "spend_usd": round(panel.spent, 6),
        "scan_counts": counts,
        "calibration": cal_summary,
        "result": {
            "correct": correct,
            "wrong": n - correct,
            "n": n,
            "precision": round(precision, 4),
            "wilson_lb_95": round(lb, 4),
            "bar": PRECISION_WILSON_LB_BAR,
            "programmatic_desk_wire_leaks": counts["programmatic_desk_leaks"],
            "panel_desk_wire_leaks": panel_desk_wire_leaks,
            "total_desk_wire_leaks": total_desk_wire_leaks,
            "passed": bar_passed,
        },
        "items": item_rows,
    }

    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"byline_norm precision: {correct}/{n} correct ({precision:.4f}), "
        f"one-sided 95% Wilson LB={lb:.4f} (bar >= {PRECISION_WILSON_LB_BAR:.2f}, "
        f"desk_wire_leaks={total_desk_wire_leaks}): {'PASS' if bar_passed else 'FAIL'}; "
        f"spend=${panel.spent:.4f}"
    )
    print(f"report written: {report_path}")
    return 0 if bar_passed else 1


if __name__ == "__main__":
    sys.exit(main())
