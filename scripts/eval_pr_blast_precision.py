#!/usr/bin/env python3
"""SYS-327 (#688, ADR-043 / ADR-035): evaluate MinHash PR-blast classifier precision via calibrated judge panel.

    venv\\Scripts\\python.exe scripts/eval_pr_blast_precision.py --dry-run --seed 20261219 --sample 150
    venv\\Scripts\\python.exe scripts/eval_pr_blast_precision.py --seed 20261219 --sample 150

Reads events/event_members/sitemaps/articles from a hard read-only Postgres connection
(readonly=True, autocommit=True, asserting SHOW transaction_read_only = on), classifies candidate
multi-outlet burst events in-memory using `newscrawler.core.media_reach.classify_event_origin`,
calibrates `judge_panel.py --task pr_blast` on >= 30 constructed anchors (>= 10 failing),
judges up to `n=150` `pr_blast` events under a hard <= $1.50 spend cap, and computes the
one-sided 95% Wilson lower bound (bar >= 0.88).
"""
import argparse
import hashlib
import importlib.util
import json
import os
import random
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.media_reach import (  # noqa: E402
    ORIGIN_KINDS,
    PR_BLAST_MIN_PORTALS,
    PR_BLAST_WINDOW_MINUTES,
    WIRE_SOURCE,
    StoryMember,
    classify_event_origin,
    load_media_groups,
    media_group_of,
)

MAX_SPEND_USD = 1.50
PRECISION_WILSON_LB_BAR = 0.88
MIN_SAMPLE_SIZE_FOR_BADGE = 150
LEAD_CHARS = 500
MAX_MEMBERS_IN_PROMPT = 6
DEFAULT_MANIFEST_PATH = ROOT / "data" / "intel_eval" / "pr_blast_eligibility.json"
DEFAULT_REPORT_PATH = ROOT / "reports" / "intel_eval" / "pr_blast_precision_report.json"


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


