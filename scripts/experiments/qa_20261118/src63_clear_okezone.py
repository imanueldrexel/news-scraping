"""SRC-63 AC3 (owner-approved 2026-11-18, backup newsaggregator_20261118T154445Z.dump): NULL OKEZONE published_at."""
import sys, os
sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv
load_dotenv(".env")
from sqlalchemy import text
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

with SQLAlchemyClient().get_session() as s:
    one = lambda sql: s.execute(text(sql)).fetchone()
    before = one("SELECT count(*), max(sitemap_id) FROM sitemaps WHERE sources='OKEZONE' AND published_at IS NOT NULL")
    others = one("SELECT count(*) FROM sitemaps WHERE sources<>'OKEZONE' AND published_at IS NOT NULL")
    print("before: okezone with published_at =", tuple(before), "| other sources with it =", others[0])
    n = s.execute(text("UPDATE sitemaps SET published_at = NULL WHERE sources='OKEZONE' AND published_at IS NOT NULL")).rowcount
    if n != before[0]:
        s.rollback(); sys.exit("rolled back: updated %d, expected %d" % (n, before[0]))
    s.commit()
    after = one("SELECT count(*) FROM sitemaps WHERE sources='OKEZONE' AND published_at IS NOT NULL")
    others2 = one("SELECT count(*) FROM sitemaps WHERE sources<>'OKEZONE' AND published_at IS NOT NULL")
    print("updated:", n, "| after: okezone with published_at =", after[0], "| other sources with it =", others2[0], "(unchanged)" if others2[0] == others[0] else "(CHANGED)")
    print("watermark: next OKEZONE crawl must add 0 rows above sitemap_id", one("SELECT max(sitemap_id) FROM sitemaps")[0])
