"""SYS-328 (#689, ADR-043) AC1 integration test: migrate_outlet_intelligence_stats.sql,
nightly build job populating per-portal per-beat first-mover win rate, 1-120 min follower
echo ratios, exclusivity share, empirical authority in [0.0, 1.0], timestamp_excluded flag,
and hard read-only --dry-run on newsaggregator_test.
"""
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_SQL = ROOT / "scripts" / "migrate_outlet_intelligence_stats.sql"
WIB = timezone(timedelta(hours=7))
TEST_AS_OF = date(2099, 6, 15)


def _connect():
    return psycopg2.connect(
        host=os.environ["POSTGRES_DB_HOST"],
        port=int(os.environ["POSTGRES_DB_PORT"]),
        user=os.environ["POSTGRES_DB_USER"],
        password=os.environ["POSTGRES_DB_PASS"],
        dbname=os.environ["POSTGRES_DB_NAME"],
    )


def _insert_article(cur, link: str, source: str, headline: str, published_at, posted_at: int, topic: str) -> int:
    cur.execute(
        "INSERT INTO sitemaps (link, headline, posted_at, sources, published_at) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING sitemap_id",
        (link, headline, posted_at, source, published_at),
    )
    sid = int(cur.fetchone()[0])
    cur.execute(
        "INSERT INTO articles (sitemap_id, extracted_text, topic) VALUES (%s, %s, %s)",
        (sid, f"Body text for {headline}", topic),
    )
    return sid


def _insert_event(cur, members):
    cur.execute(
        "INSERT INTO events (status, n_articles, n_canonical, n_outlets) "
        "VALUES ('active', %s, %s, %s) RETURNING event_id",
        (len(members), len(members), len({m[1] for m in members})),
    )
    eid = int(cur.fetchone()[0])
    for sid, _src in members:
        cur.execute(
            "INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key) "
            "VALUES (%s, %s, %s, 'sys328_test')",
            (eid, sid, sid),
        )
    return eid


