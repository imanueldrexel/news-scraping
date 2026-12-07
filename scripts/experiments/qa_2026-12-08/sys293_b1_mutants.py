"""QA of SYS-293 round 2: undo each half of the B1 (#611) fix in a scratch clone and
confirm the b1 integration tests go red. Usage: ... sys293_b1_mutants.py <scratch clone at HEAD>"""
import subprocess
import sys
from pathlib import Path

PY = Path(__file__).resolve().parents[3] / "venv/Scripts/python.exe"
S = Path(sys.argv[1])
T = [str(PY), "-m", "pytest", "tests/integration/test_sys293_acceptance.py", "-q", "-p", "no:cacheprovider", "-k", "b1"]
DS = "newscrawler/infrastructure/datasource/dataflow/write/sqlalchemy/sql_alchemy_chunk_data_source.py"
MUTANTS = [
    ("B1-M1 enqueue_chunks inserts without the to_regclass check", DS,
     "    if queue_table_missing(session):\n        if not _warned_queue_missing:", "    if False:\n        if not _warned_queue_missing:"),
    ("B1-M2 reconcile reads the queue without the check", "newscrawler/tools/index_reconciler.py",
     "            if queue_table_missing(session):\n                return ReconcileResult(error=QUEUE_MISSING)",
     "            pass"),
]
r = subprocess.run(T, cwd=S, capture_output=True, text=True)
print("control exit", r.returncode, r.stdout.strip().splitlines()[-1])
for name, rel, old, new in MUTANTS:
    p = S / rel
    src = p.read_text(encoding="utf-8")
    assert src.count(old) == 1, name
    p.write_text(src.replace(old, new), encoding="utf-8")
    try:
        r = subprocess.run(T, cwd=S, capture_output=True, text=True)
    finally:
        p.write_text(src, encoding="utf-8")
    fails = [l for l in r.stdout.splitlines() if l.startswith("FAILED")]
    print(f"{name}: exit {r.returncode} {'KILLED' if r.returncode else 'SURVIVED'}; {fails}; {r.stdout.strip().splitlines()[-1]}")
