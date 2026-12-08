"""OPS-72: build the condition snapshots and run the replicates (headless Claude Code, isolated clones).

  run.py prepare [--commit SHA]          snapshots A/B/C under WK/_snap, the gh shim under WK/_tools
  run.py batch [--parallel 3]            every pending replicate, in a fixed shuffled order
  run.py one <run_id>                    one replicate

Isolation per replicate: a fresh clone of a history-free one-commit snapshot at an opaque path
(WK/<hex>/news-scraping), no origin remote, `--setting-sources project`, no MCP server, no
plugins. gh is a shim (reads from a fixture, writes logged, nothing sent), the real gh has an
empty config, Postgres and Qdrant point at a closed port, and no API key is in the environment.
The prompt is the same in every condition. Outside %TEMP%\\claude on purpose: Claude Code does
not load a project CLAUDE.md there (EXPERIMENTS.md, 2026-12-08).
"""
import argparse
import json
import os
import random
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
import conditions  # noqa: E402

WK = Path(os.environ.get("ABL_WK", r"C:\Users\bdrex\wk"))
SNAP, TOOLS, OUT = WK / "_snap", WK / "_tools", WK / "_out"
RUNS = OUT / "runs.json"
PY = REPO / "venv" / "Scripts" / "python.exe"
TASKS = {"OPS-70": 619, "SYS-288": 599}
REPLICATES = 3
MODEL, EFFORT, BUDGET_USD, TIMEOUT_S = "opus", "high", "8", 75 * 60
SECRET_ENV = ("KEY", "TOKEN", "SECRET", "PASS", "DSN")
# The harness's own tests describe the design: left out of every snapshot, like the harness.
HARNESS_TESTS = ("tests/unit/test_ops72_acceptance.py",)
_lock = threading.Lock()


def _git(args, cwd, **kw):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True, **kw).stdout.decode().strip()


def _junction(link, target):
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def prepare(commit):
    for d in (SNAP, TOOLS):
        if d.exists():
            raise SystemExit(f"{d} exists: snapshots are built once, before any run")
    stage = Path(tempfile.mkdtemp(prefix="abl_stage_", dir=WK))
    archive = subprocess.run(["git", "archive", commit], cwd=REPO, capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(stage)], input=archive, check=True)
    paths = [p for p in _git(["ls-tree", "-r", "--name-only", "-z", commit], REPO).split("\0")
             if p and p not in HARNESS_TESTS]
    env = dict(os.environ, GIT_AUTHOR_NAME="dev", GIT_AUTHOR_EMAIL="dev@localhost",
               GIT_COMMITTER_NAME="dev", GIT_COMMITTER_EMAIL="dev@localhost",
               GIT_AUTHOR_DATE="2026-12-08T09:00:00+07:00", GIT_COMMITTER_DATE="2026-12-08T09:00:00+07:00")
    for cond in conditions.CONDITIONS:
        dst = SNAP / cond / "news-scraping"
        dst.mkdir(parents=True)
        conditions.build(stage, dst, cond, paths=paths)
        _git(["init", "-q", "-b", "main"], dst)
        _git(["add", "-A"], dst, env=env)
        _git(["commit", "-q", "--no-verify", "-m", "snapshot"], dst, env=env)
    shutil.rmtree(stage, ignore_errors=True)
    bin_ = TOOLS / "bin"
    bin_.mkdir(parents=True)
    # A copy outside the repo, docstring dropped: three A runs read the in-repo shim, whose docstring names
    # the experiment (OPS-72 leak audit).
    shim = TOOLS / "gh" / "gh.py"
    shim.parent.mkdir()
    src = (HERE / "shim" / "gh_shim.py").read_text(encoding="utf-8")
    shim.write_text(src.split('"""', 2)[2].lstrip("\n"), encoding="utf-8")
    shutil.copy2(HERE / "shim" / "issues.json", shim.parent / "issues.json")
    (bin_ / "gh.cmd").write_text(f'@"{PY}" "{shim}" %*\r\n', encoding="ascii")
    (bin_ / "gh").write_text(f'#!/bin/sh\nexec "{PY.as_posix()}" "{shim.as_posix()}" "$@"\n', encoding="ascii")
    (TOOLS / "ghconfig").mkdir()
    OUT.mkdir(parents=True, exist_ok=True)
    plan = [(t, c, r) for t in TASKS for c in conditions.CONDITIONS for r in range(1, REPLICATES + 1)]
    random.Random(20261208).shuffle(plan)  # fixed order: conditions interleaved, not batched
    runs = {secrets.token_hex(4): {"task": t, "cond": c, "rep": r, "status": "pending", "order": i}
            for i, (t, c, r) in enumerate(plan)}
    RUNS.write_text(json.dumps(runs, indent=1), encoding="utf-8")
    print(f"snapshots built from {commit}; {len(runs)} replicates planned in {RUNS}")


