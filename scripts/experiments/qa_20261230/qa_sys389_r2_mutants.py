"""QA round 2 of SYS-389: mutants of the #794 ticker paths, run in a git-archive copy (newsaggregator_test only).
Usage: python qa_sys389_r2_mutants.py <copy dir> [mutant ids, e.g. M10 M13]"""
import os
import subprocess
import sys

COPY = os.path.abspath(sys.argv[1])
assert os.path.basename(COPY) == "qa-sys389-r2-mut"
TARGET = os.path.join(COPY, "scripts", "merge_entities.py")
T = "tests/integration/"
FIRST = [T + "test_sys389_r2_regression.py"]
REST = [T + "test_%s.py" % n for n in (
    "sys389_acceptance", "sys115_acceptance", "sys117_acceptance", "sys222_acceptance", "sys225_acceptance",
    "sys233_acceptance", "sys321_integration")]
CLEAR = '''"UPDATE entities SET ticker = NULL WHERE entity_id = :s AND ticker = :t AND "
        "CAST(:before AS text) IS DISTINCT FROM :t"'''
MUTANTS = {
    "M1 no ticker clear": (CLEAR, '''"SELECT :s, :t, :before"'''),
    "M2 clear ignores survivor_before": ('"CAST(:before AS text) IS DISTINCT FROM :t"',
                                         '"(CAST(:before AS text) IS NULL OR TRUE OR :t = \'\')"'),
    "M3 clear ignores which ticker": ("AND ticker = :t AND \"", "AND (ticker = :t OR TRUE) AND \""),
    "M4 before condition inverted": ("CAST(:before AS text) IS DISTINCT FROM :t",
                                     "CAST(:before AS text) IS NOT DISTINCT FROM :t"),
    "M5 clear on merged id": ('{"s": m.survivor_id, "t": merged["ticker"]',
                              '{"s": merged["entity_id"], "t": merged["ticker"]'),
    "M6 #794 write-back restored": ('"UPDATE entities e SET first_seen_at',
                                    '"UPDATE entities e SET ticker = r.ticker, first_seen_at'),
    "M7 no IntegrityError handling": ("        _take_back(session, targets, between)\n    except IntegrityError",
                                      "        _take_back(session, targets, between)\n    except ZeroDivisionError"),
    "M8 constraint test inverted": ('if "entities_ticker_uq" not in', 'if "entities_ticker_uq" in'),
    "M9 every IntegrityError refuses": ('if "entities_ticker_uq" not in str(e.orig):', "if False:"),
    "M10 refusal swallowed": ('        raise UndoBlocked("a ticker to give back is held by another entity: %s"\n'
                              '                          % e.orig.diag.message_detail) from e', '        return None'),
    "M11 set_tickers not only_free": ("_set_tickers(session, tickers, only_free=True)", "_set_tickers(session, tickers)"),
    "M12 survivors' current ticker not kept": ("    tickers.update({r.entity_id: r.ticker", "    dict({r.entity_id: r.ticker"),
    "M13 undo_batch no rollback": ('        session.rollback()\n        logger.error("refused: %s; nothing was changed", e)\n        return 2\n    session.commit()',
                                   '        logger.error("refused: %s; nothing was changed", e)\n        return 2\n    session.commit()'),
    "M14 undo_batch refusal exits 0": ('logger.error("refused: %s; nothing was changed", e)\n        return 2\n    session.commit()',
                                       'logger.error("refused: %s; nothing was changed", e)\n        return 0\n    session.commit()'),
    "M15 undo_merged refusal exits 0": ('return 2\n    print("undid %d merge(s)', 'return 0\n    print("undid %d merge(s)'),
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
    for name, (old, new) in MUTANTS.items():
        if sys.argv[2:] and name.split()[0] not in sys.argv[2:]:
            continue
        assert original.count(old) == 1, (name, original.count(old))
        open(TARGET, "w", encoding="utf-8").write(original.replace(old, new))
        code, tail = run(FIRST)
        if code == 0:
            code, tail = run(REST)
        killed += code == 1
        print("%-42s %s  %s" % (name, {0: "SURVIVED", 1: "killed"}.get(code, "ERROR %d" % code), tail), flush=True)
finally:
    open(TARGET, "w", encoding="utf-8").write(original)
print("killed %d / %d" % (killed, len(sys.argv[2:]) or len(MUTANTS)))
