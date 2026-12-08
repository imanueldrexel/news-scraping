"""SYS-122 (#299) AC2-AC4 against the test DB: the extract_links queue, the writes to entity_relations and
the article's link state, the OPS-09 / SYS-19 failure rules, and the budget stop and crawl_log note. The
provider is a fake; everything else is the real SQL."""
import json
import re
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

SOURCE = "SYS122TEST"
MODEL = "fake-links"
API_NAME = f"links:{MODEL}"


class FakeProvider:
    """Answers by the article's marker (ART<key>) in the prompt; records the order of what was sent."""
    name, priced = MODEL, True

    def __init__(self, replies):
        self.replies = replies      # key -> reply text, or an Exception instance to raise
        self.sent = []

    def complete(self, prompt):
        from newscrawler.core.extraction_provider import Completion
        key = re.search(r"ART(\w+)", prompt).group(1)
        self.sent.append(key)
        reply = self.replies.get(key, json.dumps({"links": []}))
        if isinstance(reply, Exception):
            raise reply
        return Completion(reply, 1000, 150)


def _valid_reply(key):
    return json.dumps({"links": [{"subject": 1, "relation": "supplier_of", "object": 2, "state": "berjalan",
                                  "evidence": f"Perusahaan A{key} memasok semen untuk B{key}"}]})


@pytest.fixture
def client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    c = SQLAlchemyClient()
    try:
        with c.get_session() as s:
            s.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    # The queue selects every article in the shared test DB that is not yet links_extracted:
    # park the other modules' rows for the duration so a run sees only this test's articles.
    with c.get_session() as s:
        parked = [r[0] for r in s.execute(text("SELECT articles_id FROM articles WHERE NOT links_extracted"))]
        if parked:
            s.execute(text("UPDATE articles SET links_extracted = true WHERE articles_id = ANY(:ids)"), {"ids": parked})
        s.execute(text("DELETE FROM api_usage_log WHERE api_name = :n AND log_date = CURRENT_DATE"), {"n": API_NAME})
        s.commit()
    yield c
    with c.get_session() as s:
        ours = "SELECT sitemap_id FROM sitemaps WHERE sources = :s"
        s.execute(text(f"DELETE FROM entity_relations WHERE sitemap_id IN ({ours})"), {"s": SOURCE})
        s.execute(text(f"DELETE FROM entity_mentions WHERE sitemap_id IN ({ours})"), {"s": SOURCE})
        s.execute(text("DELETE FROM entities WHERE normalized_name LIKE 'sys122 %'"))
        s.execute(text(f"DELETE FROM articles WHERE sitemap_id IN ({ours})"), {"s": SOURCE})
        s.execute(text("DELETE FROM sitemaps WHERE sources = :s"), {"s": SOURCE})
        s.execute(text("DELETE FROM api_usage_log WHERE api_name = :n AND log_date = CURRENT_DATE"), {"n": API_NAME})
        s.execute(text("DELETE FROM crawl_log WHERE task = 'extract_links' AND started_at > NOW() - INTERVAL '10 minutes'"))
        if parked:
            s.execute(text("UPDATE articles SET links_extracted = false WHERE articles_id = ANY(:ids)"), {"ids": parked})
        s.commit()


