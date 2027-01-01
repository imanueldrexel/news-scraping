"""SYS-307 (#644) V8 regressions on newsaggregator_test: `WHERE` asks the GIN index for the keyword rule itself
(`QueryProcessor._precise_tsquery`) and `_fts_search` still returns the ids, order and scores of the a0a8c30
statement. The frozen acceptance file is imported for its literal a0a8c30 statement, never edited."""
import itertools
from datetime import date
from types import SimpleNamespace

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

from integration.test_sys307_acceptance import TODAY, _client, _old_fts_sql, _plan, _qp  # noqa: E402
from newscrawler.web import keywords  # noqa: E402
from newscrawler.web.filters import Filters  # noqa: E402
from newscrawler.web.query_processor import QueryProcessor  # noqa: E402

SRC_A, SRC_B = "SYS307V8A", "SYS307V8B"
SOURCES = (SRC_A, SRC_B)
FILLER = "SYS307V8 filler"
S, D, T, E, H = "zvsatu", "zvdua", "zvtiga", "zvempat", "zvbi-rate"
SPREAD = ("{0}", "{0} lain kata lain kata lain kata {0}", "{0} {0}", "kata {0} kata")
FILTERS = {
    "none": Filters(),
    "topic": Filters(topic="markets"),
    "source": Filters(source=SRC_A),
    "days7": Filters(days=7),
    "date_range": Filters(date_from=date(2026, 11, 20), date_to=date(2026, 11, 30)),
    "topic_source_days": Filters(topic="markets", source=SRC_A, days=7),
}
DAYS = (20261206, 20261206, 20261205, 20261125, 20261124)


def _kq(words, anchors, need, names=()):
    weights = {w: (i + 2.0) for i, w in enumerate(words)}
    total = sum(weights.values())
    return keywords.KeywordQuery(words=list(words), weights={w: v / total for w, v in weights.items()},
                                 anchors=list(anchors), names=list(names), need=need)


QUERIES = {
    "need1_of_3": _kq((S, D, T), (S, D, T), 1),
    "need2_of_2": _kq((S, D), (S, D), 2),
    "need2_of_3": _kq((S, D, T), (S, D, T), 2),
    "need2_of_3_names": _kq((S, D, T), (S, D, T), 2, names=(S,)),
    "need2_of_3_two_names": _kq((S, D, T), (S, D, T), 2, names=(S, T)),
    "need3_of_4": _kq((S, D, T, E), (S, D, T, E), 3),
    "need3_of_4_a_non_anchor_word": _kq((S, D, T, E, H), (S, D, T, E), 3, names=(D,)),
    "hyphenated": _kq((H, S, D), (H, S), 2, names=(H,)),
    "need_over_anchors": _kq((S, D), (S, D), 3),
    "no_match": _kq(("zvnonada", S), ("zvnonada", S), 2),
    "no_match_need1": _kq(("zvnonada",), ("zvnonada",), 1),
    "names_are_the_anchors": _kq((S, D), (S, D), 2, names=(S, D)),
}
EMPTY = {"no_match", "no_match_need1", "need_over_anchors"}