def fetch_pr_blast_candidates(conn) -> Tuple[List[dict], Dict[str, int]]:
    """Read-only scan of burst events in newsaggregator, classified in-memory via ADR-043 rules."""
    group_map = load_media_groups()
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH m AS (
                SELECT em.event_id, em.sitemap_id, s.sources, s.published_at
                FROM event_members em
                JOIN events e ON e.event_id = em.event_id
                JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
                WHERE e.status IN ('active', 'frozen')
                  AND s.published_at IS NOT NULL
            ),
            burst_events AS (
                SELECT DISTINCT a.event_id
                FROM m a
                JOIN m b ON b.event_id = a.event_id
                        AND b.published_at >= a.published_at
                        AND b.published_at <= a.published_at + make_interval(mins => %s)
                GROUP BY a.event_id, a.sitemap_id
                HAVING count(DISTINCT b.sources) >= %s
            )
            SELECT em.event_id,
                   em.sitemap_id,
                   em.canonical_sitemap_id,
                   s.sources,
                   s.published_at,
                   COALESCE(s.headline, ''),
                   COALESCE(left(a.extracted_text, 4000), '')
            FROM burst_events be
            JOIN event_members em ON em.event_id = be.event_id
            JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
            LEFT JOIN articles a ON a.sitemap_id = em.sitemap_id
            ORDER BY em.event_id, s.published_at NULLS LAST, em.sitemap_id
            """,
            (PR_BLAST_WINDOW_MINUTES, PR_BLAST_MIN_PORTALS),
        )
        rows = cur.fetchall()

    by_event: Dict[int, List[StoryMember]] = {}
    for eid, sid, canon_sid, src, pub_at, headline, body in rows:
        by_event.setdefault(int(eid), []).append(
            StoryMember(
                sitemap_id=int(sid),
                source=src or "",
                canonical_sitemap_id=int(canon_sid),
                published_at=pub_at,
                body=body or "",
                headline=headline or "",
            )
        )

    counts: Counter = Counter()
    antaranews_in_pr_blast = 0
    pr_blast_items: List[dict] = []

    for eid in sorted(by_event):
        members = by_event[eid]
        res = classify_event_origin(members, media_groups=group_map)
        counts[res.origin_kind] += 1
        if res.origin_kind != "pr_blast":
            continue

        burst_set = set(res.burst_sitemap_ids)
        burst_members = [m for m in members if m.sitemap_id in burst_set]
        burst_members.sort(key=lambda m: (m.published_at.timestamp() if m.published_at else 0.0, m.sitemap_id))
        if any((m.source or "").strip().upper() == WIRE_SOURCE for m in burst_members):
            antaranews_in_pr_blast += 1

        member_dicts = [
            {
                "sitemap_id": m.sitemap_id,
                "source": (m.source or "").strip().upper(),
                "media_group": media_group_of(m.source, group_map),
                "published_at": m.published_at.isoformat() if m.published_at else "",
                "headline": (m.headline or "").strip(),
                "lead": " ".join((m.body or "").split())[:LEAD_CHARS],
            }
            for m in burst_members[:MAX_MEMBERS_IN_PROMPT]
        ]
        pr_blast_items.append(
            {
                "event_id": eid,
                "origin_kind": res.origin_kind,
                "n_portals": res.n_portals,
                "n_media_groups": res.n_media_groups,
                "burst_span_minutes": res.burst_span_minutes,
                "min_pair_jaccard": res.min_pair_jaccard,
                "members": member_dicts,
            }
        )

    summary_counts = {
        "burst_events_scanned": len(by_event),
        "pr_blast": counts["pr_blast"],
        "wire": counts["wire"],
        "scoop": counts["scoop"],
        "organic": counts["organic"],
        "antaranews_in_pr_blast": antaranews_in_pr_blast,
    }
    return pr_blast_items, summary_counts


def deterministic_sample(rows: Sequence[dict], sample_size: int, seed: int) -> List[dict]:
    """Deterministically draw up to sample_size items ordered by event_id, shuffled by seed."""
    ordered = sorted(rows, key=lambda r: int(r["event_id"]))
    rng = random.Random(seed)
    rng.shuffle(ordered)
    chosen = ordered[: max(0, sample_size)]
    return sorted(chosen, key=lambda r: int(r["event_id"]))


def build_eligibility_manifest(
    correct: int,
    n: int,
    target_sample_size: int,
    counts: Dict[str, int],
    calibration: dict,
    seed: int,
    guide_sha256: str,
    spend_usd: float,
) -> dict:
    """Build the frozen PR-blast badge eligibility manifest (ADR-043 G43-2 off-switch)."""
    precision = (correct / n) if n else 0.0
    lb = wilson_lower(correct, n)
    antaranews_mislabelled = int(counts.get("antaranews_in_pr_blast", 0))
    badge_enabled = (
        bool(calibration.get("calibrated"))
        and n >= max(MIN_SAMPLE_SIZE_FOR_BADGE, target_sample_size)
        and lb >= PRECISION_WILSON_LB_BAR
        and antaranews_mislabelled == 0
    )
    reasons = []
    if not calibration.get("calibrated"):
        reasons.append("panel_uncalibrated")
    if n < max(MIN_SAMPLE_SIZE_FOR_BADGE, target_sample_size):
        reasons.append(f"sample_shortfall:{n}<{max(MIN_SAMPLE_SIZE_FOR_BADGE, target_sample_size)}")
    if lb < PRECISION_WILSON_LB_BAR:
        reasons.append(f"wilson_lb_below_bar:{lb:.4f}<{PRECISION_WILSON_LB_BAR:.2f}")
    if antaranews_mislabelled > 0:
        reasons.append(f"antaranews_in_pr_blast:{antaranews_mislabelled}")
    return {
        "schema_version": 1,
        "ticket": "SYS-327",
        "issue": 688,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": seed,
        "target_sample_size": target_sample_size,
        "sample_size": n,
        "guide": "data/intel_eval/pr_blast_guide.md",
        "guide_sha256": guide_sha256,
        "spend_usd": round(spend_usd, 6),
        "bars": {
            "min_sample_size": max(MIN_SAMPLE_SIZE_FOR_BADGE, target_sample_size),
            "wilson_lb_95": PRECISION_WILSON_LB_BAR,
            "max_antaranews_in_pr_blast": 0,
            "z_one_sided_95": jp.Z_ONE_SIDED_95,
        },
        "calibration": calibration,
        "scan_counts": counts,
        "result": {
            "correct": correct,
            "wrong": n - correct,
            "n": n,
            "precision": round(precision, 4),
            "wilson_lb_95": round(lb, 4),
        },
        "badge_enabled": badge_enabled,
        "status": "badge_enabled" if badge_enabled else "badge_hidden_off_switch",
        "retained_origin_kinds": ["wire", "scoop", "organic"],
        "off_switch_reasons": reasons,
    }


def load_eligibility_manifest(path: Path = DEFAULT_MANIFEST_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def is_pr_blast_badge_enabled(manifest: dict) -> bool:
    """Return True only if manifest explicitly passes G43-2 (calibrated, n>=150, LB>=0.88, 0 wire leaks)."""
    if not bool(manifest.get("badge_enabled")):
        return False
    res = manifest.get("result", {})
    n = int(res.get("n", manifest.get("sample_size", 0)))
    lb = float(res.get("wilson_lb_95", 0.0))
    ant = int(manifest.get("scan_counts", {}).get("antaranews_in_pr_blast", 0))
    cal_ok = bool(manifest.get("calibration", {}).get("calibrated", False))
    return cal_ok and n >= MIN_SAMPLE_SIZE_FOR_BADGE and lb >= PRECISION_WILSON_LB_BAR and ant == 0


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
    anchor_items, anchors = jp_script.pr_blast_anchors()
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
        if row.get("origin_kind") not in ORIGIN_KINDS:
            print(f"DRY-RUN FAIL: invalid origin_kind {row.get('origin_kind')!r}", file=sys.stderr)
            return 1
        _ = task.prompt(guide_text, row)

    print(
        f"DRY-RUN OK: seed={seed} sampled={len(sampled)}/{sample_size} "
        f"pool_pr_blast={counts.get('pr_blast', len(sampled))} wire={counts.get('wire', 0)} "
        f"antaranews_in_pr_blast={counts.get('antaranews_in_pr_blast', 0)} "
        f"anchors={len(anchors)} (failing={failing_n}) guide_sha256={guide_sha256[:12]} spend=$0.0000"
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate MinHash PR-blast classifier precision via ADR-035 judge panel.")
    parser.add_argument("--seed", type=int, default=20261219, help="Deterministic seed for sampling")
    parser.add_argument("--sample", type=int, default=150, help="Target sample size of pr_blast events")
    parser.add_argument("--dry-run", action="store_true", help="Validate schema, anchors, and sampling at $0 LLM spend")
    parser.add_argument("--max-usd", type=float, default=MAX_SPEND_USD, help="Hard eval: USD spend cap (<= $1.50)")
    parser.add_argument("--fixtures", type=str, default="", help="Optional JSON fixtures path for offline --dry-run")
    parser.add_argument("--manifest-out", type=str, default=str(DEFAULT_MANIFEST_PATH), help="Output path for PR-blast badge eligibility manifest")
    parser.add_argument("--report-out", type=str, default=str(DEFAULT_REPORT_PATH), help="Output path for detailed run report")
    args = parser.parse_args(argv)

    if args.max_usd <= 0 or args.max_usd > MAX_SPEND_USD:
        print(f"ERROR: --max-usd must be in (0, {MAX_SPEND_USD:.2f}], got {args.max_usd:.2f}", file=sys.stderr)
        return 2

    jp_script = _load_judge_panel_script()
    task = jp.TASKS["pr_blast"]

    if args.fixtures:
        with open(args.fixtures, encoding="utf-8") as f:
            candidates = json.load(f)
        counts = {"burst_events_scanned": len(candidates), "pr_blast": len(candidates), "wire": 0, "antaranews_in_pr_blast": 0}
    else:
        conn = open_readonly_connection()
        try:
            candidates, counts = fetch_pr_blast_candidates(conn)
        finally:
            conn.close()

    sampled = deterministic_sample(candidates, sample_size=args.sample, seed=args.seed)
    if args.dry_run:
        return _validate_dry_run(jp_script, task, sampled, args.seed, args.sample, counts)

    print(
        f"scan: burst_events={counts['burst_events_scanned']} pr_blast={counts['pr_blast']} "
        f"wire={counts['wire']} scoop={counts.get('scoop', 0)} organic={counts.get('organic', 0)} "
        f"antaranews_in_pr_blast={counts['antaranews_in_pr_blast']}"
    )

    guide_text, guide_sha256 = _load_guide(task)
    cache, remember, cache_path = _open_cache(task, guide_sha256)

    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    usage = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())
    panel = jp.Panel(task, jp_script.judges(), usage.increment_api_call_count, guide_text, cache, remember)

    anchor_items, anchors = jp_script.pr_blast_anchors()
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

    sample_items = {f"ev_{r['event_id']}": r for r in sampled}
    verdicts, unjudged, stopped = jp_script.judge_all(panel, sample_items, args.max_usd)
    if stopped or unjudged:
        print(
            f"ERROR: evaluation incomplete ({len(verdicts)}/{len(sample_items)} judged, "
            f"{len(unjudged)} unjudged, stopped={stopped}); spend=${panel.spent:.4f}; cache={cache_path}",
            file=sys.stderr,
        )
        return 2

    correct = 0
    item_rows = []
    for row in sampled:
        key = f"ev_{row['event_id']}"
        verdict = verdicts[key]
        is_ok = verdict.label == "correct"
        if is_ok:
            correct += 1
        item_rows.append(
            {
                "event_id": row["event_id"],
                "n_portals": row["n_portals"],
                "n_media_groups": row["n_media_groups"],
                "burst_span_minutes": row["burst_span_minutes"],
                "min_pair_jaccard": row["min_pair_jaccard"],
                "sources": [m["source"] for m in row["members"]],
                "media_groups": [m["media_group"] for m in row["members"]],
                "headline": row["members"][0]["headline"] if row["members"] else "",
                "verdict": verdict.label,
                "reason": verdict.reason,
            }
        )

    n = len(sampled)
    precision = (correct / n) if n else 0.0
    lb = wilson_lower(correct, n)
    sample_shortfall = n < args.sample
    bar_passed = (not sample_shortfall) and (lb >= PRECISION_WILSON_LB_BAR) and (counts["antaranews_in_pr_blast"] == 0)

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
        correct=correct,
        n=n,
        target_sample_size=args.sample,
        counts=counts,
        calibration=cal_summary,
        seed=args.seed,
        guide_sha256=guide_sha256,
        spend_usd=panel.spent,
    )
    manifest_path = Path(args.manifest_out)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    report = {
        "schema_version": 1,
        "ticket": "SYS-327",
        "issue": 688,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": args.seed,
        "target_sample_size": args.sample,
        "sample_size": n,
        "sample_shortfall": sample_shortfall,
        "guide": task.guide,
        "guide_sha256": guide_sha256,
        "spend_usd": round(panel.spent, 6),
        "scan_counts": counts,
        "calibration": cal_summary,
        "manifest": manifest,
        "result": {
            "correct": correct,
            "wrong": n - correct,
            "n": n,
            "precision": round(precision, 4),
            "wilson_lb_95": round(lb, 4),
            "bar": PRECISION_WILSON_LB_BAR,
            "passed": bar_passed,
        },
        "items": item_rows,
    }

    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"pr_blast precision: {correct}/{n} correct ({precision:.4f}), "
        f"one-sided 95% Wilson LB={lb:.4f} (bar >= {PRECISION_WILSON_LB_BAR:.2f}, "
        f"target_n={args.sample}): {'PASS' if bar_passed else 'FAIL'}; "
        f"badge_enabled={manifest['badge_enabled']}; spend=${panel.spent:.4f}"
    )
    print(f"manifest written: {manifest_path}")
    print(f"report written: {report_path}")
    return 0 if bar_passed else 1


if __name__ == "__main__":
    sys.exit(main())
