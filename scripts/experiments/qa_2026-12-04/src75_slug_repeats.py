"""QA of SRC-75 AC4: the 12-04 19:00 run's new INEWS rows (sitemap_id 539665..545641, all
www.inews.id): repeated article identity by slug (the last path segment) and by /read/<id>/,
within the run and against older INEWS rows. Read-only.
Usage: venv\Scripts\python.exe scripts/experiments/qa_2026-12-04/src75_slug_repeats.py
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


def slug(link):
    return link.split("?")[0].rstrip("/").rsplit("/", 1)[-1]


cur.execute("select sitemap_id, link from sitemaps where sources = 'INEWS' and sitemap_id between 539665 and 545641")
new = cur.fetchall()
c = collections.Counter(slug(l) for _, l in new)
rep = {k: v for k, v in c.items() if v > 1}
print(f"new rows {len(new)}; distinct slugs {len(c)}; slugs repeated within run {len(rep)}",
      list(rep.items())[:5])
read_ids = [m.group(1) for _, l in new for m in [re.search(r"/read/(\d+)/", l)] if m]
print(f"/read/<id>/ links in run {len(read_ids)}; repeated {sum(1 for v in collections.Counter(read_ids).values() if v > 1)}")
cur.execute("select link from sitemaps where sources = 'INEWS' and sitemap_id < 539665")
old = {slug(l) for (l,) in cur.fetchall()}
print(f"run slugs also in older INEWS rows: {len(set(c) & old)}")
