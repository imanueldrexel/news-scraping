"""SYS-389 (#791, ADR-058 "Merge and undo (Phase 0)") acceptance, on newsaggregator_test only: merging moves
affiliations and quote speakers, undo restores them, recounts mentions and crosses batches, and a past survivor
can be merged away.

The migration is applied here: test_sys115 rebuilds entity_merges with the old foreign key while the migration
stays recorded as applied."""
import copy
import importlib.util
import logging
import os
import random
import uuid
from datetime import date

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "merge_entities.py")
MIGRATION = "migrate_entity_merges_past_survivor.sql"
SOURCE = "SYS389"
FKEY = "entity_merges_survivor_id_fkey"
INDEX = "entity_merges_merged_id"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _migration_sql():
    with open(os.path.join(ROOT, "scripts", MIGRATION), encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="module")
def merger():
    return _load("merge_entities_sys389", SCRIPT)


@pytest.fixture
def client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    c = SQLAlchemyClient()
    try:
        with c.get_session() as s:
            assert s.execute(text("SELECT current_database()")).scalar() == "newsaggregator_test"
    except AssertionError:
        raise
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    _clean(c)
    yield c
    _clean(c)


@pytest.fixture
def migrated(client):
    with client.get_session() as s:
        s.connection().exec_driver_sql(_migration_sql())
        s.commit()
    return client


OURS = "SELECT entity_id FROM entities WHERE normalized_name LIKE 'sys389 %'"


def _clean(c):
    with c.get_session() as s:
        # ledger rows name entities that may be merged away, so they are found by their own names
        s.execute(text("DELETE FROM entity_merges WHERE merged_entity->>'normalized_name' LIKE 'sys389 %'"))
        s.execute(text(f"DELETE FROM entity_ticker_removals WHERE entity_id IN ({OURS})"))
        s.execute(text(f"DELETE FROM entity_relations WHERE subject_id IN ({OURS}) OR object_id IN ({OURS})"))
        s.execute(text("DELETE FROM article_quotes WHERE sitemap_id IN "
                       "(SELECT sitemap_id FROM sitemaps WHERE sources = :s)"), {"s": SOURCE})
        s.execute(text(f"DELETE FROM person_org_affiliations WHERE person_entity_id IN ({OURS}) "
                       f"OR org_entity_id IN ({OURS})"))
        s.execute(text("DELETE FROM entity_mentions WHERE source = :s"), {"s": SOURCE})
        s.execute(text(f"DELETE FROM entity_aliases WHERE entity_id IN ({OURS})"))
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE 'sys389 %'"))
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources=:s)"),
                  {"s": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.commit()


# ---------------------------------------------------------------- fixtures


def _entity(s, name, kind="ORGANIZATION", ticker=None):
    return s.execute(text(
        "INSERT INTO entities (name, normalized_name, entity_type, ticker, mention_count) "
        "VALUES (:n, :nn, :k, :t, 0) RETURNING entity_id"),
        {"n": f"SYS389 {name}", "nn": f"sys389 {name.lower()}", "k": kind, "t": ticker}).scalar()


def _article(s, day=1):
    sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at) VALUES ('t', :l, :s, 20261101) "
                         "RETURNING sitemap_id"), {"l": f"https://sys389.test/{uuid.uuid4().hex}",
                                                   "s": SOURCE}).scalar()
    aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, 'x') RETURNING articles_id"),
                    {"i": sid}).scalar()
    return {"sitemap": sid, "article": aid, "day": date(2026, 11, day)}


def _mention(s, entity_id, article):
    s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                   "VALUES (:e, :s, :a, :d, :src)"),
              {"e": entity_id, "s": article["sitemap"], "a": article["article"], "d": article["day"], "src": SOURCE})


def _sync_counts(s, ids):
    s.execute(text(
        "UPDATE entities e SET mention_count = x.c, first_seen_at = x.mn, last_seen_at = x.mx FROM "
        "(SELECT i.id, count(m.mention_id) AS c, min(m.posted_at) AS mn, max(m.posted_at) AS mx "
        " FROM unnest(CAST(:ids AS bigint[])) i(id) LEFT JOIN entity_mentions m ON m.entity_id = i.id GROUP BY i.id) x "
        "WHERE e.entity_id = x.id"), {"ids": list(ids)})


