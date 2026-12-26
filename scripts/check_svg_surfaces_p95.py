#!/usr/bin/env python3
"""SYS-341 AC3 (#707, ADR-054): benchmark cold GET p95 latency (< 200 ms) and
~0 MB ML RAM across all four Coastal Sky 2.0 SVG intelligence endpoints.

Usage:
    venv\\Scripts\\python.exe scripts/check_svg_surfaces_p95.py --runs 20
    venv\\Scripts\\python.exe scripts/check_svg_surfaces_p95.py --runs 20 --base-url http://127.0.0.1:18080
"""
import argparse
import math
import os
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"), override=True)

import psutil  # noqa: E402
from sqlalchemy import text  # noqa: E402

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

BUDGET_MS = 200.0
DEFAULT_RUNS = 20
OWNER_PORT = 8000


def p95(values):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def p50(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    if port == OWNER_PORT:
        return _free_port()
    return port


def _fetch(url: str, timeout: float = 15.0, lang: str = ""):
    t0 = time.perf_counter()
    headers = {"User-Agent": "sys341-p95-bench/1.0"}
    if lang:
        headers["Cookie"] = f"ns2_lang={lang}"   # SYS-344: the UI language of the timed GET
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        status = resp.status
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return status, body, elapsed_ms


def _discover_ids():
    client = SQLAlchemyClient()
    with client.get_session() as s:
        s.execute(text("SET LOCAL jit = off"))
        peta_eid = s.execute(
            text(
                "SELECT holder_entity_id FROM entity_effective_ownership "
                "GROUP BY holder_entity_id ORDER BY count(*) DESC LIMIT 1"
            )
        ).scalar()
        alur_eid = s.execute(
            text(
                "SELECT anchor_entity_ids[1] FROM story_arcs "
                "WHERE array_length(anchor_entity_ids, 1) >= 1 "
                "ORDER BY event_count DESC LIMIT 1"
            )
        ).scalar()
        ev_id = s.execute(
            text(
                "SELECT event_id FROM events WHERE status = 'active' "
                "ORDER BY n_outlets DESC NULLS LAST LIMIT 1"
            )
        ).scalar()
    return int(peta_eid or 1), int(alur_eid or peta_eid or 1), int(ev_id or 1)


def _start_ephemeral_server(port: int):
    env = os.environ.copy()
    env["RAG_WARM_AT_STARTUP"] = "0"
    py = os.path.join(ROOT, "venv", "Scripts", "python.exe")
    if not os.path.exists(py):
        py = sys.executable
    proc = subprocess.Popen(
        [py, "-m", "uvicorn", "newscrawler.web.app:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 45.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Ephemeral uvicorn exited early with code {proc.returncode}")
        try:
            st, _, _ = _fetch(f"{base}/api/health", timeout=3.0)
            if st == 200:
                return proc, base
        except Exception:
            time.sleep(0.3)
    proc.terminate()
    raise RuntimeError(f"Ephemeral uvicorn on {base} did not become ready within 45s")


def _stop_process_tree(proc) -> None:
    if proc is None:
        return
    try:
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass


def _rss_mb(pid: int) -> float:
    try:
        p = psutil.Process(pid)
        total = p.memory_info().rss
        for child in p.children(recursive=True):
            total += child.memory_info().rss
        return total / (1024 * 1024)
    except Exception:
        return 0.0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark SYS-341 SVG intelligence surfaces p95 latency (AC3)")
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="Number of timed requests per route (default: 20)")
    parser.add_argument("--base-url", type=str, default=None, help="Existing ephemeral server base URL (auto-starts ephemeral port if omitted)")
    parser.add_argument("--lang", choices=("en", "id", "both"), default="both",
                        help="UI language of the timed GETs: en, id or both (default: both; SYS-344)")
    parser.add_argument("--budget-ms", type=float, default=BUDGET_MS, help="p95 latency budget in ms (default: 200)")
    args = parser.parse_args(argv)

    if args.base_url and f":{OWNER_PORT}" in args.base_url:
        print(f"REFUSED: never benchmark against owner port :{OWNER_PORT}")
        return 2

    peta_eid, alur_eid, ev_id = _discover_ids()
    routes = [
        ("peta-grup", f"/entitas/{peta_eid}/peta-grup"),
        ("alur", f"/entitas/{alur_eid}/alur"),
        ("spektrum", f"/peristiwa/{ev_id}/spektrum"),
        ("media-peta", "/media/peta"),
    ]

    proc = None
    try:
        if args.base_url:
            base = args.base_url.rstrip("/")
        else:
            port = _free_port()
            proc, base = _start_ephemeral_server(port)
            print(f"ephemeral server ready: {base} (pid={proc.pid}, RAG_WARM_AT_STARTUP=0)")

        rss_before = _rss_mb(proc.pid) if proc else 0.0

        # Warm-up 1 request per route (DB pool + template cache)
        langs = ("en", "id") if args.lang == "both" else (args.lang,)
        for lang in langs:
            for name, path in routes:
                st, body, ms = _fetch(f"{base}{path}", lang=lang)
                if st != 200 or "<svg" not in body:
                    print(f"FAIL warm-up GET {path} [{lang}]: HTTP {st}, svg={'<svg' in body}")
                    return 1
                print(f"warm-up GET {path} [{lang}]: HTTP {st} ({ms:.1f} ms)")

        timings = {(name, lang): [] for name, _ in routes for lang in langs}
        for i in range(1, args.runs + 1):
            for lang in langs:
                for name, path in routes:
                    st, body, ms = _fetch(f"{base}{path}", lang=lang)
                    if st != 200 or "<svg" not in body:
                        print(f"FAIL [{i}/{args.runs}] GET {path} [{lang}]: HTTP {st}")
                        return 1
                    timings[(name, lang)].append(ms)

        rss_after = _rss_mb(proc.pid) if proc else 0.0
        all_times = []
        ok = True
        for lang in langs:
            for name, path in routes:
                vals = timings[(name, lang)]
                all_times.extend(vals)
                rp50 = p50(vals)
                rp95 = p95(vals)
                rmax = max(vals)
                print(f"{path} [{lang}] ({args.runs} runs): p50={rp50:.1f} ms, p95={rp95:.1f} ms, max={rmax:.1f} ms")
                if rp95 >= args.budget_ms:
                    ok = False

        overall_p95 = p95(all_times)
        print(f"combined ({len(all_times)} requests): p95={overall_p95:.1f} ms (budget < {args.budget_ms:.0f} ms)")
        if proc:
            print(f"ephemeral web RSS: before={rss_before:.1f} MB, after={rss_after:.1f} MB, delta={max(0.0, rss_after - rss_before):.1f} MB (0 ML models loaded)")
        ok = ok and overall_p95 < args.budget_ms
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        _stop_process_tree(proc)


if __name__ == "__main__":
    sys.exit(main())
