"""QA 2026-11-23b, SYS-133 AC5: shared buffers each entity-page read touches (EXPLAIN ANALYZE BUFFERS, read-only).
A cold page reads these from disk; the count is the same on every run."""
import os, re, sys
from datetime import date, timedelta
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))
from sqlalchemy import text
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
from newscrawler.web import entity_pages as ep

captured = []
class Spy(ep.EntityStore):
    def _all(self, sql, **params):
        captured.append((sql, params)); return super()._all(sql, **params)
store = Spy(SQLAlchemyClient())
for eid in [int(a) for a in sys.argv[1:]] or [38, 840, 467]:
    captured.clear()
    ep.page(store, eid, date.today())
    with store.client.get_session() as s:
        for sql, params in captured:
            plan = "\n".join(r[0] for r in s.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + sql), params))
            top = re.search(r"Buffers: shared ([^\n]+)", plan)
            ms = re.search(r"Execution Time: ([\d.]+)", plan)
            print(f"{eid:>6} {sql.split('FROM')[1].split()[0][:22]:<22} buffers {top.group(1) if top else '-':<28} "
                  f"exec {ms.group(1) if ms else '-'} ms")
