"""SYS-115 (#292) acceptance, against the test DB only: entity links migration A1 creates the anchor,
merge and relation tables, their SQLAlchemy models round-trip every column, and entity_relations
refuses a self-link and a repeated news row."""
import importlib.util
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

WIB = timezone(timedelta(hours=7))
DB_CONFIG = {'host': 'localhost', 'port': 5431, 'user': 'postgres', 'password': 'postgres',
             'dbname': 'newsaggregator_test'}  # NEVER the production DB
MIGRATION = "migrate_entity_links_a1.sql"
TABLES = ("listed_companies", "listed_company_aliases", "entity_merges", "entity_ticker_removals",
          "entity_relations")
TICKER = "ZZQX"


@pytest.fixture(scope="module")
def raw_conn():
    try:
        c = psycopg2.connect(**DB_CONFIG)
        c.autocommit = True
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    yield c
    c.close()


def _migrate_module():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "scripts", "migrate.py")
    spec = importlib.util.spec_from_file_location("migrate_for_sys115", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _existing_tables(conn):
    cur = conn.cursor()
    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
                "AND table_name = ANY(%s)", (list(TABLES),))
    return {row[0] for row in cur.fetchall()}


@pytest.fixture
def rows(raw_conn):
    """Two entities and one sitemap for the new tables to point at; everything is removed after."""
    cur = raw_conn.cursor()
    tag = uuid.uuid4().hex
    ids = []
    for suffix in ("a", "b"):
        cur.execute("INSERT INTO entities (name, normalized_name, entity_type, mention_count) "
                    "VALUES (%s, %s, 'ORGANIZATION', 0) RETURNING entity_id",
                    (f"sys115 {tag} {suffix}", f"sys115 {tag} {suffix}"))
        ids.append(cur.fetchone()[0])
    cur.execute("INSERT INTO sitemaps (headline, link, sources, posted_at) "
                "VALUES ('h', %s, 'CNBC', 20261116) RETURNING sitemap_id", (f"https://sys115.test/{tag}",))
    sitemap_id = cur.fetchone()[0]
    yield {"a": ids[0], "b": ids[1], "sitemap": sitemap_id}
    for table in TABLES:
        cur.execute("SELECT to_regclass(%s)", (table,))
        if cur.fetchone()[0] is None:
            continue
        if table == "listed_companies":
            continue
        column = {"listed_company_aliases": "ticker", "entity_merges": "survivor_id",
                  "entity_ticker_removals": "entity_id", "entity_relations": "subject_id"}[table]
        values = [TICKER] if column == "ticker" else ids
        cur.execute(f"DELETE FROM {table} WHERE {column} = ANY(%s)", (values,))
    cur.execute("SELECT to_regclass('listed_companies')")
    if cur.fetchone()[0] is not None:
        cur.execute("DELETE FROM listed_companies WHERE ticker = %s", (TICKER,))
    cur.execute("DELETE FROM sitemaps WHERE sitemap_id = %s", (sitemap_id,))
    cur.execute("DELETE FROM entities WHERE entity_id = ANY(%s)", (ids,))


def test_ac1_apply_pending_twice_creates_the_five_tables_once(raw_conn):
    migrate = _migrate_module()
    cur = raw_conn.cursor()
    for table in reversed(TABLES):
        cur.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    cur.execute("DELETE FROM schema_migrations WHERE name = %s", (MIGRATION,))
    assert _existing_tables(raw_conn) == set()

    conn = psycopg2.connect(**DB_CONFIG)
    try:
        first = migrate.apply_pending(conn)
        second = migrate.apply_pending(conn)
    finally:
        conn.close()

    assert first == [MIGRATION]
    assert _existing_tables(raw_conn) == set(TABLES)
    assert second == []


def _round_trip(row, key_column):
    """Insert one model row, read it back in a new session, return {column: stored value}."""
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    model = type(row)
    client = SQLAlchemyClient()
    with client.get_session() as session:
        session.add(row)
        session.commit()
        key = getattr(row, key_column)
    with client.get_session() as session:
        stored = session.query(model).filter(getattr(model, key_column) == key).one()
        return {column.name: getattr(stored, column.name) for column in model.__table__.columns}


def test_ac2_every_column_of_each_new_table_round_trips_through_its_model(raw_conn, rows):
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.links_table import (
        EntityMergesTable,
        EntityRelationsTable,
        EntityTickerRemovalsTable,
        ListedCompaniesTable,
        ListedCompanyAliasesTable,
    )
    moment = datetime(2026, 11, 16, 15, 59, tzinfo=WIB)
    later = datetime(2026, 11, 17, 8, 0, tzinfo=WIB)
    batch = f"sys115-{uuid.uuid4().hex}"
    alias = f"sys115 {uuid.uuid4().hex}"

    company = {"ticker": TICKER, "legal_name": "PT Uji Coba Tbk", "sector": "Keuangan",
               "listing_date": date(2001, 2, 3), "delisting_date": date(2025, 4, 5), "refreshed_at": moment}
    assert _round_trip(ListedCompaniesTable(**company), "ticker") == company

    alias_row = {"normalized_alias": alias, "alias": alias.upper(), "ticker": TICKER, "kind": "short"}
    assert _round_trip(ListedCompanyAliasesTable(**alias_row), "normalized_alias") == alias_row

    merge = {"batch_id": batch, "survivor_id": rows["a"],
             "merged_entity": {"entity_id": rows["b"], "name": "BRI", "ticker": None},
             "repointed_mentions": [11, 12], "deleted_mentions": [{"mention_id": 13, "sitemap_id": 7}],
             "aliases_added": [21], "survivor_before": {"ticker": "BBRI", "mention_count": 5},
             "applied_at": moment, "undone_at": later}
    stored = _round_trip(EntityMergesTable(**merge), "batch_id")
    assert stored.pop("merge_id") is not None
    assert stored == merge

    removal = {"entity_id": rows["a"], "batch_id": batch, "old_ticker": "PGAS", "applied_at": moment,
               "undone_at": later}
    assert _round_trip(EntityTickerRemovalsTable(**removal), "batch_id") == removal

    relation = {"subject_id": rows["a"], "object_id": rows["b"], "relation_type": "pemasok", "source": "news",
                "state": "rencana", "sitemap_id": rows["sitemap"], "evidence": "A memasok B.",
                "evidence_norm": "a memasok b.", "stake_pct": Decimal("51.2345"), "as_of": date(2026, 10, 31),
                "holder_kind": "holder", "model": "deepseek-chat", "created_at": moment}
    stored = _round_trip(EntityRelationsTable(**relation), "subject_id")
    assert stored.pop("relation_id") is not None
    assert stored == relation


NEWS_ROW = ("INSERT INTO entity_relations (subject_id, object_id, relation_type, source, sitemap_id, evidence) "
            "VALUES (%s, %s, 'pemasok', 'news', %s, %s)")


def test_ac3_a_self_relation_is_refused(raw_conn, rows):
    with pytest.raises(psycopg2.errors.CheckViolation):
        raw_conn.cursor().execute(NEWS_ROW, (rows["a"], rows["a"], rows["sitemap"], "A memasok A."))


def test_ac3_a_second_news_row_for_the_same_link_and_article_is_refused(raw_conn, rows):
    cur = raw_conn.cursor()
    cur.execute(NEWS_ROW, (rows["a"], rows["b"], rows["sitemap"], "A memasok B."))
    with pytest.raises(psycopg2.errors.UniqueViolation):
        cur.execute(NEWS_ROW, (rows["a"], rows["b"], rows["sitemap"], "B dipasok A."))