def test_ac1_migration_and_nightly_outlet_intelligence_build():
    """AC1: idempotent migration + nightly build populates beat-stratified first-mover,
    1-120 min follower echo ratios, exclusivity share, and empirical authority in [0.0, 1.0].
    """
    assert MIGRATION_SQL.exists(), f"{MIGRATION_SQL} does not exist"
    from newscrawler.core.constants import SOURCE_AUTHORITY
    from newscrawler.core.outlet_authority import (
        ALL_BEAT,
        load_empirical_authority_scores,
        resolve_portal_authority,
        run_outlet_intelligence_build,
    )

    sql_text = MIGRATION_SQL.read_text(encoding="utf-8")
    posted_ymd = int(TEST_AS_OF.strftime("%Y%m%d"))
    t0 = datetime(2099, 6, 15, 9, 13, 0, tzinfo=WIB)

    conn = _connect()
    try:
        # Idempotent migration execution (twice)
        with conn.cursor() as cur:
            cur.execute(sql_text)
            cur.execute(sql_text)
        conn.commit()

        # Clean any prior rows for this isolated test fixture window
        with conn.cursor() as cur:
            cur.execute("DELETE FROM outlet_intelligence_stats WHERE as_of = %s", (TEST_AS_OF,))
            cur.execute("DELETE FROM event_members WHERE atom_key = 'sys328_test'")
            cur.execute("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE link LIKE 'https://sys328.test/%')")
            cur.execute("DELETE FROM sitemaps WHERE link LIKE 'https://sys328.test/%'")
        conn.commit()

        # Populate multi-outlet & single-outlet events across corporate & policy beats
        with conn.cursor() as cur:
            # Corporate event 1: KONTAN first (09:13), CNBC follows +15m (09:28), INVESTORID has NULL published_at
            s1 = _insert_article(cur, "https://sys328.test/c1/kontan", "KONTAN", "Laba BBCA Q2", t0, posted_ymd, "corporate")
            s2 = _insert_article(cur, "https://sys328.test/c1/cnbc", "CNBC", "Laba BBCA Q2", t0 + timedelta(minutes=15), posted_ymd, "corporate")
            s3 = _insert_article(cur, "https://sys328.test/c1/inv", "INVESTORID", "Laba BBCA Q2", None, posted_ymd, "corporate")
            _insert_event(cur, [(s1, "KONTAN"), (s2, "CNBC"), (s3, "INVESTORID")])

            # Corporate event 2: KONTAN exclusive single-outlet story
            s4 = _insert_article(cur, "https://sys328.test/c2/kontan", "KONTAN", "Eksklusif Dividen Emas", t0 + timedelta(hours=1), posted_ymd, "corporate")
            _insert_event(cur, [(s4, "KONTAN")])

            # Policy event 1: ANTARANEWS first (10:13), METROTVNEWS follows +25m (10:38), DETIK hour-rounded (10:00:00)
            t_pol = datetime(2099, 6, 15, 10, 13, 0, tzinfo=WIB)
            t_round = datetime(2099, 6, 15, 10, 0, 0, tzinfo=WIB)
            s5 = _insert_article(cur, "https://sys328.test/p1/antara", "ANTARANEWS", "BI Tahan Suku Bunga", t_pol, posted_ymd, "macro_policy")
            s6 = _insert_article(cur, "https://sys328.test/p1/metro", "METROTVNEWS", "BI Tahan Suku Bunga", t_pol + timedelta(minutes=25), posted_ymd, "macro_policy")
            s7 = _insert_article(cur, "https://sys328.test/p1/detik", "DETIK", "BI Tahan Suku Bunga", t_round, posted_ymd, "macro_policy")
            _insert_event(cur, [(s5, "ANTARANEWS"), (s6, "METROTVNEWS"), (s7, "DETIK")])
        conn.commit()

        # Hard read-only --dry-run must execute cleanly and write 0 rows
        ro_conn = _connect()
        try:
            ro_conn.set_session(readonly=True, autocommit=True)
            dry_summary = run_outlet_intelligence_build(ro_conn, as_of=TEST_AS_OF, window_days=30, dry_run=True)
            assert dry_summary.dry_run is True
            assert dry_summary.rows_written == 0
            assert dry_summary.rows_computed > 0
        finally:
            ro_conn.close()

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM outlet_intelligence_stats WHERE as_of = %s", (TEST_AS_OF,))
            assert cur.fetchone()[0] == 0

        # Apply nightly build (twice to confirm idempotent upsert)
        summary1 = run_outlet_intelligence_build(conn, as_of=TEST_AS_OF, window_days=30, dry_run=False)
        summary2 = run_outlet_intelligence_build(conn, as_of=TEST_AS_OF, window_days=30, dry_run=False)
        assert summary1.rows_written == summary2.rows_written
        assert summary1.rows_written > 0

        with conn.cursor() as cur:
            cur.execute(
                "SELECT source, beat, events_participated, first_mover_wins, first_mover_rate, "
                "exclusivity_rate, follower_out_edges, empirical_authority, timestamp_excluded "
                "FROM outlet_intelligence_stats WHERE as_of = %s",
                (TEST_AS_OF,),
            )
            rows = {
                (r[0], r[1]): {
                    "events_participated": r[2],
                    "first_mover_wins": r[3],
                    "first_mover_rate": r[4],
                    "exclusivity_rate": r[5],
                    "follower_out_edges": r[6],
                    "empirical_authority": r[7],
                    "timestamp_excluded": r[8],
                }
                for r in cur.fetchall()
            }

        # Corporate beat assertions
        kontan_corp = rows[("KONTAN", "corporate")]
        assert kontan_corp["events_participated"] == 2
        assert kontan_corp["first_mover_wins"] == 1
        assert kontan_corp["first_mover_rate"] == pytest.approx(1.0)
        assert kontan_corp["exclusivity_rate"] == pytest.approx(0.5)
        assert kontan_corp["follower_out_edges"].get("CNBC") == pytest.approx(1.0)
        assert 0.0 <= kontan_corp["empirical_authority"] <= 1.0
        assert kontan_corp["timestamp_excluded"] is False

        # INVESTORID (0% published_at) and DETIK (100% :00:00) must be flagged timestamp_excluded
        assert rows[("INVESTORID", "corporate")]["timestamp_excluded"] is True
        assert rows[("INVESTORID", "corporate")]["first_mover_wins"] == 0
        assert rows[("DETIK", "policy")]["timestamp_excluded"] is True
        assert rows[("DETIK", "policy")]["first_mover_wins"] == 0

        # Policy beat assertions: ANTARANEWS wins over METROTVNEWS (DETIK excluded)
        antara_pol = rows[("ANTARANEWS", "policy")]
        assert antara_pol["first_mover_wins"] == 1
        assert antara_pol["first_mover_rate"] == pytest.approx(1.0)
        assert antara_pol["follower_out_edges"].get("METROTVNEWS") == pytest.approx(1.0)
        assert 0.0 <= antara_pol["empirical_authority"] <= 1.0

        # Every stored empirical_authority must lie in [0.0, 1.0]
        for key, vals in rows.items():
            assert 0.0 <= vals["empirical_authority"] <= 1.0, f"out of range for {key}: {vals}"

        # Lookup helper reads DB scores for active portals and falls back for inactive BISNIS/TEMPO
        scores = load_empirical_authority_scores(conn, as_of=TEST_AS_OF, beat=ALL_BEAT)
        assert "KONTAN" in scores
        assert "BISNIS" not in scores
        assert "TEMPO" not in scores
        assert resolve_portal_authority("KONTAN", empirical_scores=scores) == pytest.approx(scores["KONTAN"])
        assert resolve_portal_authority("BISNIS", empirical_scores=scores) == pytest.approx(SOURCE_AUTHORITY["BISNIS"])
        assert resolve_portal_authority("TEMPO", empirical_scores=scores) == pytest.approx(SOURCE_AUTHORITY["TEMPO"])
    finally:
        conn.close()
