"""QA of SYS-276 AC3: recount headline-anchored tier-A articles per source with
probe_tier_rules.py's own set-based matcher (lines 76-83), over every registered
source, posted_at 20261101..20261130 inclusive, and print counts/shares to compare
with e2_freshness_verdict.py. Read-only.

Usage: venv\\Scripts\\python.exe scripts/experiments/qa_2026-12-04/sys276_tier_a_recount.py
"""
import collections
import os
import re
import sys
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "scripts" / "experiments"), str(ROOT)]
import probe_mover_coverage as m  # noqa: E402
from newscrawler.domain.entities.extraction.website_name import WebsiteName  # noqa: E402

load_dotenv(ROOT / ".env")
con = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST"), port=os.getenv("POSTGRES_DB_PORT"),
                       user=os.getenv("POSTGRES_DB_USER"), password=os.getenv("POSTGRES_DB_PASS"),
                       dbname=os.getenv("POSTGRES_DB_NAME"))
con.set_session(readonly=True)
cur = con.cursor()
cur.execute("select ticker from listed_companies where delisting_date is null")
valid = {r[0] for r in cur.fetchall()}
cur.execute("select ticker, alias from listed_company_aliases where kind in ('legal','short')")
aliases = collections.defaultdict(set)
for t, al in cur.fetchall():
    n = m.norm(al)
    if len(n) >= 6 and " " in n:
        aliases[t].add(n)
registered = [w.value for w in WebsiteName]
cur.execute("""select s.sources, s.headline, a.extracted_text from sitemaps s join articles a using(sitemap_id)
               where s.posted_at >= 20261101 and s.posted_at <= 20261130 and s.sources = any(%s)""",
            (registered,))
counts = collections.Counter()
for src, head, body in cur.fetchall():
    head, body = head or "", body or ""
    ctx = bool(m.CTX.search(body)) or bool(m.CTX.search(head))
    ht = {tok for tok in set(re.findall(r"\b[A-Z]{4}\b", head)) if tok in valid and ctx}
    nh = " " + m.norm(head) + " "
    ht |= {t for t, names in aliases.items() if any(" " + n + " " in nh for n in names)}
    if ht:
        counts[src] += 1
total = sum(counts.values())
print(f"registered={len(registered)} total={total}")
for src, c in counts.most_common():
    print(f"{src:14s} {c:6d} {c / total:7.2%}")
