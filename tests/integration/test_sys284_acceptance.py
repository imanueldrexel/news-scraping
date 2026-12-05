"""SYS-284 (#593): integration acceptance test for fts_lexeme_df builder on newsaggregator_test."""
import importlib.util
import os
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MIGRATE_PATH = os.path.join(REPO_ROOT, "scripts", "migrate.py")
SOURCE = "SYS284"


def _load_migrate():
    spec = importlib.util.spec_from_file_location("migrate_sys284", MIGRATE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _builder():
    try:
        from newscrawler.core import fts_lexeme_df
    except ImportError:
        fts_lexeme_df = None
    assert fts_lexeme_df is not None, "SYS-284: newscrawler.core.fts_lexeme_df does not exist"
    return fts_lexeme_df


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


def _clean(c):
    with c.get_session() as s:
        if s.execute(text("SELECT to_regclass('fts_lexeme_df') IS NOT NULL")).scalar():
            s.execute(text("DELETE FROM fts_lexeme_df"))
        s.execute(text("DELETE FROM crawl_log WHERE task = 'fts_lexeme_df'"))
        s.execute(text(
            "DELETE FROM chunks WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources = :src)"
        ), {"src": SOURCE})
        s.execute(text(
            "DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources = :src)"
        ), {"src": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :src"), {"src": SOURCE})
        s.commit()


def _seed_chunk(s, chunk_level, chunk_index, body):
    sid = s.execute(
        text(
            "INSERT INTO sitemaps (headline, link, sources, posted_at) "
            "VALUES ('SYS284 test', :link, :src, 20261205) RETURNING sitemap_id"
        ),
        {"link": f"https://sys284.test/{uuid.uuid4().hex}", "src": SOURCE},
    ).scalar()
    aid = s.execute(
        text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:sid, :txt) RETURNING articles_id"),
        {"sid": sid, "txt": body},
    ).scalar()
    s.execute(
        text(
            "INSERT INTO chunks (sitemap_id, article_id, chunk_level, chunk_index, chunk_total, "
            "is_first_chunk, is_last_chunk, text_content, token_count, chunk_status) "
            "VALUES (:sid, :aid, :lvl, :idx, 1, true, true, :txt, 5, 'embedded')"
        ),
        {"sid": sid, "aid": aid, "lvl": chunk_level, "idx": chunk_index, "txt": body},
    )


def test_ac3_fts_lexeme_df_builder_matches_l2_counts_excludes_l1_idempotent_and_registered(client):
    migrate_mod = _load_migrate()
    assert "migrate_fts_lexeme_df.sql" in migrate_mod.MIGRATIONS

    mod = _builder()
    with client.get_session() as s:
        _seed_chunk(s, 1, 0, "l1onlysys284token headline lead")
        _seed_chunk(s, 2, 0, "sys284alpha sys284beta sys284gamma")
        _seed_chunk(s, 2, 1, "sys284beta sys284gamma")
        _seed_chunk(s, 2, 2, "sys284gamma")
        s.commit()

    count1 = mod.run(client)
    assert count1 > 0

    with client.get_session() as s:
        first_rows = s.execute(text("SELECT word, ndoc FROM fts_lexeme_df ORDER BY word")).fetchall()
        first_map = {r[0]: int(r[1]) for r in first_rows}
        assert "l1onlysys284token" not in first_map

        for lex in ("sys284alpha", "sys284beta", "sys284gamma"):
            exact = s.execute(
                text("SELECT COUNT(*) FROM chunks WHERE chunk_level = 2 AND fts_vector @@ to_tsquery('simple', :q)"),
                {"q": f"'{lex}'"},
            ).scalar()
            assert first_map[lex] == int(exact)

        log_row = s.execute(
            text(
                "SELECT status, article_count, error_msg FROM crawl_log "
                "WHERE task = 'fts_lexeme_df' ORDER BY log_id DESC LIMIT 1"
            )
        ).fetchone()
        assert log_row is not None
        assert log_row[0] == "completed"
        assert int(log_row[1]) == count1
        assert str(count1) in (log_row[2] or "")

    count2 = mod.rebuild(client)
    assert count2 == count1
    with client.get_session() as s:
        second_rows = s.execute(text("SELECT word, ndoc FROM fts_lexeme_df ORDER BY word")).fetchall()
    assert [(r[0], int(r[1])) for r in second_rows] == [(r[0], int(r[1])) for r in first_rows]
