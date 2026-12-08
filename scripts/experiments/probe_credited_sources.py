#!/usr/bin/env python3
"""
Rail v2 (owner 2026-11-23): which organisations appear mostly as a credited source ("dilansir Reuters",
"mengutip CNN")? Owner rule: a news agency or credited outlet stays an entity but gets no co-mention rail and is on
no other entity's rail, because it co-occurs with every story it is credited on.

    venv\\Scripts\\python.exe scripts/experiments/probe_credited_sources.py [--write]

For the 600 most-mentioned organisations of the last 90 days it samples 60 recent articles each and measures the
share whose text credits the organisation (a credit verb right before one of its names). --write freezes the ones at
or above CREDIT_SHARE into data/rail_eval/credited_sources.json. Read only.
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

OUT = os.path.join(ROOT, "data", "rail_eval", "credited_sources.json")
TOP, SAMPLE, CREDIT_SHARE = 600, 60, 0.15
# reviewed once, 2026-11-23, before the held-out test: above the line but not a news or data publisher
NOT_PUBLISHERS = {"Logam Mulia"}
CREDIT = r"(?:dilansir|melansir|mengutip|dikutip|seperti dilaporkan|dilaporkan|seperti diberitakan|lapor)" \
         r"(?:\s+(?:dari|oleh|kantor berita|media|laman|situs))*\s+"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    rows = []
    with SQLAlchemyClient().get_session() as s:
        s.execute(text("SET TRANSACTION READ ONLY"))
        orgs = s.execute(text(
            "SELECT m.entity_id, e.name, count(*) AS n FROM entity_mentions m JOIN entities e USING (entity_id) "
            "WHERE m.posted_at >= current_date - 90 AND e.entity_type = 'ORGANIZATION' "
            "GROUP BY 1, 2 ORDER BY n DESC LIMIT :k"), {"k": TOP}).fetchall()
        for o in orgs:
            forms = {o.name} | {r[0] for r in s.execute(text(
                "SELECT alias_name FROM entity_aliases WHERE entity_id = :e LIMIT 20"), {"e": o.entity_id})}
            forms = sorted((f for f in forms if len(f) >= 2), key=len, reverse=True)
            pat = re.compile(CREDIT + "(?:" + "|".join(re.escape(f) for f in forms) + r")\b", re.I)
            texts = [r[0] or "" for r in s.execute(text(
                "SELECT a.extracted_text FROM entity_mentions m JOIN articles a ON a.articles_id = m.article_id "
                "WHERE m.entity_id = :e AND m.posted_at >= current_date - 90 ORDER BY m.mention_id DESC LIMIT :k"),
                {"e": o.entity_id, "k": SAMPLE})]
            share = sum(bool(pat.search(t)) for t in texts) / max(len(texts), 1)
            rows.append({"entity_id": o.entity_id, "name": o.name, "mentions_90d": o.n, "credit_share": round(share, 3)})
    rows.sort(key=lambda r: -r["credit_share"])
    for r in rows[:60]:
        print("%-44s %6d  %.2f" % (r["name"][:44], r["mentions_90d"], r["credit_share"]))
    kept = [r for r in rows if r["credit_share"] >= CREDIT_SHARE and r["name"] not in NOT_PUBLISHERS]
    print("%d of %d organisations at credit share >= %.2f" % (len(kept), len(rows), CREDIT_SHARE))
    if args.write:
        if os.path.exists(OUT):
            print("%s exists: the list is frozen before the held-out test" % OUT)
            return 1
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump({"credit_share_min": CREDIT_SHARE, "sources": kept}, f, ensure_ascii=False, indent=1)
        print("wrote %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
