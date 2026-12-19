"""SYS-319 (#679) AC1 integration tests against newsaggregator_test."""
import os
from datetime import date

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

from newscrawler.infrastructure.datasource.dataflow.model.entity_model import EntityMentionModel  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E402
    SQLAlchemyKnowledgeDataSource,
)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MIGRATION_PATH = os.path.join(REPO_ROOT, "scripts", "migrate_entity_mentions_role_text.sql")


def _connect_test_db():
    conn = psycopg2.connect(
        host=os.environ["POSTGRES_DB_HOST"],
        port=int(os.environ["POSTGRES_DB_PORT"]),
        user=os.environ["POSTGRES_DB_USER"],
        password=os.environ["POSTGRES_DB_PASS"],
        dbname=os.environ["POSTGRES_DB_NAME"],
    )
    with conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        db_name = cur.fetchone()[0]
    if db_name != "newsaggregator_test":
        conn.close()
        raise RuntimeError(f"Refusing to run SYS-319 integration test on {db_name!r}")
    return conn


def test_ac1_role_text_column_nullable_and_preexisting_rows_stay_null():
    assert os.path.exists(MIGRATION_PATH), "scripts/migrate_entity_mentions_role_text.sql is missing"
    migration_sql = open(MIGRATION_PATH, encoding="utf-8").read()

    conn = _connect_test_db()
    sitemap_id = None
    article_id = None
    entity_ids = []
    try:
        with conn.cursor() as cur:
            cur.execute(migration_sql)
        conn.commit()

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT data_type, is_nullable
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'entity_mentions'
                  AND column_name = 'role_text'
                """
            )
            col = cur.fetchone()
        assert col is not None, "entity_mentions.role_text column missing after migration"
        assert col[0] == "text"
        assert col[1] == "YES"

        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO sitemaps (headline, link, sources, posted_at) "
                "VALUES (%s, %s, %s, %s) RETURNING sitemap_id",
                ("SYS-319 AC1", "https://example.test/sys319-ac1", "KONTAN", 20261219),
            )
            sitemap_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO articles (sitemap_id, extracted_text) "
                "VALUES (%s, %s) RETURNING articles_id",
                (sitemap_id, "Dian Ediana Rae di Jakarta."),
            )
            article_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO entities (name, normalized_name, entity_type) "
                "VALUES (%s, %s, %s) RETURNING entity_id",
                ("Preexisting Person SYS319", "preexisting person sys319", "PERSON"),
            )
            pre_entity_id = cur.fetchone()[0]
            entity_ids.append(pre_entity_id)
            cur.execute(
                "INSERT INTO entity_mentions "
                "(entity_id, sitemap_id, article_id, posted_at, source) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING mention_id",
                (pre_entity_id, sitemap_id, article_id, date(2026, 12, 19), "KONTAN"),
            )
            pre_mention_id = cur.fetchone()[0]
        conn.commit()

        with conn.cursor() as cur:
            cur.execute(migration_sql)
            cur.execute("SELECT role_text FROM entity_mentions WHERE mention_id = %s", (pre_mention_id,))
            assert cur.fetchone()[0] is None
        conn.commit()

        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO entities (name, normalized_name, entity_type) "
                "VALUES (%s, %s, %s) RETURNING entity_id",
                ("Dian Ediana Rae SYS319", "dian ediana rae sys319", "PERSON"),
            )
            person_entity_id = cur.fetchone()[0]
            entity_ids.append(person_entity_id)
            cur.execute(
                "INSERT INTO entities (name, normalized_name, entity_type) "
                "VALUES (%s, %s, %s) RETURNING entity_id",
                ("OJK SYS319", "ojk sys319", "ORGANIZATION"),
            )
            org_entity_id = cur.fetchone()[0]
            entity_ids.append(org_entity_id)
        conn.commit()

        ds = SQLAlchemyKnowledgeDataSource(SQLAlchemyClient())
        ds.insert_entity_mention(EntityMentionModel(
            entity_id=person_entity_id,
            sitemap_id=sitemap_id,
            article_id=article_id,
            posted_at=date(2026, 12, 19),
            source="KONTAN",
            role_text="Kepala Eksekutif Pengawas Perbankan OJK",
        ))
        ds.insert_entity_mention(EntityMentionModel(
            entity_id=org_entity_id,
            sitemap_id=sitemap_id,
            article_id=article_id,
            posted_at=date(2026, 12, 19),
            source="KONTAN",
            role_text=None,
        ))

        with conn.cursor() as cur:
            cur.execute(
                "SELECT entity_id, role_text FROM entity_mentions WHERE sitemap_id = %s",
                (sitemap_id,),
            )
            rows = dict(cur.fetchall())
        assert rows[pre_entity_id] is None
        assert rows[person_entity_id] == "Kepala Eksekutif Pengawas Perbankan OJK"
        assert rows[org_entity_id] is None
    finally:
        with conn.cursor() as cur:
            if sitemap_id is not None:
                cur.execute("DELETE FROM entity_mentions WHERE sitemap_id = %s", (sitemap_id,))
            if article_id is not None:
                cur.execute("DELETE FROM articles WHERE articles_id = %s", (article_id,))
            if sitemap_id is not None:
                cur.execute("DELETE FROM sitemaps WHERE sitemap_id = %s", (sitemap_id,))
            if entity_ids:
                cur.execute("DELETE FROM entities WHERE entity_id = ANY(%s)", (entity_ids,))
        conn.commit()
        conn.close()
