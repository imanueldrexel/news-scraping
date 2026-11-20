"""QA of SYS-217 (#486) AC3, read-only on production: report_owner_groups.py prints the five largest groups only, so
this checks EVERY group of the latest KSEI as_of, with the same edges and build_groups: no group lists a Kejaksaan
holder, and HOME, JSKY, KBRI, NUSA, POLA, POOL, SMRU, TRAM are not all in one group.

    venv\\Scripts\\python.exe scripts/experiments/qa_20261121/sys217_ac3_all_groups.py
"""
import os
import sys

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv
load_dotenv()

from sqlalchemy import text  # noqa: E402

from newscrawler.core.link_graph import Edge, build_groups  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

EIGHT = ("HOME", "JSKY", "KBRI", "NUSA", "POLA", "POOL", "SMRU", "TRAM")

with SQLAlchemyClient().get_session() as session:
    as_of = session.execute(text("SELECT max(as_of) FROM entity_relations WHERE source = 'ksei'")).scalar()
    rows = session.execute(text(
        "SELECT r.subject_id, r.object_id, r.stake_pct, r.holder_kind, e.name FROM entity_relations r "
        "JOIN entities e ON e.entity_id = r.subject_id WHERE r.source = 'ksei' AND r.as_of = :d"), {"d": as_of}).fetchall()
    edges = [Edge(r.subject_id, r.object_id, float(r.stake_pct), r.holder_kind) for r in rows]
    ids = list({e.holder for e in edges} | {e.issuer for e in edges})
    names = {r.entity_id: (r.ticker, r.name) for r in session.execute(text(
        "SELECT entity_id, ticker, name FROM entities WHERE entity_id = ANY(:i)"), {"i": ids})}
kej = [(r.name, r.holder_kind, float(r.stake_pct)) for r in rows if "KEJAKSAAN" in r.name.upper()]
kej_ids = {r.subject_id for r in rows if "KEJAKSAAN" in r.name.upper()}
result = build_groups(edges)
print("as_of", as_of, "edges", len(edges), "groups", len(result.groups))
print("Kejaksaan stakes by holder_kind:", sorted({(n[:60], k) for n, k, _ in kej}))
print("groups listing a Kejaksaan holder:", sum(1 for g in result.groups if g & kej_ids))
by_ticker = {}
for k, g in enumerate(result.groups, 1):
    for n in g:
        if names[n][0]:
            by_ticker[names[n][0]] = k
print("eight tickers -> group:", {t: by_ticker.get(t) for t in EIGHT})
shared = {by_ticker.get(t) for t in EIGHT}
print("all eight in one group:", len(shared) == 1 and None not in shared)
