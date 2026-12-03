"""SYS-262 AC3: time 50 cold /entitas/{id} requests with Linimasa enabled across top, mid and tail entities.

Read-only (PGOPTIONS sets default_transaction_read_only=on). Selects 10 entities from each prominence class
(top >= 1000, mid 200-999, tail 20-199 mentions) that have >= 3 shown moments in `entity_events`, enables
`entity_pages.TIMELINE_ENABLED` in-process, runs 1 pool warm-up request, then times 50 requests across the
selected entities and checks p95 < 1000 ms, 0 rows added to `api_usage_log`, and no FAISS load.

Exits 2 when any prominence class has fewer than 10 entities with >= 3 moments (QA holds AC3 until SYS-263
fills them), 0 on PASS, 1 on FAIL.
"""
import argparse
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
os.environ["RAG_WARM_AT_STARTUP"] = "0"

from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(ROOT, ".env"), override=True)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import newscrawler.web.app as app_mod  # noqa: E402
from newscrawler.core import web_copy  # noqa: E402
from newscrawler.web import entity_pages  # noqa: E402

CLASSES = (
    ("top", 1000, None),
    ("mid", 200, 999),
    ("tail", 20, 199),
)
MIN_MOMENTS = 3
PER_CLASS = 10
REQUESTS = 50
BUDGET_MS = 1000.0


def p95(values):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def _select_entities(session):
    picked = {}
    for label, lo, hi in CLASSES:
        hi_clause = "" if hi is None else "AND e.mention_count <= :hi"
        params = {"min_m": MIN_MOMENTS, "lo": lo, "n": PER_CLASS}
        if hi is not None:
            params["hi"] = hi
        rows = session.execute(
            text(
                "SELECT e.entity_id, e.name, e.entity_type, e.mention_count, count(*) AS moments "
                "FROM entity_events ee "
                "JOIN entities e ON e.entity_id = ee.entity_id "
                "JOIN events ev ON ev.event_id = ee.event_id "
                "WHERE ee.shown AND ev.status <> 'retired' AND ev.event_date IS NOT NULL "
                "  AND e.entity_type IN ('PERSON', 'ORGANIZATION') "
                f"  AND e.mention_count >= :lo {hi_clause} "
                "GROUP BY e.entity_id, e.name, e.entity_type, e.mention_count "
                "HAVING count(*) >= :min_m "
                "ORDER BY e.mention_count DESC, e.entity_id ASC "
                "LIMIT :n"
            ),
            params,
        ).fetchall()
        picked[label] = rows
    return picked


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-ms", type=float, default=BUDGET_MS)
    parser.add_argument("--requests", type=int, default=REQUESTS)
    args = parser.parse_args()

    entity_pages.TIMELINE_ENABLED = True
    client = TestClient(app_mod.app)
    store = app_mod._get_entity_store()

    with store.client.get_session() as session:
        picked = _select_entities(session)
        usage_before = session.execute(text("SELECT COUNT(*) FROM api_usage_log")).scalar()

    counts_summary = " ".join(f"{name}={len(picked[name])}/{PER_CLASS}" for name, _, _ in CLASSES)
    print(f"classes (>= {MIN_MOMENTS} moments): {counts_summary}")
    short = [name for name, _, _ in CLASSES if len(picked[name]) < PER_CLASS]
    if short:
        print(f"HOLD: fewer than {PER_CLASS} entities with >= {MIN_MOMENTS} moments in class(es): {', '.join(short)}")
        return 2

    # Interleave classes so each class is spread evenly across the 50 requests.
    schedule = []
    while len(schedule) < args.requests:
        for i in range(PER_CLASS):
            for name, _, _ in CLASSES:
                schedule.append((name, picked[name][i]))
                if len(schedule) >= args.requests:
                    break
            if len(schedule) >= args.requests:
                break

    start = time.perf_counter()
    client.get("/entitas", params={"q": "zzzz"})
    print(f"warm-up (DB pool, search template): {(time.perf_counter() - start) * 1000:.1f} ms")

    times = []
    for idx, (cls_name, row) in enumerate(schedule, 1):
        t0 = time.perf_counter()
        response = client.get(f"/entitas/{row.entity_id}")
        ms = (time.perf_counter() - t0) * 1000
        if response.status_code != 200:
            print(f"FAIL [{idx}/{args.requests}] {cls_name} {row.entity_id} {row.name}: HTTP {response.status_code}")
            return 1
        if web_copy.ENTITY_TIMELINE not in response.text:
            print(f"FAIL [{idx}/{args.requests}] {cls_name} {row.entity_id} {row.name}: Linimasa section missing")
            return 1
        times.append(ms)
        print(f"[{idx:>2}/{args.requests}] {cls_name:<4} {row.entity_id:>8} {row.name[:38]:<38} {ms:7.1f} ms")

    with store.client.get_session() as session:
        usage_after = session.execute(text("SELECT COUNT(*) FROM api_usage_log")).scalar()

    usage_delta = int(usage_after) - int(usage_before)
    faiss_loaded = app_mod._faiss_ds is not None or app_mod._processor is not None
    overall_p95 = p95(times)
    cold30_p95 = p95(times[:30])
    print(
        f"requests: {len(times)}, p95 {overall_p95:.1f} ms (cold-30 p95 {cold30_p95:.1f} ms, "
        f"budget {args.budget_ms:.0f}), max {max(times):.1f} ms; "
        f"api_usage_log delta: {usage_delta}; FAISS loaded: {faiss_loaded}"
    )
    ok = overall_p95 < args.budget_ms and usage_delta == 0 and not faiss_loaded
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
