"""QA read-only (2026-11-20): SYS-119 AC4 over the 2026-11-19 21:00 WIB extraction (crawl_log 7126,
14:00:52-14:29:40 UTC), the first run with the anchors loaded. Also: the same query 2 over the entities the
SYS-121 KSEI ingest created on 2026-11-20 (23:29:34 UTC on), which the next run's "created today" will count.
Query 1 at run time is rebuilt by putting back the tickers SYS-215's batch cleared afterwards."""
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv  # noqa: E402
load_dotenv(".env")
from sqlalchemy import text  # noqa: E402

from newscrawler.core.entity_resolution import normalise_org  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

RUN_START, RUN_END = "2026-11-19 14:00:52", "2026-11-19 14:29:41"
DAY0 = "2026-11-18 17:00:00"           # 2026-11-19 00:00 WIB
KSEI = "2026-11-19 23:29:34"
SYS215 = "merge-20261119232903-db9512"

with SQLAlchemyClient().get_session() as s:
    s.execute(text("SET TRANSACTION READ ONLY"))
    q = lambda sql, **p: [tuple(r) for r in s.execute(text(sql), p).fetchall()]  # noqa: E731
    print("run:", q("select log_id, status, article_count, started_at, finished_at from crawl_log where log_id=7126"))
    print("entities created during the run:", q("select entity_type, count(*) from entities where created_at "
                                                 "between :a and :b group by 1", a=RUN_START, b=RUN_END))
    print("ORG created during the run with a ticker now:", q(
        "select count(*) from entities where entity_type='ORGANIZATION' and ticker is not null and created_at "
        "between :a and :b", a=RUN_START, b=RUN_END))

    # Query 1 as of the end of the run: today's tickers plus the ones SYS-215 cleared after it.
    held = q("select e.entity_id, coalesce(e.ticker, nullif(r.old_ticker, '')) from entities e left join "
             "entity_ticker_removals r on r.entity_id = e.entity_id and r.batch_id = :b "
             "where e.entity_type='ORGANIZATION' and e.created_at <= :end", b=SYS215, end=RUN_END)
    by_t = defaultdict(list)
    for eid, t in held:
        if t:
            by_t[t].append(eid)
    shared = {t: v for t, v in by_t.items() if len(v) > 1}
    listed = {r[0] for r in q("select ticker from listed_companies")}
    new_ids = {r[0] for r in q("select entity_id from entities where created_at between :a and :b",
                               a=RUN_START, b=RUN_END)}
    print("QUERY 1 at run end (rebuilt): %d shared tickers, %d listed, %d involving a row the run created" % (
        len(shared), sum(t in listed for t in shared), sum(bool(set(v) & new_ids) for v in shared.values())))
    print("QUERY 1 now:", q("select count(*) from (select ticker from entities where ticker is not null "
                            "group by 1 having count(*) > 1) x"))

    rows = q("select entity_id, name, created_at from entities where entity_type='ORGANIZATION'")
    by = defaultdict(list)
    for eid, name, created in rows:
        by[normalise_org(name)].append((str(created), eid, name))
    for label, lo, hi in (("QUERY 2, created 2026-11-19 WIB", DAY0, "2026-11-19 17:00:00"),
                          ("QUERY 2, created during the run", RUN_START, RUN_END),
                          ("same check, KSEI ingest rows (2026-11-20)", KSEI, "9999")):
        hits = []
        for k, v in by.items():
            v.sort()
            for c, eid, name in v:
                if lo <= c < hi and any(o[0] < lo for o in v):
                    hits.append((eid, name, c, [o[2] for o in v if o[0] < lo][:2]))
        print("%s: %d" % (label, len(hits)))
        for h in hits[:15]:
            print("   ", h)
