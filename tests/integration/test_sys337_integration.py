"""Frozen integration tests for SYS-337 (#701, ADR-050):
PG 12.2 migration idempotency, DB CHECK constraint for non-owner private_internal_summary,
shared event_summaries_cache deduplication across 3 overlapping profiles,
NULL-safe briefing_deliveries idempotency (artifact_path=''), and strict tenant output isolation.
"""
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, Tuple

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

from newscrawler.core.briefing_compiler import BriefingEvent
from scripts.compile_briefings import compile_profiles_from_db

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MIGRATION_SQL = REPO_ROOT / "scripts" / "migrate_briefing_profiles.sql"


def _connect_test_db():
    conn = psycopg2.connect(
        host=os.environ["POSTGRES_DB_HOST"],
        port=int(os.environ["POSTGRES_DB_PORT"]),
        user=os.environ["POSTGRES_DB_USER"],
        password=os.environ["POSTGRES_DB_PASS"],
        dbname=os.environ["POSTGRES_DB_NAME"],
    )
    with conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        assert cur.fetchone()[0] == "newsaggregator_test"
    return conn


class _CountingSummarizer:
    def __init__(self) -> None:
        self.calls_by_event: Dict[int, int] = {}

    def summarize_event(self, event: BriefingEvent, prompt_version: str) -> Tuple[str, float]:
        self.calls_by_event[event.event_id] = self.calls_by_event.get(event.event_id, 0) + 1
        return (
            f"{event.label} dengan cakupan {event.media_group_count} grup media.",
            0.00015,
        )


