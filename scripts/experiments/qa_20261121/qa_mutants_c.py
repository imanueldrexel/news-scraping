"""QA 2026-11-21 (third queue: SYS-123 round 1 after the owner's AC1/AC2 fold change): one mutant per fixed
behaviour, applied in a scratch copy of HEAD (never the live tree).

    venv\\Scripts\\python.exe scripts/experiments/qa_20261121/qa_mutants_c.py <scratch tree> [ticket ...]

Reuses qa_mutants.run() and qa_mutants_b's SYS-123 / SYS-142 mutants, plus the fold mutants below."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = _load("qa_mutants_a", "qa_mutants.py")
b = _load("qa_mutants_b", "qa_mutants_b.py")

U123, LP = b.U123, b.LP

MUTANTS = {
    "SYS-123": b.MUTANTS["SYS-123"] + [
        ("AC1 no fold (customer_of kept)", LP, 'FOLDED = {"customer_of": "supplier_of"}', "FOLDED = {}", [U123]),
        ("AC1 fold without the swap", LP,
         '"subject": link["object"], "object": link["subject"]}',
         '"subject": link["subject"], "object": link["object"]}', [U123]),
        ("AC1/AC2 customer_of still gated", LP, 'GATED = ("supplier_of", "lender_to")',
         'GATED = ("supplier_of", "customer_of", "lender_to")', [U123]),
        ("AC2 lender_to not gated", LP, 'GATED = ("supplier_of", "lender_to")', 'GATED = ("supplier_of",)', [U123]),
        ("AC1 fold in sample only, recall text unfolded", LP,
         "                     for l in map(_folded, record[\"links\"])) or \"(none)\"",
         "                     for l in record[\"links\"]) or \"(none)\"", [U123]),
    ],
    "SYS-142": b.MUTANTS["SYS-142"],
}

if __name__ == "__main__":
    base.MUTANTS = MUTANTS
    tree = sys.argv[1]
    results = base.run(tree, sys.argv[2:] or list(MUTANTS))
    print("killed %d / %d" % (sum(r[2] == "KILLED" for r in results), len(results)))
