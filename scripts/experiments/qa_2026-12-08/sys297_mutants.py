"""QA SYS-297 (#610) mutants, 2026-12-08. Usage: python sys297_mutants.py <scratch git-archive tree>"""
import os
import subprocess
import sys

TREE = sys.argv[1]
PY = os.path.join(os.path.dirname(__file__), "..", "..", "..", "venv", "Scripts", "python.exe")
S = "scripts/experiments/ticker_e4_search.py"
T = "tests/unit/test_sys297_acceptance.py"
AC1, AC2, AC3 = (T + "::test_ac1_recurring_series_detector",
                 T + "::test_ac2_out_of_family_judge_validation_fail_closed_and_eval_logging",
                 T + "::test_ac3_select_winner_scoring_freeze_and_overwrite_refusal")

MUTANTS = [
    ("S1 corporate exemption dropped", "and not bool(_EXEMPT_RE.search(text))", "", AC1),
    ("S2 buyback emas not recurring", r'r"|buyback\s+(?:emas|perak|logam\s+mulia)"', 'r"|zzzz"', AC1),
    ("S3 forbidden families not checked", "if not m or any(fam in m.lower() for fam in FORBIDDEN_FAMILIES):",
     "if not m:", AC2),
    ("S4 error fails open", 'return JudgeDecision(FAIL_CLOSED_RULE, f"fail_closed:{type(exc).__name__}", True)',
     'return JudgeDecision("same_story", "x", False)', AC2),
    ("S5 cut_at ignored", "if comp.cut_at is not None:", "if False:", AC2),
    ("S6 spend logged outside eval:", 'self.api_name = f"eval:{self.model}"', 'self.api_name = f"timeline:{self.model}"', AC2),
    ("S7 temperature 0.2", "temperature=0,\n                    max_tokens", "temperature=0.2,\n                    max_tokens", AC2),
    ("S8 Arm B no recurring skip", "if is_recurring_series(a.headline) or is_recurring_series(b.headline):\n            skipped_recurring",
     "if False:\n            skipped_recurring", AC3),
    ("S9 recall bar dropped", 'r["wilson_lb"] >= LB_BAR and r["recall"] >= RECALL_BAR', 'r["wilson_lb"] >= LB_BAR', AC3),
    ("S10 overwrite allowed", "if out is None and target.exists():", "if False:", AC3),
    ("S11 recall n_eff unweighted", "n_eff = (est_all ** 2) / sum_w2 if sum_w2 else 0.0",
     "n_eff = est_all", AC3),
    ("S12 freeze omits fail-closed rule", '"fail_closed_rule": FAIL_CLOSED_RULE,', '', AC3),
]


def run(test):
    r = subprocess.run([PY, "-m", "pytest", test, "-q", "-p", "no:cacheprovider", "-x"],
                       cwd=TREE, capture_output=True, text=True)
    return r.returncode, (r.stdout.strip().splitlines() or [""])[-1]


rc, line = run(T)
print(f"control: rc={rc} {line}")
killed = 0
path = os.path.join(TREE, S)
for name, old, new, test in MUTANTS:
    src = open(path, encoding="utf-8").read()
    if src.count(old) != 1:
        print(f"{name}: SKIP (pattern found {src.count(old)} times)")
        continue
    open(path, "w", encoding="utf-8").write(src.replace(old, new))
    try:
        rc, line = run(test)
    finally:
        open(path, "w", encoding="utf-8").write(src)
    killed += rc != 0
    print(f"{name}: {'KILLED' if rc else 'SURVIVED'} ({line})")
print(f"{killed}/{len(MUTANTS)} killed")
