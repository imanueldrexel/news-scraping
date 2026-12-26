"""SYS-307 (#644) acceptance tests on newsaggregator_test (AC1): `_fts_search` returns the ids and
order of the a0a8c30 statement when more than `k` paragraphs tie at place `k`, ranks with
`ts_rank_cd` only the rows whose `rank()` over coverage (and newest) is <= k, and still scans
`idx_chunks_fts_l2`. Also the live parity of scoring by chunk_id with scoring by text (AC2).

Frozen at the red commit; never edited afterwards.
"""
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from newscrawler.web import keywords  # noqa: E402
from newscrawler.web.filters import Filters  # noqa: E402
from newscrawler.web.query_processor import SEMANTIC, QueryProcessor  # noqa: E402

TODAY = date(2026, 12, 6)
SOURCE_A, SOURCE_B = "SYS307A", "SYS307B"
SOURCES = (SOURCE_A, SOURCE_B)
FILLER_HEADLINE = "SYS307 filler"
KQ = keywords.KeywordQuery(words=["zqsatu", "zqdua", "zqtiga"], weights={"zqsatu": 0.5, "zqdua": 0.3, "zqtiga": 0.2},
                           anchors=["zqsatu", "zqdua", "zqtiga"], names=[], need=1)
NAMED = keywords.KeywordQuery(words=KQ.words, weights=KQ.weights, anchors=KQ.anchors, names=["zqsatu"], need=1)
# three densities, so ts_rank_cd differs inside a tie; equal texts tie on it too and fall to chunk_id
SPREAD = ("{0}", "{0} lain kata lain kata lain kata {0}", "{0} {0}")
DAYS = (20261206, 20261206, 20261205, 20261125, 20261124)
FILTERS = {
    "none": Filters(),
    "topic": Filters(topic="markets"),
    "source": Filters(source=SOURCE_A),
    "days7": Filters(days=7),
    "date_range": Filters(date_from=date(2026, 11, 20), date_to=date(2026, 11, 30)),
    "topic_source_days": Filters(topic="markets", source=SOURCE_A, days=7),
}


def _old_fts_sql(kq, k, filters, today, recent=False):
    """`QueryProcessor._fts_sql` as of a0a8c30, copied literally: the statement SYS-307 must reproduce."""
    start_day, end_day = filters.bounds(today)
    params, has = {}, {}
    for i, w in enumerate(kq.words):
        params[f"t{i}"], params[f"w{i}"] = keywords.lexeme(w), kq.weights[w]
        has[w] = f"(c.fts_vector @@ to_tsquery('simple', :t{i}))::int"
    score = " + ".join(f"CAST(:w{i} AS float8) * {has[w]}" for i, w in enumerate(kq.words))
    params.update({"k": k, "anchors": " | ".join(keywords.lexeme(w) for w in kq.anchors), "need": kq.need})
    rule = f"AND ({' + '.join(has[w] for w in kq.anchors)}) >= :need"
    if kq.names:
        rule += f" AND ({' + '.join(has[w] for w in kq.names)}) >= 1"
    filter_values = {"topic": filters.topic, "source": filters.source,
                     "from_day": int(start_day.strftime("%Y%m%d")) if start_day else None,
                     "to_day": int(end_day.strftime("%Y%m%d")) if end_day else None}
    fixed = (("topic", "AND a.topic = :topic"), ("source", "AND s.sources = :source"),
             ("from_day", "AND s.posted_at >= :from_day"), ("to_day", "AND s.posted_at <= :to_day"))
    where = " ".join(sql for name, sql in fixed if filter_values[name] is not None)
    params.update({name: v for name, v in filter_values.items() if v is not None})
    join = "LEFT JOIN articles a ON a.sitemap_id = c.sitemap_id" if filters.topic else ""
    newest = f"CASE WHEN ({score}) > 0.9999 THEN s.posted_at END DESC NULLS LAST, " if recent else ""
    sql = text(f"""
        SELECT c.chunk_id, c.text_content, c.sitemap_id, c.embedding_id, ({score}) AS keyword_score
        FROM chunks c
        JOIN sitemaps s ON c.sitemap_id = s.sitemap_id
        {join}
        WHERE c.fts_vector @@ to_tsquery('simple', :anchors)
          AND c.chunk_level = 2
          {rule}
          {where}
        ORDER BY keyword_score DESC, {newest}ts_rank_cd(c.fts_vector, to_tsquery('simple', :anchors)) DESC,
                 c.chunk_id DESC
        LIMIT :k
    """)
    return sql, params


def _client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    c = SQLAlchemyClient()
    try:
        with c.get_session() as s:
            name = s.execute(text("SELECT current_database()")).scalar()
    except Exception as exc:
        pytest.skip(f"Cannot connect to test DB: {exc}")
    assert name == "newsaggregator_test", f"refusing to seed {name!r}"
    return c


