"""OPS-86 (#691) integration tests: fast_lane_items & fast_lane_stories schema and isolated writes on newsaggregator_test."""
from datetime import datetime, timedelta, timezone

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

WIB = timezone(timedelta(hours=7))


def _test_conn():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    client = SQLAlchemyClient()
    with client.get_session() as session:
        engine = session.get_bind()
    return engine.raw_connection()


def test_fast_lane_migration_registered():
    import scripts.migrate as migrate_mod

    assert "migrate_fast_lane.sql" in migrate_mod.MIGRATIONS


def test_fast_lane_tables_isolated_write_and_lag_query():
    from newscrawler.core.fast_lane import FastLaneFeedItem
    from scripts.run_fast_lane_poller import PostgresFastLaneStore
    from scripts.check_fast_lane_lag import query_lag_items

    conn = _test_conn()
    test_links = [
        "https://investasi.kontan.co.id/news/ops86-integration-test-1",
        "https://finance.detik.com/berita-ekonomi-bisnis/ops86-integration-test-2",
    ]
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM sitemaps")
            sitemaps_before = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM articles")
            articles_before = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM chunks")
            chunks_before = cur.fetchone()[0]

        store = PostgresFastLaneStore(conn)
        now = datetime.now(WIB)
        items = [
            FastLaneFeedItem(
                source="KONTAN",
                link=test_links[0],
                headline="OPS86 Integration Test Bank Sentral Tahan Suku Bunga",
                category="investasi",
                published_at=now - timedelta(minutes=5),
                first_seen_at=now,
                is_paywall=False,
            ),
            FastLaneFeedItem(
                source="DETIK",
                link=test_links[1],
                headline="OPS86 Integration Test Bank Sentral Tahan Suku Bunga Acuan",
                category="berita-ekonomi-bisnis",
                published_at=now - timedelta(minutes=7),
                first_seen_at=now,
                is_paywall=False,
            ),
        ]
        inserted_first = store.save_items(items)
        inserted_second = store.save_items(items)
        assert inserted_first == 2
        assert inserted_second == 0

        lag_rows = query_lag_items(conn, hours=24)
        matched = [r for r in lag_rows if r["source"] in ("KONTAN", "DETIK")]
        assert len(matched) >= 2

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM sitemaps")
            assert cur.fetchone()[0] == sitemaps_before
            cur.execute("SELECT COUNT(*) FROM articles")
            assert cur.fetchone()[0] == articles_before
            cur.execute("SELECT COUNT(*) FROM chunks")
            assert cur.fetchone()[0] == chunks_before
    finally:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT story_id FROM fast_lane_items WHERE link = ANY(%s) AND story_id IS NOT NULL",
                (test_links,),
            )
            story_ids = [r[0] for r in cur.fetchall()]
            cur.execute("DELETE FROM fast_lane_items WHERE link = ANY(%s)", (test_links,))
            if story_ids:
                cur.execute("DELETE FROM fast_lane_stories WHERE story_id = ANY(%s)", (story_ids,))
        conn.commit()
        conn.close()
