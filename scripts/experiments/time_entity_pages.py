"""SYS-133 AC5: time the /entitas pages of the most-mentioned persons and organisations against the live DB.

Read-only (every transaction is opened READ ONLY through PGOPTIONS). After one search request that opens the DB
pool (printed apart), each page is requested --repeats times through the app (no server needed). The script
prints every time, the p95 and whether the app loaded FAISS, and exits 0 only when p95 < --budget-ms and FAISS
was not loaded.

    venv\\Scripts\\python.exe scripts/experiments/time_entity_pages.py --top 10

--lists (SYS-267 AC4): instead of the entity pages, time the two places the rising list is built -- the home deck
(a fresh SiteStatsCache load, which includes `entity_pages.rising`) and the /entitas default list -- the same way.
"""
import argparse
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
os.environ["RAG_WARM_AT_STARTUP"] = "0"

from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(ROOT, ".env"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import newscrawler.web.app as app_mod  # noqa: E402


def p95(values):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def time_lists(client, store, args) -> int:
    from newscrawler.web.site_stats import SiteStatsCache
    start = time.perf_counter()
    client.get("/entitas", params={"q": "zzzz"})
    print(f"warm-up (DB pool, search template): {(time.perf_counter() - start) * 1000:.1f} ms")
    times = []
    for k in range(args.repeats):
        start = time.perf_counter()
        deck = SiteStatsCache(store.client).get().rising_entities       # what / renders, cache cold
        ms = (time.perf_counter() - start) * 1000
        times.append(ms)
        print(f"home deck run {k + 1}: {ms:7.1f} ms, {len(deck)} names")
        start = time.perf_counter()
        response = client.get("/entitas")
        ms = (time.perf_counter() - start) * 1000
        if response.status_code != 200:
            print(f"FAIL /entitas: HTTP {response.status_code}")
            return 1
        times.append(ms)
        print(f"/entitas list run {k + 1}: {ms:7.1f} ms")
    faiss_loaded = app_mod._faiss_ds is not None or app_mod._processor is not None
    result = p95(times)
    print(f"lists: {len(times)}, p95 {result:.1f} ms (budget {args.budget_ms:.0f}), max {max(times):.1f} ms; "
          f"FAISS loaded: {faiss_loaded}")
    ok = result < args.budget_ms and not faiss_loaded and bool(deck)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--lists", action="store_true", help="time the home deck and the /entitas default list")
    parser.add_argument("--budget-ms", type=float, default=1000)
    args = parser.parse_args()

    client = TestClient(app_mod.app)
    store = app_mod._get_entity_store()
    if args.lists:
        return time_lists(client, store, args)
    with store.client.get_session() as session:
        top = session.execute(text(
            "SELECT entity_id, name, entity_type FROM entities WHERE entity_type IN ('PERSON', 'ORGANIZATION') "
            "ORDER BY mention_count DESC LIMIT :n"), {"n": args.top}).fetchall()
        listed = session.execute(text(
            "SELECT e.entity_id, e.name, e.entity_type FROM entities e JOIN listed_companies lc ON lc.ticker = e.ticker "
            "ORDER BY e.mention_count DESC LIMIT 1")).fetchall()

    # the process's first request opens the DB pool; it is start-up, not a page, and is printed apart
    start = time.perf_counter()
    client.get("/entitas", params={"q": "zzzz"})
    print(f"warm-up (DB pool, search template): {(time.perf_counter() - start) * 1000:.1f} ms")
    times = []
    for entity_id, name, etype in list(top) + list(listed):
        for k in range(args.repeats):
            start = time.perf_counter()
            response = client.get(f"/entitas/{entity_id}")
            ms = (time.perf_counter() - start) * 1000
            if response.status_code != 200:
                print(f"FAIL {entity_id} {name}: HTTP {response.status_code}")
                return 1
            times.append(ms)
            print(f"{entity_id:>8} {etype:<12} {name[:40]:<40} run {k + 1}: {ms:7.1f} ms")
    start = time.perf_counter()
    client.get("/entitas", params={"q": "kpk"})
    print(f"search 'kpk': {(time.perf_counter() - start) * 1000:.1f} ms")

    faiss_loaded = app_mod._faiss_ds is not None or app_mod._processor is not None
    result = p95(times)
    print(f"pages: {len(times)}, p95 {result:.1f} ms (budget {args.budget_ms:.0f}), max {max(times):.1f} ms; "
          f"FAISS loaded: {faiss_loaded}")
    ok = result < args.budget_ms and not faiss_loaded
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