def test_migration_idempotent_and_db_check_rejects_non_owner_summary_without_clearance():
    sql = MIGRATION_SQL.read_text(encoding="utf-8")
    conn = _connect_test_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            cur.execute(sql)
        conn.commit()

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO watch_specs (slug, name, mode, seed_entity_ids, expansion_rule, facets, delivery_channel)
                VALUES ('sys337-check-watch', 'SYS-337 Check Watch', 'corporate', ARRAY[1]::bigint[], 'none', '{}'::jsonb, 'web')
                ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name
                RETURNING watch_id
                """
            )
            watch_id = cur.fetchone()[0]
            cur.execute("DELETE FROM briefing_profiles WHERE profile_id LIKE 'sys337_chk_%'")
        conn.commit()

        with pytest.raises(psycopg2.errors.CheckViolation):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO briefing_profiles
                        (profile_id, name, watch_id, persona, delivery_mode, is_owner_internal,
                         legal_clearance_ref, schedule_cron, channels, output_dir, enabled)
                    VALUES
                        ('sys337_chk_reject', 'Blocked External', %s, 'equity_fund', 'private_internal_summary',
                         FALSE, NULL, '30 6 * * *', ARRAY['daily_html']::text[], 'data/briefings/sys337_chk_reject', TRUE)
                    """,
                    (watch_id,),
                )
        conn.rollback()

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO briefing_profiles
                    (profile_id, name, watch_id, persona, delivery_mode, is_owner_internal,
                     legal_clearance_ref, schedule_cron, channels, output_dir, enabled)
                VALUES
                    ('sys337_chk_commercial', 'Commercial OK', %s, 'equity_fund', 'headline_link_only',
                     FALSE, NULL, '30 6 * * *', ARRAY['daily_html']::text[], 'data/briefings/sys337_chk_commercial', TRUE),
                    ('sys337_chk_owner', 'Owner Internal OK', %s, 'corpsec_ir', 'private_internal_summary',
                     TRUE, NULL, '30 6 * * *', ARRAY['daily_html']::text[], 'data/briefings/sys337_chk_owner', TRUE),
                    ('sys337_chk_cleared', 'Cleared External OK', %s, 'ministry_reg', 'private_internal_summary',
                     FALSE, 'LEGAL-2026-SYS337', '30 6 * * *', ARRAY['daily_html']::text[], 'data/briefings/sys337_chk_cleared', TRUE)
                ON CONFLICT (profile_id) DO NOTHING
                """,
                (watch_id, watch_id, watch_id),
            )
            cur.execute("DELETE FROM briefing_profiles WHERE profile_id LIKE 'sys337_chk_%'")
        conn.commit()
    finally:
        conn.close()


def test_compile_three_overlapping_profiles_twice_dedups_cache_deliveries_and_isolates_files(tmp_path: Path):
    digest_date = date(2026, 12, 18)
    conn = _connect_test_db()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM briefing_deliveries WHERE profile_id LIKE 'sys337_ov_%'")
            cur.execute("DELETE FROM briefing_profiles WHERE profile_id LIKE 'sys337_ov_%'")

            cur.execute(
                """
                INSERT INTO entities (name, normalized_name, entity_type, mention_count)
                VALUES
                    ('Otoritas Jasa Keuangan', 'otoritas jasa keuangan', 'ORGANIZATION', 100),
                    ('Bank Indonesia', 'bank indonesia', 'ORGANIZATION', 90),
                    ('Aneka Tambang', 'aneka tambang', 'ORGANIZATION', 80)
                ON CONFLICT (normalized_name, entity_type) DO UPDATE
                    SET mention_count = EXCLUDED.mention_count
                RETURNING entity_id
                """
            )
            e_ojk, e_bi, e_antm = [r[0] for r in cur.fetchall()]

            cur.execute(
                """
                INSERT INTO sitemaps (headline, link, sources, posted_at, crawl_status, fetch_failures, published_at)
                VALUES
                    ('OJK perkuat pengawasan likuiditas bank 12 persen',
                     'https://finansial.bisnis.com/read/20261218/sys337-ev1', 'Bisnis.com', 1797561000, 'saved', 0, %s),
                    ('BI pertahankan suku bunga acuan 5,75 persen',
                     'https://money.kompas.com/read/20261218/sys337-ev2', 'Kompas.com', 1797564600, 'saved', 0, %s)
                ON CONFLICT (link) DO UPDATE
                    SET headline = EXCLUDED.headline
                RETURNING sitemap_id
                """,
                (
                    datetime(2026, 12, 18, 2, 30, tzinfo=timezone.utc),
                    datetime(2026, 12, 18, 3, 30, tzinfo=timezone.utc),
                ),
            )
            s1, s2 = [r[0] for r in cur.fetchall()]

            cur.execute(
                """
                INSERT INTO articles (sitemap_id, extracted_text, is_embedded, knowledge_extracted,
                                      knowledge_extract_attempts, links_extracted, links_extract_attempts)
                VALUES
                    (%s, 'OJK perkuat pengawasan likuiditas bank sebesar 12 persen dengan cakupan 1 grup media pada 18 Desember 2026.', FALSE, 0, 0, FALSE, 0),
                    (%s, 'Bank Indonesia pertahankan suku bunga acuan sebesar 5,75 persen dengan cakupan 1 grup media pada 18 Desember 2026.', FALSE, 0, 0, FALSE, 0)
                """,
                (s1, s2),
            )

            cur.execute(
                """
                INSERT INTO events (status, event_date, label, label_refused, n_articles, n_canonical, n_outlets)
                VALUES
                    ('active', %s, 'OJK perkuat pengawasan likuiditas bank 12 persen', FALSE, 1, 1, 1),
                    ('active', %s, 'BI pertahankan suku bunga acuan 5,75 persen', FALSE, 1, 1, 1)
                RETURNING event_id
                """,
                (digest_date, digest_date),
            )
            ev1, ev2 = [r[0] for r in cur.fetchall()]
            cur.execute("DELETE FROM event_summaries_cache WHERE event_id IN (%s, %s)", (ev1, ev2))

            cur.execute(
                """
                INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key)
                VALUES (%s, %s, %s, 'atom-1'), (%s, %s, %s, 'atom-2')
                """,
                (ev1, s1, s1, ev2, s2, s2),
            )

            cur.execute(
                """
                INSERT INTO entity_events (entity_id, event_id, central_count, salience, shown)
                VALUES
                    (%s, %s, 2, 0.9, TRUE),
                    (%s, %s, 2, 0.85, TRUE),
                    (%s, %s, 1, 0.6, TRUE)
                """,
                (e_ojk, ev1, e_bi, ev2, e_antm, ev1),
            )

            watch_ids = {}
            for slug, name, seeds in (
                ("sys337-ov-corpsec", "CorpSec Overlap", [e_ojk, e_antm]),
                ("sys337-ov-equity", "Equity Overlap", [e_ojk, e_bi]),
                ("sys337-ov-ministry", "Ministry Overlap", [e_ojk, e_bi]),
            ):
                cur.execute(
                    """
                    INSERT INTO watch_specs (slug, name, mode, seed_entity_ids, expansion_rule, facets, delivery_channel)
                    VALUES (%s, %s, 'corporate', %s::bigint[], 'none', '{}'::jsonb, 'web')
                    ON CONFLICT (slug) DO UPDATE SET seed_entity_ids = EXCLUDED.seed_entity_ids
                    RETURNING watch_id
                    """,
                    (slug, name, seeds),
                )
                watch_ids[slug] = cur.fetchone()[0]

            for pid, name, wslug, persona in (
                ("sys337_ov_corpsec", "Owner CorpSec", "sys337-ov-corpsec", "corpsec_ir"),
                ("sys337_ov_equity", "Owner Equity", "sys337-ov-equity", "equity_fund"),
                ("sys337_ov_ministry", "Owner Ministry", "sys337-ov-ministry", "ministry_reg"),
            ):
                cur.execute(
                    """
                    INSERT INTO briefing_profiles
                        (profile_id, name, watch_id, persona, delivery_mode, is_owner_internal,
                         legal_clearance_ref, schedule_cron, channels, output_dir, enabled)
                    VALUES
                        (%s, %s, %s, %s, 'private_internal_summary', TRUE, NULL,
                         '30 6 * * *', ARRAY['daily_pdf','daily_html','telegram_digest']::text[], %s, TRUE)
                    """,
                    (pid, name, watch_ids[wslug], persona, f"data/briefings/{pid}"),
                )
        conn.commit()

        summarizer = _CountingSummarizer()
        run1 = compile_profiles_from_db(
            conn=conn,
            digest_date=digest_date,
            base_output_dir=tmp_path,
            summarizer=summarizer,
            profile_ids=["sys337_ov_corpsec", "sys337_ov_equity", "sys337_ov_ministry"],
        )
        run2 = compile_profiles_from_db(
            conn=conn,
            digest_date=digest_date,
            base_output_dir=tmp_path,
            summarizer=summarizer,
            profile_ids=["sys337_ov_corpsec", "sys337_ov_equity", "sys337_ov_ministry"],
        )

        # Each overlapping event summarized <= 1 time across 3 profiles and 2 runs
        assert summarizer.calls_by_event[ev1] == 1
        assert summarizer.calls_by_event[ev2] == 1
        assert run2["deliveries_inserted"] == 0

        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM event_summaries_cache WHERE event_id IN (%s, %s)",
                (ev1, ev2),
            )
            assert cur.fetchone()[0] == 2

            cur.execute(
                """
                SELECT profile_id, kind, channel, artifact_path, COUNT(*)
                FROM briefing_deliveries
                WHERE profile_id LIKE 'sys337_ov_%%' AND digest_date = %s
                GROUP BY profile_id, kind, channel, artifact_path
                """,
                (digest_date,),
            )
            rows = cur.fetchall()
            assert len(rows) == 9  # 3 profiles x (daily_pdf, daily_html, telegram_digest)
            assert all(r[4] == 1 for r in rows)
            # Verify PG 12.2 NULL-safe empty-string artifact_path was exercised
            assert any(r[1] == "telegram_digest" and r[3] == "" for r in rows)

        # Verify files are isolated strictly under <tmp_path>/<profile_id>/<YYYY-MM-DD>/
        for pid in ("sys337_ov_corpsec", "sys337_ov_equity", "sys337_ov_ministry"):
            pdir = tmp_path / pid / digest_date.isoformat()
            assert (pdir / "briefing.html").is_file()
            assert (pdir / "briefing.pdf").is_file()
            assert (pdir / "briefing.pdf").stat().st_size > 100
        assert run1["deliveries_inserted"] == 9
    finally:
        conn.close()
