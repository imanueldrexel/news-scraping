"""QA read-only: SYS-119 AC4 after the 2026-11-18 21:00 extraction (and the later SYS-117 apply)."""
import sys, os
sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv
load_dotenv(".env")
from collections import defaultdict
from sqlalchemy import text
from newscrawler.core.entity_resolution import normalise_org
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

with SQLAlchemyClient().get_session() as s:
    q = lambda sql, **p: [tuple(r) for r in s.execute(text(sql), p).fetchall()]
    print("entities cols:", [r[0] for r in q("select column_name from information_schema.columns where table_name='entities'")])
    print("crawl_log cols:", [r[0] for r in q("select column_name from information_schema.columns where table_name='crawl_log'")])
    print("extract runs:", q("select started_at, status, left(coalesce(error_msg,''),200) from crawl_log where task='extract_knowledge' order by started_at desc limit 3"))
    for t in ("listed_companies", "listed_company_aliases"):
        cols = [r[0] for r in q("select column_name from information_schema.columns where table_name=:t", t=t)]
        ts = [c for c in cols if c in ("created_at", "loaded_at", "updated_at")]
        print(t, cols, q("select %s from %s" % (", ".join("min(%s), max(%s)" % (c, c) for c in ts), t)) if ts else "no timestamp")
    RUN = "2026-11-18 14:01:03"
    print("entities created since run start:", q("select entity_type, count(*) from entities where created_at >= :r group by 1", r=RUN))
    # query 2: ORG entities created today whose normalise_org name equals an older entity's
    rows = q("select entity_id, name, created_at, ticker from entities where entity_type='ORGANIZATION'")
    by = defaultdict(list)
    for eid, name, created, ticker in rows:
        by[normalise_org(name)].append((created, eid, name, ticker))
    day0 = "2026-11-17 17:00:00"   # 2026-11-18 00:00 WIB
    hits = []
    for k, v in by.items():
        v.sort(key=lambda x: x[0])
        for i, (c, eid, name, t) in enumerate(v):
            if str(c) >= day0 and any(str(o[0]) < day0 for o in v[:i] if o[1] != eid):
                hits.append((eid, name, str(c)))
    print("QUERY 2 (new today, same normalise_org as an older entity), post-merge:", len(hits), hits[:10])
    print("QUERY 1 (tickers on >1 entity):", q("select count(*), count(*) filter (where ticker in (select ticker from listed_companies)) from (select ticker from entities where entity_type='ORGANIZATION' and ticker is not null group by 1 having count(*)>1) x"))
    # what tonight's run created that the merge then folded away (the merge ledger keeps the deleted rows)
    led = q("select merged_entity->>'name', merged_entity->>'created_at', survivor_id, (merged_entity->>'ticker') from entity_merges where batch_id like 'merge-20261118%' and (merged_entity->>'created_at')::timestamp >= :r", r=RUN)
    print("rows created by tonight's run and folded away by the merge:", len(led), led[:12])
    tot = q("select count(*) from entity_merges where batch_id like 'merge-20261118%'")[0][0]
    print("of", tot, "merged-away rows in the batch")