def _paragraphs():
    """Every non-empty subset of the five words, four times each, over sources, topics and days."""
    rows, n = [], 0
    for size in range(1, 6):
        for words in itertools.combinations((S, D, T, E, H), size):
            for rep in range(4):
                body = " ".join(SPREAD[(n + j) % 4].format(w) for j, w in enumerate(words))
                rows.append((body, SOURCES[n % 2], ("markets", "economy", "markets")[(n // 2) % 3], DAYS[n % 5]))
                n += 1
    return rows


@pytest.fixture(scope="module")
def seeded():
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
    with client.get_session() as s:
        s.execute(text("""
            WITH sm AS (INSERT INTO sitemaps (headline, link, sources, posted_at)
                        SELECT :h, 'https://sys307v8.test/f/' || g, :src, 20261206
                        FROM generate_series(1, 2000) g RETURNING sitemap_id),
                 ar AS (INSERT INTO articles (sitemap_id, extracted_text, topic)
                        SELECT sitemap_id, 'seed', 'markets' FROM sm RETURNING sitemap_id, articles_id)
            INSERT INTO chunks (sitemap_id, article_id, chunk_level, chunk_index, chunk_total,
                                is_first_chunk, is_last_chunk, text_content, token_count, chunk_status)
            SELECT sitemap_id, articles_id, 2, idx, 3, true, true,
                   'kata' || (articles_id % 500) || ' berita harga pasar rupiah', 5, 'embedded'
            FROM ar CROSS JOIN (VALUES (0), (1), (2)) AS v(idx)
        """), {"h": FILLER, "src": SRC_A})
        for n, (body, source, topic, posted) in enumerate(_paragraphs()):
            sid = s.execute(text("INSERT INTO sitemaps (headline, link, sources, posted_at) VALUES (:h, :l, :src, :d) "
                                 "RETURNING sitemap_id"),
                            {"h": f"SYS307V8 {n}", "l": f"https://sys307v8.test/{n}", "src": source,
                             "d": posted}).scalar()
            aid = s.execute(text("INSERT INTO articles (sitemap_id, extracted_text, topic) VALUES (:sid, 'seed', :t) "
                                 "RETURNING articles_id"), {"sid": sid, "t": topic}).scalar()
            s.execute(text(
                "INSERT INTO chunks (sitemap_id, article_id, chunk_level, chunk_index, chunk_total, is_first_chunk, "
                "is_last_chunk, text_content, token_count, chunk_status) "
                "VALUES (:sid, :aid, 2, 0, 1, true, true, :body, 5, 'embedded')"),
                {"sid": sid, "aid": aid, "body": body})
        s.commit()
    vacuum()
    yield SimpleNamespace(client=client)
    clean()
    vacuum()


def _old(client, kq, k, filters, recent):
    sql, params = _old_fts_sql(kq, k, filters, TODAY, recent)
    with client.get_session() as s:
        return s.execute(sql, params).fetchall()


@pytest.mark.parametrize("recent", [False, True])
@pytest.mark.parametrize("shape", list(FILTERS))
@pytest.mark.parametrize("k", [3, 20])
@pytest.mark.parametrize("name", list(QUERIES))
def test_v8_ids_order_and_scores_equal_the_a0a8c30_statement(seeded, name, k, shape, recent):
    kq = QUERIES[name]
    old = _old(seeded.client, kq, k, FILTERS[shape], recent)
    new = _qp(seeded.client)._fts_search(kq, k, FILTERS[shape], TODAY, recent)
    if name in EMPTY:
        assert old == [] and new == []
        return
    assert old, "the case selects rows"
    assert [h["chunk_id"] for h in new] == [r.chunk_id for r in old]
    assert [h["keyword_score"] for h in new] == [float(r.keyword_score) for r in old]
    assert [(h["sitemap_id"], h["text_content"], h["embedding_id"]) for h in new] \
        == [(r.sitemap_id, r.text_content, r.embedding_id) for r in old]


@pytest.mark.parametrize("name", [n for n in QUERIES if n not in EMPTY])
def test_v8_the_matching_set_is_the_old_one_not_a_subset_of_a_cut(seeded, name):
    """k large enough to take every match: V8 must not drop a paragraph the rule keeps."""
    kq = QUERIES[name]
    old = _old(seeded.client, kq, 1000, Filters(), False)
    new = _qp(seeded.client)._fts_search(kq, 1000, Filters(), TODAY, False)
    assert len(old) > 20 and [h["chunk_id"] for h in new] == [r.chunk_id for r in old]


def _index_conds(plan):
    return [ln.strip() for ln in plan.splitlines() if "Index Cond" in ln and "fts_vector" in ln]


def _q(*parts):
    return "'" + "".join(parts) + "'::tsquery"


# What the planner prints for the index condition: the tsquery the rule needs, not the anchors' OR.
PRECISE = {
    "need2_of_2": _q("''zvsatu'' & ''zvdua''"),
    "need2_of_3": _q("''zvsatu'' & ''zvdua'' | ''zvsatu'' & ''zvtiga'' | ''zvdua'' & ''zvtiga''"),
    "need2_of_3_names": _q("( ''zvsatu'' & ''zvdua'' | ''zvsatu'' & ''zvtiga'' | ''zvdua'' & ''zvtiga'' ) & ''zvsatu'' "),
    "need3_of_4": _q("''zvsatu'' & ''zvdua'' & ''zvtiga'' | ''zvsatu'' & ''zvdua'' & ''zvempat'' | "
                     "''zvsatu'' & ''zvtiga'' & ''zvempat'' | ''zvdua'' & ''zvtiga'' & ''zvempat''"),
    "hyphenated": _q("''zvbi-rate'' & ''zvbi'' & ''rate'' & ''zvsatu'' & ''zvbi-rate'' & ''zvbi'' & ''rate''"),
    "need1_of_3": _q("''zvsatu'' | ''zvdua'' | ''zvtiga''"),
}


@pytest.mark.parametrize("recent", [False, True])
@pytest.mark.parametrize("shape", list(FILTERS))
@pytest.mark.parametrize("name", [n for n in QUERIES if n not in EMPTY])
def test_v8_explain_scans_the_partial_l2_index(seeded, name, shape, recent):
    plan = _plan(seeded.client, *QueryProcessor._fts_sql(QUERIES[name], 20, FILTERS[shape], TODAY, recent))
    assert "idx_chunks_fts_l2" in plan, plan
    assert _index_conds(plan), plan


@pytest.mark.parametrize("name", list(PRECISE))
@pytest.mark.parametrize("recent", [False, True])
def test_v8_the_index_condition_is_the_precise_tsquery(seeded, name, recent):
    plan = _plan(seeded.client, *QueryProcessor._fts_sql(QUERIES[name], 20, Filters(), TODAY, recent))
    assert "Bitmap Index Scan on idx_chunks_fts_l2" in plan, plan
    conds = _index_conds(plan)
    expected = PRECISE[name].replace(" '::tsquery", "'::tsquery")
    assert any(expected in c for c in conds), (expected, conds)


@pytest.mark.parametrize("name", ["need2_of_2", "need2_of_3", "need2_of_3_names", "need3_of_4", "hyphenated"])
def test_v8_the_a0a8c30_index_condition_was_the_anchors_or(seeded, name):
    """The probe is real: the old statement's index condition differs from V8's."""
    conds = _index_conds(_plan(seeded.client, *_old_fts_sql(QUERIES[name], 20, Filters(), TODAY, False)))
    assert conds and not any(PRECISE[name].replace(" '::tsquery", "'::tsquery") in c for c in conds)