def _seed(client, key, *, entities=2, topic="politik", posted_at=20261120, links_extracted=False, attempts=0):
    """One extracted article (marker ART<key>) with `entities` ORGANIZATION mentions, A<key> then B<key>."""
    run = uuid.uuid4().hex[:8]
    body = f"ART{key}. Perusahaan A{key} memasok semen untuk B{key} sejak 2024."
    with client.get_session() as s:
        sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, category, posted_at, crawl_status) "
                             "VALUES (:h, :l, :s, 'bisnis', :p, 'saved') RETURNING sitemap_id"),
                        {"h": f"h{key}", "l": f"https://sys122.test/{key}/{run}", "s": SOURCE, "p": posted_at}).scalar()
        aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text, writer, meta_data, knowledge_extracted, "
                             "topic, links_extracted, links_extract_attempts) "
                             "VALUES (:sid, :t, '[]', '{}', 1, :topic, :le, :at) RETURNING articles_id"),
                        {"sid": sid, "t": body, "topic": topic, "le": links_extracted, "at": attempts}).scalar()
        ids = []
        for name in [f"A{key}", f"B{key}"][:entities]:
            eid = s.execute(text("INSERT INTO entities (name, normalized_name, entity_type) "
                                 "VALUES (:n, :nn, 'ORGANIZATION') RETURNING entity_id"),
                            {"n": name, "nn": f"sys122 {name.lower()} {run}"}).scalar()
            s.execute(text("INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                           "VALUES (:e, :sid, :aid, '2026-11-20', :s)"), {"e": eid, "sid": sid, "aid": aid, "s": SOURCE})
            ids.append(eid)
        s.commit()
    return {"sitemap_id": sid, "article_id": aid, "entities": ids}


def _extractor(client, provider):
    from newscrawler.core.link_extractor import LinkExtractor
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    return LinkExtractor(SQLAlchemyKnowledgeDataSource(client), provider=provider, allow_peak=True)


def _article(client, article_id):
    with client.get_session() as s:
        return s.execute(text("SELECT links_extracted, links_extract_attempts, last_link_error FROM articles "
                              "WHERE articles_id = :a"), {"a": article_id}).fetchone()


def _relations(client):
    with client.get_session() as s:
        return s.execute(text("SELECT subject_id, object_id, relation_type, source, state, sitemap_id, evidence, model "
                              "FROM entity_relations WHERE sitemap_id IN "
                              "(SELECT sitemap_id FROM sitemaps WHERE sources = :s) ORDER BY sitemap_id"),
                         {"s": SOURCE}).fetchall()


def test_ac2_only_eligible_articles_are_sent_finance_first_then_newest_and_a_rerun_sends_nothing(client):
    from newscrawler.core.constants import KNOWLEDGE_EXTRACT_MAX_ATTEMPTS
    finance_old = _seed(client, "fin", topic="markets", posted_at=20261101)
    news_new = _seed(client, "new", posted_at=20261120)
    news_old = _seed(client, "old", posted_at=20261110)
    _seed(client, "one", entities=1)
    _seed(client, "done", links_extracted=True)
    _seed(client, "cap", attempts=KNOWLEDGE_EXTRACT_MAX_ATTEMPTS)

    provider = FakeProvider({k: _valid_reply(k) for k in ("fin", "new", "old", "one", "done", "cap")})
    _extractor(client, provider).extract_all()
    assert provider.sent == ["fin", "new", "old"]

    rows = _relations(client)
    expected = sorted([finance_old, news_new, news_old], key=lambda a: a["sitemap_id"])
    assert [(r.subject_id, r.object_id, r.sitemap_id) for r in rows] == \
        [(a["entities"][0], a["entities"][1], a["sitemap_id"]) for a in expected]
    assert {(r.relation_type, r.source, r.state, r.model) for r in rows} == {("supplier_of", "news", "berjalan", MODEL)}
    assert all(_article(client, a["article_id"]).links_extracted for a in expected)

    again = FakeProvider({})
    _extractor(client, again).extract_all()
    assert again.sent == []
    assert len(_relations(client)) == 3


def test_ac3_unparseable_reply_counts_against_the_article_and_a_transient_error_does_not(client):
    from newscrawler.core.extraction_provider import ProviderTransientError
    bad = _seed(client, "bad", posted_at=20261120)
    down = _seed(client, "down", posted_at=20261119)
    provider = FakeProvider({"bad": "not json {", "down": ProviderTransientError("connection reset")})
    _extractor(client, provider).extract_all()
    assert provider.sent == ["bad", "down"]

    b = _article(client, bad["article_id"])
    assert (b.links_extracted, b.links_extract_attempts) == (False, 1) and b.last_link_error
    d = _article(client, down["article_id"])
    assert (d.links_extracted, d.links_extract_attempts, d.last_link_error) == (False, 0, None)


def test_ac3_five_failures_in_a_row_stop_the_run_with_that_reason(client):
    from newscrawler.core.extraction_provider import ProviderTransientError
    keys = [f"t{i}" for i in range(6)]
    for i, k in enumerate(keys):
        _seed(client, k, posted_at=20261120 - i)
    provider = FakeProvider({k: ProviderTransientError("503 service unavailable") for k in keys})
    result = _extractor(client, provider).extract_all()
    assert provider.sent == keys[:5]
    assert "5 failed calls in a row" in result.stopped


def _run_logged(client, provider):
    from newscrawler.application.links_app import LinksRepo, run_logged
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_articles_data_source import (
        SQLAlchemyArticleDataSource,
    )
    run_logged(LinksRepo(_extractor(client, provider), SQLAlchemyArticleDataSource(client)))
    with client.get_session() as s:
        return s.execute(text("SELECT status, article_count, error_msg FROM crawl_log WHERE task = 'extract_links' "
                              "ORDER BY log_id DESC LIMIT 1")).fetchone()


def test_ac4_spent_budget_sends_nothing_and_the_note_names_the_stop(client):
    from newscrawler.core.constants import LINKS_DAILY_COST_LIMIT_USD
    _seed(client, "budget")
    with client.get_session() as s:
        s.execute(text("INSERT INTO api_usage_log (log_date, api_name, call_count, input_tokens, output_tokens, cost_usd) "
                       "VALUES (CURRENT_DATE, :n, 1, 0, 0, :c)"), {"n": API_NAME, "c": LINKS_DAILY_COST_LIMIT_USD})
        s.commit()
    provider = FakeProvider({"budget": _valid_reply("budget")})
    row = _run_logged(client, provider)
    assert provider.sent == []
    assert row.status == "completed" and "LINKS_DAILY_COST_LIMIT_USD" in row.error_msg


def test_ac4_a_normal_run_notes_tokens_cost_links_drops_and_the_stop_reason(client):
    _seed(client, "note")
    reply = json.dumps({"links": [
        {"subject": 1, "relation": "supplier_of", "object": 2, "state": "berjalan",
         "evidence": "Perusahaan Anote memasok semen untuk Bnote"},
        {"subject": 1, "relation": "director_of", "object": 2, "state": "berjalan",
         "evidence": "Perusahaan Anote memasok semen untuk Bnote"},
    ]})
    provider = FakeProvider({"note": reply})
    row = _run_logged(client, provider)
    assert provider.sent == ["note"]
    assert row.status == "completed" and row.article_count == 1
    note = row.error_msg
    assert "1000 in / 150 out tokens" in note and "$" in note
    assert "1 links kept" in note and "type: 1" in note
    assert "stopped:" in note
    with client.get_session() as s:
        usage = s.execute(text("SELECT call_count FROM api_usage_log WHERE api_name = :n AND log_date = CURRENT_DATE"),
                          {"n": API_NAME}).scalar()
    assert usage == 1
