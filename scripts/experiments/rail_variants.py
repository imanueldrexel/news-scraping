#!/usr/bin/env python3
"""
Rail v2 method search: rebuild each development anchor's rail under many method variants and score each variant's
hub-noise rate with the judge of scripts/experiments/rail_judge.py.

    venv\\Scripts\\python.exe scripts/experiments/rail_variants.py --check            # v1 variant == entity_comentions
    venv\\Scripts\\python.exe scripts/experiments/rail_variants.py --sets v1 --top 40 --max-usd 2

Development sets only: v1 (data/comention_anchors.json) and dev1/dev2 of data/rail_eval/draws.json. The held-out sets
ho1..ho5 are refused here; they are rebuilt once, for the chosen variant, by the final test.

A variant is (unit, weight, salience, score, floors, dedupe):
  unit      article | story (shared articles with the same 6-word headline start count once)
  weight    flat | ra (1 / (entities in the article - 1)) | orgcut (an article whose ORG share >= 0.6 with >= 6 ORGs,
            a stock list or market wrap by research 1, counts 0)
  salience  any | head1 (at least one shared article names either side in its headline)
  score     npmi | pmi | llr | npmi_log (npmi * log(1 + n)) | jaccard
  floors    (min shared units, min outlets)
  dedupe    none | names (drop an entry whose normalised name contains, or is contained in, the anchor's or a higher
            entry's, or shares its acronym)
Marginals are the window's unweighted article counts; only the joint count is weighted. LOCATION hubs (>= 5% of the
window's articles) are excluded as in v1. The database is read only.
"""
import argparse
import itertools
import json
import math
import os
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts", "experiments"))
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402
import rail_judge  # noqa: E402

DRAWS = os.path.join(ROOT, "data", "rail_eval", "draws.json")
OUT = os.path.join(ROOT, "reports", "rail_eval", "variants.jsonl")
WINDOW, HUB_SHARE, TOP_K = 90, 0.05, 10
UNITS, SALIENCE = ("article", "story"), ("any", "head1")
WEIGHTS = ("flat", "orgcut", "evcut", "evorg", "evorg2", "evorg2s")
SCORES = ("npmi", "llr", "npmi_log")
WRAP_EVENTS = {"market_movement", "commodity_price"}
DATA_EVENTS = WRAP_EVENTS | {"economic_data"}
FLOORS = ((3, 2), (5, 2), (5, 3))
DEDUPE = ("none", "names", "names2")
# names2 (round 3): names, plus an alias shared with a higher entry, plus no venue-named or credited-source entries
VENUE = re.compile(r"^(gedung|kantor|kompleks|istana|balai|wisma|hotel|aula|ruang|graha|pendopo)\b", re.I)
# owner 2026-11-23: a credited source has no rail and is on no rail; the list is frozen (probe_credited_sources.py)
with open(os.path.join(ROOT, "data", "rail_eval", "credited_sources.json"), encoding="utf-8") as _f:
    CREDITED = {s["entity_id"] for s in json.load(_f)["sources"]}
LEGAL = re.compile(r"\b(pt|tbk|persero|ri|republik indonesia|the)\b")


def variants():
    for v in itertools.product(UNITS, ("evorg", "evorg2"), ("any",), SCORES, FLOORS, ("names2",)):
        yield dict(zip(("unit", "weight", "salience", "score", "floors", "dedupe"), v))


V1 = {"unit": "article", "weight": "flat", "salience": "any", "score": "npmi", "floors": (3, 2), "dedupe": "none"}


def vkey(v):
    return "%s/%s/%s/%s/%d-%d/%s" % (v["unit"], v["weight"], v["salience"], v["score"], v["floors"][0],
                                     v["floors"][1], v["dedupe"])


def norm(name):
    return " ".join(LEGAL.sub(" ", re.sub(r"[^\w ]", " ", name.lower())).split())


def acronyms(name):
    return {a.lower() for a in re.findall(r"\(([A-Za-z]{2,10})\)", name)} | (
        {name.lower()} if re.fullmatch(r"[A-Z]{2,10}", name.strip()) else set())


