"""QA 2026-11-24, SYS-225 round 1 (AC4 changed by the owner: `--undo-merged IDS --batch B`): one mutant per fixed
behaviour, applied in a scratch copy of HEAD (never the live tree).

    venv\Scripts\python.exe scripts/experiments/qa_20261124/qa_sys225_r1_mutants.py <scratch tree>

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qa_mutants_base", os.path.join(HERE, "..", "qa_20261121", "qa_mutants.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

ME = "scripts/merge_entities.py"
I225 = "tests/integration/test_sys225_acceptance.py"
UNDO_MERGED = I225 + "::test_ac4_undo_merged_takes_entity_ids_prints_what_it_undid_and_a_second_run_undoes_nothing"
ONE_MERGE = I225 + "::test_ac4_one_merge_is_undone_exactly_and_the_groups_other_merge_stays"

base.MUTANTS = {"SYS-225": [
    ("AC4 already-undone merges selected again", ME,
     '"AND undone_at IS NULL AND (merged_entity->>\'entity_id\')::bigint = ANY(:e) ORDER BY merge_id"',
     '"AND (merged_entity->>\'entity_id\')::bigint = ANY(:e) ORDER BY merge_id"', [UNDO_MERGED]),
    ("AC4 dry run writes", ME, "    if dry_run or not merges:\n        return 0\n",
     "    if not merges:\n        return 0\n", [UNDO_MERGED]),
    ("AC4 second run not reported", ME,
     '        print("nothing to undo for %s: no open merge in batch %s" % (missing, batch_id))\n',
     "        pass\n", [UNDO_MERGED]),
    ("AC4 undone merge not printed", ME,
     '"would undo" if dry_run else "undo", m.merge_id, m.name, m.entity_id,',
     '"would undo" if dry_run else "undo", m.merge_id, "?", m.entity_id,', [UNDO_MERGED]),
    ("AC4 group's other merges not merged again", ME,
     "            if m.merge_id not in targets:\n", "            if False:\n", [ONE_MERGE]),
    ("AC4 survivor not recounted", ME, "        _recount(session, survivor_id)\n    session.commit()\n",
     "    session.commit()\n", [ONE_MERGE]),
    # the 11-23 AC3 mutant, re-anchored: the restore moved from undo_batch into _undo_merge (2555c3d)
    ("AC3 undo does not restore the merged entity", ME,
     '    session.execute(text("INSERT INTO entities SELECT * FROM jsonb_populate_record(NULL::entities, "\n'
     '                         "CAST(:j AS jsonb))"), {"j": _jsonb(merged)})\n', "",
     ["tests/integration/test_sys225_acceptance.py::test_ac3_merged_names_become_aliases_and_undo_restores_the_snapshot"]),
]}

if __name__ == "__main__":
    results = base.run(sys.argv[1], ["SYS-225"])
    print("killed %d of %d" % (sum(r[2] == "KILLED" for r in results), len(results)))
