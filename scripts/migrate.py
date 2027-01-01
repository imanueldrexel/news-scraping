#!/usr/bin/env python3
"""
OPS-05: run every scripts/migrate_*.sql not yet recorded in schema_migrations, in
the order of MIGRATIONS below (the one list; OPS-71), so "run once, in this
order on a fresh DB" is executed by code instead of by memory. Records each applied
file in a schema_migrations(name, applied_at) table so a second run is a no-op.

Usage:
    python scripts/migrate.py                  # apply every unrecorded migration
    python scripts/migrate.py --dry-run         # show what would be applied, change nothing
    python scripts/migrate.py --prod            # production (newsaggregator): needs a backup_db.py
                                                 # dump newer than 6 h and the owner's go (DBT-22)
    python scripts/migrate.py --seed-existing   # record every listed migration as already
                                                 # applied WITHOUT running its SQL

--seed-existing exists to bootstrap this tool onto a database that already has every
migration applied by hand (both newsaggregator and newsaggregator_test are in this
state as of 2026-09-16). The migration files are NOT idempotent as a set -- e.g.
migrate_articles_columns.sql's `ALTER TABLE articles ALTER COLUMN is_embedded TYPE
BOOLEAN ...` has no guard against running twice -- so this tool never blindly
re-applies a file it has no record of; it only ever runs a file once, the first time
it sees no schema_migrations row for it.

Uses the same POSTGRES_DB_* env vars as SQLAlchemyClient (loaded from .env).
"""
import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
except Exception:
    pass

import psycopg2

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))

# The one list of migrations, in the order they apply (OPS-71: CLAUDE.md no longer repeats it).
MIGRATIONS = [
    "migrate_phase1.sql",
    "migrate_articles_columns.sql",
    "migrate_sitemap_crawl_attempt.sql",
    "migrate_phase2.sql",
    "migrate_phase3.sql",
    "migrate_phase4.sql",
    "migrate_phase5.sql",
    "migrate_articles_unique_sitemap.sql",
    "migrate_extracted_text_prose.sql",
    "migrate_sitemap_crawl_status.sql",
    "migrate_knowledge_extract_attempts.sql",
    "migrate_chunks_unique.sql",
    "migrate_sitemap_fetch_failures.sql",
    "migrate_sitemaps_unique_link.sql",
    "migrate_articles_topic.sql",
    "migrate_chunks_article_id.sql",
    "migrate_api_usage_tokens.sql",
    "migrate_entity_mentions_indexes.sql",
    "migrate_nli_shadow.sql",
    "migrate_sitemaps_published_at.sql",
    "migrate_entity_links_a1.sql",
    "migrate_entities_ticker_uq.sql",
    "migrate_entity_links_a2.sql",
    "migrate_entity_comentions.sql",
    "migrate_entity_mentions_entity_posted.sql",
    "migrate_entity_timeline.sql",
    "migrate_fts_lexeme_df.sql",
    "migrate_chunks_fts_l2_index.sql",
    "migrate_chunk_index_queue.sql",
    "migrate_newsletter_polls.sql",
    "migrate_entity_mentions_role_text.sql",
    "migrate_watch_specs.sql",
    "migrate_conglomerate_graph.sql",
    "migrate_fast_lane.sql",
    "migrate_structural_drift.sql",
    "migrate_events_origin_kind.sql",
    "migrate_outlet_intelligence_stats.sql",
    "migrate_journalist_graph.sql",
    "migrate_early_warning_signals.sql",
    "migrate_affiliations_quotes.sql",
    "migrate_ksei_ownership_deltas.sql",
    "migrate_event_voice_balance.sql",
    "migrate_briefing_profiles.sql",
    "migrate_story_arc_dags.sql",
    "migrate_entity_merges_past_survivor.sql",
]

# Superseded/dead files kept in scripts/ for reference only -- excluded from both the
# pending list and the "unknown migrate_*.sql file" warning below.
#   migrate_posted_at.sql: converts sitemaps.posted_at TIMESTAMP -> INTEGER "after the
#   database was created with init.sql" -- init.sql doesn't exist in this repo (it was
#   the orphaned worktree-phase1-migration branch's own bootstrap flow, never adopted;
#   see EXPERIMENTS.md's "is the orphaned worktree branch still needed" entry), and
#   sitemaps.posted_at is already INTEGER on both real databases via whatever created
#   the base schema. Running it now would fail (posted_at is already an int, not a
#   timestamp, so the USING cast has nothing to convert from).
IGNORED_MIGRATIONS = {"migrate_posted_at.sql"}


