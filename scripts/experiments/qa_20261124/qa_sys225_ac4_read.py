"""QA SYS-225 AC4: read-only check of the production state after --undo-merged (independent QA, 2026-11-24)."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))
from sqlalchemy import text
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

B = "batch-20261122131547-0cb2b4"
IDS = [428722, 33652, 4146]
with SQLAlchemyClient().get_session() as s:
    s.execute(text("SET TRANSACTION READ ONLY"))
    print("db:", s.execute(text("SELECT current_database()")).scalar())
    print("merges total / open / undone:", s.execute(text(
        "SELECT count(*), count(*) FILTER (WHERE undone_at IS NULL), count(*) FILTER (WHERE undone_at IS NOT NULL) "
        "FROM entity_merges WHERE batch_id = :b"), {"b": B}).fetchone())
    # per target: its merges, survivor, repointed mentions and where they are now
    for e in IDS:
        rows = s.execute(text(
            "SELECT merge_id, survivor_id, undone_at, merged_entity->>'name' AS name, merged_entity->>'normalized_name' AS nn, "
            "repointed_mentions, deleted_mentions, aliases_added FROM entity_merges WHERE batch_id = :b "
            "AND (merged_entity->>'entity_id')::bigint = :e ORDER BY merge_id"), {"b": B, "e": e}).fetchall()
        for r in rows:
            moved = list(r.repointed_mentions or [])
            on_e = s.execute(text("SELECT count(*) FROM entity_mentions WHERE mention_id = ANY(:i) AND entity_id = :e"),
                             {"i": moved, "e": e}).scalar()
            gone = len(moved) - s.execute(text("SELECT count(*) FROM entity_mentions WHERE mention_id = ANY(:i)"),
                                           {"i": moved}).scalar()
            delm = r.deleted_mentions or []
            del_back = s.execute(text("SELECT count(*) FROM entity_mentions WHERE mention_id = ANY(:i) AND entity_id = :e"),
                                 {"i": [d["mention_id"] for d in delm], "e": e}).scalar()
            print(f"target {e} {r.name!r}: merge {r.merge_id} survivor {r.survivor_id} undone_at {r.undone_at}; "
                  f"repointed {len(moved)}, on target now {on_e}, rows gone {gone}; deleted {len(delm)} back on target {del_back}")
            ent = s.execute(text("SELECT entity_id, name, normalized_name, entity_type, mention_count FROM entities WHERE entity_id = :e"),
                            {"e": e}).fetchone()
            print("   entity row:", ent, " actual mentions:", s.execute(text(
                "SELECT count(*) FROM entity_mentions WHERE entity_id = :e"), {"e": e}).scalar())
            al = s.execute(text("SELECT alias_id, normalized_alias, entity_id FROM entity_aliases WHERE normalized_alias = :n"),
                           {"n": r.nn}).fetchall()
            print("   aliases of its normalised name:", al)
            al2 = s.execute(text("SELECT count(*) FROM entity_aliases WHERE alias_id = ANY(:i)"), {"i": list(r.aliases_added or [])}).scalar()
            print("   its merge's aliases_added still present:", al2)
    # remaining open merges joining Prabowo Subianto and Listyo Sigit Prabowo
    p = s.execute(text("SELECT entity_id, name, mention_count FROM entities WHERE normalized_name IN "
                       "('prabowo subianto','listyo sigit prabowo') AND entity_type='PERSON'")).fetchall()
    print("prabowo/listyo entities:", p)
    j = s.execute(text(
        "SELECT merge_id, survivor_id, merged_entity->>'name' FROM entity_merges WHERE undone_at IS NULL AND ("
        "(survivor_id IN (SELECT entity_id FROM entities WHERE normalized_name='prabowo subianto') AND merged_entity->>'normalized_name' ~ 'listyo') OR "
        "(survivor_id IN (SELECT entity_id FROM entities WHERE normalized_name='listyo sigit prabowo') AND merged_entity->>'normalized_name' ~ 'subianto'))")).fetchall()
    print("open merges joining them:", j)
    # every merge that's undone: is it re-merged as an open row (merged entity absent)?
    und = s.execute(text("SELECT merge_id, survivor_id, (merged_entity->>'entity_id')::bigint AS e FROM entity_merges "
                         "WHERE batch_id = :b AND undone_at IS NOT NULL"), {"b": B}).fetchall()
    bad = []
    for u in und:
        if u.e in IDS:
            continue
        reopen = s.execute(text("SELECT count(*) FROM entity_merges WHERE batch_id=:b AND undone_at IS NULL AND "
                                "(merged_entity->>'entity_id')::bigint = :e AND survivor_id = :s"), {"b": B, "e": u.e, "s": u.survivor_id}).scalar()
        exists = s.execute(text("SELECT count(*) FROM entities WHERE entity_id = :e"), {"e": u.e}).scalar()
        if reopen != 1 or exists:
            bad.append((u.merge_id, u.e, reopen, exists))
    print(f"undone non-target merges: {len([u for u in und if u.e not in IDS])}, not cleanly re-merged: {bad}")
    # open merges whose merged entity exists (should be none)
    alive = s.execute(text("SELECT count(*) FROM entity_merges m JOIN entities e ON e.entity_id = (m.merged_entity->>'entity_id')::bigint "
                           "WHERE m.batch_id = :b AND m.undone_at IS NULL"), {"b": B}).scalar()
    print("open merges whose merged entity still exists:", alive)
    # merged names alias the survivor, for open merges
    miss = s.execute(text("SELECT count(*) FROM entity_merges m WHERE m.batch_id=:b AND m.undone_at IS NULL AND NOT EXISTS ("
                          "SELECT 1 FROM entity_aliases a WHERE a.normalized_alias = m.merged_entity->>'normalized_name' AND a.entity_id = m.survivor_id)"),
                     {"b": B}).scalar()
    print("open merges whose merged name is not an alias of the survivor:", miss)
    # survivor counts match mention rows
    surv = s.execute(text("SELECT count(*) FROM entities e WHERE e.entity_id IN (SELECT survivor_id FROM entity_merges WHERE batch_id=:b) "
                          "AND e.mention_count <> (SELECT count(*) FROM entity_mentions m WHERE m.entity_id = e.entity_id)"), {"b": B}).scalar()
    print("survivors whose mention_count != mention rows:", surv)
