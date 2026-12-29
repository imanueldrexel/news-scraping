"""SYS-219 (#488) acceptance AC2: scripts/ingest_ksei_ownership.py --apply on newsaggregator_test. Listed company
SYQX holds 30% of listed company SYQY under its own legal name, in the long "Perusahaan Perseroan" form KSEI
uses; the relation's subject must be SYQX's issuer entity and no untickered entity is made for the holder."""
from datetime import datetime

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from tests.unit.test_sys121_acceptance import HEADER, _script, _xlsx  # noqa: E402

X, Y = "SYQX", "SYQY"
COMPANIES = [(X, "Sys219 Induk Karya (Persero) Tbk.", "sys219 induk karya"),
             (Y, "Sys219 Anak Beton Tbk.", "sys219 anak beton")]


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
        for ticker, legal, key in COMPANIES:
            s.execute(text("INSERT INTO listed_companies (ticker, legal_name) VALUES (:t, :n)"),
                      {"t": ticker, "n": legal})
            s.execute(text("INSERT INTO listed_company_aliases (normalized_alias, alias, ticker, kind) "
                           "VALUES (:k, :n, :t, 'legal')"), {"k": key, "n": legal, "t": ticker})
        s.commit()
    yield c
    _clean(c)


def _clean(c):
    with c.get_session() as s:
        ids = "SELECT entity_id FROM entities WHERE normalized_name LIKE '%sys219%'"
        s.execute(text(f"DELETE FROM entity_relations WHERE subject_id IN ({ids}) OR object_id IN ({ids})"))
        s.execute(text(f"DELETE FROM entity_ticker_removals WHERE entity_id IN ({ids})"))
        s.execute(text(f"DELETE FROM entity_aliases WHERE entity_id IN ({ids})"))
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE '%sys219%'"))
        s.execute(text("DELETE FROM listed_company_aliases WHERE ticker IN (:x, :y)"), {"x": X, "y": Y})
        s.execute(text("DELETE FROM listed_companies WHERE ticker IN (:x, :y)"), {"x": X, "y": Y})
        s.commit()


def test_ac2_a_listed_holder_is_its_issuer_entity_and_no_untickered_entity_is_made(client, tmp_path):
    rows = [{"DATE": datetime(2026, 10, 30), "SHARE_CODE": Y, "ISSUER_NAME": "SYS219 ANAK BETON Tbk",
             "INVESTOR_NAME": "PERUSAHAAN PERSEROAN (PERSERO) PT SYS219 INDUK KARYA TBK",
             "INVESTOR_CLASSIFICATION": "Corporate", "CONTROLLER_OR_AFFILIATE": "CONTROLLER", "PERCENTAGE": 30.0}]
    assert _script().main([_xlsx(tmp_path, HEADER, rows), "--apply"]) == 0

    with client.get_session() as s:
        subjects = s.execute(text(
            "SELECT e.ticker FROM entity_relations r JOIN entities e ON e.entity_id = r.subject_id "
            "JOIN entities o ON o.entity_id = r.object_id WHERE r.source = 'ksei' AND o.ticker = :y"),
            {"y": Y}).fetchall()
        untickered = s.execute(text(
            "SELECT name FROM entities WHERE normalized_name LIKE '%sys219%' AND ticker IS NULL")).fetchall()
    assert subjects == [(X,)]
    assert untickered == []


def test_a_month_loaded_again_after_the_holder_resolves_keeps_no_row_under_the_old_holder(client, tmp_path):
    rows = [{"DATE": datetime(2026, 10, 30), "SHARE_CODE": Y, "ISSUER_NAME": "SYS219 ANAK BETON Tbk",
             "INVESTOR_NAME": "PT SYS219 INDUK KARYA HOLDING TBK", "INVESTOR_CLASSIFICATION": "Corporate",
             "CONTROLLER_OR_AFFILIATE": "CONTROLLER", "PERCENTAGE": 30.0}]
    path = _xlsx(tmp_path, HEADER, rows)
    assert _script().main([path, "--apply"]) == 0                     # no anchor yet: an untickered holder
    with client.get_session() as s:
        s.execute(text("INSERT INTO listed_company_aliases (normalized_alias, alias, ticker, kind) "
                       "VALUES ('sys219 induk karya holding', 'Sys219 Induk Karya Holding', :x, 'legal')"), {"x": X})
        s.commit()
    assert _script().main([path, "--apply"]) == 0

    with client.get_session() as s:
        subjects = s.execute(text(
            "SELECT e.ticker FROM entity_relations r JOIN entities e ON e.entity_id = r.subject_id "
            "JOIN entities o ON o.entity_id = r.object_id WHERE r.source = 'ksei' AND o.ticker = :y"),
            {"y": Y}).fetchall()
    assert subjects == [(X,)]
