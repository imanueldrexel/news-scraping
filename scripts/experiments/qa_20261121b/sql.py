"""QA 2026-11-21 evening: run read-only SQL against production (newsaggregator)."""
import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from dotenv import load_dotenv
load_dotenv()
from sqlalchemy import text
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

with SQLAlchemyClient().get_session() as s:
    s.execute(text("SET TRANSACTION READ ONLY"))
    res = s.execute(text(sys.argv[1]))
    print(list(res.keys()))
    for r in res:
        print(tuple(r))
