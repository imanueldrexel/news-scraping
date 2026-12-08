"""SYS-118 (#295, ADR-009): the partial unique index entities_ticker_uq, through scripts/migrate.py on
newsaggregator_test. Each test starts from the index dropped and unrecorded, and teardown applies it again."""
import importlib.util
import os

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

MIGRATION = "migrate_entities_ticker_uq.sql"
INDEX = "entities_ticker_uq"
TICKER = "SYQT"
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                      "scripts", "migrate.py")


def _migrate():
    spec = importlib.util.spec_from_file_location("migrate_sys118", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _clean(cur):
    cur.execute("DELETE FROM entities WHERE normalized_name LIKE '%%sys118%%'")


@pytest.fixture
def conn():
    try:
        c = psycopg2.connect(host=os.environ["POSTGRES_DB_HOST"], port=int(os.environ["POSTGRES_DB_PORT"]),
                             user=os.environ["POSTGRES_DB_USER"], password=os.environ["POSTGRES_DB_PASS"],
                             dbname=os.environ["POSTGRES_DB_NAME"])
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    with c.cursor() as cur:
        cur.execute("SELECT current_database()")
        assert cur.fetchone()[0] == "newsaggregator_test"
        _clean(cur)
        cur.execute(f"DROP INDEX IF EXISTS {INDEX}")
        cur.execute("DELETE FROM schema_migrations WHERE name = %s", (MIGRATION,))
    c.commit()
    yield c
    c.rollback()
    with c.cursor() as cur:
        _clean(cur)
    c.commit()
    _migrate().apply_pending(c)
    c.close()


def _entity(cur, name, ticker):
    cur.execute("INSERT INTO entities (name, normalized_name, entity_type, ticker) "
                "VALUES (%s, %s, 'ORGANIZATION', %s)", (name, name.lower(), ticker))


def _recorded(cur):
    cur.execute("SELECT count(*) FROM schema_migrations WHERE name = %s", (MIGRATION,))
    return cur.fetchone()[0]


def _index_exists(cur):
    cur.execute("SELECT count(*) FROM pg_indexes WHERE tablename = 'entities' AND indexname = %s", (INDEX,))
    return cur.fetchone()[0]


def test_ac1_migration_fails_on_a_shared_ticker_and_is_not_recorded(conn):
    with conn.cursor() as cur:
        _entity(cur, "Bank Sys118 A", TICKER)
        _entity(cur, "Bank Sys118 B", TICKER)
    conn.commit()
    with pytest.raises(psycopg2.Error):
        _migrate().apply_pending(conn)
    conn.rollback()
    with conn.cursor() as cur:
        assert _recorded(cur) == 0
        assert _index_exists(cur) == 0


def test_ac2_migration_creates_the_index_and_refuses_a_second_holder(conn):
    with conn.cursor() as cur:
        _entity(cur, "Bank Sys118 A", TICKER)
        _entity(cur, "Bank Sys118 B", None)
        _entity(cur, "Bank Sys118 C", None)          # many null tickers stay allowed (partial index)
    conn.commit()
    assert MIGRATION in _migrate().apply_pending(conn)
    with conn.cursor() as cur:
        assert _index_exists(cur) == 1 and _recorded(cur) == 1
        with pytest.raises(psycopg2.errors.UniqueViolation):
            _entity(cur, "Bank Sys118 D", TICKER)
