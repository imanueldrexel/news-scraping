"""QA 2026-11-24, SYS-225 round 1 (independent session): one mutant per fixed behaviour, applied in a scratch copy
of HEAD (never the live tree). AC1-AC3 reuse qa_20261123's list; AC4 (`--undo-merged` over `undo_merges`) is new.

    venv\Scripts\python.exe scripts/experiments/qa_20261124/qa_sys225_r1_mutants.py <scratch tree>

Reuses qa_20261121/qa_mutants.run() (exact-string replace, STALE when not found once, restore after)."""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "..", rel, "qa_mutants.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


base = _load("qa_mutants_base", "qa_20261121")
prior = _load("qa_mutants_1123", "qa_20261123")

ME = "scripts/merge_entities.py"
I225 = ["tests/integration/test_sys225_acceptance.py"]

AC4 = [
    ("AC4 undo only the target, not the survivor's tail", ME,
     "tail = [m for m in group if m.merge_id >= hit[0]]", "tail = [m for m in group if m.merge_id in targets]", I225),
    ("AC4 untargeted tail merges not merged again", ME,
     "            if m.merge_id not in targets:\n", "            if False:\n", I225),
    ("AC4 undone deleted mentions not restored", ME,
     '"NULL::entity_mentions, CAST(:j AS jsonb))"), {"j": _jsonb(m.deleted_mentions)})',
     '"NULL::entity_mentions, CAST(:j AS jsonb))"), {"j": _jsonb([])})', I225),
    ("AC4 undo leaves the merged name's alias at the survivor", ME,
     '"DELETE FROM entity_aliases WHERE alias_id = ANY(CAST(:ids AS bigint[]))"',
     '"SELECT CAST(:ids AS bigint[])"', I225),
    ("AC4 dry run writes", ME, "    if dry_run or not merges:\n", "    if not merges:\n", I225),
    ("AC4 per-merge lines not printed", ME,
     '        print("%s merge %d: %s (%d) out of survivor %d, %d mention(s) back" % (\n'
     '            "would undo" if dry_run else "undo", m.merge_id, m.name, m.entity_id, m.survivor_id, m.moved))\n',
     "        pass\n", I225),
    ("AC4 second run re-selects undone merges", ME,
     '"AND undone_at IS NULL AND (merged_entity->>\'entity_id\')::bigint = ANY(:e) ORDER BY merge_id"',
     '"AND (merged_entity->>\'entity_id\')::bigint = ANY(:e) ORDER BY merge_id"', I225),
    ("AC4 second run says nothing", ME,
     '        print("nothing to undo for %s: no open merge in batch %s" % (missing, batch_id))\n',
     "        pass\n", I225),
    ("AC4 final recount dropped (N3, expected to survive)", ME,
     "        _recount(session, survivor_id)\n    session.commit()\n", "    session.commit()\n", I225),
]

MR = "newscrawler/core/entity_merge_rules.py"
REFRESHED = [
    # qa_20261123's restore mutant went STALE: the undo moved into _undo_merge (2555c3d)
    ("AC3 undo does not restore the merged entity (re-anchored)", ME,
     '    session.execute(text("INSERT INTO entities SELECT * FROM jsonb_populate_record(NULL::entities, "\n'
     '                         "CAST(:j AS jsonb))"), {"j": _jsonb(merged)})\n', "", I225),
]
both = ("AC2 both single-word guards removed", MR, None, None, ["tests/unit/test_sys225_acceptance.py"])

base.MUTANTS = {"SYS-225": [m for m in prior.MUTANTS["SYS-225"] if "does not restore the merged entity" not in m[0]]
                + REFRESHED + AC4}


def _both_guards(tree):
    """N2's two guards together, as one mutant (each alone survives: defence in depth)."""
    path = os.path.join(tree, MR)
    with open(path, encoding="utf-8", newline="") as f:
        original = f.read()
    nl = "\r\n" if "\r\n" in original else "\n"
    a = 'rows = [e for e in entities if not (e.entity_type == "PERSON" and len(e.normalized_name.split()) < 2)]'
    b = "        keys = {k for k in keys if len(k.split()) > 1}" + nl
    assert original.count(a) == 1 and original.count(b) == 1, "STALE"
    import subprocess
    try:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(original.replace(a, "rows = list(entities)").replace(b, "        pass" + nl))
        p = subprocess.run([base.PY, "-m", "pytest", both[4][0], "-q", "-p", "no:cacheprovider"], cwd=tree,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"), capture_output=True, text=True)
        status = "KILLED" if p.returncode else "SURVIVED"
        print("%-8s %-46s %-9s %s" % ("SYS-225", both[0], status, p.stdout.strip().splitlines()[-1]), flush=True)
        return status
    finally:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(original)

if __name__ == "__main__":
    results = base.run(sys.argv[1], ["SYS-225"])
    killed = sum(r[2] == "KILLED" for r in results) + (_both_guards(sys.argv[1]) == "KILLED")
    print("killed %d of %d" % (killed, len(results) + 1))
