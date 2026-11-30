#!/usr/bin/env python3
"""
SRC-67 (#555): run after scripts/repair_detik_published_at.py --apply (SRC-66). That repair moves DETIK
sitemaps.posted_at back a day for articles published from 17:00 WIB, but entity_mentions keep their own copy of
the date. This sets each DETIK mention's posted_at to its sitemap's posted_at; other sources are not touched.

A dry run is the default and writes nothing. --apply (after scripts/backup_db.py) updates in one transaction.
A re-run after it finds 0.

Usage:
    python scripts/repair_detik_mention_dates.py            # dry run
    python scripts/repair_detik_mention_dates.py --apply
"""
import argparse
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

STALE_SQL = text("""
    SELECT m.mention_id, s.sources, m.posted_at, s.posted_at AS sitemap_posted_at
    FROM entity_mentions m JOIN sitemaps s USING (sitemap_id)
    WHERE s.sources = 'DETIK' AND to_char(m.posted_at, 'YYYYMMDD')::int <> s.posted_at""")
UPDATE_SQL = text("""
    UPDATE entity_mentions m SET posted_at = v.day
    FROM unnest(CAST(:ids AS bigint[]), CAST(:days AS date[])) AS v(mention_id, day)
    WHERE m.mention_id = v.mention_id""")


def fixes(rows):
    """(mention_id, its sitemap's day) for each DETIK mention whose posted_at is another day."""
    out = []
    for r in rows:
        day = datetime.strptime(str(r.sitemap_posted_at), "%Y%m%d").date()
        if r.sources == "DETIK" and r.posted_at != day:
            out.append((r.mention_id, day))
    return out


def repair(session, apply: bool) -> int:
    """The number of DETIK mentions whose date is stale; with `apply`, also corrects them (the caller commits)."""
    stale = fixes(session.execute(STALE_SQL).fetchall())
    print(f"{len(stale)} DETIK entity_mentions whose posted_at is not their sitemap's posted_at")
    for mention_id, day in stale[:5]:
        print(f"  mention {mention_id} -> {day}")
    if not apply or not stale:
        if not apply:
            print("[dry-run] nothing written; run scripts/backup_db.py, then --apply.")
        return len(stale)
    updated = session.execute(UPDATE_SQL, {"ids": [m for m, _ in stale], "days": [d for _, d in stale]}).rowcount
    print(f"Updated {updated} mention(s).")
    return len(stale)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="correct the dates (default: dry run); back up first")
    args = parser.parse_args(argv)
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    with SQLAlchemyClient().get_session() as session:
        repair(session, args.apply)
        if args.apply:
            session.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
