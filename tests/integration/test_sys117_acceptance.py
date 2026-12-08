"""SYS-117 (#294, ADR-009): scripts/merge_entities.py on newsaggregator_test.

Fixture: listed company SYQA, three variants of its name (the most-mentioned is the survivor), one
row that holds SYQA but is not the company, and an article that mentions two of the variants."""
import importlib.util
import os
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

SOURCE = "SYS117"
TICKER = "SYQA"
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                      "scripts", "merge_entities.py")


def _script():
    spec = importlib.util.spec_from_file_location("merge_entities", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
        ids = "SELECT entity_id FROM entities WHERE normalized_name LIKE '%sys117%'"
        s.execute(text(f"DELETE FROM entity_merges WHERE survivor_id IN ({ids})"))
        s.execute(text(f"DELETE FROM entity_ticker_removals WHERE entity_id IN ({ids})"))
        s.execute(text(f"DELETE FROM entity_mentions WHERE entity_id IN ({ids}) OR source = :s"), {"s": SOURCE})
        s.execute(text(f"DELETE FROM entity_aliases WHERE entity_id IN ({ids})"))
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE '%sys117%'"))
        s.execute(text("DELETE FROM listed_company_aliases WHERE ticker = :t"), {"t": TICKER})
        s.execute(text("DELETE FROM listed_companies WHERE ticker = :t"), {"t": TICKER})
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources=:s)"),
                  {"s": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.commit()


def _entity(s, name, ticker):
    return s.execute(text("INSERT INTO entities (name, normalized_name, entity_type, ticker) "
                          "VALUES (:n, :nn, 'ORGANIZATION', :t) RETURNING entity_id"),
                     {"n": name, "nn": name.lower(), "t": ticker}).scalar()


def _article(s, posted_at):
    sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at) VALUES ('t', :l, :s, :p) "
                         "RETURNING sitemap_id"), {"l": f"https://sys117.test/{uuid.uuid4().hex}", "s": SOURCE,
                                                   "p": posted_at}).scalar()
    aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, 'x') RETURNING articles_id"),
                    {"i": sid}).scalar()
    return sid, aid


def _mention(s, entity_id, sitemap_id, article_id, posted_at):
    s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                   "VALUES (:e, :s, :a, :d, :src)"),
              {"e": entity_id, "s": sitemap_id, "a": article_id, "d": posted_at, "src": SOURCE})


@pytest.fixture
def world(client):
    """-> dict of ids. Mentions: big 3 articles, small 2 (one shared with big), tiny 1, wrong 2."""
    with client.get_session() as s:
        s.execute(text("INSERT INTO listed_companies (ticker, legal_name) VALUES (:t, 'PT Bank Sys117 Indonesia Tbk')"),
                  {"t": TICKER})
        for alias, kind in (("bank sys117 indonesia", "legal"), ("syqa", "ticker"), ("sys117", "short")):
            s.execute(text("INSERT INTO listed_company_aliases (normalized_alias, alias, ticker, kind) "
                           "VALUES (:a, :a, :t, :k)"), {"a": alias, "t": TICKER, "k": kind})
        big = _entity(s, "PT Bank Sys117 Indonesia Tbk", TICKER)
        small = _entity(s, "Bank Sys117 Indonesia", None)
        tiny = _entity(s, "Sys117", TICKER)
        wrong = _entity(s, "Pertamina Sys117 MOR", TICKER)
        arts = [_article(s, 20261101 + k) for k in range(5)]
        for k in range(3):
            _mention(s, big, *arts[k], f"2026-11-0{k + 1}")
        _mention(s, small, *arts[0], "2026-11-01")          # the same article as big's first
        _mention(s, small, *arts[3], "2026-11-04")
        _mention(s, tiny, *arts[4], "2026-11-05")
        _mention(s, wrong, *arts[0], "2026-11-01")
        _mention(s, wrong, *arts[4], "2026-11-05")
        for eid in (big, small, tiny, wrong):
            s.execute(text("UPDATE entities SET mention_count = (SELECT count(*) FROM entity_mentions WHERE "
                           "entity_id = :e), first_seen_at = (SELECT min(posted_at) FROM entity_mentions WHERE "
                           "entity_id = :e), last_seen_at = (SELECT max(posted_at) FROM entity_mentions WHERE "
                           "entity_id = :e) WHERE entity_id = :e"), {"e": eid})
        s.commit()
    return {"big": big, "small": small, "tiny": tiny, "wrong": wrong}


