"""QA of SYS-276 AC2/AC3: for the undated links in the two freshness reports, how many
exist in sitemaps by exact link, by link without query/trailing slash, and how many of
those carry published_at. Read-only.

Usage: venv\\Scripts\\python.exe scripts/experiments/qa_2026-12-04/sys276_undated_join_check.py
"""
import json
import os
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


def stem(u):
    return u.split("?")[0].split("#")[0].rstrip("/").replace("http://", "https://").replace("://www.", "://")


for src in ("INVESTORID", "EMITENNEWS"):
    links = set()
    for day in ("2026-11-30", "2026-12-01"):
        doc = json.load(open(ROOT / "reports" / f"sitemap_freshness_{day}.json", encoding="utf-8"))
        links |= {it[0] for it in doc["items"][src] if it[3] in (None, "None", "")}
    cur.execute("select link, published_at from sitemaps where link = any(%s)", (sorted(links),))
    exact = cur.fetchall()
    cur.execute("select link, published_at from sitemaps where sources = %s and posted_at >= 20261129",
                (src,))
    by_stem = {stem(l): p for l, p in cur.fetchall()}
    fuzzy = [l for l in links if stem(l) in by_stem]
    print(f"{src}: undated links {len(links)}; exact in sitemaps {len(exact)} "
          f"(with published_at {sum(p is not None for _, p in exact)}); "
          f"stem match {len(fuzzy)} (with published_at {sum(by_stem[stem(l)] is not None for l in fuzzy)}); "
          f"sample {sorted(links)[:2]}")