PROD_DB = "newsaggregator"
BACKUP_MAX_AGE_H = 6.0


def newest_backup_age_hours():
    sys.path.insert(0, SCRIPTS_DIR)
    import backup_db
    return backup_db.newest_dump_age_hours()


def prod_refusal(dbname, prod, backup_age_hours):
    """DBT-22: why migrating this database must not go ahead, or None."""
    if dbname != PROD_DB:
        return None
    if not prod:
        return (f"DBT-22: {PROD_DB} is production. Back it up (venv\\Scripts\\python.exe scripts/backup_db.py), "
                "get the owner's go, then re-run with --prod. Nothing was changed.")
    if backup_age_hours is None or backup_age_hours > BACKUP_MAX_AGE_H:
        newest = "none" if backup_age_hours is None else f"{backup_age_hours:.1f} h old"
        return (f"DBT-22: --prod needs a scripts/backup_db.py dump newer than {BACKUP_MAX_AGE_H:g} h "
                f"(newest: {newest}). Run venv\\Scripts\\python.exe scripts/backup_db.py first. Nothing was changed.")
    return None


def _dbname(conn):
    try:
        return conn.get_dsn_parameters().get("dbname")
    except Exception:
        return None


def _refuse_unless_allowed(conn, prod):
    if _dbname(conn) == PROD_DB:
        reason = prod_refusal(PROD_DB, prod, newest_backup_age_hours() if prod else None)
        if reason:
            raise SystemExit(reason)


def _connect():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=os.getenv("POSTGRES_DB_PORT", 5431),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


def _ensure_schema_migrations_table(conn):
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                name TEXT PRIMARY KEY,
                applied_at TIMESTAMP NOT NULL DEFAULT NOW()
            )
        """)
    conn.commit()


def _already_applied(conn) -> set:
    with conn.cursor() as cur:
        cur.execute("SELECT name FROM schema_migrations")
        return {row[0] for row in cur.fetchall()}


def apply_pending(conn, seed_existing: bool = False, prod: bool = False) -> list:
    """Apply (or, with seed_existing, only record) every listed migration the
    database has not recorded, in order, one commit each. Returns the names.
    The integration suite's session fixture calls this on newsaggregator_test
    (DBT-22), so a new migration reaches the test DB without a manual step.
    On production it refuses unless prod and a fresh dump (OPS-74)."""
    _refuse_unless_allowed(conn, prod)
    _ensure_schema_migrations_table(conn)
    applied = _already_applied(conn)
    pending = [m for m in MIGRATIONS if m not in applied]
    for name in pending:
        with conn.cursor() as cur:
            if seed_existing:
                logger.info("Marking %s as already applied (not run)", name)
            else:
                logger.info("Applying %s ...", name)
                sql = open(os.path.join(SCRIPTS_DIR, name), encoding="utf-8").read()
                cur.execute(sql)
            cur.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (name,))
        conn.commit()
    return pending


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="Show what would be applied, change nothing")
    parser.add_argument("--seed-existing", action="store_true",
                        help="Record every unrecorded migration as already applied WITHOUT running its SQL")
    parser.add_argument("--prod", action="store_true",
                        help=f"Allow {PROD_DB}: needs a backup_db.py dump newer than {BACKUP_MAX_AGE_H:g} h (DBT-22)")
    args = parser.parse_args()

    conn = _connect()
    conn.autocommit = False
    try:
        if not args.dry_run:
            _refuse_unless_allowed(conn, args.prod)
        _ensure_schema_migrations_table(conn)
        applied = _already_applied(conn)

        unknown_files = sorted(
            f for f in os.listdir(SCRIPTS_DIR)
            if f.startswith("migrate_") and f.endswith(".sql")
            and f not in MIGRATIONS and f not in IGNORED_MIGRATIONS
        )
        if unknown_files:
            logger.warning("migrate_*.sql file(s) not in this script's MIGRATIONS list -- add them: %s",
                            ", ".join(unknown_files))

        pending = [m for m in MIGRATIONS if m not in applied]
        if not pending:
            logger.info("Nothing to do -- all %d known migrations are recorded.", len(MIGRATIONS))
            return 0

        logger.info("Pending (%d): %s", len(pending), ", ".join(pending))
        if args.dry_run:
            logger.info("[dry-run] Not applying anything.")
            return 0

        apply_pending(conn, seed_existing=args.seed_existing, prod=args.prod)

        logger.info("Done.")
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
