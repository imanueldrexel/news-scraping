"""SYS-228 (#500, ADR-034 §8): `core.comentions.rebuild` on newsaggregator_test. Two builds give the same rows, only
mentions of the last 90 days count, and the table is replaced in one transaction (a failed build keeps the old rows).

Fixture: X-Y share 3 recent articles from 2 outlets (kept); X-Z share 3, but 2 are 120 days old (absent); Y-Z share
3 articles that are all 120 days old (absent)."""
import uuid
from datetime import date, timedelta

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

SOURCE = "SYS228"
NAMES = ("Budi Sysduadelapan", "Bank Sysduadelapan", "Wati Sysduadelapan")
TODAY = date(2026, 11, 22)


def _cm():
    try:
        from newscrawler.core import comentions
    except ImportError:
        comentions = None
    assert comentions is not None, "SYS-228: newscrawler.core.comentions does not exist"
    return comentions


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
        exists = s.execute(text("SELECT to_regclass('entity_comentions') IS NOT NULL")).scalar()
        if exists:
            s.execute(text("DELETE FROM entity_comentions"))
        s.execute(text("DELETE FROM entity_mentions WHERE source LIKE :s"), {"s": SOURCE + "%"})
        s.execute(text("DELETE FROM entities WHERE name = ANY(:n)"), {"n": list(NAMES)})
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources=:s)"),
                  {"s": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.commit()


def _article(s, entity_ids, outlet, days_ago):
    sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at) VALUES ('t', :l, :s, 20261101) "
                         "RETURNING sitemap_id"), {"l": f"https://sys228.test/{uuid.uuid4().hex}", "s": SOURCE}).scalar()
    aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, 'x') RETURNING articles_id"),
                    {"i": sid}).scalar()
    for e in entity_ids:
        s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                       "VALUES (:e, :s, :a, :p, :src)"),
                  {"e": e, "s": sid, "a": aid, "p": TODAY - timedelta(days=days_ago), "src": SOURCE + outlet})


@pytest.fixture
def world(client):
    with client.get_session() as s:
        x, y, z = (s.execute(text("INSERT INTO entities (name, normalized_name, entity_type) VALUES (:n, :nn, :k) "
                                  "RETURNING entity_id"), {"n": n, "nn": n.lower(), "k": k}).scalar()
                   for n, k in zip(NAMES, ("PERSON", "ORGANIZATION", "PERSON")))
        for outlet, days in (("A", 1), ("B", 2), ("A", 3)):
            _article(s, [x, y], outlet, days)
        for outlet, days in (("A", 5), ("B", 120), ("A", 120)):
            _article(s, [x, z], outlet, days)
        for outlet in ("A", "B", "A"):
            _article(s, [y, z], outlet, 120)
        s.commit()
    return x, y, z


def _rows(c):
    with c.get_session() as s:
        return [tuple(r) for r in s.execute(text(
            "SELECT entity_a, entity_b, n_articles, n_outlets, npmi FROM entity_comentions ORDER BY 1, 2")).fetchall()]


def test_ac3_two_builds_agree_only_the_window_counts_and_a_failed_build_keeps_the_table(client, world, monkeypatch):
    x, y, z = world
    cm = _cm()
    with client.get_session() as s:
        s.execute(text("INSERT INTO entity_comentions (entity_a, entity_b, n_articles, n_outlets, npmi) "
                       "VALUES (:a, :b, 99, 9, 0.5)"), {"a": min(y, z), "b": max(y, z)})       # a stale row
        s.commit()

    cm.rebuild(client, today=TODAY)
    first = _rows(client)
    ours = [(a, b, n, o) for a, b, n, o, _ in first if {a, b} <= {x, y, z}]
    assert ours == [(min(x, y), max(x, y), 3, 2)]

    cm.rebuild(client, today=TODAY)
    assert _rows(client) == first

    def broken(*args, **kwargs):
        raise RuntimeError("insert failed")
    monkeypatch.setattr(cm, "_insert", broken)
    with pytest.raises(RuntimeError):
        cm.rebuild(client, today=TODAY)
    assert _rows(client) == first
