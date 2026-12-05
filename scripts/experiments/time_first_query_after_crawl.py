#!/usr/bin/env python3
"""OPS-65 (#595) AC4: measure first-call vs second-call retrieval latency and web working-set page-in.

    venv\\Scripts\\python.exe scripts/experiments/time_first_query_after_crawl.py

Posts 5 frozen standalone questions twice each to `/api/query/form` (retrieval only, $0 LLM)
and reports per-question first/second ms plus the web process working set before and after.
"""
import argparse
import os
import statistics
import sys
import time
import urllib.parse
import urllib.request

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from newscrawler.tools.memory_monitor import GIB, web_process_stats  # noqa: E402


FROZEN_QUESTIONS = (
    "Kenapa rupiah melemah pekan ini?",
    "Bagaimana kinerja IHSG pekan ini?",
    "Apa isi RUU Ketenagakerjaan yang baru disahkan?",
    "Apa keputusan Bank Indonesia soal BI-Rate?",
    "Apa itu Danantara?",
)


def _post_retrieve(base: str, query: str, timeout: float) -> float:
    data = urllib.parse.urlencode({"query": query}).encode("utf-8")
    req = urllib.request.Request(
        f"{base.rstrip('/')}/api/query/form",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        resp.read()
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} for {query!r}")
    return (time.perf_counter() - t0) * 1000.0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="http://127.0.0.1:8000", help="Base URL of running web process")
    ap.add_argument("--timeout", type=float, default=180.0, help="Per-request timeout in seconds")
    args = ap.parse_args(argv)

    before = web_process_stats()
    if not before["pids"]:
        print("OPS-65: no running `uvicorn newscrawler.web.app` process found", file=sys.stderr)
        return 1

    mib = 1024 ** 2
    print(
        f"Web working set BEFORE: {before['rss_bytes'] / mib:.1f} MB ({before['rss_bytes'] / GIB:.3f} GB) "
        f"| private commit: {before['private_bytes'] / GIB:.3f} GB | pids={before['pids']}"
    )

    first_ms = []
    second_ms = []
    for i, q in enumerate(FROZEN_QUESTIONS, 1):
        ms1 = _post_retrieve(args.base, q, args.timeout)
        ms2 = _post_retrieve(args.base, q, args.timeout)
        first_ms.append(ms1)
        second_ms.append(ms2)
        print(f"[{i}/{len(FROZEN_QUESTIONS)}] first={ms1:.1f} ms | second={ms2:.1f} ms | {q}")

    after = web_process_stats()
    print(
        f"Web working set AFTER:  {after['rss_bytes'] / mib:.1f} MB ({after['rss_bytes'] / GIB:.3f} GB) "
        f"| private commit: {after['private_bytes'] / GIB:.3f} GB | delta_rss={(after['rss_bytes'] - before['rss_bytes']) / mib:+.1f} MB"
    )
    print(
        f"Summary: first median={statistics.median(first_ms):.1f} ms max={max(first_ms):.1f} ms | "
        f"second median={statistics.median(second_ms):.1f} ms max={max(second_ms):.1f} ms"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
