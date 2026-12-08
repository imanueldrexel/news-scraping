"""QA 2026-11-23b, SYS-133 AC5: per-read time of EntityStore for entities the timing script did not visit
(mention ranks 11..20), i.e. cold pages. Read-only (PGOPTIONS)."""
import os, sys, time
from datetime import date, timedelta
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))
from sqlalchemy import text
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
from newscrawler.web import entity_pages as ep
from newscrawler.core.comentions import WINDOW_DAYS

store = ep.EntityStore(SQLAlchemyClient())
top = store._all("SELECT entity_id, name FROM entities WHERE entity_type IN ('PERSON','ORGANIZATION') "
                 "ORDER BY mention_count DESC OFFSET 10 LIMIT 10")
today = date.today()
for eid, name in top:
    t = {}
    def tm(k, f):
        s = time.perf_counter(); r = f(); t[k] = (time.perf_counter() - s) * 1000; return r
    tm("names", lambda: store.names(eid))
    tm("weekly", lambda: store.weekly_mentions(eid, today - timedelta(weeks=26)))
    tm("recent300", lambda: store.recent_articles(eid, ep.HEADLINE_SCAN))
    pairs = tm("pairs", lambda: store.comention_pairs(eid, ep.RAIL_SIZE))
    tm("shared", lambda: store.shared_articles(eid, [p.entity_id for p in pairs], today - timedelta(days=WINDOW_DAYS)))
    s = time.perf_counter(); ep.page(store, eid, today); total2 = (time.perf_counter() - s) * 1000
    print(f"{eid:>7} {name[:28]:<28} " + " ".join(f"{k}={v:6.0f}" for k, v in t.items())
          + f"  cold_sum={sum(t.values()):6.0f}  page_again={total2:5.0f} ms")