class Window:
    """The 90-day window, read per anchor: the anchor's articles with every entity in them, plus global counts."""

    def __init__(self, session):
        self.s = session
        self.start = date.today() - timedelta(days=WINDOW)
        self.n = session.execute(text("SELECT count(DISTINCT sitemap_id) FROM entity_mentions "
                                      "WHERE posted_at >= :s"), {"s": self.start}).scalar()
        self.df, self.etype, self.name = {}, {}, {}
        for r in session.execute(text(
                "SELECT m.entity_id, e.entity_type, e.name, count(DISTINCT m.sitemap_id) AS df FROM entity_mentions m "
                "JOIN entities e USING (entity_id) WHERE m.posted_at >= :s GROUP BY 1, 2, 3"), {"s": self.start}):
            self.df[r.entity_id], self.etype[r.entity_id], self.name[r.entity_id] = r.df, r.entity_type, r.name
        self._aliases = {}
        self.hubs = {e for e, t in self.etype.items() if t == "LOCATION" and self.df[e] >= HUB_SHARE * self.n}

    def aliases(self, e):
        """The entity's alias names, normalised."""
        if e not in self._aliases:
            self._aliases[e] = {norm(r[0]) for r in self.s.execute(text(
                "SELECT alias_name FROM entity_aliases WHERE entity_id = :e"), {"e": e})} - {""}
        return self._aliases[e]

    def anchor_articles(self, a):
        rows = self.s.execute(text(
            "SELECT m2.sitemap_id, m2.entity_id, m2.event_type, s.sources, s.headline FROM entity_mentions m1 "
            "JOIN entity_mentions m2 ON m2.sitemap_id = m1.sitemap_id AND m2.posted_at >= :s "
            "JOIN sitemaps s ON s.sitemap_id = m1.sitemap_id "
            "WHERE m1.entity_id = :a AND m1.posted_at >= :s"), {"a": a, "s": self.start}).fetchall()
        arts = {}
        for r in rows:
            art = arts.setdefault(r.sitemap_id, {"outlet": r.sources, "head": (r.headline or "").lower(), "ents": [],
                                                 "event": r.event_type})
            art["ents"].append(r.entity_id)
        return arts


def rail(win, a, arts, v):
    forms_a = {norm(win.name[a])} | acronyms(win.name[a])
    joint, outlets, units, head = defaultdict(float), defaultdict(set), defaultdict(set), defaultdict(bool)
    for sid, art in arts.items():
        ents = art["ents"]
        n_org = sum(win.etype.get(e) == "ORGANIZATION" for e in ents)
        listy = n_org >= 6 and n_org >= 0.6 * len(ents)
        if v["weight"] in ("orgcut", "evorg", "evorg2", "evorg2s") and listy:
            continue
        if v["weight"] in ("evcut", "evorg") and art["event"] in WRAP_EVENTS:
            continue
        if v["weight"] == "evorg2" and art["event"] in DATA_EVENTS:
            continue
        # evorg2s: wrap/data articles still count when the anchor is in the headline (its own data release)
        if v["weight"] == "evorg2s" and art["event"] in DATA_EVENTS and not any(f and f in art["head"] for f in forms_a):
            continue
        w = 1.0
        unit = " ".join(re.findall(r"\w+", art["head"])[:6]) if v["unit"] == "story" else sid
        a_in_head = any(f and f in art["head"] for f in forms_a)
        for b in ents:
            if b == a or b in win.hubs:
                continue
            if unit not in units[b]:
                units[b].add(unit)
                joint[b] += w
            outlets[b].add(art["outlet"])
            if not head[b] and (a_in_head or norm(win.name[b]) in art["head"]):
                head[b] = True
    min_units, min_outlets = v["floors"]
    n, df_a = win.n, len(arts)
    scored = []
    for b, c in joint.items():
        if len(units[b]) < min_units or len(outlets[b]) < min_outlets or c <= 0:
            continue
        if v["salience"] == "head1" and not head[b]:
            continue
        df_b = win.df.get(b, len(units[b]))
        p_ab, p_a, p_b = c / n, df_a / n, df_b / n
        pmi = math.log(p_ab / (p_a * p_b))
        if v["score"] == "npmi":
            s = pmi / -math.log(p_ab)
        elif v["score"] == "pmi":
            s = pmi
        elif v["score"] == "npmi_log":
            s = pmi / -math.log(p_ab) * math.log1p(len(units[b]))
        elif v["score"] == "jaccard":
            s = c / (df_a + df_b - c)
        else:
            k = [[c, df_a - c], [df_b - c, n - df_a - df_b + c]]
            rows, cols = [sum(r) for r in k], [k[0][0] + k[1][0], k[0][1] + k[1][1]]
            s = 2 * sum(k[i][j] * math.log(k[i][j] * n / (rows[i] * cols[j]))
                        for i in range(2) for j in range(2) if k[i][j] > 0)
            s = s if p_ab > p_a * p_b else -s
        scored.append((s, b))
    scored.sort(key=lambda t: (-t[0], t[1]))
    out, seen = [], [norm(win.name[a])]
    seen_acr = set(acronyms(win.name[a]))
    for s, b in scored:
        if v["dedupe"] in ("names", "names2"):
            nb, ab = norm(win.name[b]), acronyms(win.name[b])
            if v["dedupe"] == "names2":
                if VENUE.match(win.name[b]) or b in CREDITED:
                    continue
                ab = ab | win.aliases(b)
            if any(nb and (nb in x or x in nb) for x in seen if x) or (ab & seen_acr) or nb in seen_acr:
                continue
            seen.append(nb)
            seen_acr |= ab | {nb}
        out.append({"other": b, "name": win.name[b], "entity_type": win.etype[b]})
        if len(out) == TOP_K:
            break
    return out


