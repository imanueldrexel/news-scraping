"""SYS-220 (#490) acceptance, against the test DB only: scripts/load_listed_companies.py keeps a stored sector when
the company file's sector cell is empty (AC1), and still adds a new company with sector NULL (AC2)."""
import importlib.util
import os

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB_CONFIG = {'host': 'localhost', 'port': 5431, 'user': 'postgres', 'password': 'postgres',
             'dbname': 'newsaggregator_test'}  # NEVER the production DB


@pytest.fixture
def conn():
    try:
        c = psycopg2.connect(**DB_CONFIG)
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    with c.cursor() as cur:
        cur.execute("DELETE FROM listed_company_aliases")
        cur.execute("DELETE FROM listed_companies")
        cur.execute("INSERT INTO listed_companies (ticker, legal_name, sector) VALUES ('ZZQC', 'Uji Tiga Tbk.', 'G')")
    c.commit()
    yield c
    c.rollback()
    with c.cursor() as cur:
        cur.execute("DELETE FROM listed_company_aliases")
        cur.execute("DELETE FROM listed_companies")
    c.commit()
    c.close()


def _loader():
    spec = importlib.util.spec_from_file_location(
        "load_listed_companies", os.path.join(ROOT, "scripts", "load_listed_companies.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _files(tmp_path):
    companies = tmp_path / "companies.csv"
    companies.write_text("ticker,legal_name,sector,listing_date,delisting_date\n"
                         "ZZQC,Uji Tiga Tbk.,,2018-07-11,\n"
                         "ZZQD,Uji Empat Tbk.,,2020-01-02,\n", encoding="utf-8")
    aliases = tmp_path / "aliases.csv"
    aliases.write_text("alias,ticker,kind\nUji Tiga Tbk.,ZZQC,legal\nUji Empat Tbk.,ZZQD,legal\n", encoding="utf-8")
    return str(companies), str(aliases)


def _sector(conn, ticker):
    with conn.cursor() as cur:
        cur.execute("SELECT sector FROM listed_companies WHERE ticker = %s", (ticker,))
        return cur.fetchall()


def test_ac1_an_empty_sector_cell_keeps_the_stored_sector(conn, tmp_path):
    _loader().load(conn, *_files(tmp_path))
    assert _sector(conn, "ZZQC") == [("G",)]


def test_ac2_a_new_company_with_an_empty_sector_cell_is_added_with_sector_null(conn, tmp_path):
    report = _loader().load(conn, *_files(tmp_path))
    assert report.added == ["ZZQD"]
    assert _sector(conn, "ZZQD") == [(None,)]
