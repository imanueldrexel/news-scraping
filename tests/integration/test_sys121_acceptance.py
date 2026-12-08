"""SYS-121 (#298, ADR-009): scripts/ingest_ksei_ownership.py --apply on newsaggregator_test.

Fixture: listed company SYQK and a file of three holders of it; month two is the same holders a month later."""
from datetime import date, datetime

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from tests.unit.test_sys121_acceptance import HEADER, _script, _xlsx  # noqa: E402

TICKER = "SYQK"
OCT, NOV = date(2026, 10, 30), date(2026, 11, 27)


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
    with c.get_session() as s:
        s.execute(text("INSERT INTO listed_companies (ticker, legal_name) VALUES (:t, 'PT Sys121 Kapital Tbk')"),
                  {"t": TICKER})
        s.execute(text("INSERT INTO listed_company_aliases (normalized_alias, alias, ticker, kind) "
                       "VALUES ('sys121 kapital', 'Sys121 Kapital', :t, 'legal')"), {"t": TICKER})
        s.commit()
    yield c
    _clean(c)


def _clean(c):
    with c.get_session() as s:
        ids = "SELECT entity_id FROM entities WHERE normalized_name LIKE '%sys121%'"
        s.execute(text(f"DELETE FROM entity_relations WHERE subject_id IN ({ids}) OR object_id IN ({ids})"))
        s.execute(text(f"DELETE FROM entity_aliases WHERE entity_id IN ({ids})"))
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE '%sys121%'"))
        s.execute(text("DELETE FROM listed_company_aliases WHERE ticker = :t"), {"t": TICKER})
        s.execute(text("DELETE FROM listed_companies WHERE ticker = :t"), {"t": TICKER})
        s.commit()


def _month(tmp_path, day, name):
    holders = [("PT Sys121 Holding Andalan", "Corporate", "CONTROLLER", 51.0),
               ("SYS121 NOMINEES LIMITED", "Private Bank", "", 10.1599999999999999),
               ("BUDI SYS121", "Individual", "", 2.5)]
    rows = [{"DATE": datetime(day.year, day.month, day.day), "SHARE_CODE": TICKER,
             "ISSUER_NAME": "SYS121 KAPITAL Tbk", "INVESTOR_NAME": n, "INVESTOR_CLASSIFICATION": cls,
             "CONTROLLER_OR_AFFILIATE": flag, "PERCENTAGE": pct} for n, cls, flag, pct in holders]
    sub = tmp_path / name
    sub.mkdir()
    return _xlsx(sub, HEADER, rows)


def _rows(c):
    with c.get_session() as s:
        return s.execute(text(
            "SELECT r.as_of, count(*) FROM entity_relations r JOIN entities o ON o.entity_id = r.object_id "
            "WHERE r.source = 'ksei' AND o.ticker = :t GROUP BY 1 ORDER BY 1"), {"t": TICKER}).fetchall()


def test_ac3_same_month_twice_is_unchanged_and_a_second_month_adds_its_as_of(client, tmp_path):
    october = _month(tmp_path, OCT, "oct")
    assert _script().main([october, "--apply"]) == 0
    first = _rows(client)
    assert first == [(OCT, 3)]
    assert _script().main([october, "--apply"]) == 0
    assert _rows(client) == first
    assert _script().main([_month(tmp_path, NOV, "nov"), "--apply"]) == 0
    assert _rows(client) == [(OCT, 3), (NOV, 3)]