def _snapshot(c):
    with c.get_session() as s:
        return {t: [tuple(r) for r in s.execute(text(f"SELECT * FROM {t} ORDER BY 1")).fetchall()]
                for t in ("entities", "entity_mentions", "entity_aliases")}


def test_ac2_apply_folds_the_variants_into_one_entity(client, world):
    assert _script().main(["--apply"]) == 0
    with client.get_session() as s:
        holders = s.execute(text("SELECT entity_id, mention_count, first_seen_at, last_seen_at FROM entities "
                                 "WHERE ticker = :t"), {"t": TICKER}).fetchall()
        assert [h.entity_id for h in holders] == [world["big"]]
        per_article = s.execute(text("SELECT sitemap_id, count(*) FROM entity_mentions WHERE entity_id = :e "
                                     "GROUP BY 1"), {"e": world["big"]}).fetchall()
        assert len(per_article) == 5 and all(n == 1 for _, n in per_article)    # every article once
        assert (holders[0].mention_count, str(holders[0].first_seen_at), str(holders[0].last_seen_at)) == (
            5, "2026-11-01", "2026-11-05")
        wrong = s.execute(text("SELECT ticker, mention_count FROM entities WHERE entity_id = :e"),
                          {"e": world["wrong"]}).fetchone()
        assert (wrong.ticker, wrong.mention_count) == (None, 2)
        assert s.execute(text("SELECT count(*) FROM entity_mentions WHERE entity_id = :e"),
                         {"e": world["wrong"]}).scalar() == 2
        aliases = {r.normalized_alias: r.entity_id for r in s.execute(
            text("SELECT normalized_alias, entity_id FROM entity_aliases"))}
        assert aliases["bank sys117 indonesia"] == world["big"] and aliases["sys117"] == world["big"]
        assert s.execute(text("SELECT count(*) FROM entities WHERE entity_id = ANY(:i)"),
                         {"i": [world["small"], world["tiny"]]}).scalar() == 0


def test_ac3_undo_batch_restores_the_snapshot_row_for_row(client, world):
    before = _snapshot(client)
    assert _script().main(["--apply"]) == 0
    assert _snapshot(client) != before
    with client.get_session() as s:
        batch = s.execute(text("SELECT batch_id FROM entity_merges WHERE survivor_id = :e"),
                          {"e": world["big"]}).scalar()
    assert _script().main(["--undo-batch", batch]) == 0
    assert _snapshot(client) == before


def test_ac4_apply_refuses_while_the_run_lock_is_held(client, world):
    from newscrawler.tools.run_lock import RunLock
    before = _snapshot(client)
    with RunLock(purpose="test"):
        assert _script().main(["--apply"]) == 2
    assert _snapshot(client) == before


def test_ac4_apply_refuses_while_extraction_is_running(client, world):
    before = _snapshot(client)
    with client.get_session() as s:
        log_id = s.execute(text("INSERT INTO crawl_log (website, task, status) "
                                "VALUES ('SYS117', 'extract_knowledge', 'started') RETURNING log_id")).scalar()
        s.commit()
    try:
        assert _script().main(["--apply"]) == 2
    finally:
        with client.get_session() as s:
            s.execute(text("DELETE FROM crawl_log WHERE log_id = :i"), {"i": log_id})
            s.commit()
    assert _snapshot(client) == before


def test_a_dry_run_changes_nothing(client, world):
    before = _snapshot(client)
    assert _script().main([]) == 0
    assert _snapshot(client) == before
