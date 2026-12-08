"""SYS-116 (#293) acceptance, against the test DB only: loading the listed-company CSVs twice, with one
legal name changed in between, leaves exactly the CSV's rows and reports the rename."""
import importlib.util
import os

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB_CONFIG = {'host': 'localhost', 'port': 5431, 'user': 'postgres', 'password': 'postgres',
             'dbname': 'newsaggregator_test'}  # NEVER the production DB
HEADER = "ticker,legal_name,sector,listing_date,delisting_date\n"
ROWS = "ZZQA,{name},,2001-02-03,\nZZQB,Uji Dua Tbk.,Keuangan,,\nZZQC,Uji Tiga Tbk.,,2010-11-12,\n"
ALIASES = ("alias,ticker,kind\n{name},ZZQA,legal\nZZQA,ZZQA,ticker\nUji Dua Tbk.,ZZQB,legal\nZZQB,ZZQB,ticker\n"
           "Uji Tiga Tbk.,ZZQC,legal\nZZQC,ZZQC,ticker\nUjidua,ZZQB,short\n")


@pytest.fixture
def conn():
    try:
        c = psycopg2.connect(**DB_CONFIG)
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    with c.cursor() as cur:
        cur.execute("DELETE FROM listed_company_aliases")
        cur.execute("DELETE FROM listed_companies")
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


def _write(tmp_path, name):
    companies, aliases = tmp_path / "companies.csv", tmp_path / "aliases.csv"
    companies.write_text(HEADER + ROWS.format(name=name), encoding="utf-8")
    aliases.write_text(ALIASES.format(name=name), encoding="utf-8")
    return str(companies), str(aliases)


def _counts(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT (SELECT count(*) FROM listed_companies), (SELECT count(*) FROM listed_company_aliases)")
        return cur.fetchone()


def test_ac2_loading_twice_with_a_renamed_company_keeps_the_csv_row_counts_and_reports_the_rename(conn, tmp_path):
    loader = _loader()

    first = loader.load(conn, *_write(tmp_path, "Uji Satu Tbk."))
    assert _counts(conn) == (3, 7)
    assert sorted(first.added) == ["ZZQA", "ZZQB", "ZZQC"] and first.renamed == []

    second = loader.load(conn, *_write(tmp_path, "Uji Satu Baru Tbk."))
    assert _counts(conn) == (3, 7)
    assert second.added == [] and second.renamed == [("ZZQA", "Uji Satu Tbk.", "Uji Satu Baru Tbk.")]
    assert "ZZQA" in loader.report_text(second) and "Uji Satu Baru Tbk." in loader.report_text(second)
    with conn.cursor() as cur:
        cur.execute("SELECT legal_name, listing_date FROM listed_companies WHERE ticker = 'ZZQA'")
        name, listed = cur.fetchone()
        cur.execute("SELECT ticker FROM listed_company_aliases WHERE normalized_alias = 'uji satu baru'")
        assert (name, str(listed), cur.fetchone()) == ("Uji Satu Baru Tbk.", "2001-02-03", ("ZZQA",))
