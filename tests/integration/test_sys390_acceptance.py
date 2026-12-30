"""SYS-390 (#792, ADR-058) AC3 on newsaggregator_test: an open merge row redirects, an undone one does not, and a
live entity's page never reads entity_merges."""
import json

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event, text  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402

import newscrawler.web.app as app_mod  # noqa: E402
from newscrawler.web import entity_pages  # noqa: E402

BATCH = "sys390-acceptance"
GONE = 9_000_000_390        # an id no entity has


def _clean(client):
    with client.get_session() as s:
        s.execute(text("DELETE FROM entity_merges WHERE batch_id = :b"), {"b": BATCH})
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE '%sys390%'"))
        s.commit()


@pytest.fixture
def db():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    c = SQLAlchemyClient()
    with c.get_session() as s:
        assert s.execute(text("SELECT current_database()")).scalar() == "newsaggregator_test"
    _clean(c)
    yield c
    _clean(c)


@pytest.fixture
def web(db, monkeypatch):
    store = entity_pages.EntityStore(db)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store)
    monkeypatch.setattr(app_mod, "_get_db_client", lambda: db)
    return TestClient(app_mod.app, follow_redirects=False)


@pytest.fixture
def statements():
    seen = []

    def record(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    event.listen(Engine, "before_cursor_execute", record)
    yield seen
    event.remove(Engine, "before_cursor_execute", record)


def _entity(db, name):
    with db.get_session() as s:
        eid = s.execute(text("INSERT INTO entities (name, normalized_name, entity_type, mention_count) "
                             "VALUES (:n, :nn, 'ORGANIZATION', 0) RETURNING entity_id"),
                        {"n": name, "nn": name.lower()}).scalar()
        s.commit()
    return eid


def _merge(db, merged_id, survivor_id):
    with db.get_session() as s:
        s.execute(text("INSERT INTO entity_merges (batch_id, survivor_id, merged_entity, repointed_mentions, "
                       "deleted_mentions, aliases_added, survivor_before) VALUES (:b, :s, CAST(:m AS jsonb), "
                       "'{}', '[]', '{}', '{}')"),
                  {"b": BATCH, "s": survivor_id, "m": json.dumps({"entity_id": merged_id, "name": "Sys390 Old"})})
        s.commit()


def test_ac3_open_merge_redirects_and_undone_merge_is_404(db, web, statements):
    survivor = _entity(db, "Sys390 Survivor")
    _merge(db, GONE, survivor)

    response = web.get(f"/entitas/{GONE}?lang=id")

    assert response.status_code == 302
    assert response.headers["location"] == f"/entitas/{survivor}?lang=id"
    assert any("entity_merges" in s for s in statements)

    with db.get_session() as s:
        s.execute(text("UPDATE entity_merges SET undone_at = now() WHERE batch_id = :b"), {"b": BATCH})
        s.commit()

    response = web.get(f"/entitas/{GONE}")

    assert response.status_code == 404
    assert "location" not in response.headers


def test_ac3_a_live_entity_answers_200_without_reading_entity_merges(db, web, statements):
    live = _entity(db, "Sys390 Live")
    other = _entity(db, "Sys390 Other")
    _merge(db, live, other)          # a stale open row must not matter while the entity exists
    statements.clear()

    response = web.get(f"/entitas/{live}")

    assert response.status_code == 200
    assert any("entities" in s for s in statements)
    assert not any("entity_merges" in s for s in statements)
