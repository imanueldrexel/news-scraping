"""QA read-only: state of production after merge_entities --apply (SYS-117 AC5, SYS-119 AC4 query 1)."""
import sys, os
sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv
load_dotenv(".env")
from sqlalchemy import text
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

with SQLAlchemyClient().get_session() as s:
    def q(sql, **p):
        return [tuple(r) for r in s.execute(text(sql), p).fetchall()]
    print("batches:", q("select batch_id, count(*), sum(coalesce(array_length(repointed_mentions,1),0)), "
                        "sum(jsonb_array_length(deleted_mentions)) from entity_merges group by 1 order by max(merge_id) desc limit 3"))
    print("ticker removals:", q("select batch_id, count(*), count(*) filter (where undone_at is not null) from entity_ticker_removals group by 1"))
    print("ORG entities:", q("select count(*), count(ticker), sum(mention_count) from entities where entity_type='ORGANIZATION'"))
    print("all entities:", q("select entity_type, count(*) from entities group by 1 order by 1"))
    print("tickers on >1 entity:", q("select count(*) from (select ticker from entities where entity_type='ORGANIZATION' and ticker is not null group by 1 having count(*)>1) x"))
    print("mention_count != actual:", q("select count(*) from entities e where mention_count <> (select count(*) from entity_mentions m where m.entity_id=e.entity_id)"))
    print("orphan mentions:", q("select count(*) from entity_mentions m left join entities e using(entity_id) where e.entity_id is null"))
    print("dup mentions (entity,sitemap):", q("select count(*) from (select entity_id, sitemap_id from entity_mentions group by 1,2 having count(*)>1) x"))
    for t in ("BBRI", "PGAS", "BBCA", "GIAA"):
        print(t, q("select entity_id, name, ticker, mention_count from entities where entity_type='ORGANIZATION' and ticker=:t", t=t),
              "aliases:", q("select count(*) from entity_aliases a join entities e using(entity_id) where e.ticker=:t", t=t),
              "| tier3 rows with ticker removed:", q("select count(*) from entity_ticker_removals r join entities e using(entity_id) where r.old_ticker=:t and e.ticker is null", t=t))
