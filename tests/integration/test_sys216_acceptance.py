"""SYS-216 (#485) acceptance AC3, against the test DB only: loading a sector file for two listed tickers twice
gives both their sector, the second load changes no row, and a company the file does not name keeps its own."""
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
        cur.execute("INSERT INTO listed_companies (ticker, legal_name, sector) VALUES "
                    "('ZZQA', 'Uji Satu Tbk.', NULL), ('ZZQB', 'Uji Dua Tbk.', NULL), ('ZZQC', 'Uji Tiga Tbk.', 'G')")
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
        "load_listed_sectors", os.path.join(ROOT, "scripts", "load_listed_sectors.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rows(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT ticker, sector, refreshed_at FROM listed_companies ORDER BY ticker")
        return cur.fetchall()


def test_ac3_loading_a_sector_file_twice_sets_two_sectors_once_and_leaves_the_others(conn, tmp_path):
    loader = _loader()
    path = tmp_path / "sectors.csv"
    path.write_text("ticker,sector\nZZQA,A\nZZQB,K\n", encoding="utf-8")

    first = loader.load(conn, str(path))
    after_first = _rows(conn)
    assert sorted(first) == ["ZZQA", "ZZQB"]
    assert [(t, s) for t, s, _ in after_first] == [("ZZQA", "A"), ("ZZQB", "K"), ("ZZQC", "G")]

    second = loader.load(conn, str(path))
    assert second == []
    assert _rows(conn) == after_first
