"""QA of SRC-75/76/77 AC4 (run: 1): the 2026-12-04 19:00 WIB scheduled crawl. Read-only.

For INEWS, ANTARANEWS, LIPUTAN6 it prints:
  - the evening crawl_log rows (sitemap + full_text) with status / article_count / error_msg;
  - the run's new sitemaps (the top `article_count` sitemap_ids of the source, checked to be
    contiguous with the run: the next-older row of the source must be from before the run);
  - listed URLs per posted_at day: the run's new rows, and all stored rows (11-27..12-04);
  - INEWS only: article ids (`/read/<id>/` or the last numeric path segment) repeated within the
    run's new rows, and how many also exist in older rows.

Usage: venv\\Scripts\\python.exe scripts/experiments/qa_2026-12-04/src75_77_ac4.py
"""
import collections
import os
import re
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env")
con = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST"), port=os.getenv("POSTGRES_DB_PORT"),
                       user=os.getenv("POSTGRES_DB_USER"), password=os.getenv("POSTGRES_DB_PASS"),
                       dbname=os.getenv("POSTGRES_DB_NAME"))
con.set_session(readonly=True)
cur = con.cursor()
RUN_START, RUN_END = "2026-12-04 11:55", "2026-12-04 14:00"   # naive UTC = 18:55-21:00 WIB
_ID = re.compile(r"/read/(\d+)/")

for src in ("INEWS", "ANTARANEWS", "LIPUTAN6"):
    print(f"=== {src}")
    cur.execute("""select log_id, task, status, article_count, coalesce(error_msg, '') from crawl_log
                   where website = %s and started_at between %s and %s order by started_at""",
                (src, RUN_START, RUN_END))
    rows = cur.fetchall()
    for r in rows:
        print("  crawl_log", r[0], r[1], r[2], "article_count", r[3], "error_msg", repr(r[4][:200]))
    n_new = next(r[3] for r in rows if r[1] == "sitemap")
    cur.execute("select sitemap_id, link, posted_at from sitemaps where sources = %s order by sitemap_id desc limit %s",
                (src, n_new + 1))
    got = cur.fetchall()
    new, older = got[:n_new], got[n_new:]
    print(f"  run's new sitemaps {len(new)} (ids {new[-1][0]}..{new[0][0]}); next-older id "
          f"{older[0][0] if older else None}")
    cur.execute("select count(*) from sitemaps where sitemap_id > %s and sitemap_id < %s",
                (older[0][0] if older else 0, new[-1][0]))
    print(f"  rows of any source between the next-older row and the run's first: {cur.fetchone()[0]}")
    per_day = collections.Counter(p for _, _, p in new)
    print("  run's new per posted_at day:", dict(sorted(per_day.items())[-8:]),
          f"(+{sum(v for k, v in per_day.items() if k < 20261127)} older than 11-27)")
    cur.execute("""select posted_at, count(*) from sitemaps where sources = %s and posted_at between 20261127 and 20261204
                   group by 1 order by 1""", (src,))
    print("  stored per posted_at day:", dict(cur.fetchall()))
    if src == "INEWS":
        ids = [m.group(1) for _, l, _ in new for m in [_ID.search(l)] if m]
        no_id = sum(1 for _, l, _ in new if not _ID.search(l))
        rep = {k: v for k, v in collections.Counter(ids).items() if v > 1}
        print(f"  article ids in new rows: {len(ids)} (links without /read/<id>/: {no_id}); repeated within run: {len(rep)}"
              + (f" e.g. {list(rep.items())[:5]}" if rep else ""))
        cur.execute("select link from sitemaps where sources = 'INEWS' and sitemap_id < %s", (new[-1][0],))
        old_ids = {m.group(1) for (l,) in cur.fetchall() for m in [_ID.search(l)] if m}
        print(f"  new-row ids already present in older INEWS rows: {len(set(ids) & old_ids)}")
        hosts = collections.Counter(re.match(r"https?://([^/]+)/", l).group(1) for _, l, _ in new)
        print("  hosts of new rows:", hosts.most_common(6))
