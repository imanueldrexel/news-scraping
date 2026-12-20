#!/usr/bin/env python3
"""SYS-326 AC3: benchmark /grup and /entitas/{id} cold p95 latency (< 200 ms).

Usage:
    venv\\Scripts\\python.exe scripts/check_grup_p95.py --runs 20
    venv\\Scripts\\python.exe scripts/check_grup_p95.py --runs 20 --base-url http://127.0.0.1:18080 --entity-id 123
"""
import argparse
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BUDGET_MS = 200.0
DEFAULT_RUNS = 20
DEFAULT_BASE_URL = "http://127.0.0.1:8000"


def p95(values):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def p50(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _fetch(url: str, timeout: float = 15.0):
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers={"User-Agent": "sys326-p95-bench/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        status = resp.status
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return status, body, elapsed_ms


def _discover_entity_id(grup_html: str):
    m = re.search(r'href="/entitas/(\d+)"', grup_html)
    return int(m.group(1)) if m else None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark /grup and /entitas/{id} p95 latency (SYS-326 AC3)")
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="Number of timed requests per route (default: 20)")
    parser.add_argument("--base-url", type=str, default=DEFAULT_BASE_URL, help="Target web server base URL")
    parser.add_argument("--entity-id", type=int, default=None, help="Entity ID for /entitas/{id} (auto-discovered from /grup if omitted)")
    parser.add_argument("--budget-ms", type=float, default=BUDGET_MS, help="p95 latency budget in ms (default: 200)")
    args = parser.parse_args(argv)

    base = args.base_url.rstrip("/")
    grup_url = f"{base}/grup"

    try:
        status, warm_html, warm_ms = _fetch(grup_url)
    except Exception as exc:
        print(f"FAIL warm-up GET {grup_url}: {type(exc).__name__}: {exc}")
        return 1
    if status != 200:
        print(f"FAIL warm-up GET {grup_url}: HTTP {status}")
        return 1
    print(f"warm-up GET /grup: HTTP {status} ({warm_ms:.1f} ms)")

    entity_id = args.entity_id or _discover_entity_id(warm_html)
    if entity_id is None:
        print("FAIL: could not discover an /entitas/{id} link from /grup (pass --entity-id explicitly)")
        return 1
    ent_url = f"{base}/entitas/{entity_id}"

    # Warm /entitas/{id} once for DB pool / template cache parity
    try:
        status_e, _, warm_e_ms = _fetch(ent_url)
    except Exception as exc:
        print(f"FAIL warm-up GET {ent_url}: {type(exc).__name__}: {exc}")
        return 1
    if status_e != 200:
        print(f"FAIL warm-up GET {ent_url}: HTTP {status_e}")
        return 1
    print(f"warm-up GET /entitas/{entity_id}: HTTP {status_e} ({warm_e_ms:.1f} ms)")

    grup_times = []
    ent_times = []
    for i in range(1, args.runs + 1):
        st_g, _, ms_g = _fetch(grup_url)
        if st_g != 200:
            print(f"FAIL [{i}/{args.runs}] GET /grup: HTTP {st_g}")
            return 1
        grup_times.append(ms_g)

        st_e, _, ms_e = _fetch(ent_url)
        if st_e != 200:
            print(f"FAIL [{i}/{args.runs}] GET /entitas/{entity_id}: HTTP {st_e}")
            return 1
        ent_times.append(ms_e)

    all_times = grup_times + ent_times
    grup_p95 = p95(grup_times)
    ent_p95 = p95(ent_times)
    overall_p95 = p95(all_times)
    print(
        f"/grup ({args.runs} runs): p50={p50(grup_times):.1f} ms, p95={grup_p95:.1f} ms, max={max(grup_times):.1f} ms"
    )
    print(
        f"/entitas/{entity_id} ({args.runs} runs): p50={p50(ent_times):.1f} ms, p95={ent_p95:.1f} ms, max={max(ent_times):.1f} ms"
    )
    print(
        f"combined ({len(all_times)} requests): p95={overall_p95:.1f} ms (budget < {args.budget_ms:.0f} ms)"
    )
    ok = grup_p95 < args.budget_ms and ent_p95 < args.budget_ms and overall_p95 < args.budget_ms
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
