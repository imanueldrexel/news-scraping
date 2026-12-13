"""SYS-307 (#644) regressions for the cross-vendor Interrogate findings F1-F4. Offline: no database,
no Qdrant, no model. The acceptance files are frozen; what they leave open is pinned here."""
import importlib.util
import json
import logging
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from newscrawler.domain.repositories.chunk_search_repository import ChunkHit
from newscrawler.infrastructure.repositories.chunk_search.port_dense_client import PortDenseClient
from newscrawler.web import keywords
from newscrawler.web.filters import Filters
from newscrawler.web.query_processor import QueryProcessor

REPO = Path(__file__).resolve().parents[2]
TODAY = date(2026, 12, 6)
QP_LOGGER = "newscrawler.web.query_processor"


def _kq(words, anchors, need):
    return keywords.KeywordQuery(words=list(words), weights={w: 1.0 / len(words) for w in words},
                                 anchors=list(anchors), names=[], need=need)


def _sql(kq, recent=False):
    sql, _ = QueryProcessor._fts_sql(kq, 20, Filters(), TODAY, recent)
    return " ".join(sql.text.split())


THREE = _kq(("satu", "dua", "tiga"), ("satu", "dua", "tiga"), 2)


# ── F1: the window sorts ids and keys; no window when every match ties ───────

@pytest.mark.parametrize("recent", [False, True])
def test_f1_the_window_input_carries_no_paragraph_and_no_vector(recent):
    sql = _sql(THREE, recent)
    selected = sql[:sql.index("FROM chunks c")].rsplit("SELECT ", 1)[1]
    assert selected.startswith("c.chunk_id, (")
    assert "text_content" not in selected and "embedding_id" not in selected and "sitemap_id" not in selected
    assert not re.search(r"c\.fts_vector\s*(,|$)", selected), "the vector as a column of its own"
    assert "JOIN chunks c ON c.chunk_id = w.chunk_id WHERE w.pos <= :k" in sql
    assert sql.startswith("SELECT w.chunk_id, c.text_content, c.sitemap_id, c.embedding_id, w.keyword_score FROM")


@pytest.mark.parametrize("words", [("satu",), ("satu", "dua")])
def test_f1_when_where_requires_every_word_there_is_no_window(words):
    """The a0a8c30 statement: all matches have one coverage, so rank() would keep every one."""
    sql = _sql(_kq(words, words, len(words)))
    assert "rank()" not in sql and ":k" in sql
    assert sql.startswith("SELECT c.chunk_id, c.text_content, c.sitemap_id, c.embedding_id, (")
    assert sql.endswith("ORDER BY keyword_score DESC, ts_rank_cd(c.fts_vector, to_tsquery('simple', :anchors)) DESC, "
                        "c.chunk_id DESC LIMIT :k")


@pytest.mark.parametrize("kq, recent", [
    (_kq(("satu", "dua"), ("satu", "dua"), 2), True),       # newest splits the ties
    (_kq(("satu", "dua"), ("satu", "dua"), 1), False),      # a match may hold one of the two
    (_kq(("satu", "dua"), ("satu",), 1), False),            # a word that is not required
    (THREE, False),                                         # two of three
])
def test_f1_the_window_stays_when_the_leading_keys_can_differ(kq, recent):
    assert "rank() OVER (ORDER BY q.keyword_score DESC" in _sql(kq, recent)


# ── F2: the AC4 timing script's gate ─────────────────────────────────────────

@pytest.fixture
def fts(monkeypatch, tmp_path):
    import dotenv
    spec = importlib.util.spec_from_file_location("time_rag_fts_reg", str(REPO / "scripts" / "experiments" /
                                                                          "time_rag_fts.py"))
    mod = importlib.util.module_from_spec(spec)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
        spec.loader.exec_module(mod)
    queries = tmp_path / "queries.json"
    queries.write_text(json.dumps({"today": "2026-12-06", "queries": [{"query": "q0"}, {"query": "q1"}]}),
                       encoding="utf-8")
    state = SimpleNamespace(mod=mod, ids={"q0": [1], "q1": [2]}, before=tmp_path / "fts_before.json", broken=False)

    class Processor:
        def __init__(self, *a, **k):
            pass

        def _keyword_query(self, question):
            return question

        def _fts_search(self, kq, k, filters, today, recent=False):
            if state.broken:
                raise RuntimeError("boom")
            return [{"chunk_id": c} for c in state.ids[kq]]

    monkeypatch.setattr(mod, "QueryProcessor", Processor)
    monkeypatch.setattr(mod, "SQLAlchemyClient", lambda: None)
    monkeypatch.setattr(mod, "QUERIES", str(queries))
    monkeypatch.setattr(mod, "OUT", str(tmp_path / "fts_{}.json"))
    return state


