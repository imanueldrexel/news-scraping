#!/usr/bin/env python3
"""
Rail v2 evaluation: an LLM judge of rail entries, under data/rail_eval/labelling_guide.md.

    venv\\Scripts\\python.exe scripts/experiments/rail_judge.py --calibrate     # judge the v1 sheet, compare to the hand labels

Each entry (anchor, other) is judged on up to 6 of their shared articles of the last 90 days (headline, outlet and the
sentences naming either side) into `meaningful` or one noise kind. `dup` is decided per rail, by one call that groups
the rail's names referring to the same real-world entity (every member below a group's highest-ranked one is `dup`).
Answers are cached in reports/rail_eval/judge_cache.jsonl (local: it holds headlines), so a pair is judged once
whichever method put it on a rail. Spend is logged as `eval:<model>` in api_usage_log and stops at --max-usd.
The database is read only.
"""
import argparse
import csv
import itertools
import json
import os
import re
import sys
import threading
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.core.extraction_provider import ProviderTransientError, build_provider  # noqa: E402
from newscrawler.core.peak_hours import cost_usd, is_peak  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E402,E501
    SQLAlchemyKnowledgeDataSource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

GUIDE = os.path.join(ROOT, "data", "rail_eval", "labelling_guide.md")
V1_LABELS = os.path.join(ROOT, "reports", "SYS-228-rail", "labels.csv")
V1_ANCHORS = os.path.join(ROOT, "data", "comention_anchors.json")
CACHE = os.path.join(ROOT, "reports", "rail_eval", "judge_cache.jsonl")
KINDS = ("meaningful", "list", "quote", "wire", "table", "release", "venue", "self")
EVIDENCE, WINDOW = 6, 90


def survivor(session, eid):
    return session.execute(text(
        "SELECT COALESCE((SELECT survivor_id FROM entity_merges WHERE undone_at IS NULL "
        "AND (merged_entity->>'entity_id')::bigint = :e ORDER BY merge_id DESC LIMIT 1), :e)"), {"e": eid}).scalar()


def v1_rail(session, eid, k=10):
    """The v1 rail: the anchor's top k pairs of entity_comentions by NPMI."""
    return [dict(r._mapping) for r in session.execute(text(
        "SELECT CASE WHEN c.entity_a = :e THEN c.entity_b ELSE c.entity_a END AS other, e.name, e.entity_type, "
        "c.n_articles FROM entity_comentions c JOIN entities e ON e.entity_id = "
        "CASE WHEN c.entity_a = :e THEN c.entity_b ELSE c.entity_a END "
        "WHERE :e IN (c.entity_a, c.entity_b) ORDER BY c.npmi DESC, e.entity_id LIMIT :k"), {"e": eid, "k": k})]


def surface_forms(session, eid, name):
    forms = {name.lower()}
    forms |= {r[0].lower() for r in session.execute(text(
        "SELECT alias_name FROM entity_aliases WHERE entity_id = :e LIMIT 20"), {"e": eid})}
    forms |= {m.lower() for f in list(forms) for m in re.findall(r"\(([^)]{2,12})\)", f)}
    return sorted((f for f in forms if len(f) >= 3), key=len, reverse=True)


def sentences_naming(body, forms, limit=2):
    found = []
    for s in re.split(r"(?<=[.!?])\s+|\n+", body or ""):
        low = s.lower()
        if any(f in low for f in forms):
            found.append(s.strip()[:300])
            if len(found) == limit:
                break
    return found


def evidence(session, a, b, forms_a, forms_b):
    rows = session.execute(text(
        "SELECT s.headline, s.sources, s.posted_at, ar.extracted_text FROM entity_mentions m1 "
        "JOIN entity_mentions m2 ON m2.sitemap_id = m1.sitemap_id AND m2.entity_id = :b "
        "JOIN sitemaps s ON s.sitemap_id = m1.sitemap_id JOIN articles ar ON ar.articles_id = m1.article_id "
        "WHERE m1.entity_id = :a AND m1.posted_at >= :start ORDER BY s.posted_at DESC LIMIT 40"),
        {"a": a, "b": b, "start": date.today() - timedelta(days=WINDOW)}).fetchall()
    seen, out = set(), []
    for r in rows:
        key = " ".join(re.findall(r"\w+", (r.headline or "").lower())[:6])
        if key in seen:
            continue
        seen.add(key)
        out.append({"headline": r.headline, "outlet": r.sources,
                    "sentences": sentences_naming(r.extracted_text, forms_a + forms_b, 3)})
        if len(out) == EVIDENCE:
            break
    return out


