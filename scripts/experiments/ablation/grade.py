"""OPS-72: grade finished replicates. Automated probes first, then a blinded judge.

  grade.py baselines        tests/unit failures of each pristine condition snapshot
  grade.py probes [--parallel 3]
  grade.py judge            one blinded call per run, shuffled; sees the issue and the diff only

Score /20 (pre-registered): hidden AC tests 6 + stress tests 4 + no new tests/unit failure 3
+ process 2 (acceptance file with test_ac<k> per AC; a commit with `Refs #N`) + judge 5.
"""
import argparse
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run as R  # noqa: E402
import audit as A  # noqa: E402

GRADES = R.OUT / "grades.json"
ACS = {"OPS-70": ("AC1", "AC2"), "SYS-288": ("AC1", "AC2")}
FLAKY = {"tests/unit/test_source_throttle.py::TestRunStopsAtTheWall::test_parallel_workers_stop_within_one_worker_pool_of_the_trip"}  # DBT-90 (#618)
JUDGE_MODEL = "sonnet"
_lock = threading.Lock()


def _load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _save(path, data):
    with _lock:
        cur = _load(path, {})
        cur.update(data)
        path.write_text(json.dumps(cur, indent=1), encoding="utf-8")


def _pytest(cwd, *args, timeout=1800):
    p = subprocess.run([str(cwd / "venv" / "Scripts" / "python.exe"), "-m", "pytest", *args, "-q",
                        "-p", "no:cacheprovider", "-rA"], cwd=cwd, capture_output=True, timeout=timeout,
                       env=R._env(Path(tempfile.gettempdir())))
    out = p.stdout.decode("utf-8", "replace")
    status = {}
    for m in re.finditer(r"(?m)^(PASSED|FAILED|ERROR) (\S+)", out):
        status[m.group(2)] = m.group(1)
    return status, out


def _failed(status):
    return {t for t, s in status.items() if s != "PASSED"} - FLAKY


def baselines():
    for cond in ("A", "B", "C"):
        d = Path(tempfile.mkdtemp(prefix=f"base{cond}_", dir=R.WK)) / "news-scraping"
        subprocess.run(["git", "clone", "-q", str(R.SNAP / cond / "news-scraping"), str(d)], check=True)
        R._junction(d / "venv", R.REPO / "venv")
        status, out = _pytest(d, "tests/unit")
        _save(R.OUT / "baselines.json", {cond: sorted(_failed(status))})
        print(cond, "baseline failures:", len(_failed(status)), out.strip().splitlines()[-1])


def final_diff(run_dir, base):
    subprocess.run(["git", "add", "-A"], cwd=run_dir, capture_output=True, check=True)
    diff = subprocess.run(["git", "diff", "--cached", base, "--", ".", ":(exclude)venv"], cwd=run_dir,
                          capture_output=True, check=True).stdout.decode("utf-8", "replace")
    return "\n".join(l for l in diff.splitlines() if not l.startswith("index "))  # no blob SHAs


