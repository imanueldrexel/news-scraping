"""QA 2026-11-25, SYS-238 round 1: one mutant per fixed behaviour of the atoms (AC1) and the judge-gated merge tree
(AC2-AC5), applied in a scratch copy of HEAD (never the live tree); runs only tests/unit/test_sys238_acceptance.py.

    git archive HEAD | tar -x -C <scratch tree>
    venv\Scripts\python.exe scripts/experiments/qa_20261125/qa_sys238_r1_mutants.py <scratch tree>

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qa_mutants_base", os.path.join(HERE, "..", "qa_20261121", "qa_mutants.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

EA = "newscrawler/core/event_atoms.py"
EM = "newscrawler/core/event_moments.py"
T = ["tests/unit/test_sys238_acceptance.py"]

base.MUTANTS = {"SYS-238": [
    # AC1
    ("single linkage", EA, 'method="complete"', 'method="single"', T),
    ("average linkage", EA, 'method="complete"', 'method="average"', T),
    ("no article veto", EA, "            if event_card.veto(cards[i], cards[j], target_id):",
     "            if False:", T),
    ("vetoed pair inside the cut", EA, "_VETOED = 4.0", "_VETOED = 0.1", T),
    # AC2
    ("unsure builds a parent", EM, '            if verdict == "same":', '            if verdict in ("same", "unsure"):', T),
    ("proposals farthest first", EM, "sorted(proposals, key=lambda k: (proposals[k], k))",
     "sorted(proposals, key=lambda k: (-proposals[k], k))", T),
    ("merged branch merged again in the round", EM, "            if i in merged or j in merged:\n                continue",
     "            if False:\n                continue", T),
    ("cannot-link on first atoms only", EM, "                cannot |= {frozenset((a.atom_id, b.atom_id)) for a in x for b in y}",
     "                cannot |= {frozenset((a.atom_id, b.atom_id)) for a in x[:1] for b in y[:1]}", T),
    ("branch proposes its farthest", EM, "if best is None or d < best[0]:", "if best is None or d > best[0]:", T),
    # AC3
    ("judge sees first atoms, not branch cards", EM,
     "card_x, card_y = event_card.build_card(x), event_card.build_card(y)",
     "card_x, card_y = event_card.build_card(x[:1]), event_card.build_card(y[:1])", T),
    ("closure: a parent judged by its newest atom (B~C joins A)", EM,
     "card_x, card_y = event_card.build_card(x), event_card.build_card(y)",
     "card_x, card_y = event_card.build_card(x[-1:]), event_card.build_card(y[-1:])", T),
    # AC4
    ("budget spent counts as same", EM, '                    stopped = f"budget_spent: {e}"',
     '                    verdict, stopped = "same", None', T),
    ("judge error counts as different", EM,
     '                    stopped = f"judge_error: {type(e).__name__}: {e}"',
     '                    verdict, stopped = "different", None', T),
    ("proposals_left zeroed", EM, "judgments, cannot, len(ranked) - n, stopped)", "judgments, cannot, 0, stopped)", T),
    ("stop merges the rest", EM, "                    rest = [b for k, b in enumerate(branches) if k not in merged]",
     "                    rest = [tuple(a for k, b in enumerate(branches) if k not in merged for a in b)]", T),
    # AC5
    ("gap 90 h", EM, "GAP_HOURS = 72", "GAP_HOURS = 90", T),
    ("span 8 days", EM, "SPAN_DAYS = 7", "SPAN_DAYS = 8", T),
    ("gap measured start to start", EM, "gap = max(sy - ex, sx - ey)", "gap = max(sy - sx, sx - sy)", T),
    ("span not checked", EM, " and max(ex, ey) - min(sx, sy) <= timedelta(days=SPAN_DAYS)", "", T),
]}

if __name__ == "__main__":
    results = base.run(sys.argv[1], ["SYS-238"])
    print("killed %d of %d" % (sum(r[2] == "KILLED" for r in results), len(results)))
