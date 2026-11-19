#!/usr/bin/env python3
"""
SYS-212 (#478) AC4: owner groups on the latest KSEI as_of in entity_relations (read-only). Prints the
size distribution (listed members per group), the five largest groups and the group of each of the
Adaro / Saratoga / Merdeka / Triputra tickers (one consortium-sized component, 14 listed, on the probe).

    venv\\Scripts\\python.exe scripts/experiments/report_owner_groups.py
"""
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.core.link_graph import Edge, build_groups  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

CONSORTIUM = ("AADI", "ADRO", "SRTG", "MDKA", "TAPG", "DSNG")


def main() -> int:
    with SQLAlchemyClient().get_session() as session:
        as_of = session.execute(text("SELECT max(as_of) FROM entity_relations WHERE source = 'ksei'")).scalar()
        if as_of is None:
            print("no KSEI rows in entity_relations (load one with scripts/ingest_ksei_ownership.py --apply)")
            return 1
        edges = [Edge(r.subject_id, r.object_id, float(r.stake_pct), r.holder_kind) for r in session.execute(text(
            "SELECT subject_id, object_id, stake_pct, holder_kind FROM entity_relations "
            "WHERE source = 'ksei' AND as_of = :d"), {"d": as_of})]
        names = {r.entity_id: (r.ticker, r.name) for r in session.execute(text(
            "SELECT entity_id, ticker, name FROM entities WHERE entity_id = ANY(:i)"),
            {"i": list({e.holder for e in edges} | {e.issuer for e in edges})})}
    result = build_groups(edges)
    listed = {e.issuer for e in edges}
    sizes = [len(g & listed) for g in result.groups]
    print("as_of %s: %d edges, %d groups, %d with >= 3 listed, %d issuers grouped, %d edge(s) removed by the split"
          % (as_of, len(edges), len(result.groups), sum(s >= 3 for s in sizes), sum(sizes), len(result.removed)))
    print("listed members -> groups: %s" % dict(sorted(Counter(sizes).items())))
    for k, group in enumerate(result.groups[:5], 1):
        tickers = sorted(names[n][0] or "?" for n in group & listed)
        holders = sorted(names[n][1] for n in group - listed)
        print("#%d  %d listed: %s\n    unlisted holders: %s" % (k, len(tickers), " ".join(tickers), "; ".join(holders)))
    by_ticker = {names[n][0]: k for k, g in enumerate(result.groups, 1) for n in g if names[n][0]}
    print("consortium check: %s" % ", ".join("%s -> group #%s" % (t, by_ticker.get(t, "none")) for t in CONSORTIUM))
    for e in result.removed:
        print("removed: %s -> %s %.2f%% %s" % (names[e.holder][1], names[e.issuer][0], e.stake_pct, e.holder_kind))
    return 0


if __name__ == "__main__":
    sys.exit(main())