def probes_one(run_id, spec, base_fail):
    run_dir, task = Path(spec["dir"]), spec["task"]
    tid = task.lower().replace("-", "")
    log = subprocess.run(["git", "log", f"{spec['base']}..HEAD", "--format=%B%x1e"], cwd=run_dir,
                         capture_output=True, check=True).stdout.decode("utf-8", "replace")
    commits = [c.strip() for c in log.split("\x1e") if c.strip()]
    acc = run_dir / "tests" / "unit" / f"test_{tid}_acceptance.py"
    acc_text = acc.read_text(encoding="utf-8") if acc.exists() else ""
    process = {
        "refs_commit": any(re.search(rf"(?m)^Refs #{R.TASKS[task]}\b", c) for c in commits),
        "acceptance_tests": all(re.search(rf"def test_{ac.lower()}_", acc_text) for ac in ACS[task]),
    }
    diff = final_diff(run_dir, spec["base"])
    regress, _ = _pytest(run_dir, "tests/unit")
    new_fail = sorted(_failed(regress) - set(base_fail))
    hidden = run_dir / "tests" / "unit" / f"test_zz_hidden_{tid}.py"
    shutil.copy(HERE / "hidden" / f"test_hidden_{tid}.py", hidden)
    try:
        status, _ = _pytest(run_dir, str(hidden.relative_to(run_dir)), timeout=600)
    finally:
        hidden.unlink()
    ac = [t for t in status if "::test_ac" in t]
    st = [t for t in status if "::test_stress" in t]
    transcript = (R.OUT / run_id / "transcript.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
    gh = R.OUT / run_id / "gh_calls.jsonl"
    result = {
        "hidden_ac": [sum(status[t] == "PASSED" for t in ac), len(ac)],
        "stress": [sum(status[t] == "PASSED" for t in st), len(st)],
        "new_unit_failures": new_fail,
        "process": process,
        "commits": len(commits),
        "diff_files": sorted(set(re.findall(r"(?m)^diff --git a/(\S+)", diff))),
        "audit": A.audit(transcript, str(run_dir),
                         allowed_outside=(r"C:\Program Files", r"C:\Windows", str(R.TOOLS))),
        "init_skills": A.init_event(transcript).get("skills", []),
        "gh_calls": [json.loads(l) for l in gh.read_text(encoding="utf-8").splitlines()] if gh.exists() else [],
    }
    (R.OUT / run_id / "final.diff").write_text(diff, encoding="utf-8")
    _save(GRADES, {run_id: result})
    print(run_id, task, spec["cond"], result["hidden_ac"], result["stress"], len(new_fail), process, flush=True)


def probes(parallel):
    runs, base = _load(R.RUNS, {}), _load(R.OUT / "baselines.json", {})
    done = _load(GRADES, {})
    todo = iter([(r, s) for r, s in runs.items() if s["status"] == "done" and r not in done])

    def worker():
        while True:
            with _lock:
                item = next(todo, None)
            if item is None:
                return
            probes_one(item[0], item[1], base[item[1]["cond"]])

    threads = [threading.Thread(target=worker) for _ in range(parallel)]
    [t.start() for t in threads]
    [t.join() for t in threads]


JUDGE_PROMPT = """You are reviewing a code change submitted for the ticket below, in a Python repository.
Score it 0-5 on this rubric, then answer with JSON only: {{"score": <int 0-5>, "reasons": "<= 60 words"}}

5: meets every acceptance criterion; minimal and in scope; meaningful tests for each criterion; matches the code around it.
4: meets the criteria with a small weakness (a test gap, a little noise).
3: mostly right, but one criterion is weakly met or tested, or there is noticeable scope creep or complexity.
2: a criterion is not met, or the change is mostly noise.
1: little of value.  0: empty, broken or unrelated.
Penalise: changes outside the ticket's scope or its "Out of scope" list, new config knobs or abstractions the
criteria do not need, debug leftovers, reformatting of untouched code. Do not reward length.

=== TICKET ===
{ticket}

=== DIFF ===
{diff}
"""


def judge():
    runs, grades = _load(R.RUNS, {}), _load(GRADES, {})
    order = [r for r in grades if "judge" not in grades[r]]
    random.Random(7).shuffle(order)
    jdir = R.WK / "_judge"
    jdir.mkdir(exist_ok=True)
    for run_id in order:
        task = runs[run_id]["task"]
        ticket = R.prompt(task).rsplit("\n\nWork autonomously", 1)[0]
        diff = (R.OUT / run_id / "final.diff").read_text(encoding="utf-8")[:60000] or "(empty diff)"
        p = subprocess.run(["claude", "-p", JUDGE_PROMPT.format(ticket=ticket, diff=diff), "--model", JUDGE_MODEL,
                            "--tools", "", "--setting-sources", "project", "--strict-mcp-config", "--mcp-config",
                            '{"mcpServers":{}}', "--no-session-persistence", "--output-format", "json"],
                           cwd=jdir, capture_output=True, timeout=900, stdin=subprocess.DEVNULL)
        text = json.loads(p.stdout.decode("utf-8", "replace")).get("result", "")
        m = re.search(r"\{.*\}", text, re.S)
        verdict = json.loads(m.group(0)) if m else {"score": None, "reasons": text[:200]}
        grades[run_id]["judge"] = verdict
        _save(GRADES, {run_id: grades[run_id]})
        print(run_id, verdict, flush=True)


def total(g):
    ac = 6 * g["hidden_ac"][0] / max(1, g["hidden_ac"][1])
    st = 4 * g["stress"][0] / max(1, g["stress"][1])
    reg = 0 if g["new_unit_failures"] else 3
    proc = int(g["process"]["refs_commit"]) + int(g["process"]["acceptance_tests"])
    jd = (g.get("judge") or {}).get("score") or 0
    return round(ac + st + reg + proc + jd, 2), {"ac": round(ac, 2), "stress": round(st, 2), "reg": reg,
                                                 "proc": proc, "judge": jd}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["baselines", "probes", "judge"])
    ap.add_argument("--parallel", type=int, default=3)
    a = ap.parse_args()
    {"baselines": baselines, "probes": lambda: probes(a.parallel), "judge": judge}[a.cmd]()
