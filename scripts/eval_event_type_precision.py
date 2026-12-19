#!/usr/bin/env python3
"""SYS-322 (#682, ADR-041 P0-4 / ADR-035): evaluate entity_mentions.event_type gold precision.

    venv\\Scripts\\python.exe scripts/eval_event_type_precision.py --dry-run --seed 20261219
    venv\\Scripts\\python.exe scripts/eval_event_type_precision.py --seed 20261219 --sample 200

Reads entity_mentions from a hard read-only Postgres connection (readonly=True, autocommit=True,
asserting SHOW transaction_read_only = on), calibrates the ADR-035 two-family judge panel on
constructed anchors, scores a deterministic stratified sample across active EVENT_TYPES under a
hard $1.50 eval: spend cap, and emits the frozen alert-eligibility manifest.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.knowledge_extractor import EVENT_TYPES  # noqa: E402

MAX_SPEND_USD = 1.50
MACRO_PRECISION_BAR = 0.80
ALERT_ELIGIBILITY_BAR = 0.85
LEAD_CHARS = 600
DEFAULT_MANIFEST_PATH = ROOT / "data" / "intel_eval" / "event_type_eligibility.json"
DEFAULT_REPORT_PATH = ROOT / "reports" / "intel_eval" / "event_type_precision_report.json"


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


def fetch_stratified_candidates(
    conn,
    seed: int,
    per_class_pool: int = 100,
    event_types: Sequence[str] = EVENT_TYPES,
) -> List[dict]:
    """Read a deterministic per-class candidate pool from entity_mentions without modifying any table."""
    candidates: List[dict] = []
    with conn.cursor() as cur:
        for et in event_types:
            cur.execute(
                """
                SELECT mention_id, sitemap_id, entity_name, event_type, posted_at, source, headline, extracted_text
                FROM (
                    SELECT DISTINCT ON (m.sitemap_id)
                        m.mention_id,
                        m.sitemap_id,
                        e.name AS entity_name,
                        m.event_type,
                        s.posted_at,
                        COALESCE(m.source, s.sources, '') AS source,
                        s.headline,
                        left(a.extracted_text, 1500) AS extracted_text
                    FROM entity_mentions m
                    JOIN entities e ON e.entity_id = m.entity_id
                    JOIN sitemaps s ON s.sitemap_id = m.sitemap_id
                    JOIN articles a ON a.sitemap_id = m.sitemap_id
                    WHERE m.event_type = %s
                      AND s.headline IS NOT NULL
                      AND length(trim(s.headline)) > 0
                      AND a.extracted_text IS NOT NULL
                      AND length(trim(a.extracted_text)) > 40
                    ORDER BY m.sitemap_id, m.mention_id
                ) sub
                ORDER BY md5(CAST(%s AS text) || ':' || CAST(sitemap_id AS text)), mention_id
                LIMIT %s
                """,
                (et, str(seed), per_class_pool),
            )
            for mention_id, sitemap_id, entity_name, event_type, posted_at, source, headline, body in cur.fetchall():
                p = int(posted_at or 0)
                date_str = f"{p // 10000:04d}-{(p // 100) % 100:02d}-{p % 100:02d}" if p else "unknown"
                lead = " ".join((body or "").split())[:LEAD_CHARS]
                candidates.append(
                    {
                        "mention_id": int(mention_id),
                        "sitemap_id": int(sitemap_id),
                        "entity_name": entity_name or "",
                        "event_type": event_type,
                        "date": date_str,
                        "source": source or "",
                        "headline": (headline or "").strip(),
                        "lead": lead,
                    }
                )
    return candidates


def stratified_sample(
    rows: Sequence[dict],
    sample_size: int,
    seed: int,
    event_types: Sequence[str] = EVENT_TYPES,
) -> List[dict]:
    """Deterministically draw a stratified sample across active event_types keyed by seed."""
    rng = random.Random(seed)
    by_class: Dict[str, List[dict]] = {et: [] for et in event_types}
    seen_sitemaps = set()
    for row in sorted(rows, key=lambda r: (r.get("event_type", ""), int(r["mention_id"]), int(r["sitemap_id"]))):
        et = row.get("event_type")
        if et not in by_class:
            continue
        sid = int(row["sitemap_id"])
        if sid in seen_sitemaps:
            continue
        seen_sitemaps.add(sid)
        by_class[et].append(row)

    active = [et for et in event_types if by_class[et]]
    if not active or sample_size <= 0:
        return []

    for et in active:
        rng.shuffle(by_class[et])

    base_quota = sample_size // len(active)
    remainder = sample_size % len(active)
    order = list(active)
    rng.shuffle(order)

    selected: List[dict] = []
    remaining_by_class: Dict[str, List[dict]] = {}
    for idx, et in enumerate(order):
        quota = base_quota + (1 if idx < remainder else 0)
        pool = by_class[et]
        selected.extend(pool[:quota])
        remaining_by_class[et] = pool[quota:]

    while len(selected) < sample_size:
        progressed = False
        for et in order:
            if remaining_by_class[et] and len(selected) < sample_size:
                selected.append(remaining_by_class[et].pop(0))
                progressed = True
        if not progressed:
            break

    return sorted(selected, key=lambda r: (event_types.index(r["event_type"]), int(r["mention_id"])))


def build_eligibility_manifest(
    per_class_counts: Dict[str, Dict[str, int]],
    macro_correct: int,
    macro_n: int,
    calibration: dict,
    seed: int,
    sample_size: int,
    guide_sha256: str,
    spend_usd: float,
) -> dict:
    """Build the frozen alert-eligibility manifest from per-class Wilson LB scores."""
    macro_precision = (macro_correct / macro_n) if macro_n else 0.0
    macro_lb = wilson_lower(macro_correct, macro_n)
    classes = {}
    for et in EVENT_TYPES:
        stats = per_class_counts.get(et, {"n": 0, "correct": 0})
        n = int(stats.get("n", 0))
        correct = int(stats.get("correct", 0))
        wrong = n - correct
        prec = (correct / n) if n else 0.0
        lb = wilson_lower(correct, n)
        eligible = lb >= ALERT_ELIGIBILITY_BAR
        classes[et] = {
            "n": n,
            "correct": correct,
            "wrong": wrong,
            "precision": round(prec, 4),
            "wilson_lb_95": round(lb, 4),
            "status": "alert_eligible" if eligible else "browse_only",
            "alert_eligible": eligible,
        }

    return {
        "schema_version": 1,
        "ticket": "SYS-322",
        "issue": 682,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": seed,
        "sample_size": sample_size,
        "guide": "data/intel_eval/event_type_guide.md",
        "guide_sha256": guide_sha256,
        "spend_usd": round(spend_usd, 6),
        "bars": {
            "macro_precision_lb": MACRO_PRECISION_BAR,
            "alert_eligibility_lb": ALERT_ELIGIBILITY_BAR,
            "z_one_sided_95": jp.Z_ONE_SIDED_95,
        },
        "calibration": calibration,
        "macro": {
            "n": macro_n,
            "correct": macro_correct,
            "wrong": macro_n - macro_correct,
            "precision": round(macro_precision, 4),
            "wilson_lb_95": round(macro_lb, 4),
            "passed": macro_lb >= MACRO_PRECISION_BAR,
        },
        "classes": classes,
        "alert_eligible_types": [et for et in EVENT_TYPES if classes[et]["alert_eligible"]],
        "browse_only_types": [et for et in EVENT_TYPES if not classes[et]["alert_eligible"]],
    }


def load_eligibility_manifest(path: Path = DEFAULT_MANIFEST_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get_alert_eligible_event_types(manifest: dict) -> Tuple[str, ...]:
    classes = manifest.get("classes", {})
    return tuple(
        et
        for et in EVENT_TYPES
        if et in classes
        and classes[et].get("status") == "alert_eligible"
        and bool(classes[et].get("alert_eligible"))
        and float(classes[et].get("wilson_lb_95", 0.0)) >= ALERT_ELIGIBILITY_BAR
    )


def is_alert_eligible(event_type: str, manifest: dict) -> bool:
    return event_type in get_alert_eligible_event_types(manifest)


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


def _validate_dry_run(jp_script, task: jp.Task, sampled: Sequence[dict], seed: int, sample_size: int) -> int:
    anchor_items, anchors = jp_script.event_type_anchors()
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
        if row["event_type"] not in EVENT_TYPES:
            print(f"DRY-RUN FAIL: unknown event_type {row['event_type']!r}", file=sys.stderr)
            return 1
        _ = task.prompt(guide_text, row)

    per_class = {}
    for row in sampled:
        per_class[row["event_type"]] = per_class.get(row["event_type"], 0) + 1

    print(
        f"DRY-RUN OK: seed={seed} sampled={len(sampled)}/{sample_size} classes={len(per_class)}/{len(EVENT_TYPES)} "
        f"anchors={len(anchors)} (failing={failing_n}) guide_sha256={guide_sha256[:12]} spend=$0.0000"
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate entity_mentions.event_type precision via ADR-035 judge panel.")
    parser.add_argument("--seed", type=int, default=20261219, help="Deterministic seed for stratified sampling")
    parser.add_argument("--sample", type=int, default=200, help="Total stratified sample size across active EVENT_TYPES")
    parser.add_argument("--dry-run", action="store_true", help="Validate schema, anchors, and sampling at $0 LLM spend")
    parser.add_argument("--max-usd", type=float, default=MAX_SPEND_USD, help="Hard eval: USD spend cap (<= $1.50)")
    parser.add_argument("--fixtures", type=str, default="", help="Optional JSON fixtures path for offline --dry-run")
    parser.add_argument("--manifest-out", type=str, default=str(DEFAULT_MANIFEST_PATH), help="Output path for eligibility manifest")
    parser.add_argument("--report-out", type=str, default=str(DEFAULT_REPORT_PATH), help="Output path for detailed run report")
    args = parser.parse_args(argv)

    if args.max_usd <= 0 or args.max_usd > MAX_SPEND_USD:
        print(f"ERROR: --max-usd must be in (0, {MAX_SPEND_USD:.2f}], got {args.max_usd:.2f}", file=sys.stderr)
        return 2

    jp_script = _load_judge_panel_script()
    task = jp.TASKS["event_type"]

    if args.fixtures:
        with open(args.fixtures, encoding="utf-8") as f:
            candidates = json.load(f)
    else:
        conn = open_readonly_connection()
        try:
            per_class_pool = max(30, (args.sample // len(EVENT_TYPES)) * 3)
            candidates = fetch_stratified_candidates(conn, seed=args.seed, per_class_pool=per_class_pool)
        finally:
            conn.close()

    sampled = stratified_sample(candidates, sample_size=args.sample, seed=args.seed)
    if args.dry_run:
        return _validate_dry_run(jp_script, task, sampled, args.seed, args.sample)

    guide_text, guide_sha256 = _load_guide(task)
    cache, remember, cache_path = _open_cache(task, guide_sha256)

    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    usage = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())
    panel = jp.Panel(task, jp_script.judges(), usage.increment_api_call_count, guide_text, cache, remember)

    anchor_items, anchors = jp_script.event_type_anchors()
    anchor_verdicts, anchor_unjudged, anchor_stopped = jp_script.judge_all(panel, anchor_items, args.max_usd)
    cal = jp.calibrate(task, anchor_verdicts, anchors)
    cal_ok = jp.calibrated(cal, task)
    print(
        f"calibration: {jp.calibration_text(task, cal)} -> "
        f"{'CALIBRATED' if cal_ok else 'UNCALIBRATED'} (spend=${panel.spent:.4f}){jp.anchor_tag(cal)}"
    )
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

    sample_items = {f"m_{r['mention_id']}": r for r in sampled}
    verdicts, unjudged, stopped = jp_script.judge_all(panel, sample_items, args.max_usd)
    if stopped or unjudged:
        print(
            f"ERROR: evaluation incomplete ({len(verdicts)}/{len(sample_items)} judged, "
            f"{len(unjudged)} unjudged, stopped={stopped}); spend=${panel.spent:.4f}; cache={cache_path}",
            file=sys.stderr,
        )
        return 2

    per_class_counts: Dict[str, Dict[str, int]] = {et: {"n": 0, "correct": 0} for et in EVENT_TYPES}
    item_rows = []
    macro_correct = 0
    for row in sampled:
        key = f"m_{row['mention_id']}"
        verdict = verdicts[key]
        is_ok = verdict.label == "correct"
        et = row["event_type"]
        per_class_counts[et]["n"] += 1
        if is_ok:
            per_class_counts[et]["correct"] += 1
            macro_correct += 1
        item_rows.append(
            {
                "mention_id": row["mention_id"],
                "sitemap_id": row["sitemap_id"],
                "event_type": et,
                "entity_name": row["entity_name"],
                "source": row["source"],
                "date": row["date"],
                "headline": row["headline"],
                "verdict": verdict.label,
                "reason": verdict.reason,
            }
        )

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
    manifest = build_eligibility_manifest(
        per_class_counts=per_class_counts,
        macro_correct=macro_correct,
        macro_n=len(sampled),
        calibration=cal_summary,
        seed=args.seed,
        sample_size=len(sampled),
        guide_sha256=guide_sha256,
        spend_usd=panel.spent,
    )

    manifest_path = Path(args.manifest_out)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_payload = {"manifest": manifest, "items": item_rows}
    report_path.write_text(json.dumps(report_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    m = manifest["macro"]
    print(
        f"event_type macro: {m['correct']}/{m['n']} correct ({m['precision']:.4f}), "
        f"one-sided 95% Wilson LB={m['wilson_lb_95']:.4f} (bar >= {MACRO_PRECISION_BAR:.2f}): "
        f"{'PASS' if m['passed'] else 'FAIL'}; spend=${panel.spent:.4f}"
    )
    for et in EVENT_TYPES:
        c = manifest["classes"][et]
        print(
            f"  {et:<25} {c['correct']:>2}/{c['n']:<2} ({c['precision']:.4f}) "
            f"LB={c['wilson_lb_95']:.4f} -> {c['status']}"
        )
    print(f"manifest written: {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
