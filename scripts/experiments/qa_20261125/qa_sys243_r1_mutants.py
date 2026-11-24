"""QA 2026-11-25, SYS-243 round 1: one mutant per fixed behaviour of the R0 draw (AC1), applied in a scratch copy of
HEAD (never the live tree); runs only tests/unit/test_sys243_acceptance.py.

    git archive HEAD | tar -x -C <scratch tree>
    venv\Scripts\python.exe scripts/experiments/qa_20261125/qa_sys243_r1_mutants.py <scratch tree>

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qa_mutants_base", os.path.join(HERE, "..", "qa_20261121", "qa_mutants.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

R0 = "scripts/experiments/timeline_r0_draws.py"
T = ["tests/unit/test_sys243_acceptance.py"]

base.MUTANTS = {"SYS-243": [
    ("pool order follows the input", R0, "pool = sorted(e for e in entities if", "pool = list(e for e in entities if", T),
    ("unseeded draw", R0, "rng = random.Random(seed)", "rng = random.Random()", T),
    ("top floor 999", R0, '(("top", 1000), ("mid", 242), ("tail", 20))', '(("top", 999), ("mid", 242), ("tail", 20))', T),
    ("mid floor 241", R0, '(("top", 1000), ("mid", 242), ("tail", 20))', '(("top", 1000), ("mid", 241), ("tail", 20))', T),
    ("tail floor 19", R0, '(("top", 1000), ("mid", 242), ("tail", 20))', '(("top", 1000), ("mid", 242), ("tail", 19))', T),
    ("exclusion ignored", R0, " and e[0] not in excluded)\n        if len(pool)", ")\n        if len(pool)", T),
    ("bursts from the lowest peaks", R0, "sorted(peaks)[:BURSTS]", "sorted(peaks)[-BURSTS:]", T),
    ("window starts on the peak day", R0, "datetime.combine(peak - timedelta(days=1), time(), WIB)",
     "datetime.combine(peak, time(), WIB)", T),
    ("window 48 h", R0, "start + timedelta(hours=72)", "start + timedelta(hours=48)", T),
    ("window in UTC", R0, "datetime.combine(peak - timedelta(days=1), time(), WIB)",
     "datetime.combine(peak - timedelta(days=1), time(), timezone.utc)", T),
    ("peak tie goes to the latest day", R0, "(days[d], -d.toordinal())", "(days[d], d.toordinal())", T),
    ("exclusion file keeps comments", R0, ' and not line.lstrip().startswith("#")', "", T),
]}

if __name__ == "__main__":
    results = base.run(sys.argv[1], ["SYS-243"])
    print("killed %d of %d" % (sum(r[2] == "KILLED" for r in results), len(results)))
