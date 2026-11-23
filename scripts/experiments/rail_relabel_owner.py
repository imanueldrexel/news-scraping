#!/usr/bin/env python3
"""
Rail v2 held-out re-label under the owner's reading (owner spot check 2026-11-23, 40/50 agreement, 9 of 11
disagreements lenient). The rules are the "Owner reading" section of data/rail_eval/labelling_guide.md.

    venv\\Scripts\\python.exe scripts/experiments/rail_relabel_owner.py --dump ho1 0 120   # compact rows to read
    venv\\Scripts\\python.exe scripts/experiments/rail_relabel_owner.py --set ho1 12=place 40=quote
    venv\\Scripts\\python.exe scripts/experiments/rail_relabel_owner.py --score

The held-out sheets (reports/rail_eval/heldout/ho*.csv) and their first labels are never changed: the new labels go to
reports/rail_eval/heldout/owner_rule_labels.json, which starts as a copy of the sheets' labels. --score prints the
same numbers as rail_heldout.py --score from those labels, and the owner's 50-entry agreement with them.
"""
import argparse
import csv
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT_DIR = os.path.join(ROOT, "reports", "rail_eval", "heldout")
LABELS = os.path.join(OUT_DIR, "owner_rule_labels.json")
SETS = ("ho1", "ho2", "ho3", "ho4", "ho5")
ALLOWED = {"meaningful", "list", "quote", "wire", "table", "release", "venue", "self", "dup", "junk", "unrelated",
           "place", "n/a"}


def sheet(name):
    with open(os.path.join(OUT_DIR, "%s.csv" % name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


def labels():
    if not os.path.exists(LABELS):
        return {name: {str(i): r["label"] for i, r in enumerate(sheet(name))} for name in SETS}
    with open(LABELS, encoding="utf-8") as f:
        return json.load(f)


def dump(name, start, end):
    lab = labels()[name]
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    anchor = None
    for i, r in enumerate(sheet(name)):
        if not start <= i < end or r["label"] == "n/a":
            continue
        if r["anchor"] != anchor:
            anchor = r["anchor"]
            out.write("## %s (%s)\n" % (anchor, r["anchor_type"]))
        ev = []
        for x in r["evidence"].split(" || ")[:2]:
            head, _, sent = x.partition(" -- ")
            ev.append(head[:80] + ((" -- " + sent[:110]) if sent else ""))
        out.write("%d %s [%s] %s | %s\n" % (i, r["other"], r["other_type"][:3], lab[str(i)], " | ".join(ev)))
    out.flush()


def set_labels(name, pairs):
    lab = labels()
    for p in pairs:
        i, label = p.split("=")
        if label not in ALLOWED or i not in lab[name]:
            print("refused %s: unknown row or label" % p)
            return 1
        lab[name][i] = label
    with open(LABELS, "w", encoding="utf-8") as f:
        json.dump(lab, f, indent=0)
    print("%s: %d set" % (name, len(pairs)))
    return 0


def score():
    lab = labels()
    entries = []
    for name in SETS:
        for i, r in enumerate(sheet(name)):
            r = dict(r, first=r["label"], label=lab[name][str(i)])
            entries.append(r)
    scored = [e for e in entries if e["label"] != "n/a"]
    noise = [e for e in scored if e["label"] != "meaningful"]
    print("pooled hub/noise (owner reading): %d / %d = %.3f (bar <= 0.20); first labels: %d"
          % (len(noise), len(scored), len(noise) / len(scored), sum(e["first"] != "meaningful" for e in scored)))
    for name in SETS:
        sc = [e for e in scored if e["set"] == name]
        n = sum(e["label"] != "meaningful" for e in sc)
        print("  %s: %d / %d = %.3f" % (name, n, len(sc), n / len(sc)))
    for group in ("person", "organisation", "listed"):
        g = [e for e in scored if e["anchor_type"] == group]
        n = sum(e["label"] != "meaningful" for e in g)
        print("  %-12s %d / %d = %.3f" % (group, n, len(g), n / len(g)))
    kinds = {}
    for e in noise:
        kinds[e["label"]] = kinds.get(e["label"], 0) + 1
    print("kinds:", dict(sorted(kinds.items(), key=lambda kv: -kv[1])))
    moved = [e for e in scored if (e["first"] == "meaningful") != (e["label"] == "meaningful")]
    print("changed meaningful/noise: %d (to noise %d, to meaningful %d)"
          % (len(moved), sum(e["label"] != "meaningful" for e in moved), sum(e["label"] == "meaningful" for e in moved)))
    # agreement with the owner's 50, keyed by (set, anchor, rank)
    by_key = {(e["set"], e["anchor"], e["rank"]): e for e in scored}
    with open(os.path.join(OUT_DIR, "owner_spot_check.csv"), encoding="utf-8-sig") as f:
        spot = list(csv.DictReader(f))
    agree = 0
    for s in spot:
        owner = s["owner_label"].strip()
        owner_noise = (s["claude_label"] != "meaningful") if owner == "ok" else owner != "meaningful"
        if (s["set"], s["anchor"], s["rank"]) == ("ho3", "Soekarno", "5"):
            owner_noise = True  # the owner withdrew this row: "treat it as I was wrong"
        agree += owner_noise == (by_key[(s["set"], s["anchor"], s["rank"])]["label"] != "meaningful")
    print("agreement with the owner's 50: %d / %d" % (agree, len(spot)))
    return 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dump", nargs=3)
    p.add_argument("--set", nargs="+")
    p.add_argument("--score", action="store_true")
    a = p.parse_args()
    if a.dump:
        return dump(a.dump[0], int(a.dump[1]), int(a.dump[2]))
    if a.set:
        return set_labels(a.set[0], a.set[1:])
    return score() if a.score else 2


if __name__ == "__main__":
    sys.exit(main())
