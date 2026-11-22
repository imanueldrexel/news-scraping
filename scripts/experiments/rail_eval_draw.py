#!/usr/bin/env python3
"""
Rail v2 evaluation (owner 2026-11-23): draw the anchor sets once, before any v2 result.

    venv\\Scripts\\python.exe scripts/experiments/rail_eval_draw.py

Seven disjoint sets of 25 anchors (10 persons, 10 organisations, 5 listed companies, stratified by mention band as
in scripts/comention_anchors.py), none of them a v1 anchor (data/comention_anchors.json):
  dev1, dev2      seeds 20261123, 20261124 -- method search may look at their rails;
  ho1 .. ho5      seeds 20261125 .. 20261129 -- held out: no method is tuned on them; their rails are generated
                  and labelled only for the final test.
The population is today's top 500 persons and organisations (after SYS-225's merges) plus the listed companies with
at least as many mentions as rank 500. Writes data/rail_eval/draws.json and refuses to overwrite it. Read only.
"""
import importlib.util
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

OUT = os.path.join(ROOT, "data", "rail_eval", "draws.json")
SETS = [("dev1", 20261123), ("dev2", 20261124)] + [("ho%d" % i, 20261124 + i) for i in range(1, 6)]


def _anchors_module():
    spec = importlib.util.spec_from_file_location("comention_anchors",
                                                  os.path.join(ROOT, "scripts", "comention_anchors.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    if os.path.exists(OUT):
        print("%s exists: the draws are fixed before any result" % OUT)
        return 1
    ca = _anchors_module()
    me = ca._merge_entities()
    with open(ca.ANCHORS_FILE, encoding="utf-8") as f:
        used = {a["entity_id"] for a in json.load(f)["anchors"]}
    with SQLAlchemyClient().get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        entities = me.load_entities(session)
        ranked = sorted(entities, key=lambda e: (-e.mentions, e.entity_id))
        top = [e for e in ranked if e.mentions][:ca.TOP]
        floor = top[-1].mentions
        listed = {r[0] for r in session.execute(text("SELECT ticker FROM listed_companies"))}
    population = {
        "person": [e for e in top if e.entity_type == "PERSON"],
        "organisation": [e for e in top if e.entity_type == "ORGANIZATION" and not e.ticker],
        "listed": [e for e in ranked if e.entity_type == "ORGANIZATION" and e.ticker in listed
                   and e.mentions >= floor],
    }
    sets = {}
    for name, seed in SETS:
        rng = random.Random(seed)
        anchors = []
        for group, k in ca.GROUPS:
            pool = [e for e in population[group] if e.entity_id not in used]
            for band, e in ca.stratified(pool, k, rng):
                used.add(e.entity_id)
                anchors.append({"group": group, "band": band, "entity_id": e.entity_id, "name": e.name,
                                "mentions": e.mentions})
        sets[name] = {"seed": seed, "anchors": anchors}
        print("%-5s seed %d: %d anchors" % (name, seed, len(anchors)))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"floor_mentions": floor, "sets": sets}, f, ensure_ascii=False, indent=1)
    print("wrote %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
