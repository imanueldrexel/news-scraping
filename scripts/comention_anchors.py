#!/usr/bin/env python3
"""
SYS-228 AC5 (ADR-034 §9): the rail's pre-registered test set and the owner's labelling sheet.

    venv\\Scripts\\python.exe scripts/comention_anchors.py --draw      # once, before the first build
    venv\\Scripts\\python.exe scripts/comention_anchors.py --report    # after a build: each anchor's top 10 pairs

--draw picks 25 anchors with seed 20261121: 10 persons, 10 organisations and 5 listed companies (an organisation
holding a ticker). Each group is split into three mention bands (by rank: top, middle, bottom third) and drawn
round-robin across them (10 = 4/3/3, 5 = 2/2/1). The population is merge batch 1's survivors (SYS-225's plan over
the top 500), and the organisations holding a listed_companies ticker with at least as many mentions as rank 500. It writes
data/comention_anchors.json and refuses to overwrite it: the anchors are fixed before any result.
--report writes reports/SYS-228-rail/labels.csv (anchor, its top 10 by NPMI, an empty label column). An anchor
SYS-225 merged away is read through its survivor (entity_merges). Both read the database only.
"""
import argparse
import csv
import importlib.util
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

ANCHORS_FILE = os.path.join(ROOT, "data", "comention_anchors.json")
REPORT = os.path.join(ROOT, "reports", "SYS-228-rail", "labels.csv")
SEED, TOP, PER_ANCHOR = 20261121, 500, 10
GROUPS = (("person", 10), ("organisation", 10), ("listed", 5))


def _merge_entities():
    spec = importlib.util.spec_from_file_location("merge_entities", os.path.join(ROOT, "scripts", "merge_entities.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stratified(population, k, rng):
    """`k` of `population` (sorted most-mentioned first), round-robin over its three rank bands."""
    third = -(-len(population) // 3)
    bands = [population[i:i + third] for i in range(0, len(population), third)]
    picks, band = [], 0
    for b in bands:
        rng.shuffle(b)
    while len(picks) < k and any(bands):
        if bands[band % len(bands)]:
            picks.append((band % len(bands), bands[band % len(bands)].pop()))
        band += 1
    return picks


def draw(session) -> int:
    if os.path.exists(ANCHORS_FILE):
        print("%s exists: the anchors are fixed before any result (ADR-034 §9)" % ANCHORS_FILE)
        return 1
    me = _merge_entities()
    entities = me.load_entities(session)
    merged = {m.entity_id for g in me.batch_plan(session, TOP) for m in g.merged}
    top = [e for e in sorted(entities, key=lambda e: (-e.mentions, e.entity_id)) if e.mentions][:TOP]
    floor = top[-1].mentions
    listed = {r[0] for r in session.execute(text("SELECT ticker FROM listed_companies"))}
    ranked = sorted(entities, key=lambda e: (-e.mentions, e.entity_id))
    population = {
        "person": [e for e in top if e.entity_type == "PERSON" and e.entity_id not in merged],
        "organisation": [e for e in top if e.entity_type == "ORGANIZATION" and not e.ticker
                         and e.entity_id not in merged],
        "listed": [e for e in ranked if e.entity_type == "ORGANIZATION" and e.ticker in listed and e.mentions >= floor],
    }
    rng = random.Random(SEED)
    anchors = [{"group": group, "band": band, "entity_id": e.entity_id, "name": e.name, "mentions": e.mentions}
               for group, k in GROUPS for band, e in stratified(population[group], k, rng)]
    os.makedirs(os.path.dirname(ANCHORS_FILE), exist_ok=True)
    with open(ANCHORS_FILE, "w", encoding="utf-8") as f:
        json.dump({"seed": SEED, "floor_mentions": floor, "anchors": anchors}, f, ensure_ascii=False, indent=1)
    for a in anchors:
        print("%-12s band %d  %6d  %s" % (a["group"], a["band"], a["mentions"], a["name"]))
    return 0


def report(session) -> int:
    with open(ANCHORS_FILE, encoding="utf-8") as f:
        anchors = json.load(f)["anchors"]
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["anchor_group", "anchor", "rank", "other", "other_type", "n_articles", "n_outlets", "npmi",
                    "label (meaningful / hub-noise)"])
        for a in anchors:
            eid = session.execute(text(
                "SELECT COALESCE((SELECT survivor_id FROM entity_merges WHERE undone_at IS NULL "
                "AND (merged_entity->>'entity_id')::bigint = :e ORDER BY merge_id DESC LIMIT 1), :e)"),
                {"e": a["entity_id"]}).scalar()
            rows = session.execute(text(
                "SELECT e.name, e.entity_type, c.n_articles, c.n_outlets, c.npmi FROM entity_comentions c "
                "JOIN entities e ON e.entity_id = CASE WHEN c.entity_a = :e THEN c.entity_b ELSE c.entity_a END "
                "WHERE :e IN (c.entity_a, c.entity_b) ORDER BY c.npmi DESC, e.entity_id LIMIT :k"),
                {"e": eid, "k": PER_ANCHOR}).fetchall()
            for rank, r in enumerate(rows, 1):
                w.writerow([a["group"], a["name"], rank, r.name, r.entity_type, r.n_articles, r.n_outlets,
                            "%.4f" % r.npmi, ""])
            print("%-12s %-40s %d pair(s)" % (a["group"], a["name"][:40], len(rows)))
    print("labels sheet: %s" % REPORT)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--draw", action="store_true")
    mode.add_argument("--report", action="store_true")
    args = parser.parse_args(argv)
    with SQLAlchemyClient().get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        return draw(session) if args.draw else report(session)


if __name__ == "__main__":
    sys.exit(main())