def pair_prompt(guide, anchor, other, ev):
    lines = ["%d. [%s] %s" % (i, e["outlet"], e["headline"]) + "".join("\n   - " + s for s in e["sentences"])
             for i, e in enumerate(ev, 1)]
    return (guide + "\n\n## Judge this entry\nAnchor: %s (%s)\nOther: %s (%s)\nShared articles (%d shown):\n%s\n\n"
            "Ignore `dup` here (it is judged per rail). Answer JSON only: "
            '{"label": one of %s, "why": "<= 15 words"}'
            % (anchor["name"], anchor["type"], other["name"], other["entity_type"], len(ev), "\n".join(lines),
               json.dumps(list(KINDS))))


def dup_prompt(anchor, names):
    listing = "\n".join("- %s" % n for n in names)
    return ("Entity page for: %s\nNames that may appear on its rail:\n%s\n\n"
            "Group the names that refer to the very SAME real-world entity, including the page's own entity: a "
            "spelling or language variant (Rusia / Russia), an acronym form, a nickname, a short form of a full name, a "
            "'PT ...' / '(Persero)' / 'Tbk' form, a 'city, country' form. NOT the same: a country and its leader or "
            "capital, two companies, a party and its board or branch, an institution and its unit or chair, a company "
            "and its subsidiary, related but distinct bodies. Leave out names that have no duplicate. Answer JSON only, "
            'copying names exactly: {"groups": [["<name>", "<name>", ...], ...]}' % (anchor["name"], listing))


