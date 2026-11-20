"""QA read-only (2026-11-20): KSEI holders (entity_relations source 'ksei') that are a listed company but were
not resolved to that company's issuer entity. A holder row counts when it has no ticker and its name ends in
TBK or holds a listed company's legal name with PT/Tbk/Persero stripped (normalise_org)."""
import os
import sys

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv  # noqa: E402
load_dotenv(".env")
from sqlalchemy import text  # noqa: E402

from newscrawler.core.entity_resolution import normalise_org  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

with SQLAlchemyClient().get_session() as s:
    s.execute(text("SET TRANSACTION READ ONLY"))
    legal = {normalise_org(r.legal_name): r.ticker for r in s.execute(text(
        "SELECT ticker, legal_name FROM listed_companies"))}
    holders = s.execute(text(
        "SELECT e.entity_id, e.name, e.ticker, count(*) n, array_agg(DISTINCT o.ticker) held "
        "FROM entity_relations r JOIN entities e ON e.entity_id = r.subject_id "
        "JOIN entities o ON o.entity_id = r.object_id "
        "WHERE r.source = 'ksei' AND e.entity_type = 'ORGANIZATION' GROUP BY 1, 2, 3")).fetchall()
    tbk = [h for h in holders if h.ticker is None and "TBK" in h.name.upper()]
    named = [h for h in holders if h.ticker is None and normalise_org(h.name) in legal]
    print("KSEI org holders: %d; with a ticker: %d" % (len(holders), sum(h.ticker is not None for h in holders)))
    print("no ticker, name has TBK: %d holders, %d relation rows" % (len(tbk), sum(h.n for h in tbk)))
    for h in sorted(tbk, key=lambda h: -h.n)[:20]:
        print("   ", h.entity_id, h.name, "->", h.held)
    print("no ticker, normalise_org name equals a listed legal name: %d" % len(named))
    for h in named[:20]:
        print("   ", h.entity_id, h.name, "= legal name of", legal[normalise_org(h.name)])
