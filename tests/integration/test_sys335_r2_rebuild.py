"""SYS-335 Dev Round 2 (#699 / #799): `build_affiliations_quotes.py --rebuild` on newsaggregator_test."""
from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

from scripts import build_affiliations_quotes as builder  # noqa: E402

SINCE = 20991201  # far future: the quote re-scan sees only this file's articles
LINK = "https://example.test/sys335r2/%"


def _connect():
    conn = psycopg2.connect(
        host=os.environ["POSTGRES_DB_HOST"],
        port=int(os.environ["POSTGRES_DB_PORT"]),
        user=os.environ["POSTGRES_DB_USER"],
        password=os.environ["POSTGRES_DB_PASS"],
        dbname=os.environ["POSTGRES_DB_NAME"],
    )
    with conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        assert cur.fetchone()[0] == "newsaggregator_test"
    return conn


def _delete_seed(conn):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("SELECT sitemap_id FROM sitemaps WHERE link LIKE %s", (LINK,))
        sids = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT entity_id FROM entities WHERE normalized_name LIKE 'sys335r2%%'")
        eids = [r[0] for r in cur.fetchall()]
        cur.execute("DELETE FROM article_quotes WHERE sitemap_id = ANY(%s)", (sids,))
        cur.execute("DELETE FROM person_org_affiliations WHERE person_entity_id = ANY(%s)", (eids,))
        cur.execute("DELETE FROM entity_mentions WHERE sitemap_id = ANY(%s)", (sids,))
        cur.execute("DELETE FROM articles WHERE sitemap_id = ANY(%s)", (sids,))
        cur.execute("DELETE FROM sitemaps WHERE sitemap_id = ANY(%s)", (sids,))
        cur.execute("DELETE FROM entities WHERE entity_id = ANY(%s)", (eids,))
    conn.commit()


@pytest.fixture
def seeded():
    """A role-backed officer of one company, plus the stale co-mention row and quote org the old builder wrote."""
    conn = _connect()
    _delete_seed(conn)
    with conn.cursor() as cur:
        ids = {}
        for key, name, etype in (
            ("person", "Ratnawati Kusumadewi", "PERSON"),
            ("org", "PT Samudera Nusantara Abadi", "ORGANIZATION"),
            ("stale_org", "PT Cakrawala Timur Raya", "ORGANIZATION"),
        ):
            cur.execute(
                "INSERT INTO entities (name, normalized_name, entity_type) VALUES (%s, %s, %s) RETURNING entity_id",
                (name, f"sys335r2 {key}", etype),
            )
            ids[key] = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO sitemaps (sources, link, headline, posted_at, published_at, crawl_status) "
            "VALUES ('KONTAN', %s, 'Samudera Nusantara Ekspansi', 20991219, %s, 'saved') RETURNING sitemap_id",
            (LINK.replace("%", "a1"), datetime(2099, 12, 19, 8, 0, tzinfo=timezone.utc)),
        )
        ids["sitemap"] = sid = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO articles (sitemap_id, extracted_text) VALUES (%s, %s) RETURNING articles_id",
            (sid, '"Kami akan menambah armada kapal tahun depan," ujar Ratnawati Kusumadewi.'),
        )
        aid = cur.fetchone()[0]
        for eid, role in (
            (ids["person"], "Direktur Utama PT Samudera Nusantara Abadi"),
            (ids["org"], None),
            (ids["stale_org"], None),
        ):
            cur.execute(
                "INSERT INTO entity_mentions (article_id, sitemap_id, entity_id, source, role_text, posted_at) "
                "VALUES (%s, %s, %s, 'KONTAN', %s, '2099-12-19')",
                (aid, sid, eid, role),
            )
        cur.execute(
            "INSERT INTO person_org_affiliations (person_entity_id, org_entity_id, role_label, is_former, "
            "is_corsec_or_spokesperson, evidence_count, confidence) "
            "VALUES (%s, %s, 'co_mentioned_affiliate', false, false, 9, 0.8)",
            (ids["person"], ids["stale_org"]),
        )
    conn.commit()
    builder.run_nightly_build(conn, since_posted_at=SINCE)  # writes the quote row with its quote_id
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE article_quotes SET speaker_org_id = %s WHERE sitemap_id = %s RETURNING quote_id",
            (ids["stale_org"], sid),
        )
        ids["quote_id"] = cur.fetchone()[0]
    conn.commit()
    try:
        yield conn, ids
    finally:
        _delete_seed(conn)
        conn.close()


def _state(conn, ids):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT org_entity_id, role_label FROM person_org_affiliations WHERE person_entity_id = %s ORDER BY 1",
            (ids["person"],),
        )
        affiliations = cur.fetchall()
        cur.execute("SELECT quote_id, speaker_org_id FROM article_quotes WHERE sitemap_id = %s", (ids["sitemap"],))
        quotes = cur.fetchall()
    conn.rollback()
    return affiliations, quotes


def _expected_before(ids):
    return (
        [
            (ids["org"], "Direktur Utama PT Samudera Nusantara Abadi"),
            (ids["stale_org"], "co_mentioned_affiliate"),
        ],
        [(ids["quote_id"], ids["stale_org"])],
    )


def test_nightly_upsert_never_deletes_and_rebuild_removes_stale_rows_keeping_quote_ids(seeded):
    conn, ids = seeded
    assert _state(conn, ids) == _expected_before(ids)

    stats = builder.run_rebuild(conn, since_posted_at=SINCE, min_rows=1)

    assert stats.affiliations_deleted >= 2
    assert _state(conn, ids) == (
        [(ids["org"], "Direktur Utama PT Samudera Nusantara Abadi")],
        [(ids["quote_id"], ids["org"])],
    )


def test_rebuild_below_floor_changes_nothing(seeded):
    conn, ids = seeded
    with pytest.raises(builder.RebuildFloorError):
        builder.run_rebuild(conn, since_posted_at=SINCE, min_rows=10**9)
    assert _state(conn, ids) == _expected_before(ids)


def test_rebuild_rolls_back_the_delete_when_the_quote_refresh_fails(seeded, monkeypatch):
    conn, ids = seeded

    def fail(cur, rows):
        raise RuntimeError("quote upsert failed")

    monkeypatch.setattr(builder, "_upsert_quotes", fail)
    with pytest.raises(RuntimeError, match="quote upsert failed"):
        builder.run_rebuild(conn, since_posted_at=SINCE, min_rows=1)
    assert _state(conn, ids) == _expected_before(ids)
