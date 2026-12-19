"""SYS-320 (#680, ADR-041) AC2 integration: reversible ticker cleanup via scripts/merge_entities.py
(entity_ticker_removals) and --undo-batch on newsaggregator_test, plus runtime collision / null-ticker guards."""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from newscrawler.core.clean_graph import GraphNode, filter_idx_nodes  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "merge_entities.py"

CONTAMINATED_ROWS = [
    (8182, "Meta", "ORGANIZATION", "META", "emiten"),
    (41456, "NATO", "ORGANIZATION", "NATO", None),
    (88001, "NASA", "ORGANIZATION", "NASA", None),
    (88002, "KBRI", "ORGANIZATION", "KBRI", None),
    (88003, "PSSI", "ORGANIZATION", "PSSI", None),
    (88004, "Dokter Tifa", "PERSON", "TIFA", None),
    (88005, "Danau Toba", "ORGANIZATION", "TOBA", None),
    (88006, "Mina", "ORGANIZATION", "MINA", None),
    (88007, "Gold", "ORGANIZATION", "GOLD", None),
]
VALID_ROW = (88010, "PT Bank Central Asia Tbk", "ORGANIZATION", "BBCA", "emiten")
NULL_EMITEN_ROW = (88011, "PT Unanchored Sys320 Emiten Tbk", "ORGANIZATION", None, "emiten")
ALL_IDS = [r[0] for r in CONTAMINATED_ROWS] + [VALID_ROW[0], NULL_EMITEN_ROW[0]]


def _script():
    spec = importlib.util.spec_from_file_location("merge_entities", str(SCRIPT))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _clean(client):
    with client.get_session() as s:
        s.execute(text("DELETE FROM entity_ticker_removals WHERE entity_id = ANY(:ids)"), {"ids": ALL_IDS})
        s.execute(text("DELETE FROM entities WHERE entity_id = ANY(:ids)"), {"ids": ALL_IDS})
        s.commit()


@pytest.fixture
def client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    c = SQLAlchemyClient()
    try:
        with c.get_session() as s:
            s.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    _clean(c)
    yield c
    _clean(c)


@pytest.fixture
def seeded(client):
    with client.get_session() as s:
        for entity_id, name, entity_type, ticker, subtype in CONTAMINATED_ROWS + [VALID_ROW, NULL_EMITEN_ROW]:
            s.execute(
                text(
                    "INSERT INTO entities (entity_id, name, normalized_name, entity_type, ticker, subtype) "
                    "VALUES (:id, :name, :nn, :et, :ticker, :subtype)"
                ),
                {
                    "id": entity_id,
                    "name": name,
                    "nn": name.lower(),
                    "et": entity_type,
                    "ticker": ticker,
                    "subtype": subtype,
                },
            )
        s.commit()
    return client


def _tickers_by_id(client):
    with client.get_session() as s:
        rows = s.execute(
            text("SELECT entity_id, ticker FROM entities WHERE entity_id = ANY(:ids) ORDER BY entity_id"),
            {"ids": ALL_IDS},
        ).fetchall()
        return {r.entity_id: r.ticker for r in rows}


def _graph_nodes(client):
    with client.get_session() as s:
        rows = s.execute(
            text(
                "SELECT entity_id, name, entity_type, ticker, subtype "
                "FROM entities WHERE entity_id = ANY(:ids) ORDER BY entity_id"
            ),
            {"ids": ALL_IDS},
        ).fetchall()
        return [GraphNode(r.entity_id, r.name, r.entity_type, r.ticker, r.subtype) for r in rows]


def test_ac2_strip_collision_tickers_is_reversible_and_guards_idx_nodes(seeded):
    before = _tickers_by_id(seeded)
    assert before[8182] == "META"
    assert before[41456] == "NATO"
    assert before[VALID_ROW[0]] == "BBCA"
    assert before[NULL_EMITEN_ROW[0]] is None

    kept_before = filter_idx_nodes(_graph_nodes(seeded))
    assert [n.entity_id for n in kept_before] == [VALID_ROW[0]]

    assert _script().main(["--strip-collision-tickers", "--apply"]) == 0

    after_strip = _tickers_by_id(seeded)
    for entity_id, _, _, _, _ in CONTAMINATED_ROWS:
        assert after_strip[entity_id] is None
    assert after_strip[VALID_ROW[0]] == "BBCA"
    assert after_strip[NULL_EMITEN_ROW[0]] is None

    with seeded.get_session() as s:
        batches = s.execute(
            text(
                "SELECT DISTINCT batch_id FROM entity_ticker_removals "
                "WHERE entity_id = ANY(:ids) AND undone_at IS NULL"
            ),
            {"ids": [r[0] for r in CONTAMINATED_ROWS]},
        ).scalars().all()
    assert len(batches) == 1
    batch_id = batches[0]

    kept_after = filter_idx_nodes(_graph_nodes(seeded))
    assert [n.entity_id for n in kept_after] == [VALID_ROW[0]]

    assert _script().main(["--undo-batch", batch_id]) == 0
    assert _tickers_by_id(seeded) == before

    diff = subprocess.run(
        ["git", "diff", "--", "newscrawler/core/reference/ticker_collisions.txt"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert diff.stdout == ""


def test_ac2_strip_collision_tickers_preserves_verified_listed_pt_entity(client):
    verified_id = 88020
    with client.get_session() as s:
        s.execute(text("DELETE FROM entity_ticker_removals WHERE entity_id = :id"), {"id": verified_id})
        s.execute(text("DELETE FROM entities WHERE entity_id = :id"), {"id": verified_id})
        s.execute(
            text(
                "INSERT INTO entities (entity_id, name, normalized_name, entity_type, ticker, subtype) "
                "VALUES (:id, 'PT Nusantara Infrastructure Tbk', 'pt nusantara infrastructure tbk', "
                "'ORGANIZATION', 'META', 'emiten')"
            ),
            {"id": verified_id},
        )
        s.commit()
    try:
        assert _script().main(["--strip-collision-tickers", "--apply"]) == 0
        with client.get_session() as s:
            row = s.execute(
                text(
                    "SELECT entity_id, name, entity_type, ticker, subtype "
                    "FROM entities WHERE entity_id = :id"
                ),
                {"id": verified_id},
            ).fetchone()
        assert row.ticker == "META"
        node = GraphNode(row.entity_id, row.name, row.entity_type, row.ticker, row.subtype)
        assert filter_idx_nodes([node]) == [node]
    finally:
        with client.get_session() as s:
            s.execute(text("DELETE FROM entity_ticker_removals WHERE entity_id = :id"), {"id": verified_id})
            s.execute(text("DELETE FROM entities WHERE entity_id = :id"), {"id": verified_id})
            s.commit()