def _affiliation(s, person, org, former=False, role="Direktur", count=1):
    s.execute(text(
        "INSERT INTO person_org_affiliations (person_entity_id, org_entity_id, role_label, is_former, evidence_count, "
        "confidence, first_seen, last_seen) VALUES (:p, :o, :r, :f, :c, 0.9, '2026-11-01', '2026-11-02')"),
        {"p": person, "o": org, "r": role, "f": former, "c": count})


def _quote(s, article, speaker, org):
    return s.execute(text(
        "INSERT INTO article_quotes (sitemap_id, speaker_entity_id, speaker_org_id, quote_text, quote_5gram_hash, "
        "quote_verb) VALUES (:s, :p, :o, 'q', :h, 'kata') RETURNING quote_id"),
        {"s": article["sitemap"], "p": speaker, "o": org, "h": uuid.uuid4().hex}).scalar()


def _relation(s, subject, obj, sitemap_id, relation_type="pemasok"):
    return s.execute(text(
        "INSERT INTO entity_relations (subject_id, object_id, relation_type, source, sitemap_id, evidence) "
        "VALUES (:s, :o, :t, 'news', :sm, 'e') RETURNING relation_id"),
        {"s": subject, "o": obj, "t": relation_type, "sm": sitemap_id}).scalar()


def _merge(c, merger, batch, survivor, merged, ticker=None):
    """One merge through the script's own path; `ticker` is given to the survivor, logged under the batch."""
    with c.get_session() as s:
        rows = {r.entity_id: r for r in s.execute(
            text("SELECT entity_id, name, ticker FROM entities WHERE entity_id = ANY(:i)"),
            {"i": [survivor, merged]})}
        row = lambda e: merger.Row(e, rows[e].name, rows[e].ticker, 0, 0, None)  # noqa: E731
        merger.apply_group(s, batch, merger.Group(rows[survivor].ticker, row(survivor), [row(merged)], []))
        if ticker:
            merger._set_ticker(s, batch, survivor, ticker)
        s.commit()


def _open(c, batch=None):
    """{merged entity_id: (merge_id, batch_id, survivor_id)} of the open sys389 merges."""
    with c.get_session() as s:
        rows = s.execute(text(
            "SELECT merge_id, batch_id, survivor_id, (merged_entity->>'entity_id')::bigint AS m FROM entity_merges "
            "WHERE undone_at IS NULL AND merged_entity->>'normalized_name' LIKE 'sys389 %'")).fetchall()
    return {r.m: (r.merge_id, r.batch_id, r.survivor_id) for r in rows if batch in (None, r.batch_id)}


def _undo_batch(c, merger, batch):
    with c.get_session() as s:
        rc = merger.undo_batch(s, batch)
        s.rollback()
    return rc


def _undo_merged(c, merger, batch, ids):
    with c.get_session() as s:
        rc = merger.undo_merged(s, batch, ids)
        s.rollback()
    return rc


def _state(c, ids, quote_ids=()):
    """The entity, mention, alias, relation, affiliation and quote rows of these ids, without alias_id/updated_at."""
    ids = list(ids)
    with c.get_session() as s:
        def rows(sql, **p):
            return [r[0] for r in s.execute(text(sql), p or {"i": ids})]
        return {
            "entities": {r["entity_id"]: {k: v for k, v in r.items() if k != "updated_at"} for r in rows(
                "SELECT to_jsonb(e) FROM entities e WHERE entity_id = ANY(:i)")},
            "mentions": {r["mention_id"]: r for r in rows(
                "SELECT to_jsonb(m) FROM entity_mentions m WHERE entity_id = ANY(:i)")},
            "aliases": sorted((r["normalized_alias"], r["alias_name"], r["entity_id"]) for r in rows(
                "SELECT to_jsonb(a) FROM entity_aliases a WHERE entity_id = ANY(:i)")),
            "relations": {r["relation_id"]: r for r in rows(
                "SELECT to_jsonb(r) FROM entity_relations r WHERE subject_id = ANY(:i) OR object_id = ANY(:i)")},
            "affiliations": {(r["person_entity_id"], r["org_entity_id"], r["is_former"]): r for r in rows(
                "SELECT to_jsonb(a) FROM person_org_affiliations a WHERE person_entity_id = ANY(:i) "
                "OR org_entity_id = ANY(:i)")},
            "quotes": {r["quote_id"]: r for r in rows(
                "SELECT to_jsonb(q) FROM article_quotes q WHERE quote_id = ANY(:q)", q=list(quote_ids))},
        }


def _count_and_rows(c, entity_id):
    with c.get_session() as s:
        return s.execute(text(
            "SELECT e.mention_count, (SELECT count(*) FROM entity_mentions m WHERE m.entity_id = e.entity_id) "
            "FROM entities e WHERE entity_id = :e"), {"e": entity_id}).one()


