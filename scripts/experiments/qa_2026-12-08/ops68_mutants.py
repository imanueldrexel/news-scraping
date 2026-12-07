"""QA of OPS-68: run verify_web.py smoke mutants from a scratch copy (never the live tree).

Each mutant is the script with one guard undone; REPO is pinned to the real checkout
so the mutant drives the real web app. Expect every mutant's smoke to exit non-zero.
Usage: venv\Scripts\python.exe scripts/experiments/qa_2026-12-08/ops68_mutants.py <scratch_dir>
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = (REPO / ".claude/skills/verify-web/scripts/verify_web.py").read_text(encoding="utf-8")
PIN = ('REPO = Path(__file__).resolve().parents[4]', f'REPO = Path(r"{REPO}")')
MUTANTS = {
    "M1 cleanup never kills": ('subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)', "pass"),
    "M2 search fragment sent without HX-Request": ('"entitas-search-fragment", hx=True', '"entitas-search-fragment", hx=False'),
    "M3 entity page link not followed (wrong href)": ('rec.request("GET", base + href, "entitas-page")',
                                                     'rec.request("GET", base + "/entitas/0", "entitas-page")'),
}
scratch = Path(sys.argv[1])
scratch.mkdir(parents=True, exist_ok=True)
py = REPO / "venv/Scripts/python.exe"
killed = 0
for name, (old, new) in MUTANTS.items():
    assert SRC.count(old) == 1 and SRC.count(PIN[0]) == 1, name
    f = scratch / f"verify_web_{name.split()[0]}.py"
    f.write_text(SRC.replace(PIN[0], PIN[1]).replace(old, new), encoding="utf-8")
    r = subprocess.run([str(py), str(f), "smoke"], cwd=REPO, capture_output=True, text=True)
    fails = [l for l in r.stdout.splitlines() if l.startswith("[FAIL]")]
    print(f"{name}: exit {r.returncode} {'KILLED' if r.returncode else 'SURVIVED'}; {fails}")
    killed += r.returncode != 0
    # leave nothing running: the real script's cleanup acts on the state file the mutant wrote
    c = subprocess.run([str(py), str(REPO / ".claude/skills/verify-web/scripts/verify_web.py"), "cleanup"],
                       cwd=REPO, capture_output=True, text=True)
    print("   cleanup:", c.stdout.strip().splitlines()[-1] if c.stdout.strip() else c.returncode)
print(f"{killed}/{len(MUTANTS)} killed")
