"""QA 2026-11-23b, SYS-229: the groups both production readers build (newsletter get_group_news_rows, /entitas
EntityStore.ksei_edges) on the live DB, read-only: GIAA's and BRIS's groups and the largest group."""
import os, sys
from datetime import date
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))
from newscrawler.core.link_graph import Edge, build_groups
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_newsletter_data_source import \
    SQLAlchemyNewsletterDataSource
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
from newscrawler.web.entity_pages import EntityStore

client = SQLAlchemyClient()
rows = SQLAlchemyNewsletterDataSource(client).get_group_news_rows(date.today(), date.today())
store = EntityStore(client)
ticker_of = {eid: t for eid, (n, t) in store.listed_entities(sorted({e[1] for e in rows["edges"]})).items()}
for label, edges in (("newsletter", rows["edges"]), ("entitas", store.ksei_edges())):
    groups = [sorted(ticker_of[n] for n in g if n in ticker_of) for g in build_groups([Edge(*e) for e in edges]).groups]
    giaa = next((g for g in groups if "GIAA" in g), [])
    bris = next((g for g in groups if "BRIS" in g), [])
    print(f"{label:<10} edge tuple len {len(edges[0])}; GIAA group {giaa}; BRIS group has BBRI,BMRI: "
          f"{'BBRI' in bris and 'BMRI' in bris}; largest {max(len(g) for g in groups)} listed")
