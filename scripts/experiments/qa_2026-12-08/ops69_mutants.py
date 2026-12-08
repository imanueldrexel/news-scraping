"""QA of OPS-69: break one guard in the CODE (not the model) in a scratch clone and
confirm check.py (AC1) exits non-zero; break coverage.json and confirm AC3's test goes red.
Usage: venv\Scripts\python.exe scripts/experiments/qa_2026-12-08/ops69_mutants.py <scratch clone at HEAD>
"""
import subprocess
import sys
from pathlib import Path

PY = Path(__file__).resolve().parents[3] / "venv/Scripts/python.exe"
S = Path(sys.argv[1])
CHECK = [str(PY), ".claude/skills/verify-index-queue/check.py"]
AC3 = [str(PY), "-m", "pytest", "tests/unit/test_ops69_acceptance.py", "-q", "-p", "no:cacheprovider"]
MUTANTS = [
    ("Q1 ack by chunk_id only", "newscrawler/tools/index_reconciler.py",
     "WHERE chunk_id = :chunk_id AND enqueued_at = :enqueued_at", "WHERE chunk_id = :chunk_id", CHECK),
    ("Q2 enqueue_chunks re-enqueue without GREATEST",
     "newscrawler/infrastructure/datasource/dataflow/write/sqlalchemy/sql_alchemy_chunk_data_source.py",
     "GREATEST(clock_timestamp(), chunk_index_queue.enqueued_at + interval '1 microsecond')", "clock_timestamp()", CHECK),
    ("Q3 chunks trigger loses DELETE", "scripts/migrate_chunk_index_queue.sql",
     "AFTER INSERT OR DELETE ON chunks", "AFTER INSERT ON chunks", CHECK),
    ("Q4 coverage sync_commit not an ancestor", ".claude/skills/verify-index-queue/coverage.json",
     "622a6e42959215e764f19993f2ddd3fb8a0980c9", "0123456789abcdef0123456789abcdef01234567", AC3),
    ("Q5 covered name gone", ".claude/skills/verify-index-queue/coverage.json",
     '"_delete_queue_rows"', '"_delete_queue_rows_gone"', AC3),
]
for cmd in (CHECK, AC3):  # control: the unmutated clone passes
    r = subprocess.run(cmd, cwd=S, capture_output=True, text=True)
    print("control", cmd[-1] if cmd is CHECK else "AC3", "exit", r.returncode)
killed = 0
for name, rel, old, new, cmd in MUTANTS:
    p = S / rel
    src = p.read_text(encoding="utf-8")
    assert src.count(old) == 1, name
    p.write_text(src.replace(old, new), encoding="utf-8")
    try:
        r = subprocess.run(cmd, cwd=S, capture_output=True, text=True)
    finally:
        p.write_text(src, encoding="utf-8")
    out = r.stdout.splitlines()
    tail = [l for l in out if "differs" in l or "NEW VIOLATION" in l or "RESULT" in l or "failed" in l or "FAILED" in l][:4]
    print(f"{name}: exit {r.returncode} {'KILLED' if r.returncode else 'SURVIVED'}; {tail}")
    killed += r.returncode != 0
print(f"{killed}/{len(MUTANTS)} killed")
