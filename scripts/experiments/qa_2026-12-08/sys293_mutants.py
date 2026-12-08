"""QA SYS-293 (#606) mutants, 2026-12-08. Usage: python sys293_mutants.py <scratch git-archive tree>

Each mutant edits one file in the scratch tree, runs the AC's unit test there, and restores it.
"""
import os
import subprocess
import sys

TREE = sys.argv[1]
PY = os.path.join(os.path.dirname(__file__), "..", "..", "..", "venv", "Scripts", "python.exe")
REC = "newscrawler/tools/index_reconciler.py"
SCRIPT = "scripts/reconcile_index.py"
DS = "newscrawler/infrastructure/datasource/dataflow/write/sqlalchemy/sql_alchemy_chunk_data_source.py"
SVC = "newscrawler/domain/services/crawler_service_impl.py"
T = "tests/unit/test_sys293_acceptance.py"

MUTANTS = [
    ("M1 always upsert (no set_payload)", REC,
     "to_upsert = [(q, r) for q, r in items if int(r.chunk_id) not in existing]",
     "to_upsert = list(items); existing = {}", T + "::test_ac2_reconciler_upsert_set_payload_delete_and_no_chunk_status_change"),
    ("M2 terminal never deleted", REC,
     "return row.articles_id is None and (", "return False and (", T + "::test_ac2_reconciler_upsert_set_payload_delete_and_no_chunk_status_change"),
    ("M3 outage raises", REC,
     "except (ChunkSearchUnavailable, EncoderMismatchError) as exc:", "except ZeroDivisionError as exc:",
     T + "::test_ac2_reconciler_leaves_queue_intact_on_outage_and_encoder_mismatch"),
    ("M4 ack ignores enqueued_at in SQL", REC,
     "WHERE chunk_id = :chunk_id AND enqueued_at = :enqueued_at", "WHERE chunk_id = :chunk_id",
     T + "::test_ac2_reconciler_upsert_set_payload_delete_and_no_chunk_status_change"),
    ("M5 script without RunLock", SCRIPT,
     'with RunLock(purpose="reconcile_index"):', "if True:", T + "::test_ac3_reconcile_index_script_refuses_when_lock_held_and_drains_when_unheld"),
    ("M6 script exit 1 on held lock", SCRIPT, "        return 2\n", "        return 1\n",
     T + "::test_ac3_reconcile_index_script_refuses_when_lock_held_and_drains_when_unheld"),
    ("M7 save_chunks never enqueues", DS,
     "                enqueue_chunks(session, [(int(r[0]), int(r[1])) for r in rows])\n                saved_ids",
     "                saved_ids", T + "::test_ac4_dual_write_chunk_save_terminal_delete_and_qdrant_failure_note"),
    ("M8 delete never enqueues", DS,
     "                enqueue_chunks(session, [(int(r[0]), int(r[1])) for r in rows])\n                count",
     "                count", T + "::test_ac4_dual_write_chunk_save_terminal_delete_and_qdrant_failure_note"),
    ("M9 reconcile note dropped", SVC,
     "getattr(self, \"_reconcile_notes\", []).append(rnote)", "pass",
     T + "::test_ac4_dual_write_chunk_save_terminal_delete_and_qdrant_failure_note"),
    ("M10 batch_size ignored by script", SCRIPT,
     "res = reconciler.reconcile(batch_size=args.batch_size)", "res = reconciler.reconcile()",
     T + "::test_ac3_reconcile_index_script_refuses_when_lock_held_and_drains_when_unheld"),
]


def run(test):
    r = subprocess.run([PY, "-m", "pytest", test, "-q", "-p", "no:cacheprovider", "-x"],
                       cwd=TREE, capture_output=True, text=True)
    return r.returncode, (r.stdout.strip().splitlines() or [""])[-1]


rc, line = run(T)
print(f"control: rc={rc} {line}")
chk = subprocess.run([PY, "-c", "import newscrawler.tools.index_reconciler as m; print(m.__file__)"],
                     cwd=TREE, capture_output=True, text=True).stdout.strip()
print(f"imports from: {chk}")
killed = 0
for name, rel, old, new, test in MUTANTS:
    path = os.path.join(TREE, rel)
    src = open(path, encoding="utf-8").read()
    if src.count(old) != 1:
        print(f"{name}: SKIP (pattern found {src.count(old)} times)")
        continue
    open(path, "w", encoding="utf-8").write(src.replace(old, new))
    try:
        rc, line = run(test)
    finally:
        open(path, "w", encoding="utf-8").write(src)
    red = rc != 0
    killed += red
    print(f"{name}: {'KILLED' if red else 'SURVIVED'} ({line})")
print(f"{killed}/{len(MUTANTS)} killed")
