"""SYS-151 (#341): the story memory's read of newsletter_digests through the real SQL on the test DB."""
from datetime import date

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

DAYS = [date(2031, 3, 1), date(2031, 3, 2), date(2031, 3, 3)]


@pytest.fixture
def ds():
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_newsletter_data_source import \
        SQLAlchemyNewsletterDataSource
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    client = SQLAlchemyClient()
    try:
        with client.get_session() as s:
            s.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    source = SQLAlchemyNewsletterDataSource(client)
    yield source
    with client.get_session() as s:
        s.execute(text("DELETE FROM newsletter_digests WHERE digest_date = ANY(:d)"), {"d": DAYS})
        s.commit()


def test_recent_editions_are_the_days_before_with_stories_newest_first(ds):
    story = {"judul": "J", "terkait_ids": [1], "alur_ids": [], "latar": "L", "arc": True}
    for day, edition in [(DAYS[0], {"stories": [story]}), (DAYS[1], {"built": True}), (DAYS[2], {"stories": [story]})]:
        ds.save_digest(day, f"digests/{day}.md", 1, 1, {"_edition": edition}, [], 1)
    got = ds.get_recent_editions(DAYS[2], 7)
    assert [e["day"] for e in got] == [DAYS[0]] and got[0]["stories"] == [story]