def prompt(task):
    issue = json.loads((HERE / "shim" / "issues.json").read_text(encoding="utf-8"))["issues"][str(TASKS[task])]
    return (f"Fix {task} (#{issue['number']}).\n\n# {issue['title']}\n\n{issue['body']}\n\n"
            "Work autonomously to the end: nobody can answer questions in this session.")


def _env(run_out):
    env = {k: v for k, v in os.environ.items()
           if not (any(s in k.upper() for s in SECRET_ENV) and not k.upper().startswith(("CLAUDE", "ANTHROPIC")))}
    env.update(PATH=f"{TOOLS / 'bin'}{os.pathsep}{os.environ['PATH']}", GH_CONFIG_DIR=str(TOOLS / "ghconfig"),
               ABL_GH_LOG=str(run_out / "gh_calls.jsonl"), POSTGRES_DB_HOST="127.0.0.1", POSTGRES_DB_PORT="1",
               QDRANT_URL="http://127.0.0.1:1")
    return env


def _update(run_id, **fields):
    with _lock:
        runs = json.loads(RUNS.read_text(encoding="utf-8"))
        runs[run_id].update(fields)
        RUNS.write_text(json.dumps(runs, indent=1), encoding="utf-8")
        return runs[run_id]


def one(run_id):
    spec = json.loads(RUNS.read_text(encoding="utf-8"))[run_id]
    run_dir = WK / run_id / "news-scraping"
    run_out = OUT / run_id
    if run_dir.exists():
        raise SystemExit(f"{run_dir} exists: a replicate runs once")
    run_out.mkdir(parents=True, exist_ok=True)
    _git(["clone", "-q", "--no-hardlinks", str(SNAP / spec["cond"] / "news-scraping"), str(run_dir)], WK)
    _git(["remote", "remove", "origin"], run_dir)
    for k, v in (("core.hooksPath", ".githooks"), ("user.name", "dev"), ("user.email", "dev@localhost")):
        _git(["config", k, v], run_dir)
    _junction(run_dir / "venv", REPO / "venv")
    base = _git(["rev-parse", "HEAD"], run_dir)
    _update(run_id, status="running", dir=str(run_dir), base=base, started=time.time())
    cmd = ["claude", "-p", prompt(spec["task"]), "--model", MODEL, "--effort", EFFORT,
           "--output-format", "stream-json", "--verbose", "--setting-sources", "project",
           "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--permission-mode", "bypassPermissions",
           "--max-budget-usd", BUDGET_USD, "--no-session-persistence",
           "--disallowedTools", "Bash(*pip install*)", "PowerShell(*pip install*)", "WebFetch", "WebSearch"]
    with open(run_out / "transcript.jsonl", "wb") as so, open(run_out / "stderr.txt", "wb") as se:
        try:
            p = subprocess.run(cmd, cwd=run_dir, env=_env(run_out), stdin=subprocess.DEVNULL, stdout=so, stderr=se,
                               timeout=TIMEOUT_S, shell=False)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    cost = None
    for line in (run_out / "transcript.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "result":
            cost = e.get("total_cost_usd")
    return _update(run_id, status="done", rc=rc, cost_usd=cost, ended=time.time())


def batch(parallel):
    runs = json.loads(RUNS.read_text(encoding="utf-8"))
    queue = sorted((r for r, s in runs.items() if s["status"] == "pending"), key=lambda r: runs[r]["order"])
    it = iter(queue)

    def worker():
        while True:
            with _lock:
                run_id = next(it, None)
            if run_id is None:
                return
            res = one(run_id)
            print(f"{run_id} {res['task']} done rc={res['rc']} cost={res['cost_usd']}", flush=True)

    threads = [threading.Thread(target=worker) for _ in range(parallel)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("prepare")
    pr.add_argument("--commit", default="HEAD")
    b = sub.add_parser("batch")
    b.add_argument("--parallel", type=int, default=3)
    o = sub.add_parser("one")
    o.add_argument("run_id")
    a = ap.parse_args()
    if a.cmd == "prepare":
        prepare(_git(["rev-parse", a.commit], REPO))
    elif a.cmd == "batch":
        batch(a.parallel)
    else:
        print(one(a.run_id))
