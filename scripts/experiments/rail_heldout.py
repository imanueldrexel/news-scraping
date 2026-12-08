#!/usr/bin/env python3
"""
Rail v2 final test (owner 2026-11-23): the frozen method on the five held-out draws.

    venv\\Scripts\\python.exe scripts/experiments/rail_heldout.py --build     # rails + evidence sheets, once
    venv\\Scripts\\python.exe scripts/experiments/rail_heldout.py --score     # after the hand labels are filled in

--build reads data/rail_eval/final_method.json (frozen 4bc4ea6) and writes, per set, reports/rail_eval/heldout/<set>.csv:
anchor, rank, other, type, shared articles, and up to 4 shared headlines with one sentence naming either side. The
`label` column is filled by hand under data/rail_eval/labelling_guide.md (meaningful or a noise kind); the judge's
labels are never written there. Credited-source anchors are listed apart. It refuses to rebuild an existing sheet.
--score prints pooled and per-set hub/noise, coverage, the kinds, and draws the owner's 50-entry spot check
(seed 20261130). The database is read only.
"""
import argparse
import csv
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts", "experiments"))
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.core import comentions  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402
import rail_judge  # noqa: E402
import rail_variants  # noqa: E402

METHOD = os.path.join(ROOT, "data", "rail_eval", "final_method.json")
OUT_DIR = os.path.join(ROOT, "reports", "rail_eval", "heldout")
SETS = ("ho1", "ho2", "ho3", "ho4", "ho5")
COLUMNS = ["set", "anchor", "anchor_type", "rank", "other", "other_type", "shared", "evidence", "label"]


def parse_method(key):
    unit, weight, salience, score, floors, dedupe = key.split("/")
    a, b = floors.split("-")
    return {"unit": unit, "weight": weight, "salience": salience, "score": score, "floors": (int(a), int(b)),
            "dedupe": dedupe}


def build():
    with open(METHOD, encoding="utf-8") as f:
        method = parse_method(json.load(f)["method"])
    with open(rail_variants.DRAWS, encoding="utf-8") as f:
        draws = json.load(f)["sets"]
    os.makedirs(OUT_DIR, exist_ok=True)
    with SQLAlchemyClient().get_session() as s:
        s.execute(text("SET TRANSACTION READ ONLY"))
        win = rail_variants.Window(s)
        for name in SETS:
            path = os.path.join(OUT_DIR, "%s.csv" % name)
            if os.path.exists(path):
                print("%s exists: the held-out sheets are built once" % path)
                continue
            rows, credited = [], []
            for a in draws[name]["anchors"]:
                eid = rail_judge.survivor(s, a["entity_id"])
                if eid in rail_variants.CREDITED:
                    credited.append(a["name"])
                    continue
                aname = win.name.get(eid, a["name"])
                forms_a = rail_judge.surface_forms(s, eid, aname)
                rail = rail_variants.rail(win, eid, win.anchor_articles(eid), method)
                if not rail:
                    rows.append([name, aname, a["group"], 0, "", "", 0, "(empty rail)", "n/a"])
                for rank, e in enumerate(rail, 1):
                    ev = rail_judge.evidence(s, eid, e["other"], forms_a,
                                             rail_judge.surface_forms(s, e["other"], e["name"]))[:4]
                    shared = s.execute(text(
                        "SELECT count(*) FROM entity_mentions m1 JOIN entity_mentions m2 ON m2.sitemap_id = "
                        "m1.sitemap_id AND m2.entity_id = :b WHERE m1.entity_id = :a AND m1.posted_at >= :s"),
                        {"a": eid, "b": e["other"], "s": win.start}).scalar()
                    evidence = " || ".join("[%s] %s%s" % (x["outlet"], x["headline"],
                                                         (" -- " + x["sentences"][0][:160]) if x["sentences"] else "")
                                           for x in ev)
                    rows.append([name, aname, a["group"], rank, e["name"], e["entity_type"], shared, evidence, ""])
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(COLUMNS)
                w.writerows(rows)
            print("%s: %d entries, %d anchors with an empty rail, credited (not scored): %s"
                  % (name, sum(r[3] > 0 for r in rows), sum(r[3] == 0 for r in rows), credited or "none"))
    return 0


