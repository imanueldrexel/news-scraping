"""QA read-only: why do tickers still sit on more than one entity after the apply?"""
import sys, os
sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv
load_dotenv(".env")
from sqlalchemy import text
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

with SQLAlchemyClient().get_session() as s:
    def q(sql, **p):
        return [tuple(r) for r in s.execute(text(sql), p).fetchall()]
    base = ("with d as (select ticker from entities where entity_type='ORGANIZATION' and ticker is not null "
            "group by 1 having count(*)>1) ")
    print("residual tickers:", q(base + "select count(*), count(*) filter (where ticker in (select ticker from listed_companies)) from d"))
    print("rows on them:", q(base + "select count(*) from entities e join d using(ticker) where e.entity_type='ORGANIZATION'"))
    print("sample listed:", q(base + "select e.ticker, e.entity_id, e.name, e.mention_count, e.created_at::date from entities e join d using(ticker) "
                              "where e.ticker in (select ticker from listed_companies) and e.entity_type='ORGANIZATION' order by e.ticker, e.mention_count desc limit 16"))
    print("sample unlisted:", q(base + "select e.ticker, e.entity_id, e.name, e.mention_count from entities e join d using(ticker) "
                                "where e.ticker not in (select ticker from listed_companies) order by e.ticker, e.mention_count desc limit 10"))
    print("residual rows created after batch start:", q(base + "select count(*) from entities e join d using(ticker) where e.created_at > now() - interval '12 hours'"))