def _paragraphs():
    """(words, source, topic, posted_at): 36 hold every word, 30 two of them, 30 one."""
    rows = []
    for words, count in ((("zqsatu", "zqdua", "zqtiga"), 36), (("zqsatu", "zqdua"), 30), (("zqdua",), 30)):
        for i in range(count):
            body = " ".join(SPREAD[i % 3].format(w) for w in words)
            rows.append((body, (SOURCE_A, SOURCE_B)[i % 2], ("markets", "economy", "markets")[(i // 2) % 3],
                         DAYS[i % 5]))
    return rows


@pytest.fixture(scope="module")
def seeded():
    """The tied paragraphs among enough filler L2 rows, analysed, for the planner to have statistics. The
    filler holds none of the words but passes the topic, source and day filters, so the rare words stay
    the selective path under a filter, as on the real corpus."""
    client = _client()
    engine = client.Session.kw["bind"]

    def vacuum():
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            for table in ("chunks", "sitemaps", "articles"):
                conn.execute(text(f"VACUUM ANALYZE {table}"))

    def clean():
        with client.get_session() as s:
            for table in ("chunks", "articles"):
                s.execute(text(f"DELETE FROM {table} WHERE sitemap_id IN "
                               "(SELECT sitemap_id FROM sitemaps WHERE sources = ANY(:src))"), {"src": list(SOURCES)})
            s.execute(text("DELETE FROM sitemaps WHERE sources = ANY(:src)"), {"src": list(SOURCES)})
            s.commit()

    clean()
    days = {}
    with client.get_session() as s:
        s.execute(text("""
            WITH sm AS (INSERT INTO sitemaps (headline, link, sources, posted_at)
                        SELECT :h, 'https://sys307.test/f/' || g, :src, 20261206
                        FROM generate_series(1, 2000) g RETURNING sitemap_id),
                 ar AS (INSERT INTO articles (sitemap_id, extracted_text, topic)
                        SELECT sitemap_id, 'seed', 'markets' FROM sm RETURNING sitemap_id, articles_id)
            INSERT INTO chunks (sitemap_id, article_id, chunk_level, chunk_index, chunk_total,
                                is_first_chunk, is_last_chunk, text_content, token_count, chunk_status)
            SELECT sitemap_id, articles_id, 2, idx, 3, true, true,
                   'kata' || (articles_id % 500) || ' berita harga pasar rupiah', 5, 'embedded'
            FROM ar CROSS JOIN (VALUES (0), (1), (2)) AS v(idx)
        """), {"h": FILLER_HEADLINE, "src": SOURCE_A})
        for n, (body, source, topic, posted) in enumerate(_paragraphs()):
            sid = s.execute(text(
                "INSERT INTO sitemaps (headline, link, sources, posted_at) VALUES (:h, :l, :src, :d) "
                "RETURNING sitemap_id"),
                {"h": f"SYS307 {n}", "l": f"https://sys307.test/{n}", "src": source, "d": posted}).scalar()
            aid = s.execute(text(
                "INSERT INTO articles (sitemap_id, extracted_text, topic) VALUES (:sid, 'seed', :t) "
                "RETURNING articles_id"), {"sid": sid, "t": topic}).scalar()
            for level in (2,) if n else (1, 2):     # one L1 lead holding every word: never a keyword hit
                s.execute(text(
                    "INSERT INTO chunks (sitemap_id, article_id, chunk_level, chunk_index, chunk_total, "
                    "is_first_chunk, is_last_chunk, text_content, token_count, chunk_status) "
                    "VALUES (:sid, :aid, :lvl, 0, 1, true, true, :body, 5, 'embedded')"),
                    {"sid": sid, "aid": aid, "lvl": level, "body": body})
            days[sid] = posted
        s.commit()
    vacuum()
    yield SimpleNamespace(client=client, days=days)
    clean()
    vacuum()


def _qp(client, faiss_ds=None):
    return QueryProcessor(faiss_ds or MagicMock(), client, summarizer=None, usage=MagicMock(), rewriter=None)


def _old_rows(client, k, filters, recent, kq=KQ):
    sql, params = _old_fts_sql(kq, k, filters, TODAY, recent)
    with client.get_session() as s:
        return s.execute(sql, params).fetchall()


def _key(row, days, recent):
    """The coverage (and newest) keys rank() is computed over; a NULL newest (partial coverage) sorts last."""
    newest = days[row.sitemap_id] if recent and row.keyword_score > 0.9999 else None
    return row.keyword_score, newest or -1


@pytest.mark.parametrize("recent", [False, True])
@pytest.mark.parametrize("shape", list(FILTERS))
@pytest.mark.parametrize("k", [1, 3, 20, 50])
def test_ac1_ids_order_and_scores_equal_the_a0a8c30_statement(seeded, recent, shape, k):
    old = _old_rows(seeded.client, k, FILTERS[shape], recent)
    new = _qp(seeded.client)._fts_search(KQ, k, FILTERS[shape], TODAY, recent)
    assert old, "the case selects rows"
    assert [h["chunk_id"] for h in new] == [r.chunk_id for r in old]
    assert [h["keyword_score"] for h in new] == [float(r.keyword_score) for r in old]
    assert [(h["sitemap_id"], h["text_content"], h["embedding_id"]) for h in new] \
        == [(r.sitemap_id, r.text_content, r.embedding_id) for r in old]


@pytest.mark.parametrize("recent", [False, True])
@pytest.mark.parametrize("k", [3, 20])
def test_ac1_the_fixture_ties_across_place_k(seeded, recent, k):
    """More than k rows tie on the keys at place k, so a cut by row_number() would be arbitrary."""
    rows = _old_rows(seeded.client, 1000, Filters(), recent)
    keys = [_key(r, seeded.days, recent) for r in rows]
    assert keys[k - 1] == keys[k]


def _rank_calls(client, sql, params):
    """How often the statement calls ts_rank_cd: a counting function of the same signature shadows
    pg_catalog's for one rolled-back transaction."""
    with client.get_session() as s:
        s.execute(text("CREATE SCHEMA sys307_probe"))
        s.execute(text("CREATE SEQUENCE sys307_probe.calls"))
        s.execute(text(
            "CREATE FUNCTION sys307_probe.ts_rank_cd(v tsvector, q tsquery) RETURNS real LANGUAGE plpgsql "
            "VOLATILE AS $f$ BEGIN PERFORM nextval('sys307_probe.calls'); "
            "RETURN pg_catalog.ts_rank_cd(v, q); END $f$"))
        s.execute(text("SET LOCAL search_path = sys307_probe, pg_catalog, public"))
        got = [r.chunk_id for r in s.execute(sql, params).fetchall()]
        calls = s.execute(text("SELECT CASE WHEN is_called THEN last_value ELSE 0 END FROM sys307_probe.calls")
                          ).scalar()
        s.rollback()
    return got, calls


@pytest.mark.parametrize("recent", [False, True])
@pytest.mark.parametrize("shape", ["none", "topic_source_days"])
@pytest.mark.parametrize("k", [1, 3, 20])
def test_ac1_ts_rank_cd_runs_only_on_rows_ranked_within_k(seeded, recent, shape, k):
    every = _old_rows(seeded.client, 1000, FILTERS[shape], recent)
    keys = [_key(r, seeded.days, recent) for r in every]
    contenders = sum(1 for key in keys if sum(1 for other in keys if other > key) < k)    # rank() <= k
    old_ids, old_calls = _rank_calls(seeded.client, *_old_fts_sql(KQ, k, FILTERS[shape], TODAY, recent))
    assert old_calls == len(every), "the probe counts: a0a8c30 ranks every match"
    ids, calls = _rank_calls(seeded.client, *QueryProcessor._fts_sql(KQ, k, FILTERS[shape], TODAY, recent))
    assert ids == old_ids
    assert calls == contenders


def _plan(client, sql, params):
    with client.get_session() as s:
        # the test table is small: without this the planner may read it sequentially and name no index
        s.execute(text("SET LOCAL enable_seqscan = off"))
        plan = "\n".join(r[0] for r in s.execute(text("EXPLAIN " + sql.text), params).fetchall())
        s.rollback()
    return plan


@pytest.mark.parametrize("recent", [False, True])
@pytest.mark.parametrize("shape", list(FILTERS))
def test_ac1_explain_still_scans_the_partial_l2_index(seeded, recent, shape):
    old = _plan(seeded.client, *_old_fts_sql(KQ, 20, FILTERS[shape], TODAY, recent))
    new = _plan(seeded.client, *QueryProcessor._fts_sql(KQ, 20, FILTERS[shape], TODAY, recent))
    assert "idx_chunks_fts_l2" in old, old
    assert "idx_chunks_fts_l2" in new, new


def test_ac2_scoring_by_chunk_id_equals_scoring_by_text_live(seeded):
    with seeded.client.get_session() as s:
        rows = s.execute(text(
            "SELECT c.chunk_id, c.text_content FROM chunks c JOIN sitemaps s USING (sitemap_id) "
            "WHERE s.sources = :a AND s.headline <> :h AND c.chunk_level = 2 ORDER BY c.chunk_id"),
            {"a": SOURCE_A, "h": FILLER_HEADLINE}).fetchall()
        gone = s.execute(text("SELECT MAX(chunk_id) + 1000 FROM chunks")).scalar()
    hits = [{"chunk_id": r.chunk_id, "text_content": r.text_content, "origin": SEMANTIC} for r in rows]
    hits.append({"chunk_id": gone, "text_content": "zqsatu zqtiga", "origin": SEMANTIC})   # deleted since
    texts = [h["text_content"] for h in hits]
    qp = _qp(seeded.client, SimpleNamespace(pushes_filters=True))
    by_text = qp._coverage(NAMED, texts)
    assert len(set(by_text)) >= 4 and by_text[-1] == pytest.approx(0.7)
    assert qp._coverage_of(NAMED, hits) == by_text
    held = qp._holds_subject(NAMED, texts)
    assert True in held and False in held
    assert qp._holds_subject_of(NAMED, hits) == held
