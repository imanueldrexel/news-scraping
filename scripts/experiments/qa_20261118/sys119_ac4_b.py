"""QA read-only: were the anchors loaded before the 21:01 WIB run, and were tonight's new tickers earned?"""
import sys, os
sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv
load_dotenv(".env")
from sqlalchemy import text
from newscrawler.core.entity_resolution import resolve
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

RUN = "2026-11-18 14:01:03"
with SQLAlchemyClient().get_session() as s:
    q = lambda sql, **p: [tuple(r) for r in s.execute(text(sql), p).fetchall()]
    print("anchor loaded (UTC):", q("select min(refreshed_at), max(refreshed_at), count(*) from listed_companies"), "| run start (UTC):", RUN)
    anchors = {a: t for a, t in q("select normalized_alias, ticker from listed_company_aliases")}
    new = q("select entity_id, name, ticker, mention_count from entities where entity_type='ORGANIZATION' and created_at >= :r", r=RUN)
    withticker = [r for r in new if r[2]]
    unearned = [r for r in withticker if resolve(r[1], r[2], anchors).ticker != r[2]]
    print("new orgs:", len(new), "| with a ticker:", len(withticker), "| ticker NOT earned by the name:", len(unearned), unearned[:8])
    # model-written tickers of the kind the ticket named (name resolves tier 3) among new rows
    print("new orgs whose name resolves to a listed company but got no ticker:",
          len([r for r in new if not r[2] and resolve(r[1], None, anchors).tier in (1, 2)]))