class Judge:
    def __init__(self, max_usd):
        self.provider = build_provider()
        if self.provider is None or not self.provider.priced:
            raise SystemExit("needs a priced provider (KNOWLEDGE_LLM_PROVIDER and its key)")
        self.ds = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())
        self.api_name = "eval:%s" % self.provider.name
        self.max_usd, self.spent = max_usd, 0.0
        self.guide = open(GUIDE, encoding="utf-8").read()
        self.cache, self._lock = {}, threading.Lock()
        if os.path.exists(CACHE):
            with open(CACHE, encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    self.cache[row["key"]] = row

    def _ask(self, key, prompt):
        if key in self.cache:
            return self.cache[key]["answer"]
        if self.spent >= self.max_usd:
            raise SystemExit("stopped at --max-usd %.2f" % self.max_usd)
        try:
            c = self.provider.complete(prompt)
        except ProviderTransientError as e:
            return {"error": str(e)[:120]}
        usd = cost_usd(c.input_tokens, c.output_tokens, is_peak(datetime.now(timezone.utc)))
        self.spent += usd
        self.ds.increment_api_call_count(self.api_name, c.input_tokens, c.output_tokens, usd)
        try:
            answer = json.loads(c.text)
        except (TypeError, ValueError):
            answer = {"error": "unparseable: %r" % (c.text or "")[:80]}
        if "error" not in answer:
            with self._lock:
                self.cache[key] = {"key": key, "answer": answer}
                os.makedirs(os.path.dirname(CACHE), exist_ok=True)
                with open(CACHE, "a", encoding="utf-8") as f:
                    f.write(json.dumps(self.cache[key], ensure_ascii=False) + "\n")
        return answer

    def judge_pair(self, session, anchor, entry):
        """(label, why) for one rail entry, `dup` aside."""
        ev = evidence(session, anchor["id"], entry["other"], surface_forms(session, anchor["id"], anchor["name"]),
                      surface_forms(session, entry["other"], entry["name"]))
        ans = self._ask("v2|pair|%d|%d" % (anchor["id"], entry["other"]), pair_prompt(self.guide, anchor, entry, ev))
        return [ans.get("label") if ans.get("label") in KINDS else "error", ans.get("why", ans.get("error", ""))]

    def dup_groups(self, anchor, entries):
        """Groups of entity ids (the anchor's among them) naming one real-world entity, judged once per name pool."""
        pool = sorted({e["other"]: e["name"] for e in entries}.items())
        ans = self._ask("v3|dup|%d|%s" % (anchor["id"], "|".join(str(i) for i, _ in pool)),
                        dup_prompt(anchor, [n for _, n in pool]))
        ids = {n: i for i, n in pool}
        ids[anchor["name"]] = anchor["id"]
        names = {i: n for n, i in ids.items()}
        proposed = [sorted({ids[n] for n in g if n in ids})[:8] for g in ans.get("groups", []) if isinstance(g, list)]
        # a large pool makes the group call lump related names together, so every proposed pair is confirmed alone
        verified = []
        for g in proposed:
            for x, y in itertools.combinations(g, 2):
                if self.same_entity(names[x], names[y], x, y):
                    hit = [v for v in verified if x in v or y in v]
                    merged = {x, y}.union(*hit) if hit else {x, y}
                    verified = [v for v in verified if v not in hit] + [merged]
        return verified

    def same_entity(self, name_x, name_y, x, y):
        a, b = sorted((x, y))
        ans = self._ask("v1|same|%d|%d" % (a, b), (
            "Are these two names the very SAME real-world entity (one person, one organisation or one place written "
            "two ways: a spelling or language variant, an acronym, a nickname, a short form, a 'PT ... Tbk' form)?\n"
            "A: %s\nB: %s\nAnswer \"no\" for a person and their organisation, a leader and their country, two people "
            "sharing a name part, an institution and its unit, a company and its subsidiary or group, related bodies. "
            'Answer JSON only: {"same": true or false}' % (name_x, name_y)))
        return ans.get("same") is True

    @staticmethod
    def apply_dups(rail, labels, anchor_id, groups):
        """An entry is `dup` when a group holds it with the anchor or with an entry above it."""
        above, out = {anchor_id}, [list(x) for x in labels]
        for i, entry in enumerate(rail):
            if any(entry["other"] in g and g & above for g in groups):
                out[i] = ["dup", "same entity as the anchor or an entry above"]
            above.add(entry["other"])
        return out

    def judge_rail(self, session, anchor, rail, pool=None):
        """Labels for `rail` (dicts with other/name/entity_type), in order: (label, why). Duplicates are judged over
        `pool` (every entry any variant puts on this anchor's rail), so one name pool gives one answer."""
        labels = [self.judge_pair(session, anchor, entry) for entry in rail]
        return self.apply_dups(rail, labels, anchor["id"], self.dup_groups(anchor, pool or rail))


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    cats = set(a) | set(b)
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def calibrate(judge):
    with open(V1_LABELS, encoding="utf-8") as f:
        hand = list(csv.DictReader(f))
    with open(V1_ANCHORS, encoding="utf-8") as f:
        anchors = json.load(f)["anchors"]
    mine, theirs, kinds = [], [], []
    with SQLAlchemyClient().get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for a in anchors:
            eid = survivor(session, a["entity_id"])
            row = session.execute(text("SELECT name, entity_type FROM entities WHERE entity_id = :e"),
                                  {"e": eid}).fetchone()
            rail = v1_rail(session, eid)
            rows = [r for r in hand if r["anchor"] == a["name"]]
            assert [r["other"] for r in rows] == [e["name"] for e in rail], a["name"]
            labels = judge.judge_rail(session, {"id": eid, "name": row.name, "type": row.entity_type}, rail)
            for r, (label, why) in zip(rows, labels):
                mine.append(r["label (meaningful / hub-noise)"])
                theirs.append("meaningful" if label == "meaningful" else "hub-noise")
                kinds.append((r["reason"] or "meaningful", label, r["anchor"], r["other"], why))
    agree = sum(x == y for x, y in zip(mine, theirs))
    print("binary agreement %d/%d = %.3f, kappa %.3f" % (agree, len(mine), agree / len(mine), kappa(mine, theirs)))
    print("hand noise %d, judge noise %d" % (mine.count("hub-noise"), theirs.count("hub-noise")))
    print("judge spent $%.4f" % judge.spent)
    print("disagreements (hand kind -> judge kind):")
    for (hk, jk, an, ot, why), m, t in zip(kinds, mine, theirs):
        if m != t:
            print("  %-10s -> %-10s %s ~ %s: %s" % (hk, jk, an, ot, why))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--calibrate", action="store_true")
    p.add_argument("--max-usd", type=float, default=1.0)
    args = p.parse_args()
    judge = Judge(args.max_usd)
    if args.calibrate:
        calibrate(judge)
    return 0


if __name__ == "__main__":
    sys.exit(main())
