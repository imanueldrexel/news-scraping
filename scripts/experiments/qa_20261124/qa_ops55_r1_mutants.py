"""QA 2026-11-24, OPS-55 round 1: one mutant per fixed behaviour of the calibration gate, applied in a scratch copy
of HEAD (never the live tree); runs only tests/unit/test_ops55_acceptance.py.

    venv\Scripts\python.exe scripts/experiments/qa_20261124/qa_ops55_r1_mutants.py <scratch tree>

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qa_mutants_base", os.path.join(HERE, "..", "qa_20261121", "qa_mutants.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

JP = "newscrawler/core/judge_panel.py"
T = ["tests/unit/test_ops55_acceptance.py"]

base.MUTANTS = {"OPS-55": [
    ("kappa floor dropped", JP,
     "            and calibration.kappa is not None and calibration.kappa >= MIN_KAPPA\n", "", T),
    ("kappa None passes the floor", JP, "and calibration.kappa is not None and calibration.kappa >= MIN_KAPPA",
     "and (calibration.kappa is None or calibration.kappa >= MIN_KAPPA)", T),
    ("recall floor dropped", JP, " and calibration.recall >= MIN_FAILING_RECALL)", ")", T),
    ("failing-anchor count floor dropped", JP, "calibration.failing_n >= MIN_FAILING_ANCHORS and ", "", T),
    ("recall counts every failing-label verdict, not only on failing anchors", JP,
     "sum(p == task.failing for p in failing))", "sum(p == task.failing for p, _ in pairs))", T),
    ("result line without agreement/kappa/recall", JP,
     "{'PASS' if passed else 'FAIL'}; panel {calibration_text(task, calibration)}{tag}",
     "{'PASS' if passed else 'FAIL'}{tag}", T),
    ("uncalibrated line without the recall", JP, ", recall {calibration.recall:.3f}\")", "\")", T),
]}

if __name__ == "__main__":
    results = base.run(sys.argv[1], ["OPS-55"])
    print("killed %d of %d" % (sum(r[2] == "KILLED" for r in results), len(results)))
