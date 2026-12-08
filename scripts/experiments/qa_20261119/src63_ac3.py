"""SRC-63 AC3 (read-only): after the 2026-11-18 clear (watermark 463469), new OKEZONE rows must have published_at NULL."""
import sys, os
sys.path.insert(0, os.getcwd())
from dotenv import load_dotenv
load_dotenv(".env")
from sqlalchemy import text
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

with SQLAlchemyClient().get_session() as s:
    s.execute(text("SET TRANSACTION READ ONLY"))
    q = lambda sql: s.execute(text(sql)).fetchall()
    print("crawl_log OKEZONE since 11-18 16:00:", q("SELECT task, status, started_at, left(coalesce(error_msg,''),120) FROM crawl_log WHERE website='OKEZONE' AND started_at >= '2026-11-18 16:00' ORDER BY started_at"))
    print("AC3 query, all OKEZONE rows:", q("SELECT count(*) FROM sitemaps WHERE sources='OKEZONE' AND published_at IS NOT NULL")[0][0])
    print("AC3 query, above watermark:", q("SELECT count(*) FROM sitemaps WHERE sources='OKEZONE' AND published_at IS NOT NULL AND sitemap_id > 463469")[0][0])
    print("OKEZONE rows added above watermark (count, min, max):", tuple(q("SELECT count(*), min(sitemap_id), max(sitemap_id) FROM sitemaps WHERE sources='OKEZONE' AND sitemap_id > 463469")[0]))
    print("control, other sources above watermark (source, rows, with published_at):", q("SELECT sources, count(*), count(published_at) FROM sitemaps WHERE sitemap_id > 463469 AND sources<>'OKEZONE' GROUP BY 1 ORDER BY 2 DESC LIMIT 5"))
