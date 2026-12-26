"""SRC-102 (#741) AC4 against newsaggregator_test: a retired premium row keeps its headline and
link and is never offered for crawling again."""
from datetime import timedelta, timezone

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

SOURCE = "SRC102TEST"
LINK = "https://src102.test/macroeconomy/1/premium?page=all"


@pytest.fixture
def ds_and_client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    from newscrawler.infrastructure.datasource.dataflow.write.news_data_source import NewsDataSource
    client = SQLAlchemyClient()
    try:
        with client.get_session() as s:
            assert s.execute(text("SELECT current_database()")).scalar() == "newsaggregator_test"
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    yield NewsDataSource(client), client
    with client.get_session() as s:
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.commit()


def test_ac4_a_premium_row_is_recorded_and_not_retried(ds_and_client):
    ds, client = ds_and_client
    with client.get_session() as s:
        sid = s.execute(text(
            "INSERT INTO sitemaps (headline, link, sources, posted_at, last_crawl_attempt) "
            "VALUES ('Judul', :l, :s, 20260901, NOW() - make_interval(days => 30)) RETURNING sitemap_id"),
            {"l": LINK, "s": SOURCE}).scalar()
        s.commit()

    ds.mark_sitemaps_premium([sid])
    with client.get_session() as s:
        s.execute(text("UPDATE sitemaps SET last_crawl_attempt = NOW() - make_interval(days => 30) "
                       "WHERE sitemap_id = :i"), {"i": sid})
        s.commit()
        row = s.execute(text("SELECT headline, link, crawl_status, last_fetch_error FROM sitemaps "
                             "WHERE sitemap_id = :i"), {"i": sid}).one()

    assert tuple(row) == ("Judul", LINK, "empty_extraction", "premium")
    eligible = ds.sql_alchemy_sitemap.load_all_sitemaps(website=SOURCE, n_limit=1000)
    assert sid not in {r.sitemap_id for r in eligible}
