"""SYS-267 (#559) AC2: EntityStore.rising_entities on seeded entity_mentions (newsaggregator_test)."""
import uuid
from datetime import date, timedelta

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

SOURCE = "SYS267"
AS_OF = date(2026, 6, 15)
TAG = "sys267"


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
        s.execute(text("DELETE FROM entity_mentions WHERE source = :s"), {"s": SOURCE})
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE :t"), {"t": TAG + "%"})
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources=:s)"),
                  {"s": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.commit()


def _articles(c, n: int, day: date) -> list:
    ids = []
    with c.get_session() as s:
        for _ in range(n):
            sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at) "
                                 "VALUES ('t', :l, :s, :p) RETURNING sitemap_id"),
                            {"l": f"https://sys267.test/{uuid.uuid4().hex}", "s": SOURCE,
                             "p": int(day.strftime("%Y%m%d"))}).scalar()
            aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, 'x') "
                                 "RETURNING articles_id"), {"i": sid}).scalar()
            ids.append((sid, aid, day))
        s.commit()
    return ids


def _entity(c, name: str) -> int:
    with c.get_session() as s:
        eid = s.execute(text("INSERT INTO entities (name, normalized_name, entity_type) "
                             "VALUES (:n, :nn, 'ORGANIZATION') RETURNING entity_id"),
                        {"n": name, "nn": TAG + name.lower()}).scalar()
        s.commit()
    return eid


def _mention(c, eid: int, articles: list):
    with c.get_session() as s:
        for sid, aid, day in articles:
            s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                           "VALUES (:e, :s, :a, :d, :src)"), {"e": eid, "s": sid, "a": aid, "d": day, "src": SOURCE})
        s.commit()


def test_ac2_rising_entities_ranks_the_burst_above_the_standing_name(client):
    from newscrawler.web.entity_pages import EntityStore
    this_week = _articles(client, 200, AS_OF - timedelta(days=3))
    before = _articles(client, 200, AS_OF - timedelta(days=20))
    on_as_of = _articles(client, 2, AS_OF)

    standing, new, short = (_entity(client, n) for n in ("Standing Body", "New Body", "Short Body"))
    _mention(client, standing, this_week + before)
    _mention(client, new, this_week[:25] + on_as_of[:1])       # 25 this week, 0 before, 1 dated on as_of
    _mention(client, short, this_week[:19] + on_as_of[1:])      # 19 this week: 20 only if the as_of day counted

    calls = []
    original = client.get_session

    class Recording:
        def __init__(self, session):
            self.session = session

        def execute(self, stmt, *args, **kwargs):
            calls.append(str(stmt))
            return self.session.execute(stmt, *args, **kwargs)

        def __getattr__(self, name):
            return getattr(self.session, name)

    class Ctx:
        def __init__(self, ctx):
            self.ctx = ctx

        def __enter__(self):
            return Recording(self.ctx.__enter__())

        def __exit__(self, *exc):
            return self.ctx.__exit__(*exc)

    client.get_session = lambda *a, **k: Ctx(original(*a, **k))
    rows = EntityStore(client).rising_entities(AS_OF)
    client.get_session = original

    by_id = {r.entity_id: r for r in rows}
    ids = [r.entity_id for r in rows]
    assert new in by_id and standing in by_id
    assert ids.index(new) < ids.index(standing), "the burst must outrank the standing name"
    assert short not in by_id, "19 articles this week is under the floor (the as_of day must not count)"
    assert by_id[new].r7 == 25 and by_id[new].base == 0, "a mention dated on as_of must not be counted"
    assert by_id[standing].r7 == 200 and by_id[standing].base == 200
    assert any("set local jit = off" in c.lower() for c in calls), "the read must switch JIT off in its session"
