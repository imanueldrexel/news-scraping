"""SYS-225 (#497, ADR-034 §5): `scripts/merge_entities.py --top N --apply` folds the batch's variants on
newsaggregator_test, every merged name becomes an entity_aliases row pointing at the survivor, and `--undo-batch`
restores entities, entity_mentions and entity_aliases exactly.

Fixture: an organisation in three forms ("Name (ACR)", "ACR", "Name") and a person with an honorific variant."""
import importlib.util
import os
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from newscrawler.core.entity_normalizer import EntityNormalizer  # noqa: E402

SOURCE = "SYS225"
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                      "scripts", "merge_entities.py")
# (name, type, mentions); the survivors are the long organisation name and the bare person name
FIXTURE = (("Badan Sysdualima Nasional (BSDLN)", "ORGANIZATION", 3), ("BSDLN", "ORGANIZATION", 2),
           ("Badan Sysdualima Nasional", "ORGANIZATION", 4),
           ("Dr. Wati Sysdualima", "PERSON", 1), ("Wati Sysdualima", "PERSON", 3))
NAMES = [_n for _n, _, _ in FIXTURE]
_normalize = EntityNormalizer().normalize


def _main(argv):
    """main's exit code; an argument it does not know is a failed assertion, not an argparse exit."""
    try:
        return _script().main(argv)
    except SystemExit as e:
        return f"argparse exit {e.code}"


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
    ours = "SELECT entity_id FROM entities WHERE name = ANY(:n)"
    with c.get_session() as s:
        s.execute(text(f"DELETE FROM entity_merges WHERE survivor_id IN ({ours})"), {"n": NAMES})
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
                         "RETURNING sitemap_id"), {"l": f"https://sys225.test/{uuid.uuid4().hex}", "s": SOURCE}).scalar()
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
        s.commit()
    return ids


def _snapshot(c):
    with c.get_session() as s:
        return {t: [tuple(r) for r in s.execute(text(f"SELECT * FROM {t} ORDER BY 1")).fetchall()]
                for t in ("entities", "entity_mentions", "entity_aliases")}


def test_ac3_merged_names_become_aliases_and_undo_restores_the_snapshot(client, world):
    survivors = {"Badan Sysdualima Nasional (BSDLN)": "Badan Sysdualima Nasional",
                 "BSDLN": "Badan Sysdualima Nasional", "Dr. Wati Sysdualima": "Wati Sysdualima"}
    before = _snapshot(client)

    assert _main(["--top", "500", "--apply"]) == 0

    with client.get_session() as s:
        for merged, survivor in survivors.items():
            alias = s.execute(text("SELECT entity_id FROM entity_aliases WHERE normalized_alias = :a"),
                              {"a": _normalize(merged)}).scalar()
            assert alias == world[survivor], f"{merged!r} -> alias {alias}, survivor {world[survivor]}"
        left = s.execute(text("SELECT count(*) FROM entities WHERE name = ANY(:n)"), {"n": NAMES}).scalar()
        assert left == 2
        batch = s.execute(text("SELECT DISTINCT batch_id FROM entity_merges WHERE survivor_id = ANY(:i)"),
                          {"i": [world[v] for v in set(survivors.values())]}).scalars().all()
    assert len(batch) == 1

    assert _main(["--undo-batch", batch[0]]) == 0

    assert _snapshot(client) == before
