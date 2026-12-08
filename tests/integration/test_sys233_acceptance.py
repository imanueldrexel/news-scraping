"""SYS-233 (#506): merge_entities must delete and archive entity_ticker_removals rows referencing a
merged entity (and restore them on --undo-batch) so merging does not hit entity_ticker_removals_entity_id_fkey."""
import importlib.util
import os
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from newscrawler.core.entity_normalizer import EntityNormalizer  # noqa: E402

SOURCE = "SYS233"
EARLIER_BATCH = "merge-sys233-earlier"
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                      "scripts", "merge_entities.py")
FIXTURE = (
    ("Badan Sysduatiga Nasional", "ORGANIZATION", 4),
    ("Badan Sysduatiga Nasional (BSDTG)", "ORGANIZATION", 2),
)
NAMES = [n for n, _, _ in FIXTURE]
_normalize = EntityNormalizer().normalize


def _script():
    spec = importlib.util.spec_from_file_location("merge_entities", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _main(argv):
    try:
        return _script().main(argv)
    except SystemExit as e:
        return f"argparse exit {e.code}"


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
    ours = "SELECT entity_id FROM entities WHERE name = ANY(:n)"
    with c.get_session() as s:
        s.execute(text(f"DELETE FROM entity_merges WHERE survivor_id IN ({ours})"), {"n": NAMES})
        s.execute(text(f"DELETE FROM entity_ticker_removals WHERE batch_id = :b OR entity_id IN ({ours})"),
                  {"b": EARLIER_BATCH, "n": NAMES})
        s.execute(text(f"DELETE FROM entity_mentions WHERE entity_id IN ({ours}) OR source = :s"),
                  {"n": NAMES, "s": SOURCE})
        s.execute(text(f"DELETE FROM entity_aliases WHERE entity_id IN ({ours}) OR normalized_alias = ANY(:nn)"),
                  {"n": NAMES, "nn": [_normalize(n) for n in NAMES]})
        s.execute(text("DELETE FROM entities WHERE name = ANY(:n)"), {"n": NAMES})
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources=:s)"),
                  {"s": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.commit()


def _mention(s, entity_id):
    sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at) VALUES ('t', :l, :s, 20261101) "
                         "RETURNING sitemap_id"), {"l": f"https://sys233.test/{uuid.uuid4().hex}", "s": SOURCE}).scalar()
    aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, 'x') RETURNING articles_id"),
                    {"i": sid}).scalar()
    s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                   "VALUES (:e, :s, :a, '2026-11-01', :src)"), {"e": entity_id, "s": sid, "a": aid, "src": SOURCE})


@pytest.fixture
def world(client):
    ids = {}
    with client.get_session() as s:
        for name, kind, mentions in FIXTURE:
            ids[name] = s.execute(text("INSERT INTO entities (name, normalized_name, entity_type) "
                                       "VALUES (:n, :nn, :k) RETURNING entity_id"),
                                  {"n": name, "nn": _normalize(name), "k": kind}).scalar()
            for _ in range(mentions):
                _mention(s, ids[name])
            s.execute(text("UPDATE entities SET mention_count = :c WHERE entity_id = :e"),
                      {"c": mentions, "e": ids[name]})
        s.execute(text(
            "INSERT INTO entity_ticker_removals (entity_id, batch_id, old_ticker) VALUES (:e, :b, 'SYTC')"),
            {"e": ids["Badan Sysduatiga Nasional (BSDTG)"], "b": EARLIER_BATCH})
        s.commit()
    return ids


def _snapshot(c):
    with c.get_session() as s:
        return {
            "entities": [tuple(r) for r in s.execute(text("SELECT * FROM entities ORDER BY 1")).fetchall()],
            "entity_mentions": [tuple(r) for r in s.execute(text("SELECT * FROM entity_mentions ORDER BY 1")).fetchall()],
            "entity_aliases": [tuple(r) for r in s.execute(text("SELECT * FROM entity_aliases ORDER BY 1")).fetchall()],
            "entity_ticker_removals": [tuple(r) for r in s.execute(
                text("SELECT * FROM entity_ticker_removals ORDER BY 1, 2, 3, 4")).fetchall()],
        }


def test_ac1_merge_applies_when_merged_entity_has_ticker_removal_and_earlier_undo_restores_ticker(client, world):
    survivor_id = world["Badan Sysduatiga Nasional"]
    merged_id = world["Badan Sysduatiga Nasional (BSDTG)"]

    assert _main(["--top", "500", "--apply"]) == 0

    with client.get_session() as s:
        assert s.execute(text("SELECT count(*) FROM entities WHERE entity_id = :m"), {"m": merged_id}).scalar() == 0
        assert s.execute(text("SELECT count(*) FROM entities WHERE entity_id = :s"), {"s": survivor_id}).scalar() == 1
        batch_b2 = s.execute(text(
            "SELECT batch_id FROM entity_merges WHERE survivor_id = :s AND undone_at IS NULL"),
            {"s": survivor_id}).scalar()
    assert batch_b2

    assert _main(["--undo-batch", batch_b2]) == 0
    assert _main(["--undo-batch", EARLIER_BATCH]) == 0

    with client.get_session() as s:
        assert s.execute(text("SELECT ticker FROM entities WHERE entity_id = :m"), {"m": merged_id}).scalar() == "SYTC"
        undone = s.execute(text(
            "SELECT undone_at FROM entity_ticker_removals WHERE entity_id = :m AND batch_id = :b"),
            {"m": merged_id, "b": EARLIER_BATCH}).scalar()
        assert undone is not None


def test_ac2_undo_batch_restores_entities_mentions_aliases_and_ticker_removals_snapshot(client, world):
    survivor_id = world["Badan Sysduatiga Nasional"]
    before = _snapshot(client)

    assert _main(["--top", "500", "--apply"]) == 0
    with client.get_session() as s:
        batch_b2 = s.execute(text(
            "SELECT batch_id FROM entity_merges WHERE survivor_id = :s AND undone_at IS NULL"),
            {"s": survivor_id}).scalar()
    assert batch_b2

    assert _main(["--undo-batch", batch_b2]) == 0
    assert _snapshot(client) == before
