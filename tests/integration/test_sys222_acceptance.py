"""SYS-222 (#494): scripts/merge_entities.py repoints entity_relations (news and ksei rows) on newsaggregator_test.

Fixture: per listed ticker a survivor S (the legal name, two mentions) and the variants M / M2 (one mention each)
that fold into it; X and Y are PERSON rows outside every merge group, the other ends of the links."""
import importlib.util
import os
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

SOURCE = "SYS222"
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                      "scripts", "merge_entities.py")
TICKERS = ("SYTA", "SYTB")
OURS = "SELECT entity_id FROM entities WHERE normalized_name LIKE '%sys222%'"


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
        s.execute(text(f"DELETE FROM entity_relations WHERE subject_id IN ({OURS}) OR object_id IN ({OURS})"))
        s.execute(text("DELETE FROM entity_relations WHERE sitemap_id IN "
                       "(SELECT sitemap_id FROM sitemaps WHERE sources = :s)"), {"s": SOURCE})
        s.execute(text(f"DELETE FROM entity_merges WHERE survivor_id IN ({OURS})"))
        s.execute(text(f"DELETE FROM entity_ticker_removals WHERE entity_id IN ({OURS})"))
        s.execute(text(f"DELETE FROM entity_mentions WHERE entity_id IN ({OURS}) OR source = :s"), {"s": SOURCE})
        s.execute(text(f"DELETE FROM entity_aliases WHERE entity_id IN ({OURS})"))
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE '%sys222%'"))
        s.execute(text("DELETE FROM listed_company_aliases WHERE ticker = ANY(:t)"), {"t": list(TICKERS)})
        s.execute(text("DELETE FROM listed_companies WHERE ticker = ANY(:t)"), {"t": list(TICKERS)})
        s.execute(text("DELETE FROM articles WHERE sitemap_id IN (SELECT sitemap_id FROM sitemaps WHERE sources=:s)"),
                  {"s": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.execute(text("DELETE FROM crawl_log WHERE website = :s"), {"s": SOURCE})
        s.commit()


def _entity(s, name, ticker, kind="ORGANIZATION"):
    return s.execute(text("INSERT INTO entities (name, normalized_name, entity_type, ticker) "
                          "VALUES (:n, :nn, :k, :t) RETURNING entity_id"),
                     {"n": name, "nn": name.lower(), "k": kind, "t": ticker}).scalar()


def _sitemap(s):
    return s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at) VALUES ('t', :l, :s, 20261101) "
                          "RETURNING sitemap_id"), {"l": f"https://sys222.test/{uuid.uuid4().hex}",
                                                    "s": SOURCE}).scalar()


def _mention(s, entity_id):
    sid = _sitemap(s)
    aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text) VALUES (:i, 'x') RETURNING articles_id"),
                    {"i": sid}).scalar()
    s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                   "VALUES (:e, :s, :a, '2026-11-01', :src)"), {"e": entity_id, "s": sid, "a": aid, "src": SOURCE})


def _group(s, ticker, tag):
    """A listed company with survivor S (2 mentions) and variants M, M2 (1 mention each) -> ids."""
    s.execute(text("INSERT INTO listed_companies (ticker, legal_name) VALUES (:t, :n)"),
              {"t": ticker, "n": f"PT Bank {tag} Indonesia Tbk"})
    for alias, kind in ((f"bank {tag} indonesia", "legal"), (ticker.lower(), "ticker"), (tag, "short")):
        s.execute(text("INSERT INTO listed_company_aliases (normalized_alias, alias, ticker, kind) "
                       "VALUES (:a, :a, :t, :k)"), {"a": alias, "t": ticker, "k": kind})
    ids = {"S": _entity(s, f"PT Bank {tag} Indonesia Tbk", ticker),
           "M": _entity(s, f"Bank {tag} Indonesia", None),
           "M2": _entity(s, tag, None)}
    for key, n in (("S", 2), ("M", 1), ("M2", 1)):
        for _ in range(n):
            _mention(s, ids[key])
    for eid in ids.values():
        s.execute(text("UPDATE entities SET mention_count = (SELECT count(*) FROM entity_mentions WHERE "
                       "entity_id = :e) WHERE entity_id = :e"), {"e": eid})
    return ids


