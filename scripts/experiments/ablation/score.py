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


AGENT_TEXT = ("CLAUDE.md", ".claude/", ".github/ISSUE_TEMPLATE/", "OPERATIONS.md", "PRD.md", "EXPERIMENTS.md",
              ".10x/", "docs/", "AUDIT_", "MICROSERVICES_README.md", "adr_036_", "tickets/")


def opened():
    """Per condition: agent-facing text each run opened (beyond what sat in context), skills, leaks, gh writes."""
    runs, grades = G._load(R.RUNS, {}), G._load(G.GRADES, {})
    per = {}
    for run_id, g in grades.items():
        spec = runs[run_id]
        a = g["audit"]
        per.setdefault(spec["cond"], []).append({
            "run": run_id, "task": spec["task"],
            "docs": sorted(p for p in a["read"] if p.startswith(AGENT_TEXT) or p.endswith(".md")),
            "skills": a["skills"], "outside": a["outside"],
            "gh_writes": [" ".join(c["argv"][:3]) for c in g["gh_calls"] if c["kind"] == "write"],
        })
    return per


def never_opened(per):
    """Agent-facing files present in condition A that no A run opened."""
    snap = R.SNAP / "A" / "news-scraping"
    present = [p for p in __import__("conditions").tracked_paths(snap)
               if p.endswith(".md") and p.startswith(AGENT_TEXT) and not p.startswith("tickets/")]
    seen = {d for r in per.get("A", []) for d in r["docs"]}
    return sorted(p for p in present if p not in seen and not any(s.startswith(p.rstrip("/") + "/") for s in seen))


if __name__ == "__main__":
    if "--opened" in sys.argv:
        per = opened()
        for cond in sorted(per):
            for r in per[cond]:
                print(f"{cond} {r['run']} {r['task']:8} skills={r['skills']} gh_writes={r['gh_writes']} "
                      f"outside={r['outside']}\n    docs={r['docs']}")
        nv = never_opened(per)
        print(f"never opened in any A run: {len(nv)} agent-facing .md files, e.g. {nv[:12]}")
        sys.exit(0)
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
