"""SYS-219 (#488) read-only probe: which KSEI holders whose name has TBK stay without a ticker under the fixed
holder path. Anchors come from the committed listed_company_aliases.csv (what production has after a reload),
entity aliases and organisations from the database (read-only). Nothing is written.

Usage: venv\Scripts\python.exe scripts/experiments/sys219/probe_holder_resolution.py [data/ksei/<file>.xlsx]
"""
import csv
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core.entity_normalizer import EntityNormalizer  # noqa: E402
from newscrawler.core.entity_resolution import normalise_org  # noqa: E402
from newscrawler.core.ksei_ownership import compact_anchors, holder_kind, holder_ticker, read_holdings  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E402
    SQLAlchemyKnowledgeDataSource)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "data", "ksei", "peng-2026-10-00029-satu-persen.xlsx")
with open(os.path.join(ROOT, "newscrawler", "core", "reference", "listed_company_aliases.csv"), encoding="utf-8") as f:
    anchors = {normalise_org(r["alias"]): r["ticker"] for r in csv.DictReader(l for l in f if not l.startswith("#"))}
compact = compact_anchors(anchors)
ds = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())
aliases, tickers = ds.load_alias_map(), ds.load_ticker_entities()
ticker_of = {v: k for k, v in tickers.items()}
normalizer = EntityNormalizer()

seen, alias_won, unresolved = set(), [], []
for h in read_holdings(path):
    if h.classification == "Individual" or "TBK" not in h.holder.upper() or h.holder in seen:
        continue
    seen.add(h.holder)
    via_alias = normalizer.resolve_alias(h.holder, aliases)
    ticker = holder_ticker(h.holder, anchors, compact)
    if via_alias is not None and ticker_of.get(via_alias) != ticker:
        alias_won.append((h.holder, via_alias, ticker_of.get(via_alias), ticker))
    elif via_alias is None and ticker is None:
        unresolved.append((h.holder, holder_kind(h.holder, h.flag)))
print("org holders with TBK in the name: %d" % len(seen))
print("an entity alias decides first and disagrees with the anchor ticker: %d" % len(alias_won))
for row in alias_won:
    print("   ", row)
print("no ticker: %d" % len(unresolved))
for name, kind in sorted(unresolved):
    print("    %-10s %s" % (kind, name))