def score():
    entries = []
    for name in SETS:
        with open(os.path.join(OUT_DIR, "%s.csv" % name), encoding="utf-8") as f:
            entries += list(csv.DictReader(f))
    # added during the held-out test, both counted as noise (stricter): an extraction artifact (initials as a
    # person), or no visible link in the shared articles
    allowed = set(rail_judge.KINDS) | {"dup", "n/a", "junk", "unrelated"}
    bad = [e for e in entries if e["label"] not in allowed]
    if bad:
        print("%d rows have no valid label, e.g. %s ~ %s: %r" % (len(bad), bad[0]["anchor"], bad[0]["other"],
                                                                 bad[0]["label"]))
        return 1
    scored = [e for e in entries if e["label"] != "n/a"]
    noise = [e for e in scored if e["label"] != "meaningful"]
    print("pooled hub/noise: %d / %d = %.3f (bar <= 0.20)" % (len(noise), len(scored), len(noise) / len(scored)))
    for name in SETS:
        sc = [e for e in scored if e["set"] == name]
        print("  %s: %d / %d = %.3f" % (name, sum(e["label"] != "meaningful" for e in sc), len(sc),
                                       sum(e["label"] != "meaningful" for e in sc) / len(sc)))
    per_anchor = {}
    for e in entries:
        per_anchor.setdefault((e["set"], e["anchor"]), 0)
        per_anchor[(e["set"], e["anchor"])] += e["label"] != "n/a"
    short = [k for k, n in per_anchor.items() if n < 5]
    print("anchors with < 5 entries: %d of %d (guard <= 10%%): %s" % (len(short), len(per_anchor), short))
    kinds = {}
    for e in noise:
        kinds[e["label"]] = kinds.get(e["label"], 0) + 1
    print("kinds:", kinds)
    for group in ("person", "organisation", "listed"):
        g = [e for e in scored if e["anchor_type"] == group]
        print("  %-12s %d / %d = %.3f" % (group, sum(e["label"] != "meaningful" for e in g), len(g),
                                         sum(e["label"] != "meaningful" for e in g) / len(g)))
    spot = random.Random(20261130).sample(scored, 50)
    path = os.path.join(OUT_DIR, "owner_spot_check.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["set", "anchor", "rank", "other", "evidence", "claude_label", "owner_label"])
        w.writerows([[e["set"], e["anchor"], e["rank"], e["other"], e["evidence"], e["label"], ""] for e in spot])
    print("owner spot check (50, seed 20261130): %s" % path)
    return 0


def check_production():
    """SYS-234 AC5: compare the production rail against the frozen method on the 122 scored held-out anchors."""
    with open(METHOD, encoding="utf-8") as f:
        method = parse_method(json.load(f)["method"])
    with open(rail_variants.DRAWS, encoding="utf-8") as f:
        draws = json.load(f)["sets"]
    identical, total = 0, 0
    with SQLAlchemyClient().get_session() as s:
        s.execute(text("SET TRANSACTION READ ONLY"))
        win = rail_variants.Window(s)
        for name in SETS:
            for a in draws[name]["anchors"]:
                eid = rail_judge.survivor(s, a["entity_id"])
                if eid in rail_variants.CREDITED:
                    continue
                total += 1
                frozen = [e["other"] for e in rail_variants.rail(win, eid, win.anchor_articles(eid), method)]
                prod = [e.entity_id for e in comentions.read_rail(s, eid).entries]
                if prod == frozen:
                    identical += 1
                else:
                    print("differs: %s %s (%d)\n  frozen %s\n  prod   %s"
                          % (name, win.name.get(eid, a["name"]), eid, frozen, prod))
    print("%d of %d rails identical" % (identical, total))
    return 0 if identical >= 120 else 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--build", action="store_true")
    p.add_argument("--score", action="store_true")
    p.add_argument("--check-production", action="store_true")
    args = p.parse_args()
    if args.check_production:
        return check_production()
    return build() if args.build else score() if args.score else 2


if __name__ == "__main__":
    sys.exit(main())