def _saved(**ids):
    return {"per_question_ms": {"q0": [1.0]}, "hits": {"q0": 1, "q1": 1}, **ids}


def test_f2_drifted_ids_print_fail_never_pass(fts, capsys):
    fts.before.write_text(json.dumps(_saved(ids={"q0": [1], "q1": [9]})), encoding="utf-8")
    assert fts.mod.main(["--warm"]) == 1
    out = capsys.readouterr().out
    assert "ids identical 1/2" in out and "): FAIL (" in out and "PASS" not in out


def test_f2_a_question_only_the_before_file_holds_is_drift(fts, capsys):
    fts.before.write_text(json.dumps(_saved(ids={"q0": [1], "q1": [2], "q9": [3]})), encoding="utf-8")
    assert fts.mod.main(["--warm"]) == 1
    out = capsys.readouterr().out
    assert "ids identical 2/3; differ: ['q9']" in out and "PASS" not in out


@pytest.mark.parametrize("before", [None, _saved()], ids=["no_file", "no_ids"])
def test_f2_no_ids_to_compare_is_not_measured(fts, capsys, before):
    if before is not None:
        fts.before.write_text(json.dumps(before), encoding="utf-8")
    assert fts.mod.main(["--warm"]) == 2
    out = capsys.readouterr().out
    assert "NOT MEASURED" in out and "no chunk ids" in out and "PASS" not in out


@pytest.mark.parametrize("broken", [False, True])
def test_f2_the_failure_handler_is_removed_even_when_the_run_raises(fts, broken):
    fts.broken = broken
    handlers = list(logging.getLogger(QP_LOGGER).handlers)
    if broken:
        with pytest.raises(RuntimeError):
            fts.mod.main(["--warm", "--label", "before"])
    else:
        assert fts.mod.main(["--warm", "--label", "before"]) == 0
    assert logging.getLogger(QP_LOGGER).handlers == handlers


# ── F3: a bool is not a chunk id ─────────────────────────────────────────────

class _ScoringDB:
    def __init__(self):
        self.statements = []

    def get_session(self):
        db = self

        class _Session:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                db.statements.append(" ".join(str(sql).split()))
                rows = [SimpleNamespace(value=0.5) for _ in params.get("texts", params.get("ids"))]
                return SimpleNamespace(fetchall=lambda: rows)

        return _Session()


@pytest.mark.parametrize("chunk_id", [True, False])
def test_f3_a_bool_chunk_id_is_scored_from_the_text(chunk_id):
    db = _ScoringDB()
    qp = QueryProcessor(SimpleNamespace(pushes_filters=True), db, summarizer=None, usage=None, rewriter=None)
    hits = [{"chunk_id": 7, "text_content": "satu"}, {"chunk_id": chunk_id, "text_content": "dua"}]
    assert qp._stored_chunk_ids(hits) is None
    assert qp._coverage_of(THREE, hits) == [0.5, 0.5]
    (sql,) = db.statements
    assert "unnest(CAST(:texts AS text[]))" in sql and ":ids" not in sql


# ── F4: the port hit's chunk_id is the chunk's, not the article's ────────────

