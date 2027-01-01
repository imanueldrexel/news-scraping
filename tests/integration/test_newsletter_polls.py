"""SYS-312 (#667) AC4: Integration test for newsletter_poll_votes migration & aggregate upsert.

Runs strictly against `newsaggregator_test` (enforced by tests/integration/conftest.py).
"""
from datetime import date

import pytest
from sqlalchemy import text

from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
from newscrawler.web.newsletter_pages import NewsletterStore


@pytest.fixture
def poll_db():
    client = SQLAlchemyClient()
    try:
        with client.get_session() as session:
            dbname = session.execute(text("SELECT current_database()")).scalar()
            assert dbname == "newsaggregator_test", f"Refusing to run against {dbname!r}"
            session.execute(text("DELETE FROM newsletter_poll_votes"))
            session.commit()
    except Exception as exc:
        pytest.skip(f"Cannot connect to newsaggregator_test: {exc}")
    yield client
    with client.get_session() as session:
        session.execute(text("DELETE FROM newsletter_poll_votes"))
        session.commit()


def test_ac4_poll_vote_aggregate_upsert_and_read(poll_db, tmp_path):
    store = NewsletterStore(db_client=poll_db, digests_dir=tmp_path)
    d = date(2026, 12, 11)

    assert store.get_poll_counts(d) == {}

    c1 = store.record_poll_vote(d, "tahan")
    assert c1 == {"tahan": 1}

    c2 = store.record_poll_vote(d, "tahan")
    assert c2 == {"tahan": 2}

    c3 = store.record_poll_vote(d, "turun")
    assert c3 == {"tahan": 2, "turun": 1}

    # Verify DB stores aggregate counts only (exact row count = 2 distinct options)
    with poll_db.get_session() as session:
        rows = session.execute(
            text(
                "SELECT option_key, vote_count FROM newsletter_poll_votes "
                "WHERE digest_date = :d ORDER BY option_key"
            ),
            {"d": d},
        ).fetchall()
    assert rows == [("tahan", 2), ("turun", 1)]
