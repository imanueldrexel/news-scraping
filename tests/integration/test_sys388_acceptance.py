"""SYS-388 (#790, ADR-058 Phase 0) AC5 on newsaggregator_test: the typed alias loader, the organisation load order,
and a ticker attach that never overwrites and that merge_entities.py --undo-batch reverses."""
import importlib.util
import os
from datetime import datetime, timezone

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OURS = "SELECT entity_id FROM entities WHERE normalized_name LIKE '%sys388%'"


def _merge_entities():
    spec = importlib.util.spec_from_file_location("merge_entities", os.path.join(ROOT, "scripts",
                                                                                "merge_entities.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _clean(client):
    with client.get_session() as s:
        s.execute(text(f"DELETE FROM entity_ticker_removals WHERE entity_id IN ({OURS})"))
        s.execute(text(f"DELETE FROM entity_aliases WHERE entity_id IN ({OURS})"))
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE '%sys388%'"))
        s.commit()


@pytest.fixture
def client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    c = SQLAlchemyClient()
    with c.get_session() as s:
        assert s.execute(text("SELECT current_database()")).scalar() == "newsaggregator_test"
    _clean(c)
    yield c
    _clean(c)


@pytest.fixture
def ds(client):
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource)
    return SQLAlchemyKnowledgeDataSource(client)


def _entity(client, name, kind="ORGANIZATION", mentions=0, ticker=None):
    with client.get_session() as s:
        eid = s.execute(text("INSERT INTO entities (name, normalized_name, entity_type, ticker, mention_count) "
                             "VALUES (:n, :nn, :k, :t, :m) RETURNING entity_id"),
                        {"n": name, "nn": name.lower(), "k": kind, "t": ticker, "m": mentions}).scalar()
        s.commit()
    return eid


def _ticker(client, entity_id):
    with client.get_session() as s:
        return s.execute(text("SELECT ticker FROM entities WHERE entity_id = :e"), {"e": entity_id}).scalar()


def _removals(client, entity_id):
    with client.get_session() as s:
        return [tuple(r) for r in s.execute(text(
            "SELECT old_ticker, batch_id, undone_at IS NULL FROM entity_ticker_removals WHERE entity_id = :e"),
            {"e": entity_id})]


def test_ac5_alias_keys_carry_the_entity_type(client, ds):
    org = _entity(client, "Sys388 Toba Org")
    place = _entity(client, "Sys388 Toba Place", "LOCATION")
    with client.get_session() as s:
        for alias, eid in (("sys388 toba", org), ("sys388 mina", place)):
            s.execute(text("INSERT INTO entity_aliases (alias_name, normalized_alias, entity_id) VALUES (:a, :a, :e)"),
                      {"a": alias, "e": eid})
        s.commit()

    aliases = ds.load_alias_map()

    assert aliases[("ORGANIZATION", "sys388 toba")] == org
    assert aliases[("LOCATION", "sys388 mina")] == place
    assert ("LOCATION", "sys388 toba") not in aliases
    assert all(isinstance(key, tuple) and len(key) == 2 for key in aliases)


def test_ac5_organisations_load_by_mention_count_then_id(client, ds):
    small = _entity(client, "Sys388 Small", mentions=1)
    big = _entity(client, "Sys388 Big", mentions=9)
    tie = _entity(client, "Sys388 Tie", mentions=1)
    place = _entity(client, "Sys388 Place", "LOCATION", mentions=99)

    ids = [eid for eid, _ in ds.load_organization_names()]

    assert [i for i in ids if i in (small, big, tie, place)] == [big, small, tie]


def test_ac5_a_ticker_is_attached_once_logged_and_undone(client, ds):
    entity = _entity(client, "Sys388 Sanur")
    other = _entity(client, "Sys388 Mitra")
    batch = "ingest-" + datetime.now(timezone.utc).strftime("%Y%m%d")

    assert ds.attach_ticker(entity, "SYSA") is True

    assert _ticker(client, entity) == "SYSA"
    assert _removals(client, entity) == [("", batch, True)]
    assert ds.attach_ticker(entity, "SYSB") is False      # it has a ticker
    assert ds.attach_ticker(other, "SYSA") is False       # another entity holds it
    assert (_ticker(client, entity), _ticker(client, other)) == ("SYSA", None)
    assert _removals(client, entity) == [("", batch, True)]
    assert _removals(client, other) == []

    assert _merge_entities().main(["--undo-batch", batch]) == 0

    assert _ticker(client, entity) is None
    assert _removals(client, entity) == [("", batch, False)]


def test_ac5_an_attach_in_a_rolled_back_session_leaves_nothing(client, ds):
    entity = _entity(client, "Sys388 Rollback")
    with ds.atomic_extraction_session() as session:
        assert ds.attach_ticker(entity, "SYSC", session=session) is True
        session.rollback()
    assert _ticker(client, entity) is None
    assert _removals(client, entity) == []