def test_f4_port_dense_hits_carry_the_chunk_id_not_the_sitemap_id():
    rows = [SimpleNamespace(chunk_id=c, text_content=f"teks {c}", sitemap_id=100 + c, headline="J",
                            sources="KOMPAS", posted_at=20261206, category="ekonomi") for c in (3, 4, 5)]
    db = SimpleNamespace(get_session=lambda: _Rows(rows))
    repo = SimpleNamespace(search=lambda level, vector, k, filters=None:
                           [ChunkHit(c, 100 + c, 20261206, s) for c, s in ((5, 0.9), (3, 0.8), (4, 0.7))],
                           health=lambda: "ok")
    client = PortDenseClient(repo, lambda t: [1.0, 0.0], lambda ts: [[1.0, 0.0] for _ in ts], db)
    hits = client.search_l2("apa", k=5)
    assert [h["chunk_id"] for h in hits] == [5, 3, 4]
    assert [h["sitemap_id"] for h in hits] == [105, 103, 104]


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        return SimpleNamespace(fetchall=lambda: self.rows)


# ── V8: WHERE asks the GIN index for the rule itself (`_precise_tsquery`) ────

BARE = "to_tsquery('simple', :anchors)"


def _w(n):
    return tuple(f"zzw{i}" for i in range(n))


def _kqn(words, anchors, need, names=()):
    return keywords.KeywordQuery(words=list(words), weights={w: 1.0 / len(words) for w in words},
                                 anchors=list(anchors), names=list(names), need=need)


def _t(kq, *words):
    return [f"to_tsquery('simple', :t{kq.words.index(w)})" for w in words]


def _where(kq, recent=False):
    sql = _sql(kq, recent)
    start = sql.index("WHERE c.fts_vector @@ ") + len("WHERE c.fts_vector @@ ")
    return sql[start:sql.index(" AND c.chunk_level = 2")]


@pytest.mark.parametrize("n, need", [(1, 1), (2, 1), (3, 1), (5, 1)])
def test_v8_need_one_or_a_single_anchor_keeps_the_anchors_tsquery_byte_for_byte(n, need):
    kq = _kqn(_w(n), _w(n), need)
    assert QueryProcessor._precise_tsquery(kq) == BARE
    assert _where(kq) == BARE


def test_v8_need_two_of_two_is_the_conjunction():
    kq = _kqn(_w(2), _w(2), 2)
    a, b = _t(kq, *kq.words[:2])
    assert QueryProcessor._precise_tsquery(kq) == f"(({a} && {b}))"
    assert _where(kq) == f"((({a} && {b})))"


def test_v8_need_two_of_three_is_an_or_of_the_three_pairs():
    kq = _kqn(_w(3), _w(3), 2)
    a, b, c = _t(kq, *kq.words[:3])
    assert QueryProcessor._precise_tsquery(kq) == f"(({a} && {b}) || ({a} && {c}) || ({b} && {c}))"


def test_v8_need_three_of_four_is_the_four_triples():
    kq = _kqn(_w(4), _w(4), 3)
    got = QueryProcessor._precise_tsquery(kq)
    assert got.count(" || ") == 3 and got.count(" && ") == 8
    for combo in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3)):
        assert "(" + " && ".join(f"to_tsquery('simple', :t{i})" for i in combo) + ")" in got


def test_v8_a_need_above_the_anchors_asks_for_all_of_them():
    """The rule can never hold; the index is still asked for a superset of the empty set, in per-word binds."""
    kq = _kqn(_w(2), _w(2), 3)
    a, b = _t(kq, *kq.words[:2])
    assert QueryProcessor._precise_tsquery(kq) == f"({a} && {b})"


def test_v8_a_need_above_twenty_anchors_falls_back_to_the_anchors_tsquery():
    kq = _kqn(_w(21), _w(21), 22)
    assert QueryProcessor._precise_tsquery(kq) == BARE
    kq = _kqn(_w(20), _w(20), 21)
    assert QueryProcessor._precise_tsquery(kq).count(" && ") == 19


@pytest.mark.parametrize("n, need, cap_ok", [(6, 2, True), (7, 2, False), (6, 3, True), (7, 3, False), (6, 4, True),
                                              (6, 5, True), (6, 6, True)])
def test_v8_more_than_twenty_combinations_fall_back_to_the_anchors_tsquery(n, need, cap_ok):
    kq = _kqn(_w(n), _w(n), need)
    # C(6,3) = 20 is the cap; C(7, 2) = 21 and C(7, 3) = 35 are over it
    assert (QueryProcessor._precise_tsquery(kq) != BARE) is cap_ok


