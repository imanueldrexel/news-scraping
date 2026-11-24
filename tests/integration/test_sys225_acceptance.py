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


# AC4's prune (owner gate 2, 2026-11-23): one merge undone on its own. The two merged names share an article, so
# the kept merge's duplicate of it was deleted against the undone one's: the survivor must get it back.
UNDO_FIXTURE = (("Badan Sysduaundo Nasional", "ORGANIZATION", 4), ("Badan Sysduaundo Nasional (BSDUN)", "ORGANIZATION", 3),
                ("BSDUN", "ORGANIZATION", 2))
UNDO_NAMES = [_n for _n, _, _ in UNDO_FIXTURE]


def _clean_undo(c):
    ours = "SELECT entity_id FROM entities WHERE name = ANY(:n)"
    with c.get_session() as s:
        s.execute(text(f"DELETE FROM entity_merges WHERE survivor_id IN ({ours})"), {"n": UNDO_NAMES})
        s.execute(text(f"DELETE FROM entity_mentions WHERE entity_id IN ({ours}) OR source = :s"),
                  {"n": UNDO_NAMES, "s": SOURCE})
        s.execute(text(f"DELETE FROM entity_aliases WHERE entity_id IN ({ours}) OR normalized_alias = ANY(:nn)"),
                  {"n": UNDO_NAMES, "nn": [_normalize(n) for n in UNDO_NAMES]})
        s.execute(text("DELETE FROM entities WHERE name = ANY(:n)"), {"n": UNDO_NAMES})
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources=:s)"),
                  {"s": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.commit()


@pytest.fixture
def undo_world(client):
    _clean_undo(client)
    ids = {}
    with client.get_session() as s:
        for name, kind, mentions in UNDO_FIXTURE:
            ids[name] = s.execute(text("INSERT INTO entities (name, normalized_name, entity_type) "
                                       "VALUES (:n, :nn, :k) RETURNING entity_id"),
                                  {"n": name, "nn": _normalize(name), "k": kind}).scalar()
            for _ in range(mentions):
                _mention(s, ids[name])
        shared = s.execute(text("SELECT sitemap_id, article_id FROM entity_mentions WHERE entity_id = :e LIMIT 1"),
                           {"e": ids["BSDUN"]}).fetchone()
        s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                       "VALUES (:e, :s, :a, '2026-11-01', :src)"),
                  {"e": ids["Badan Sysduaundo Nasional (BSDUN)"], "s": shared.sitemap_id, "a": shared.article_id,
                   "src": SOURCE})
        s.execute(text("UPDATE entities e SET mention_count = c.n, first_seen_at = c.mn, last_seen_at = c.mx FROM "
                       "(SELECT entity_id, count(*) AS n, min(posted_at) AS mn, max(posted_at) AS mx "
                       "FROM entity_mentions GROUP BY entity_id) c WHERE c.entity_id = e.entity_id "
                       "AND e.entity_id = ANY(:i)"), {"i": list(ids.values())})
        s.commit()
    yield ids
    _clean_undo(client)


def _rows(s, table, entity_id):
    return [tuple(r) for r in s.execute(text(f"SELECT * FROM {table} WHERE entity_id = :e ORDER BY 1"),
                                        {"e": entity_id}).fetchall()]


def test_ac4_one_merge_is_undone_exactly_and_the_groups_other_merge_stays(client, undo_world):
    survivor = undo_world["Badan Sysduaundo Nasional"]
    before = _snapshot(client)
    with client.get_session() as s:
        kept_before = {n: {t: _rows(s, t, undo_world[n]) for t in ("entities", "entity_mentions", "entity_aliases")}
                       for n in UNDO_NAMES}

    assert _main(["--top", "500", "--apply"]) == 0
    with client.get_session() as s:
        merges = s.execute(text("SELECT merge_id, batch_id, merged_entity->>'name' AS name FROM entity_merges "
                                "WHERE survivor_id = :s AND undone_at IS NULL ORDER BY merge_id"),
                           {"s": survivor}).fetchall()
    assert len(merges) == 2, merges
    undone, kept = merges[0], merges[1]

    with client.get_session() as s:
        assert _script().undo_merges(s, undone.batch_id, [undone.merge_id]) == 1

    with client.get_session() as s:
        for table in ("entities", "entity_mentions", "entity_aliases"):
            assert _rows(s, table, undo_world[undone.name]) == kept_before[undone.name][table], table
        assert _rows(s, "entities", undo_world[kept.name]) == [], "the group's other merge must stay"
        alias = s.execute(text("SELECT entity_id FROM entity_aliases WHERE normalized_alias = :a"),
                          {"a": _normalize(kept.name)}).scalar()
        assert alias == survivor
        sitemaps = set(s.execute(text("SELECT sitemap_id FROM entity_mentions WHERE entity_id = :e"),
                                 {"e": survivor}).scalars())
        own = {r[2] for n in ("Badan Sysduaundo Nasional", kept.name) for r in kept_before[n]["entity_mentions"]}
        assert sitemaps == own, "the survivor holds its own articles and the kept merge's, the shared one included"
        count = s.execute(text("SELECT mention_count FROM entities WHERE entity_id = :e"), {"e": survivor}).scalar()
        assert count == len(sitemaps)
        open_merges = s.execute(text("SELECT merged_entity->>'name' FROM entity_merges WHERE survivor_id = :s "
                                     "AND undone_at IS NULL"), {"s": survivor}).scalars().all()
        assert open_merges == [kept.name]

    assert _main(["--undo-batch", undone.batch_id]) == 0
    assert _snapshot(client) == before


def _open_merges(s, batch_id):
    return s.execute(text("SELECT count(*) FROM entity_merges WHERE batch_id = :b AND undone_at IS NULL"),
                     {"b": batch_id}).scalar()


def test_ac4_undo_merged_takes_entity_ids_prints_what_it_undid_and_a_second_run_undoes_nothing(
        client, undo_world, capsys):
    assert _main(["--top", "500", "--apply"]) == 0
    with client.get_session() as s:
        undone = s.execute(text("SELECT batch_id, (merged_entity->>'entity_id')::bigint AS entity_id, "
                                "merged_entity->>'name' AS name FROM entity_merges WHERE survivor_id = :s "
                                "AND undone_at IS NULL ORDER BY merge_id LIMIT 1"),
                           {"s": undo_world["Badan Sysduaundo Nasional"]}).fetchone()
        open_before = _open_merges(s, undone.batch_id)
    argv = ["--undo-merged", str(undone.entity_id), "--batch", undone.batch_id]
    capsys.readouterr()

    assert _main(argv + ["--dry-run"]) == 0
    assert undone.name in capsys.readouterr().out
    with client.get_session() as s:
        assert _open_merges(s, undone.batch_id) == open_before, "a dry run writes nothing"

    assert _main(argv) == 0
    assert undone.name in capsys.readouterr().out
    with client.get_session() as s:
        assert _open_merges(s, undone.batch_id) == open_before - 1
        assert _rows(s, "entities", undone.entity_id), "the merged entity exists again"

    assert _main(argv) == 0, "a second run undoes nothing and exits 0"
    assert "nothing to undo" in capsys.readouterr().out
    with client.get_session() as s:
        assert _open_merges(s, undone.batch_id) == open_before - 1