# ---------------------------------------------------------------- AC1


def test_ac1_affiliations_and_quotes_follow_the_merge_and_come_back_on_undo(migrated, merger):
    c = migrated
    with c.get_session() as s:
        ids = {"org_s": _entity(s, "Org S"), "org_m": _entity(s, "Org M"), "org_x": _entity(s, "Org X"),
               "p_s": _entity(s, "Person S", "PERSON"), "p_m": _entity(s, "Person M", "PERSON"),
               "p_x": _entity(s, "Person X", "PERSON")}
        # organisation side: one row moves, one collides with the survivor's key, a former row does not collide
        _affiliation(s, ids["p_x"], ids["org_m"], role="Komisaris", count=7)
        _affiliation(s, ids["p_x"], ids["org_s"], role="Direktur Utama", count=3)
        _affiliation(s, ids["p_x"], ids["org_m"], former=True)
        # person side
        _affiliation(s, ids["p_m"], ids["org_x"])
        _affiliation(s, ids["p_m"], ids["org_m"], former=True, count=5)
        art = [_article(s) for _ in range(3)]
        quotes = [_quote(s, art[0], ids["p_m"], ids["org_m"]), _quote(s, art[1], ids["p_x"], ids["org_m"]),
                  _quote(s, art[2], ids["p_m"], ids["org_x"])]
        s.commit()
    start = _state(c, ids.values(), quotes)

    batch = f"sys389-{uuid.uuid4().hex}"
    _merge(c, merger, batch, ids["org_s"], ids["org_m"])
    _merge(c, merger, batch, ids["p_s"], ids["p_m"])

    merged = _state(c, ids.values(), quotes)
    assert set(merged["affiliations"]) == {
        (ids["p_x"], ids["org_s"], False), (ids["p_x"], ids["org_s"], True), (ids["p_s"], ids["org_x"], False),
        (ids["p_s"], ids["org_s"], True)}
    assert merged["affiliations"][(ids["p_x"], ids["org_s"], False)] == \
        start["affiliations"][(ids["p_x"], ids["org_s"], False)], "the survivor's colliding row is unchanged"
    assert {q: (r["speaker_entity_id"], r["speaker_org_id"]) for q, r in merged["quotes"].items()} == {
        quotes[0]: (ids["p_s"], ids["org_s"]), quotes[1]: (ids["p_x"], ids["org_s"]),
        quotes[2]: (ids["p_s"], ids["org_x"])}
    with c.get_session() as s:
        ledger = s.execute(text("SELECT merged_entity FROM entity_merges WHERE batch_id = :b "
                                "AND survivor_id = :s"), {"b": batch, "s": ids["org_s"]}).scalar()
    assert start["affiliations"][(ids["p_x"], ids["org_m"], False)] in ledger["_deleted_affiliations"]

    assert _undo_batch(c, merger, batch) == 0
    after = _state(c, ids.values(), quotes)
    assert after["affiliations"] == start["affiliations"]
    assert after["quotes"] == start["quotes"]


# ---------------------------------------------------------------- AC2


@pytest.mark.parametrize("how", ["undo_batch", "undo_merged"])
def test_ac2_counts_follow_the_mention_rows_after_an_undo(migrated, merger, how):
    c = migrated
    with c.get_session() as s:
        survivor, merged = _entity(s, "Count S"), _entity(s, "Count M")
        for eid in (survivor, survivor, merged):
            _mention(s, eid, _article(s))
        _sync_counts(s, [survivor, merged])
        s.commit()
    batch = f"sys389-{uuid.uuid4().hex}"
    _merge(c, merger, batch, survivor, merged)
    with c.get_session() as s:      # extraction adds a mention after the merge and keeps the count
        _mention(s, survivor, _article(s, day=5))
        s.execute(text("UPDATE entities SET mention_count = mention_count + 1 WHERE entity_id = :e"), {"e": survivor})
        s.commit()

    if how == "undo_batch":
        assert _undo_batch(c, merger, batch) == 0
    else:
        assert _undo_merged(c, merger, batch, [merged]) == 0

    assert tuple(_count_and_rows(c, survivor)) == (3, 3)
    assert tuple(_count_and_rows(c, merged)) == (1, 1)


# ---------------------------------------------------------------- AC3