def test_v8_the_names_are_anded_when_they_are_not_all_the_anchors():
    kq = _kqn(_w(3), _w(3), 2, names=_w(1))
    a, b, c = _t(kq, *kq.words[:3])
    got = QueryProcessor._precise_tsquery(kq)
    assert got == f"(({a} && {b}) || ({a} && {c}) || ({b} && {c})) && ({a})"
    assert _where(kq) == f"({got})"            # `@@` and `&&` share a precedence: one parenthesised operand


def test_v8_two_names_are_an_or_inside_the_conjunction():
    kq = _kqn(_w(3), _w(3), 1, names=(_w(3)[0], _w(3)[2]))
    a, _, c = _t(kq, *kq.words[:3])
    assert QueryProcessor._precise_tsquery(kq) == f"{BARE} && ({a} || {c})"
    assert _where(kq) == f"({BARE} && ({a} || {c}))"


@pytest.mark.parametrize("anchors, names, need", [((0,), (0,), 1), ((0, 1), (0, 1), 2), ((0, 1), (1, 0, 2), 2)])
def test_v8_names_that_hold_every_anchor_are_redundant_and_left_out(anchors, names, need):
    kq = _kqn(_w(3), [_w(3)[i] for i in anchors], need, names=[_w(3)[i] for i in names])
    plain = _kqn(_w(3), [_w(3)[i] for i in anchors], need)
    assert QueryProcessor._precise_tsquery(kq) == QueryProcessor._precise_tsquery(plain)


def test_v8_more_than_twenty_names_are_left_to_the_rule():
    words = _w(22)
    kq = _kqn(words, words[:3], 1, names=words[1:])           # 21 names
    assert QueryProcessor._precise_tsquery(kq) == BARE


def test_v8_duplicate_anchors_stay_valid_sql_fragments():
    kq = _kqn(("zzw0", "zzw1"), ("zzw0", "zzw0", "zzw1"), 2)
    a, b = _t(kq, "zzw0", "zzw1")
    assert QueryProcessor._precise_tsquery(kq) == f"(({a} && {a}) || ({a} && {b}) || ({a} && {b}))"


@pytest.mark.parametrize("kq", [
    _kqn(("zz-rare", "bi-rate", "o'brien", "back\\slash"), ("zz-rare", "bi-rate", "o'brien"), 2, names=("bi-rate",)),
    _kqn(_w(3), _w(3), 2, names=_w(2)[1:]), _kqn(_w(3), _w(3), 1)], ids=["hyphen_quote", "names", "bare"])
@pytest.mark.parametrize("recent", [False, True])
def test_v8_no_user_word_is_ever_sql_text(kq, recent):
    sql, params = QueryProcessor._fts_sql(kq, 20, Filters(), TODAY, recent)
    text_ = " ".join(sql.text.split())
    for word in kq.words:
        assert f"'{word}'" not in text_ and f" {word} " not in text_
    for i, w in enumerate(kq.words):
        assert params[f"t{i}"] == keywords.lexeme(w)
    assert re.findall(r":t\d+", text_) and set(re.findall(r":t(\d+)", text_)) <= {str(i) for i in range(len(kq.words))}


@pytest.mark.parametrize("recent", [False, True])
def test_v8_the_order_the_filters_and_the_rule_are_unchanged(recent):
    kq = _kqn(_w(3), _w(3), 2, names=_w(1))
    sql, params = QueryProcessor._fts_sql(kq, 20, Filters(topic="markets", source="X", days=7), TODAY, recent)
    flat = " ".join(sql.text.split())
    assert "AND c.chunk_level = 2 AND ((c.fts_vector @@ to_tsquery('simple', :t0))::int + " in flat
    assert ">= :need AND ((c.fts_vector @@ to_tsquery('simple', :t0))::int) >= 1" in flat
    assert "AND a.topic = :topic AND s.sources = :source AND s.posted_at >= :from_day" in flat
    assert "ts_rank_cd(c.fts_vector, to_tsquery('simple', :anchors)) DESC" in flat
    assert params["anchors"] == " | ".join(keywords.lexeme(w) for w in kq.anchors) and params["need"] == 2