def dev_anchors(session, sets):
    out = []
    if "v1" in sets:
        with open(rail_judge.V1_ANCHORS, encoding="utf-8") as f:
            out += [("v1", a) for a in json.load(f)["anchors"]]
    with open(DRAWS, encoding="utf-8") as f:
        draws = json.load(f)["sets"]
    for name in sets:
        if name.startswith("ho"):
            raise SystemExit("%s is held out: it is rebuilt only by the final test" % name)
        if name != "v1":
            out += [(name, a) for a in draws[name]["anchors"]]
    picked = [(s, rail_judge.survivor(session, a["entity_id"]), a) for s, a in out]
    credited = [a["name"] for s, eid, a in picked if eid in CREDITED]
    print("credited-source anchors, same-story pages, not scored: %s" % (credited or "none"))
    return [x for x in picked if x[1] not in CREDITED]


def check(session, win, anchors):
    bad = 0
    for _, eid, a in anchors:
        mine = [e["other"] for e in rail(win, eid, win.anchor_articles(eid), V1)]
        stored = [e["other"] for e in rail_judge.v1_rail(session, eid)]
        if mine != stored:
            bad += 1
            print("differs: %s\n  harness %s\n  stored  %s" % (a["name"], mine, stored))
    print("v1 variant reproduces entity_comentions on %d of %d anchors" % (len(anchors) - bad, len(anchors)))
    return 1 if bad else 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    p.add_argument("--sets", default="v1")
    p.add_argument("--top", type=int, default=0, help="judge only the N variants with the fewest new pairs first")
    p.add_argument("--max-usd", type=float, default=1.0)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--dump", help="print the noise entries of this variant key")
    args = p.parse_args()
    sets = args.sets.split(",")
    with SQLAlchemyClient().get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        win = Window(session)
        anchors = dev_anchors(session, sets)
        if args.check:
            return check(session, win, anchors)
        rails = {}
        for s, eid, a in anchors:
            arts = win.anchor_articles(eid)
            for v in variants():
                rails[(vkey(v), eid)] = rail(win, eid, arts, v)
        meta = {eid: {"id": eid, "name": win.name.get(eid, a["name"]), "type": win.etype.get(eid, "")}
                for _, eid, a in anchors}
    judge = rail_judge.Judge(args.max_usd)
    pools = defaultdict(dict)
    for (vk, eid), r in rails.items():
        for e in r:
            pools[eid][e["other"]] = e
    tasks = [(eid, e) for eid, pool in pools.items() for e in pool.values()]
    print("%d variants x %d anchors -> %d distinct entries to judge"
          % (len(list(variants())), len(anchors), len(tasks)))

    shared = SQLAlchemyClient()  # one engine and pool for every worker thread

    def run(task):
        eid, e = task
        with shared.get_session() as s:
            s.execute(text("SET TRANSACTION READ ONLY"))
            return task, judge.judge_pair(s, meta[eid], e)

    pair_label = {}
    with ThreadPoolExecutor(args.workers) as pool:
        for (eid, e), lab in pool.map(run, tasks):
            pair_label[(eid, e["other"])] = lab
    groups = {eid: judge.dup_groups(meta[eid], list(pool.values())) for eid, pool in pools.items()}

    def labels_of(eid, r):
        return judge.apply_dups(r, [pair_label[(eid, e["other"])] for e in r], eid, groups.get(eid, []))

    if args.dump:
        for s2, eid, a in anchors:
            r = rails[(args.dump, eid)]
            for i, (e, (lab, why)) in enumerate(zip(r, labels_of(eid, r)), 1):
                if lab != "meaningful":
                    print("%-5s %-34s %2d %-8s %-40s %s" % (s2, meta[eid]["name"][:34], i, lab, e["name"][:40], why[:90]))
        return 0
    results = []
    for v in variants():
        lab = [x[0] for _, eid, _ in anchors for x in labels_of(eid, rails[(vkey(v), eid)])]
        entries = len(lab)
        noise = sum(x != "meaningful" for x in lab)
        short = sum(len(rails[(vkey(v), eid)]) < 5 for _, eid, _ in anchors)
        per_set = {}
        for sname in sets:
            ls = [x[0] for s2, eid, _ in anchors if s2 == sname for x in labels_of(eid, rails[(vkey(v), eid)])]
            per_set[sname] = round(sum(x != "meaningful" for x in ls) / len(ls), 3) if ls else None
        results.append({"variant": vkey(v), "entries": entries, "noise": noise, "per_set": per_set,
                        "rate": noise / entries if entries else 1.0, "short_rails": short,
                        "kinds": {k: lab.count(k) for k in set(lab) if k != "meaningful"}})
    results.sort(key=lambda r: (r["rate"], -r["entries"]))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(dict(r, sets=sets), ensure_ascii=False) + "\n")
    print("judge spent $%.4f" % judge.spent)
    print("%-48s %7s %6s %6s  kinds" % ("variant", "entries", "rate", "<5"))
    for r in results[:25] + [x for x in results if x["variant"] == vkey(V1)]:
        print("%-44s %5d %6.3f %3d %s %s" % (r["variant"], r["entries"], r["rate"], r["short_rails"], r["per_set"],
                                              r["kinds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