def _schema(c):
    with c.get_session() as s:
        fkey = s.execute(text("SELECT count(*) FROM pg_constraint WHERE conname = :n"), {"n": FKEY}).scalar()
        index = s.execute(text("SELECT indexdef FROM pg_indexes WHERE indexname = :n"), {"n": INDEX}).scalar()
    return fkey, index


def test_ac3_the_migration_runs_twice_and_a_past_survivor_can_be_merged_away(client, merger):
    c = client
    assert MIGRATION in _load("migrate_for_sys389", os.path.join(ROOT, "scripts", "migrate.py")).MIGRATIONS
    with c.get_session() as s:      # the schema as it is before the migration
        s.execute(text(f"ALTER TABLE entity_merges DROP CONSTRAINT IF EXISTS {FKEY}"))
        s.execute(text(f"DROP INDEX IF EXISTS {INDEX}"))
        s.execute(text("DELETE FROM entity_merges m WHERE NOT EXISTS "
                       "(SELECT 1 FROM entities e WHERE e.entity_id = m.survivor_id)"))
        s.execute(text(f"ALTER TABLE entity_merges ADD CONSTRAINT {FKEY} FOREIGN KEY (survivor_id) "
                       "REFERENCES entities(entity_id)"))
        a, b, z = _entity(s, "Fk A"), _entity(s, "Fk B"), _entity(s, "Fk Z")
        s.commit()
    _merge(c, merger, f"sys389-{uuid.uuid4().hex}", b, a)     # the code works before the migration

    for _ in range(2):
        with c.get_session() as s:
            s.connection().exec_driver_sql(_migration_sql())
            s.commit()

    fkey, index = _schema(c)
    assert fkey == 0
    assert index and "merged_entity" in index and "undone_at IS NULL" in index
    _merge(c, merger, f"sys389-{uuid.uuid4().hex}", z, b)
    assert set(_open(c)) == {a, b}


# ---------------------------------------------------------------- AC4


def _three(c):
    with c.get_session() as s:
        ids = {k: _entity(s, f"Chain {k}") for k in "ABSZ"}
        for eid in ids.values():
            _mention(s, eid, _article(s))
        _sync_counts(s, ids.values())
        s.commit()
    return ids, f"sys389-1-{uuid.uuid4().hex}", f"sys389-2-{uuid.uuid4().hex}"


def test_ac4_undoing_the_older_batch_keeps_the_newer_one(migrated, merger):
    c = migrated
    ids, one, two = _three(c)
    _merge(c, merger, one, ids["S"], ids["A"])
    _merge(c, merger, two, ids["S"], ids["B"])

    assert _undo_batch(c, merger, one) == 0

    assert {m: v[1:] for m, v in _open(c).items()} == {ids["B"]: (two, ids["S"])}
    assert tuple(_count_and_rows(c, ids["A"])) == (1, 1)
    assert tuple(_count_and_rows(c, ids["S"])) == (2, 2)


def test_ac4_a_survivor_merged_away_refuses_and_names_the_blocking_merge(migrated, merger, caplog):
    c = migrated
    ids, one, two = _three(c)
    start = _state(c, ids.values())
    _merge(c, merger, one, ids["S"], ids["A"])
    _merge(c, merger, two, ids["Z"], ids["S"])
    before, ledger = _state(c, ids.values()), _open(c)
    blocking = ledger[ids["S"]][0]

    with caplog.at_level(logging.INFO, logger="merge_entities"):
        assert merger.main(["--undo-batch", one]) == 2

    assert f"merge {blocking}" in caplog.text
    assert _state(c, ids.values()) == before
    assert _open(c) == ledger
    assert merger.main(["--undo-merged", str(ids["A"]), "--batch", one]) == 2
    assert _state(c, ids.values()) == before
    assert merger.main(["--undo-batch", two]) == 0
    assert merger.main(["--undo-batch", one]) == 0
    assert _state(c, ids.values()) == start


def test_ac4_a_ticker_holder_merged_away_refuses(migrated, merger, caplog):
    c = migrated
    ids, one, two = _three(c)
    _merge(c, merger, one, ids["S"], ids["A"])
    with c.get_session() as s:      # batch one also changed Z's ticker; Z is then merged away by batch two
        merger._set_ticker(s, one, ids["Z"], "ZZQA")
        s.commit()
    _merge(c, merger, two, ids["B"], ids["Z"])
    before, ledger = _state(c, ids.values()), _open(c)

    with caplog.at_level(logging.INFO, logger="merge_entities"):
        assert merger.main(["--undo-batch", one]) == 2

    assert f"merge {ledger[ids['Z']][0]}" in caplog.text
    assert _state(c, ids.values()) == before
    assert _open(c) == ledger


