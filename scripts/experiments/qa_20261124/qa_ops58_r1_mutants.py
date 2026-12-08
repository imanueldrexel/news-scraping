"""QA 2026-11-24, OPS-58 round 1: one mutant per fixed behaviour of the constructed wrong-merge anchors and their
report, applied in a scratch copy of HEAD (never the live tree); runs only tests/unit/test_ops58_acceptance.py.

    git archive HEAD | tar -x -C <scratch tree>
    venv\Scripts\python.exe scripts/experiments/qa_20261124/qa_ops58_r1_mutants.py <scratch tree>

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qa_mutants_base", os.path.join(HERE, "..", "qa_20261121", "qa_mutants.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

MA = "newscrawler/core/merge_anchors.py"
JP = "newscrawler/core/judge_panel.py"
T = ["tests/unit/test_ops58_acceptance.py"]

base.MUTANTS = {"OPS-58": [
    ("shared ticker not excluded", MA, "(a.ticker and a.ticker == b.ticker) or ", "", T),
    ("shared QID not excluded", MA, " or (qa and qa == qb)", "", T),
    ("ticker rule needs only one side keyed", MA, "if a.ticker and b.ticker:", "if a.ticker or b.ticker:", T),
    ("qid rule needs only one side keyed", MA, "if qa and qb:", "if qa or qb:", T),
    ("person: containment not checked", MA, "return na not in nb and nb not in na", "return True", T),
    ("person: shared first token allowed", MA,
     "if wa[0].startswith(wb[0]) or wb[0].startswith(wa[0]):", "if False:", T),
    ("person: single-word names allowed", MA, " or len(wa) < 2 or len(wb) < 2", "", T),
    ("person: any entity type", MA, "if a.entity_type != \"PERSON\" or", "if False or", T),
    ("mention floor dropped", MA, "e.mentions >= min_mentions and ", "", T),
    ("cap dropped", MA, "min(cap, len(pairs))", "len(pairs)", T),
    ("unseeded draw", MA, "rng = random.Random(seed)", "rng = random.Random()", T),
    ("buckets ignore entity type", MA, "buckets[(e.entity_type, w)]", "buckets[w]", T),
    ("labeller delegate, not constructed", MA, '"wrong", "constructed", rule)', '"wrong", "delegate", rule)', T),
    ("anchor carries no rule", MA, '"wrong", "constructed", rule)', '"wrong", "constructed")', T),
    ("report: no per-source recall lines", JP,
     "        out(f\"  {name} {task.failing} found", "        pass  # out(f\"  {name} {task.failing} found", T),
    ("report: always says calibrated", JP, "{'calibrated' if ok else 'uncalibrated (' + GATE_TEXT + ')'}{tag}\")\n    owner",
     "{'calibrated'}{tag}\")\n    owner", T),
    ("report: groups by labeller only", JP, 'f"{a.labeller} {a.rule}".strip()', "a.labeller", T),
]}

if __name__ == "__main__":
    results = base.run(sys.argv[1], ["OPS-58"])
    print("killed %d of %d" % (sum(r[2] == "KILLED" for r in results), len(results)))
