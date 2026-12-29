"""QA round 3 of SYS-389: mutants of the #795 replay give-back, run in a git-archive copy (newsaggregator_test only).
Usage: python qa_sys389_r3_mutants.py <copy dir>"""
import os
import subprocess
import sys

COPY = os.path.abspath(sys.argv[1])
assert os.path.basename(COPY) == "qa-sys389-r3-mut"
TARGET = os.path.join(COPY, "scripts", "merge_entities.py")
T = "tests/integration/"
FIRST = [T + "test_sys389_r3_regression.py"]
REST = [T + "test_%s.py" % n for n in (
    "sys389_r2_regression", "sys389_acceptance", "sys115_acceptance", "sys117_acceptance", "sys222_acceptance",
    "sys225_acceptance", "sys233_acceptance", "sys321_integration")]

GIVE = "                _set_tickers(session, {m.survivor_id: ticker}, only_free=True)\n"
IF = "if ticker and m.survivor_id not in reset:"
BLOCK = "            ticker = tickers.get(m.survivor_id)\n            " + IF + "\n" + GIVE
CALL = "            _merge(session, m.batch_id, m.survivor_id, Row("
MUTANTS = {
    "M1 no give-back (pre-fix)": [(IF, "if False:")],
    "M2 reset ignored": [(IF, "if ticker:")],
    "M3 reset always empty": [("reset = set(between())", "between(); reset = set()")],
    "M4 undo_batch reports no resets": [("        return original\n", "        return {}\n")],
    "M5 reset test inverted": [(IF, "if ticker and m.survivor_id in reset:")],
    "M6 give-back once, after all replays": [(BLOCK, ""), (
        "    for entity_id in {i for m in unwound for i in",
        "    _set_tickers(session, {m.survivor_id: tickers.get(m.survivor_id) for m in unwound\n"
        "                           if m.survivor_id not in reset and tickers.get(m.survivor_id)}, only_free=True)\n"
        "    for entity_id in {i for m in unwound for i in")],
    "M7 give-back before the replay": [(BLOCK, ""), (CALL, BLOCK + CALL)],
    "M8 give-back not only_free": [(GIVE, "                _set_tickers(session, {m.survivor_id: ticker})\n")],
    "M9 give-back logs a removal row": [(GIVE, "                _set_ticker(session, m.batch_id, m.survivor_id, "
                                                "ticker)\n")],
    "M10 give the merged entity's ticker": [("ticker = tickers.get(m.survivor_id)\n", "ticker = e[\"ticker\"]\n")],
    "M11 give back an empty ticker too": [(IF, "if m.survivor_id not in reset:")],
}


def run(tests):
    r = subprocess.run([sys.executable, "-m", "pytest", *tests, "-q", "-x", "-p", "no:cacheprovider"], cwd=COPY,
                       capture_output=True, text=True)
    return r.returncode, (r.stdout.strip().splitlines() or [r.stderr])[-1]


original = open(TARGET, encoding="utf-8").read()
code, tail = run(FIRST + REST)
print("control", code, tail, flush=True)
assert code == 0
killed = 0
try:
    for name, edits in MUTANTS.items():
        mutated = original
        for old, new in edits:
            assert mutated.count(old) == 1, (name, old, mutated.count(old))
            mutated = mutated.replace(old, new)
        compile(mutated, TARGET, "exec")
        open(TARGET, "w", encoding="utf-8").write(mutated)
        code, tail = run(FIRST)
        where = "r3"
        if code == 0:
            code, tail = run(REST)
            where = "rest"
        killed += code == 1
        print("%-40s %s [%s]  %s" % (name, {0: "SURVIVED", 1: "killed"}.get(code, "ERROR %d" % code), where, tail),
              flush=True)
finally:
    open(TARGET, "w", encoding="utf-8").write(original)
print("killed %d / %d" % (killed, len(MUTANTS)))
