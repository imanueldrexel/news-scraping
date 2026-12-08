"""Read-only: sample the scheduled crawl's worker process memory every N seconds.

OPS-65 records only the run's peak. This writes a time series (private commit,
working set, threads) of the crawl worker and the web process to a CSV, so the
peak can be lined up against the crawl log's phases (init, each source's fetch
batches, the deferred flushes). Question it answers (EXPERIMENTS 2026-12-07):
is the crawl worker's 22.46 GB peak transient per batch (thread parallelism) or a
ratchet across sources (fragmentation / accumulation)?

The worker is the `multiprocessing` spawn child of `run_scheduled_crawl.py`.
Touches no DB, no FAISS, no lock.

    venv\\Scripts\\python.exe scripts/experiments/sample_crawl_memory_timeseries.py \\
        --out reports/crawl_memory_timeseries_2026-12-07.csv --until 09:30
"""
import argparse
import csv
import os
import sys
import time
from datetime import datetime

import psutil

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from newscrawler.tools.memory_monitor import is_web_process  # noqa: E402

GIB = 1024 ** 3


def _cmd(p):
    try:
        return " ".join(p.cmdline() or [])
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return ""


def _runs_crawl_script(p):
    """True only for a python process whose argv runs run_scheduled_crawl.py.

    A substring match on the whole command line also hit shells whose script text
    merely names the file (another session's watcher, this sampler's own caller), and
    the first such hit has no worker child: the 2026-12-07 07:00 run saw no worker at all.
    """
    try:
        if not (p.name() or "").lower().startswith("python"):
            return False
        argv = p.cmdline() or []
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False
    return any(a.replace("\\", "/").endswith("run_scheduled_crawl.py") for a in argv[1:3])


def find_crawl_worker():
    """(parent, child) for the running scheduled crawl, else (parent or None, None).

    Every matching parent is checked (the venv launcher and the base interpreter both
    carry the script's argv); the first one with a multiprocessing descendant wins.
    """
    parent = None
    for p in psutil.process_iter():
        if not _runs_crawl_script(p):
            continue
        parent = parent or p
        try:
            kids = p.children(recursive=True)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            kids = []
        for k in kids:
            if "multiprocessing" in _cmd(k):
                return p, k
    return parent, None


def mem(p):
    try:
        mi = p.memory_info()
        return int(getattr(mi, "private", 0) or mi.rss), int(mi.rss), p.num_threads()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return 0, 0, 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--interval", type=float, default=10.0)
    ap.add_argument("--until", default="09:30", help="local HH:MM to stop at the latest")
    args = ap.parse_args()
    if os.path.exists(args.out):
        print("refusing to overwrite %s" % args.out)
        return 2
    hh, mm = (int(x) for x in args.until.split(":"))
    stop_at = datetime.now().replace(hour=hh, minute=mm, second=0, microsecond=0)
    seen_worker = False
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "worker_pid", "worker_private_gb", "worker_ws_gb", "worker_threads",
                    "web_private_gb", "web_ws_gb", "host_free_gb"])
        while datetime.now() < stop_at:
            parent, worker = find_crawl_worker()
            if worker is not None:
                seen_worker = True
                wp, wr, wt = mem(worker)
                web_p = web_r = 0
                for p in psutil.process_iter():
                    try:
                        cmd = p.cmdline() or []
                    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                        continue
                    if is_web_process(cmd):
                        a, b, _ = mem(p)
                        web_p += a
                        web_r += b
                free = psutil.virtual_memory().available
                w.writerow([datetime.now().isoformat(timespec="seconds"), worker.pid,
                            round(wp / GIB, 3), round(wr / GIB, 3), wt,
                            round(web_p / GIB, 3), round(web_r / GIB, 3), round(free / GIB, 3)])
                f.flush()
            elif seen_worker and parent is None:
                break  # the crawl has finished
            time.sleep(args.interval)
    print("done: %s (worker seen: %s)" % (args.out, seen_worker))
    return 0


if __name__ == "__main__":
    sys.exit(main())
