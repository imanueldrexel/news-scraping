"""SYS-114 (#291) acceptance, against the test DB only: sitemaps.published_at is kept as first seen
and round-trips with its offset through the SQLAlchemy model."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

WIB = timezone(timedelta(hours=7))
DB_CONFIG = {'host': 'localhost', 'port': 5431, 'user': 'postgres', 'password': 'postgres',
             'dbname': 'newsaggregator_test'}  # NEVER the production DB


@pytest.fixture(scope="module")
def raw_conn():
    try:
        c = psycopg2.connect(**DB_CONFIG)
        c.autocommit = True
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    yield c
    c.close()


@pytest.fixture
def link(raw_conn):
    value = f"https://sys114.test/{uuid.uuid4().hex}?page=all"
    yield value
    raw_conn.cursor().execute("DELETE FROM sitemaps WHERE link = %s", (value,))


def _model(link, posted_at, published_at):
    from newscrawler.infrastructure.datasource.dataflow.model.news_data_model import NewsSitemapModel
    return NewsSitemapModel(headline="h", link=link, sources="CNBC", category="market",
                            posted_at=posted_at, published_at=published_at, keywords=None)


def test_ac2_resaving_a_link_keeps_the_first_published_at_and_posted_at(raw_conn, link):
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_sitemap_data_source import (
        SQLAlchemySitemapDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    datasource = SQLAlchemySitemapDataSource(SQLAlchemyClient())
    first = datetime(2026, 11, 16, 15, 59, tzinfo=WIB)

    datasource.save_sitemaps([_model(link, datetime(2026, 11, 16, tzinfo=WIB), first)])
    datasource.save_sitemaps([_model(link, datetime(2026, 11, 17, tzinfo=WIB),
                                     datetime(2026, 11, 17, 1, 2, tzinfo=WIB))])

    cur = raw_conn.cursor()
    cur.execute("SELECT published_at, posted_at FROM sitemaps WHERE link = %s", (link,))
    rows = cur.fetchall()
    assert len(rows) == 1
    assert rows[0][0] == first
    assert rows[0][1] == 20261116


def test_ac3_published_at_round_trips_with_its_offset_through_the_model(raw_conn, link):
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.table import SitemapTable
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    moment = datetime(2026, 11, 16, 15, 59, tzinfo=WIB)

    client = SQLAlchemyClient()
    with client.get_session() as session:
        session.add(SitemapTable(_model(link, datetime(2026, 11, 16, tzinfo=WIB), moment)))
        session.commit()
    with client.get_session() as session:
        stored = session.query(SitemapTable).filter(SitemapTable.link == link).one().published_at

    assert stored == moment
    assert stored.utcoffset() is not None
