"""SYS-221 (#491) acceptance AC1, against the test DB only: migration A2 gives `articles` the link-job state
columns (links_extracted, links_extract_attempts, last_link_error), a row written without them gets the
defaults, and scripts/migrate.py has nothing left to apply afterwards."""
import importlib.util
import os

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB_CONFIG = {'host': 'localhost', 'port': 5431, 'user': 'postgres', 'password': 'postgres',
             'dbname': 'newsaggregator_test'}  # NEVER the production DB
LINK = "https://example.test/sys221"


@pytest.fixture
def conn():
    try:
        c = psycopg2.connect(**DB_CONFIG)
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    yield c
    c.rollback()
    with c.cursor() as cur:
        cur.execute("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE link = %s)",
                    (LINK,))
        cur.execute("DELETE FROM sitemaps WHERE link = %s", (LINK,))
    c.commit()
    c.close()


def _migrate():
    spec = importlib.util.spec_from_file_location("migrate_sys221", os.path.join(ROOT, "scripts", "migrate.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ac1_articles_has_the_link_job_columns_with_their_defaults_and_a_rerun_applies_nothing(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT column_name, data_type, column_default, is_nullable FROM information_schema.columns "
                    "WHERE table_name = 'articles' AND column_name IN "
                    "('links_extracted', 'links_extract_attempts', 'last_link_error') ORDER BY column_name")
        columns = cur.fetchall()
    assert columns == [("last_link_error", "text", None, "YES"),
                       ("links_extract_attempts", "integer", "0", "NO"),
                       ("links_extracted", "boolean", "false", "NO")]

    with conn.cursor() as cur:
        cur.execute("INSERT INTO sitemaps (headline, link, sources, category, posted_at) "
                    "VALUES ('sys221', %s, 'TEST', 'news', 20261121) RETURNING sitemap_id", (LINK,))
        sitemap_id = cur.fetchone()[0]
        cur.execute("INSERT INTO articles (sitemap_id, extracted_text) VALUES (%s, 'teks') "
                    "RETURNING links_extracted, links_extract_attempts, last_link_error", (sitemap_id,))
        assert cur.fetchone() == (False, 0, None)
    conn.commit()

    assert _migrate().apply_pending(conn) == []
