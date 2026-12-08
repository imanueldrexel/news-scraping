#!/usr/bin/env python3
"""
SRC-66 (#547): DETIK's sitemaps write WIB wall-clock time labelled +00:00, so every DETIK published_at stored before
the crawler fix is 7 h late, and an article published from 17:00 WIB carries the next day's posted_at.

For DETIK rows up to LAST_MISLABELLED_SITEMAP_ID (the sitemaps sequence when the fix was committed; every later row
was parsed by the fixed crawler) it shifts sitemaps.published_at by -7 h and sets sitemaps.posted_at and
articles.meta_data.posted_at to the WIB date of the shifted instant.

A dry run is the default and writes nothing. --apply (after scripts/backup_db.py) updates in one transaction with a
crawl_log row (website DETIK, task repair_published_at): that row is how a re-run knows the shift is done, since a
shifted published_at looks like any other. FAISS docstore dates are left to scripts/repair_faiss_posted_at.py.

Usage:
    python scripts/repair_detik_published_at.py            # dry run
    python scripts/repair_detik_published_at.py --apply
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

LAST_MISLABELLED_SITEMAP_ID = 516772
TASK = "repair_published_at"
_SHIFTED = "(s.published_at - interval '7 hours')"
_SHIFTED_DAY = f"to_char({_SHIFTED} AT TIME ZONE 'Asia/Jakarta', 'YYYYMMDD')::int"
_ROWS = "s.sources = 'DETIK' AND s.published_at IS NOT NULL AND s.sitemap_id <= :cutoff"

DONE_SQL = text("SELECT log_id, finished_at FROM crawl_log WHERE website = 'DETIK' AND task = :task "
                "AND status = 'completed' ORDER BY log_id DESC LIMIT 1")
COUNT_SQL = text(f"""
    SELECT count(*) AS published_at_rows,
           count(*) FILTER (WHERE {_SHIFTED_DAY} <> s.posted_at) AS posted_at_rows,
           (SELECT count(*) FROM articles a JOIN sitemaps s USING (sitemap_id)
             WHERE {_ROWS} AND (a.meta_data->>'posted_at')::bigint <> {_SHIFTED_DAY}) AS article_rows
    FROM sitemaps s WHERE {_ROWS}""")
SAMPLE_SQL = text(f"SELECT s.sitemap_id, s.published_at, {_SHIFTED} AS new_published_at, s.posted_at, "
                  f"{_SHIFTED_DAY} AS new_posted_at FROM sitemaps s WHERE {_ROWS} AND {_SHIFTED_DAY} <> s.posted_at "
                  "ORDER BY s.sitemap_id DESC LIMIT 5")
# AC4's figure as it will read after the shift (rows past the cutoff are already right).
PROJECTED_SQL = text(f"""
    SELECT round(100.0 * avg(((CASE WHEN s.sitemap_id <= :cutoff THEN {_SHIFTED} ELSE s.published_at END)
                              AT TIME ZONE 'UTC' > s.last_crawl_attempt)::int), 1)
    FROM sitemaps s WHERE s.sources = 'DETIK' AND s.last_crawl_attempt IS NOT NULL""")
ARTICLES_SQL = text(f"""
    UPDATE articles a SET meta_data = jsonb_set(a.meta_data, '{{posted_at}}', to_jsonb({_SHIFTED_DAY}))
    FROM sitemaps s WHERE a.sitemap_id = s.sitemap_id AND {_ROWS}
      AND (a.meta_data->>'posted_at')::bigint <> {_SHIFTED_DAY}""")
SITEMAPS_SQL = text(f"""
    UPDATE sitemaps s SET published_at = {_SHIFTED}, posted_at = {_SHIFTED_DAY} WHERE {_ROWS}""")
LOG_SQL = text("INSERT INTO crawl_log (website, task, status, article_count, error_msg, finished_at) "
               "VALUES ('DETIK', :task, 'completed', :n, :note, now()) RETURNING log_id")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="shift the rows (default: dry run); back up first")
    args = parser.parse_args(argv)
    cutoff = {"cutoff": LAST_MISLABELLED_SITEMAP_ID}

    with SQLAlchemyClient().get_session() as session:
        done = session.execute(DONE_SQL, {"task": TASK}).fetchone()
        if done:
            print(f"0 DETIK rows to shift: applied by crawl_log {done.log_id} at {done.finished_at}.")
            return 0
        counts = session.execute(COUNT_SQL, cutoff).fetchone()
        print(f"DETIK rows to shift by -7 h (sitemap_id <= {LAST_MISLABELLED_SITEMAP_ID}): "
              f"sitemaps.published_at {counts.published_at_rows}, sitemaps.posted_at {counts.posted_at_rows}, "
              f"articles.meta_data.posted_at {counts.article_rows}")
        for r in session.execute(SAMPLE_SQL, cutoff).fetchall():
            print(f"  sitemap {r.sitemap_id}: {r.published_at} -> {r.new_published_at}, "
                  f"posted_at {r.posted_at} -> {r.new_posted_at}")
        print(f"After the shift, {session.execute(PROJECTED_SQL, cutoff).scalar()}% of fetched DETIK rows "
              "would read as published after their fetch")
        if not args.apply:
            print("[dry-run] nothing written; run scripts/backup_db.py, then --apply.")
            return 0
        articles = session.execute(ARTICLES_SQL, cutoff).rowcount
        sitemaps = session.execute(SITEMAPS_SQL, cutoff).rowcount
        note = (f"SRC-66: shifted {sitemaps} DETIK sitemaps (<= {LAST_MISLABELLED_SITEMAP_ID}) by -7 h; "
                f"{articles} articles' meta_data.posted_at reset")
        log_id = session.execute(LOG_SQL, {"task": TASK, "n": sitemaps, "note": note}).scalar()
        session.commit()
    print(f"{note}; crawl_log {log_id}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
