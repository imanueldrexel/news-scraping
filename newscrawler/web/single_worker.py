"""The web app runs as one uvicorn worker: sessions and pending turns live in this process's memory (ADR-005).

`refuse_extra_workers()` runs when `newscrawler.web.app` is imported. Each uvicorn worker imports the app in its
own process, spawned by a supervisor whose command line holds `--workers N`, so the check reads the
supervisor's argv as well as its own (OPS-74).
"""
import os
import sys


def worker_count(argv, env):
    for i, arg in enumerate(argv):
        if arg == "--workers" and i + 1 < len(argv):
            return int(argv[i + 1])
        if arg.startswith("--workers="):
            return int(arg.split("=", 1)[1])
    return int(env.get("WEB_CONCURRENCY") or 1)


def extra_worker_refusal(argv, env):
    n = worker_count(argv, env)
    if n <= 1:
        return None
    return (f"newscrawler.web.app started with {n} uvicorn workers. It must run as one: sessions and pending "
            "turns live in memory, so a second worker loses them. Start it without --workers and with "
            "WEB_CONCURRENCY unset (OPERATIONS.md, scripts/run_web_server.py).")


def _launch_argv():
    argv = list(sys.argv)
    try:
        import psutil
        argv += psutil.Process().parent().cmdline()
    except Exception:
        pass
    return argv


def refuse_extra_workers():
    reason = extra_worker_refusal(_launch_argv(), os.environ)
    if reason:
        raise SystemExit(reason)