# ---------------------------------------------------------------- AC5

SEEDS = range(120)
ORGS, PERSONS, ARTICLES = 6, 4, 5


def _world(c, rng, tag):
    with c.get_session() as s:
        orgs = [_entity(s, f"R {tag} org {i}") for i in range(ORGS)]
        people = [_entity(s, f"R {tag} person {i}", "PERSON") for i in range(PERSONS)]
        ids = orgs + people
        arts = [_article(s, day=i + 1) for i in range(ARTICLES)]
        for eid in ids:
            for art in rng.sample(arts, rng.randint(0, 3)):
                _mention(s, eid, art)
        for eid in rng.sample(ids, 3):
            s.execute(text("INSERT INTO entity_aliases (alias_name, normalized_alias, entity_id) "
                           "VALUES (:a, :a, :e)"), {"a": f"sys389 alias {tag} {eid}", "e": eid})
        pairs = [(a, b) for a in ids for b in orgs if a != b]
        seen = set()
        for a, b in (rng.choice(pairs) for _ in range(16)):
            key = (a, b, rng.choice(["pemasok", "mitra"]), rng.choice(arts[:2])["sitemap"])
            if key not in seen:
                seen.add(key)
                _relation(s, a, b, key[3], key[2])
        keys = [(p, o, f) for p in people for o in orgs for f in (False, True)]
        for n, (p, o, f) in enumerate(rng.sample(keys, 14)):
            _affiliation(s, p, o, former=f, role=f"role {n}", count=n + 1)
        quotes = [_quote(s, rng.choice(arts), rng.choice(people + [None]), rng.choice(orgs + [None]))
                  for _ in range(8)]
        _sync_counts(s, ids)
        s.commit()
    return orgs, people, ids, quotes


def _apply_model(state, survivor, merged):
    """One merge on the plain-Python copy of the rows: what ADR-058 says a merge does."""
    ents, mentions = state["entities"], state["mentions"]
    seen = {m["sitemap_id"] for m in mentions.values() if m["entity_id"] == survivor}
    for key, m in list(mentions.items()):
        if m["entity_id"] == merged:
            if m["sitemap_id"] in seen:
                del mentions[key]
            else:
                m["entity_id"] = survivor
    aliases = [(n, a, survivor if e == merged else e) for n, a, e in state["aliases"]]
    name = ents[merged]
    if all(n != name["normalized_name"] for n, _, _ in aliases):
        aliases.append((name["normalized_name"], name["name"], survivor))
    state["aliases"] = sorted(aliases)

    relations = state["relations"]
    news = {(r["subject_id"], r["object_id"], r["relation_type"], r["sitemap_id"]) for r in relations.values()}

    def dropped(r):
        ends = (r["subject_id"], r["object_id"])
        if ends in ((merged, survivor), (survivor, merged)):
            return True
        rest = (r["relation_type"], r["sitemap_id"])
        return (ends[0] == merged and (survivor, ends[1]) + rest in news) or \
               (ends[1] == merged and (ends[0], survivor) + rest in news)

    for key in [k for k, r in relations.items() if dropped(r)]:
        del relations[key]
    for r in relations.values():
        for side in ("subject_id", "object_id"):
            if r[side] == merged:
                r[side] = survivor

    affs = state["affiliations"]
    for key in sorted(k for k in affs if merged in k[:2]):
        row = affs.pop(key)
        new = (survivor if key[0] == merged else key[0], survivor if key[1] == merged else key[1], key[2])
        if new not in affs:
            affs[new] = dict(row, person_entity_id=new[0], org_entity_id=new[1])
    for q in state["quotes"].values():
        for col in ("speaker_entity_id", "speaker_org_id"):
            if q[col] == merged:
                q[col] = survivor

    del ents[merged]
    days = [m["posted_at"] for m in mentions.values() if m["entity_id"] == survivor]
    ents[survivor].update(mention_count=len(days), first_seen_at=min(days, default=None),
                          last_seen_at=max(days, default=None))


def _expected(start, history, tickers):
    """The starting rows with the remaining merges replayed in their order; a batch's ticker follows its merges."""
    state = copy.deepcopy(start)
    batches = {b for b, _, _ in history} | set(tickers)
    for batch in sorted(batches, key=lambda b: int(b.rsplit("-", 1)[1])):
        for b, survivor, merged in history:
            if b == batch:
                _apply_model(state, survivor, merged)
        if batch in tickers:
            entity, ticker = tickers[batch]
            state["entities"][entity]["ticker"] = ticker
    return state