def _news(s, subject, obj, sitemap_id, relation_type="kerja_sama"):
    return s.execute(text(
        "INSERT INTO entity_relations (subject_id, object_id, relation_type, source, state, sitemap_id, evidence, "
        "evidence_norm, model) VALUES (:s, :o, :t, 'news', 'rencana', :sm, 'Bukti kalimat.', 'bukti kalimat.', "
        "'deepseek') RETURNING relation_id"), {"s": subject, "o": obj, "t": relation_type, "sm": sitemap_id}).scalar()


def _ksei(s, subject, obj, as_of="2026-10-31", stake=12.3456):
    return s.execute(text(
        "INSERT INTO entity_relations (subject_id, object_id, relation_type, source, stake_pct, as_of, holder_kind) "
        "VALUES (:s, :o, 'shareholder_of', 'ksei', :p, :d, 'holder') RETURNING relation_id"),
        {"s": subject, "o": obj, "p": stake, "d": as_of}).scalar()


def _relations(c, relation_ids):
    with c.get_session() as s:
        return {r.relation_id: r._asdict() for r in s.execute(
            text("SELECT * FROM entity_relations WHERE relation_id = ANY(:i)"), {"i": list(relation_ids)})}


def _ledger(c, survivor_id, merged_id):
    with c.get_session() as s:
        return s.execute(text("SELECT merged_entity FROM entity_merges WHERE survivor_id = :s AND undone_at IS NULL "
                              "AND (merged_entity->>'entity_id')::bigint = :m"),
                         {"s": survivor_id, "m": merged_id}).scalar()


def _ledger_ids(merged_entity):
    """Every relation_id the ledger row names, repointed or deleted."""
    repointed = {r["relation_id"] for r in merged_entity.get("_repointed_relations", [])}
    deleted = {r["relation_id"] for r in merged_entity.get("_deleted_relations", [])}
    return repointed, deleted


def _snapshot(c):
    with c.get_session() as s:
        return {t: [tuple(r) for r in s.execute(text(f"SELECT * FROM {t} ORDER BY 1")).fetchall()]
                for t in ("entities", "entity_mentions", "entity_aliases", "entity_relations")}


@pytest.fixture
def people(client):
    with client.get_session() as s:
        ids = {"X": _entity(s, "Budi Sys222 Ex", None, "PERSON"), "Y": _entity(s, "Wati Sys222 Wai", None, "PERSON")}
        s.commit()
    return ids


def test_ac1_news_and_ksei_rows_are_repointed_to_the_survivor(client, people):
    with client.get_session() as s:
        g = _group(s, "SYTA", "sys222a")
        news = _news(s, g["M"], people["X"], _sitemap(s))
        ksei = _ksei(s, people["Y"], g["M"])
        s.commit()
    before = _relations(client, [news, ksei])

    assert _script().main(["--apply"]) == 0

    after = _relations(client, [news, ksei])
    assert (after[news]["subject_id"], after[news]["object_id"]) == (g["S"], people["X"])
    assert (after[ksei]["subject_id"], after[ksei]["object_id"]) == (people["Y"], g["S"])
    for rid in (news, ksei):
        unchanged = {k: v for k, v in before[rid].items() if k not in ("subject_id", "object_id")}
        assert {k: after[rid][k] for k in unchanged} == unchanged
    repointed, _ = _ledger_ids(_ledger(client, g["S"], g["M"]))
    assert {news, ksei} <= repointed


