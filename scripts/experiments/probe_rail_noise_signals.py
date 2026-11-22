#!/usr/bin/env python3
"""
SYS-228 research: which measurable signals of a co-mention pair's shared articles separate the pairs labelled
hub-noise from the meaningful ones in reports/SYS-228-rail/labels.csv?

    venv\\Scripts\\python.exe scripts/experiments/probe_rail_noise_signals.py

For each labelled pair it reads the shared articles of the last 90 days and prints, per signal, its AUC against
the hub-noise label (1.0 = noise always scores higher, 0.5 = no signal) and the mean for each class. Read only.
"""
import csv
import json
import os
import re
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

LABELS = os.path.join(ROOT, "reports", "SYS-228-rail", "labels.csv")
ANCHORS = os.path.join(ROOT, "data", "comention_anchors.json")
CROWDED = 20


def auc(pos, neg):
    """P(a noise pair scores above a meaningful one), ties count half (Mann-Whitney)."""
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def head_key(headline):
    return " ".join(re.findall(r"\w+", headline.lower())[:6])


def features(session, a, b, names, start):
    rows = session.execute(text(
        "SELECT s.sitemap_id, s.headline, s.sources, "
        "(SELECT count(*) FROM entity_mentions x WHERE x.sitemap_id = s.sitemap_id) AS n_ent, "
        "(SELECT count(*) FROM entity_mentions x JOIN entities e USING (entity_id) "
        " WHERE x.sitemap_id = s.sitemap_id AND e.entity_type = 'ORGANIZATION') AS n_org "
        "FROM entity_mentions m1 JOIN entity_mentions m2 ON m2.sitemap_id = m1.sitemap_id AND m2.entity_id = :b "
        "JOIN sitemaps s ON s.sitemap_id = m1.sitemap_id "
        "WHERE m1.entity_id = :a AND m1.posted_at >= :start"), {"a": a, "b": b, "start": start}).fetchall()
    n = len(rows) or 1
    heads = [(r.headline or "").lower() for r in rows]
    na, nb = names[a].lower(), names[b].lower()
    return {
        "mean_entities": sum(r.n_ent for r in rows) / n,
        "mean_orgs": sum(r.n_org for r in rows) / n,
        "share_crowded_%d+" % CROWDED: sum(r.n_ent >= CROWDED for r in rows) / n,
        "share_digit_headline": sum(bool(re.match(r"^\d+\s", h)) for h in heads) / n,
        "1-distinct_headline_ratio": 1 - len({head_key(h) for h in heads}) / n,
        "1-share_either_in_headline": 1 - sum(na in h or nb in h for h in heads) / n,
        "1-resource_alloc_per_article": 1 - sum(1 / max(r.n_ent - 1, 1) for r in rows) / n,
    }


def main():
    with open(LABELS, encoding="utf-8") as f:
        labelled = list(csv.DictReader(f))
    with open(ANCHORS, encoding="utf-8") as f:
        anchors = {x["name"]: x["entity_id"] for x in json.load(f)["anchors"]}
    start = date.today() - timedelta(days=90)
    out = []
    with SQLAlchemyClient().get_session() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        for name, eid0 in anchors.items():
            eid = session.execute(text(
                "SELECT COALESCE((SELECT survivor_id FROM entity_merges WHERE undone_at IS NULL "
                "AND (merged_entity->>'entity_id')::bigint = :e ORDER BY merge_id DESC LIMIT 1), :e)"),
                {"e": eid0}).scalar()
            top = session.execute(text(
                "SELECT CASE WHEN c.entity_a = :e THEN c.entity_b ELSE c.entity_a END AS other, e.name "
                "FROM entity_comentions c JOIN entities e ON e.entity_id = "
                "CASE WHEN c.entity_a = :e THEN c.entity_b ELSE c.entity_a END "
                "WHERE :e IN (c.entity_a, c.entity_b) ORDER BY c.npmi DESC, e.entity_id LIMIT 10"),
                {"e": eid}).fetchall()
            rows = [r for r in labelled if r["anchor"] == name]
            anchor_name = session.execute(text("SELECT name FROM entities WHERE entity_id = :e"), {"e": eid}).scalar()
            for r, t in zip(rows, top):
                assert r["other"] == t.name, (name, r["other"], t.name)
                f = features(session, eid, t.other, {eid: anchor_name, t.other: t.name}, start)
                f["noise"] = r["label (meaningful / hub-noise)"] == "hub-noise"
                f["reason"] = r["reason"]
                out.append(f)
    noise = [f for f in out if f["noise"]]
    good = [f for f in out if not f["noise"]]
    print("pairs %d: hub-noise %d, meaningful %d" % (len(out), len(noise), len(good)))
    print("%-34s %6s %10s %10s" % ("signal (higher = noisier)", "AUC", "noise", "meaningful"))
    for k in [k for k in out[0] if k not in ("noise", "reason")]:
        p, q = [f[k] for f in noise], [f[k] for f in good]
        print("%-34s %6.3f %10.3f %10.3f" % (k, auc(p, q), sum(p) / len(p), sum(q) / len(q)))
    print("\nby reason (mean of each signal):")
    for reason in sorted({f["reason"] for f in noise}):
        fs = [f for f in noise if f["reason"] == reason]
        print("  %-8s n=%2d " % (reason, len(fs)) + " ".join(
            "%s=%.2f" % (k.split("_")[-1] if not k.startswith("1-") else k[2:12], sum(f[k] for f in fs) / len(fs))
            for k in out[0] if k not in ("noise", "reason")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
