"""OPS-72: the scorecard and the pre-registered prune decision.

Rule (frozen in tickets/OPS-72.md before any run): take the median /20 of the 6 runs per condition
(both tasks pooled). Delete A minus B unless med(A) >= med(B) + 2; delete B minus C unless
med(B) >= med(C) + 2.

  score.py --check     print one row per run, the medians, and the decision; exit 0
"""
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import grade as G  # noqa: E402
import run as R  # noqa: E402

MARGIN = 2.0


def decide(med):
    return {
        "A\\B (workflow text: CLAUDE.md Workflow, skills, qa-rules, templates, decisions)":
            "keep" if med["A"] >= med["B"] + MARGIN else "delete",
        "B\\C (domain text: CLAUDE.md Domain, OPERATIONS/PRD/EXPERIMENTS/ADRs as agent pointers)":
            "keep" if med["B"] >= med["C"] + MARGIN else "delete",
    }


def scorecard():
    runs, grades = G._load(R.RUNS, {}), G._load(G.GRADES, {})
    rows = []
    for run_id, spec in sorted(runs.items(), key=lambda kv: (kv[1]["task"], kv[1]["cond"], kv[1]["rep"])):
        if run_id not in grades:
            continue
        t, parts = G.total(grades[run_id])
        rows.append({"run": run_id, "task": spec["task"], "cond": spec["cond"], "rep": spec["rep"], "total": t,
                     **parts, "cost": spec.get("cost_usd")})
    med = {c: statistics.median([r["total"] for r in rows if r["cond"] == c] or [0]) for c in ("A", "B", "C")}
    return rows, med


if __name__ == "__main__":
    rows, med = scorecard()
    print(f"{'run':9} {'task':8} c r  total   ac  stress reg proc judge  cost")
    for r in rows:
        print(f"{r['run']:9} {r['task']:8} {r['cond']} {r['rep']}  {r['total']:5}  {r['ac']:4} {r['stress']:6}"
              f" {r['reg']:3} {r['proc']:4} {r['judge']:5}  {r['cost']}")
    n = {c: sum(r["cond"] == c for r in rows) for c in med}
    print("medians:", {c: (med[c], f"n={n[c]}") for c in med})
    for k, v in decide(med).items():
        print(f"{v.upper():6} {k}")
    if "--check" in sys.argv and sum(n.values()) != 2 * 3 * R.REPLICATES:
        print(f"incomplete: {sum(n.values())} of {2 * 3 * R.REPLICATES} runs graded")
        sys.exit(1)