def _refused(history, tickers, batch, targets, whole_batch):
    """Must this undo refuse? A later merge it does not target merged away a target's survivor, or (whole batch)
    the entity whose ticker the batch changed."""
    for i, (b, survivor, merged) in enumerate(history):
        if (b, merged) in targets and any(
                m == survivor and (lb, m) not in targets for lb, _, m in history[i + 1:]):
            return True
    if whole_batch and batch in tickers:
        entity = tickers[batch][0]
        return any(m == entity and b != batch for b, _, m in history)
    return False


def test_ac5_random_merge_and_undo_sequences_equal_a_replay_of_what_remains(migrated, merger):
    c = migrated
    refusals = undos = cross_batch = chains = 0
    for seed in SEEDS:
        rng = random.Random(seed)
        tag = f"{seed}x{uuid.uuid4().hex[:6]}"
        orgs, people, ids, quotes = _world(c, rng, tag)
        start = _state(c, ids, quotes)
        history, tickers = [], {}        # [(batch, survivor, merged)] in apply order; batch -> (entity, ticker)
        alive = {"org": list(orgs), "person": list(people)}
        held = set()
        for n in range(rng.randint(3, 4)):
            batch = f"sys389-r{tag}-{n}"
            for _ in range(rng.randint(1, 3)):
                kinds = [k for k in alive if len(alive[k]) > 1]
                if not kinds:
                    break
                kind = rng.choice(kinds)
                survivor, merged = rng.sample(alive[kind], 2)
                chains += any(s == merged for _, s, _ in history)
                _merge(c, merger, batch, survivor, merged)
                history.append((batch, survivor, merged))
                alive[kind].remove(merged)
                held.discard(merged)
            last = [s for b, s, m in history if b == batch and s not in held and s in alive["org"] + alive["person"]]
            if last and rng.random() < 0.5:
                ticker = "Q" + "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(3))
                with c.get_session() as s:
                    merger._set_ticker(s, batch, last[-1], ticker)
                    s.commit()
                tickers[batch] = (last[-1], ticker)
                held.add(last[-1])
        assert _state(c, ids, quotes) == _expected(start, history, tickers), f"seed {seed}: forward merges"

        def undo(batch, merged_ids):
            nonlocal history, refusals, undos, cross_batch
            whole = merged_ids is None
            targets = {(b, m) for b, _, m in history if b == batch and (whole or m in merged_ids)}
            refuse = _refused(history, tickers, batch, targets, whole)
            before, ledger = _state(c, ids, quotes), _open(c)
            rc = _undo_batch(c, merger, batch) if whole else _undo_merged(c, merger, batch, sorted(merged_ids))
            where = f"seed {seed}: undo {batch[-1]} {'batch' if whole else sorted(merged_ids)} of {history}"
            assert rc == (2 if refuse else 0), where
            if refuse:
                refusals += 1
                assert _state(c, ids, quotes) == before and _open(c) == ledger, where
                return False
            undos += 1
            first = min((i for i, (b, _, m) in enumerate(history) if (b, m) in targets), default=len(history))
            cross_batch += any(b != batch for b, _, _ in history[first + 1:])
            history = [(b, s, m) for b, s, m in history if (b, m) not in targets]
            if whole:
                tickers.pop(batch, None)
            assert _state(c, ids, quotes) == _expected(start, history, tickers), where
            assert {m: (v[1], v[2]) for m, v in _open(c).items() if m in ids} == \
                {m: (b, s) for b, s, m in history}, where
            return True

        for _ in range(3):
            if not history:
                break
            batch = rng.choice(sorted({b for b, _, _ in history}))
            merged_ids = [m for b, _, m in history if b == batch]
            undo(batch, None if rng.random() < 0.5 else set(rng.sample(merged_ids, rng.randint(1, len(merged_ids)))))

        # every batch, newest first, restores the starting rows exactly
        for n in reversed(range(4)):
            batch = f"sys389-r{tag}-{n}"
            if batch in tickers or any(b == batch for b, _, _ in history):
                assert undo(batch, None), f"seed {seed}: newest-first undo of batch {n} refused"
        assert _state(c, ids, quotes) == start, f"seed {seed}: not back at the start"
        _clean(c)

    assert refusals >= 10 and undos >= 100 and cross_batch >= 50 and chains >= 30, \
        (refusals, undos, cross_batch, chains)
