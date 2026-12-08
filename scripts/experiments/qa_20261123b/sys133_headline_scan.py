"""QA 2026-11-23b, SYS-133 AC2: does HEADLINE_SCAN (300 newest mentions) leave a page with fewer than 20 headlines
when older articles that name the entity in the title or L1 chunk exist? Top 60 persons/organisations, read-only."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
from newscrawler.web import entity_pages as ep

store = ep.EntityStore(SQLAlchemyClient())
top = store._all("SELECT entity_id, name, mention_count FROM entities WHERE entity_type IN ('PERSON','ORGANIZATION') "
                 "ORDER BY mention_count DESC LIMIT 60")
short = 0
for eid, name, n in top:
    pat = ep._names_pattern(store.names(eid))
    def named(rows):
        return [a for a in rows if pat.search(a.headline.casefold()) or pat.search((a.l1_text or "").casefold())]
    shown = len(named(store.recent_articles(eid, ep.HEADLINE_SCAN))[:ep.HEADLINES])
    if shown < ep.HEADLINES:
        deeper = len(named(store.recent_articles(eid, 5000))[:ep.HEADLINES])
        short += deeper > shown
        print(f"{eid:>7} {name[:40]:<40} mentions {n:>6}: page shows {shown}, a 5000-scan finds {deeper}")
print(f"entities of the top 60 shown fewer than 20 while 20 exist deeper: {short}")