@pytest.mark.parametrize("self_source", ["news", "ksei"])
def test_ac2_duplicate_and_self_rows_are_removed_and_recorded(client, people, self_source):
    with client.get_session() as s:
        g = _group(s, "SYTA", "sys222a")
        sid = _sitemap(s)
        dup = _news(s, g["M"], people["X"], sid)
        kept = _news(s, g["S"], people["X"], sid)
        self_row = _news(s, g["M"], g["S"], sid) if self_source == "news" else _ksei(s, g["M"], g["S"])
        s.commit()

    assert _script().main(["--apply"]) == 0

    with client.get_session() as s:
        to_x = s.execute(text("SELECT relation_id FROM entity_relations WHERE subject_id = :s AND object_id = :x"),
                         {"s": g["S"], "x": people["X"]}).fetchall()
        assert [r.relation_id for r in to_x] == [kept]
        assert s.execute(text("SELECT count(*) FROM entity_relations WHERE subject_id = :s AND object_id = :s"),
                         {"s": g["S"]}).scalar() == 0
    assert _relations(client, [dup, self_row]) == {}
    _, deleted = _ledger_ids(_ledger(client, g["S"], g["M"]))
    assert {dup, self_row} <= deleted


def test_ac3_a_ksei_collision_skips_that_merge_and_applies_the_others(client, people, capsys):
    with client.get_session() as s:
        a = _group(s, "SYTA", "sys222a")
        b = _group(s, "SYTB", "sys222b")
        m_row = _ksei(s, a["M"], people["X"], stake=5.0)
        s_row = _ksei(s, a["S"], people["X"], stake=7.0)
        s.commit()
    with client.get_session() as s:
        entities_before = {r.entity_id: tuple(r) for r in s.execute(
            text("SELECT * FROM entities WHERE entity_id = ANY(:i)"), {"i": [a["M"], a["S"]]})}
    rows_before = _relations(client, [m_row, s_row])

    _script().main(["--apply"])

    assert "ksei collision" in capsys.readouterr().out
    with client.get_session() as s:
        entities_after = {r.entity_id: tuple(r) for r in s.execute(
            text("SELECT * FROM entities WHERE entity_id = ANY(:i)"), {"i": [a["M"], a["S"]]})}
        assert entities_after == entities_before
        assert s.execute(text("SELECT count(*) FROM entities WHERE entity_id = ANY(:i)"),
                         {"i": [b["M"], b["M2"]]}).scalar() == 0          # the other group's merges went in
    assert _relations(client, [m_row, s_row]) == rows_before


def test_ac4_undo_restores_every_original_relation_row(client, people):
    with client.get_session() as s:
        g = _group(s, "SYTA", "sys222a")
        sid = _sitemap(s)
        ac1 = [_news(s, g["M"], people["X"], _sitemap(s)), _ksei(s, people["Y"], g["M"])]
        ac2 = [_news(s, g["M2"], people["Y"], sid), _news(s, g["S"], people["Y"], sid),
               _news(s, g["M2"], g["S"], sid), _ksei(s, g["M2"], g["S"])]
        s.commit()
    before = _relations(client, ac1 + ac2)
    assert len(before) == 6

    assert _script().main(["--apply"]) == 0
    assert _relations(client, ac1 + ac2) != before
    with client.get_session() as s:
        batch = s.execute(text("SELECT batch_id FROM entity_merges WHERE survivor_id = :e"), {"e": g["S"]}).scalar()
    assert _script().main(["--undo-batch", batch]) == 0

    assert _relations(client, ac1 + ac2) == before
    with client.get_session() as s:
        ours = [g["S"], g["M"], g["M2"], people["X"], people["Y"]]
        assert s.execute(text("SELECT count(*) FROM entity_relations WHERE subject_id = ANY(:i) OR object_id = ANY(:i)"),
                         {"i": ours}).scalar() == 6


def test_ac5_apply_refuses_while_extract_links_is_running(client, people, caplog):
    with client.get_session() as s:
        g = _group(s, "SYTA", "sys222a")
        _news(s, g["M"], people["X"], _sitemap(s))
        s.execute(text("INSERT INTO crawl_log (website, task, status) VALUES (:w, 'extract_links', 'started')"),
                  {"w": SOURCE})
        s.commit()
    before = _snapshot(client)

    assert _script().main(["--apply"]) == 2

    assert "extract_links is running" in caplog.text
    assert _snapshot(client) == before
