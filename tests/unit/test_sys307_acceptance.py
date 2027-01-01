"""SYS-307 (#644) acceptance tests -- warm retrieve(): chunk-id scoring and < 8 KB text batches (AC2),
the request-scoped headline encode while FTS runs (AC3), and the logic of the two live gates
(scripts/experiments/time_rag_fts.py ids, scripts/measure_rag_footprint.py --compare-cards).
AC1 is tests/integration/test_sys307_acceptance.py.

Frozen at the red commit; never edited afterwards. Offline: no database, no Qdrant, no model.
"""
import importlib.util
import json
import os
import re
import subprocess
import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from newscrawler.core.constants import RAG_MIN_SEMANTIC_SCORE
from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkHit,
    ChunkSearchRepository,
    ScrollPage,
)
from newscrawler.infrastructure.repositories.chunk_search import port_dense_client
from newscrawler.infrastructure.repositories.chunk_search.port_dense_client import PortDenseClient
from newscrawler.web import keywords
from newscrawler.web.filters import Filters
from newscrawler.web.query_processor import RERANK_POOL_K, SEMANTIC, QueryProcessor

REPO = Path(__file__).resolve().parents[2]
TODAY = date(2026, 12, 6)
YMD = 20261206
MAX_REQUEST_BYTES = 8000
QUESTION = "Apa rencana Danantara?"
CUE_QUESTION = "Apa rencana Danantara pekan ini?"      # a windowed cue: _window_leaders runs too
KQ = keywords.KeywordQuery(words=["danantara", "nikel"], weights={"danantara": 0.6, "nikel": 0.4},
                           anchors=["danantara", "nikel"], names=["danantara"], need=1)


def _paragraph(n, *words):
    return (f"Paragraf {n} {' '.join(words)} menurut laporan yang diterbitkan pada pekan ini para pelaku pasar "
            "menilai kebijakan pemerintah akan berdampak luas terhadap perekonomian nasional dan daerah")


def _evaluate(sql, params, body):
    """What Postgres would answer for `_word_tests`'s expression over `body`."""
    refs = re.findall(r":(t\d+)", sql)
    words = set(body.lower().split())
    present = {r: params[r].strip("'") in words for r in refs}
    if ">= 1 AS value" in sql:
        return any(present.values())
    return sum(params["w" + r[1:]] * present[r] for r in refs)


class _Result:
    def __init__(self, rows):
        self.rows = list(rows)

    def fetchall(self):
        return self.rows


class FakeDB:
    """`rows` {chunk_id: (sitemap_id, headline, text)}. Answers the dense client's row fetch, the
    article metadata fetch, and the coverage / subject statements by chunk id and by text.
    `deleted` chunk ids are gone from `chunks` by the time they are scored."""

    def __init__(self, rows=(), deleted=()):
        self.rows = dict(rows)
        self.deleted = set(deleted)
        self.statements = []        # (sql, params)
        self.sessions = 0
        self._lock = threading.Lock()

    def get_session(self):
        db = self
        with self._lock:
            self.sessions += 1

        class _Session:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                return db.execute(" ".join(str(sql).split()), dict(params or {}))

        return _Session()

    def execute(self, q, p):
        self.statements.append((q, p))
        if "unnest(CAST(:ids AS bigint[]))" in q:
            return _Result(
                SimpleNamespace(i=i, value=None if int(c) in self.deleted or int(c) not in self.rows
                                else _evaluate(q, p, self.rows[int(c)][2]))
                for i, c in enumerate(p["ids"], 1))
        if "unnest(CAST(:texts AS text[]))" in q:
            return _Result(SimpleNamespace(i=i, value=_evaluate(q, p, t)) for i, t in enumerate(p["texts"], 1))
        if "FROM chunks c" in q and "ids" in p:
            return _Result(SimpleNamespace(chunk_id=int(c), text_content=self.rows[int(c)][2],
                                           sitemap_id=self.rows[int(c)][0], headline=self.rows[int(c)][1],
                                           sources="KOMPAS", posted_at=YMD, category="ekonomi")
                           for c in p["ids"] if int(c) in self.rows)
        if "FROM sitemaps s" in q and "ids" in p:
            heads = {sid: head for sid, head, _ in self.rows.values()}
            return _Result(SimpleNamespace(sitemap_id=sid, headline=heads.get(sid, f"Judul {sid}"),
                                           link=f"https://contoh.id/{sid}", sources="KOMPAS", posted_at=YMD,
                                           topic="markets", l1_text="", l1_embedding_id=None)
                           for sid in p["ids"])
        raise RuntimeError(f"fake database has no answer for: {q[:100]}")

    def bound_strings(self):
        out = []
        for _, params in self.statements:
            for value in params.values():
                out += value if isinstance(value, list) else [value]
        return [v for v in out if isinstance(v, str)]

    def by_id(self):
        return [(q, p) for q, p in self.statements if "unnest(CAST(:ids AS bigint[]))" in q]

    def by_text(self):
        return [(q, p) for q, p in self.statements if "unnest(CAST(:texts AS text[]))" in q]


class FakeRepo(ChunkSearchRepository):
    def __init__(self, hits=(), leads=()):
        self.hits = list(hits)
        self.leads = dict(leads)

    def search(self, level, vector, k, filters=None):
        return self.hits[:k]

    def vectors(self, level, chunk_ids):
        return {}

    def lead_vectors(self, sitemap_ids):
        return {int(s): self.leads[int(s)] for s in sitemap_ids if int(s) in self.leads}

    def count(self, level):
        return len(self.hits)

    def health(self):
        return "ok"

    def upsert(self, level, points):
        raise AssertionError("a read path wrote the index")

    def delete(self, level, chunk_ids):
        raise AssertionError("a read path wrote the index")

    def set_payload(self, level, points):
        raise AssertionError("a read path wrote the index")

    def scroll(self, level, page=None, limit=1000):
        return ScrollPage([], None)


class CountingEncoder:
    """A headline or lead holding "tentang" points at the question, any other away from it."""

    def __init__(self):
        self.calls = []             # (thread id, [texts])
        self.on_documents = None

    def embed_query(self, text):
        return [1.0, 0.0]

    def embed_documents(self, texts):
        self.calls.append((threading.get_ident(), list(texts)))
        if self.on_documents:
            self.on_documents(list(texts))
        return [[1.0, 0.0] if "tentang" in t else [0.0, 1.0] for t in texts]

    @property
    def documents(self):
        return [t for _, texts in self.calls for t in texts]


def _processor(db, client=None, fts=(), kq=KQ, faiss_ds=None):
    qp = QueryProcessor(faiss_ds or client, db, summarizer=None, usage=None, rewriter=None)
    qp._keyword_query = lambda *questions: kq
    qp._fts_search = lambda *a, **k: [dict(h) for h in fts]
    qp._attach_entities = lambda hits: None
    return qp


def _port():
    return SimpleNamespace(pushes_filters=True)


def _hit(chunk_id, text, origin=SEMANTIC, semantic=0.9, **extra):
    hit = {"sitemap_id": chunk_id, "text_content": text, "semantic_score": semantic, "keyword_score": 0.0,
           "origin": origin, **extra}
    if chunk_id is not None:
        hit["chunk_id"] = chunk_id
    return hit


ROWS = {11: (11, "Judul 11", _paragraph(11, "danantara", "nikel")),
        12: (12, "Judul 12", _paragraph(12, "nikel")),
        13: (13, "Judul 13", _paragraph(13)),
        14: (14, "Judul 14", _paragraph(14, "danantara"))}


def _hits(ids=(11, 12, 13, 14)):
    return [_hit(i, ROWS[i][2]) for i in ids]


# ── AC2: the port's hits are scored by chunk_id ──────────────────────────────

def test_ac2_port_dense_hits_carry_their_chunk_id():
    client = PortDenseClient(FakeRepo([ChunkHit(11, 11, YMD, 0.9), ChunkHit(14, 14, YMD, 0.8)]),
                             lambda t: [1.0, 0.0], lambda ts: [[1.0, 0.0] for _ in ts], FakeDB(ROWS))
    assert [h["chunk_id"] for h in client.search_l2(QUESTION, k=5)] == [11, 14]


def test_ac2_coverage_of_port_hits_binds_chunk_ids_and_no_text():
    db = FakeDB(ROWS)
    hits = _hits()
    _processor(db, faiss_ds=_port())._complete_scores(QUESTION, KQ, hits)
    assert [h["keyword_score"] for h in hits] == pytest.approx([1.0, 0.4, 0.0, 0.6])
    (sql, params), = db.by_id()
    assert params["ids"] == [11, 12, 13, 14] and not db.by_text()
    assert "WITH ORDINALITY AS x(id, i)" in sql and "LEFT JOIN chunks c ON c.chunk_id = x.id" in sql
    assert "c.fts_vector @@ to_tsquery('simple', :t0)" in sql and sql.endswith("ORDER BY x.i")
    assert not [s for s in db.bound_strings() if "Paragraf" in s]


def test_ac2_the_subject_tests_of_port_hits_bind_chunk_ids_and_no_text():
    db = FakeDB(ROWS)
    qp = _processor(db, faiss_ds=_port())
    inside = _hits()
    assert [h["sitemap_id"] for h in qp._window_leaders(KQ, inside)] == [11, 14]
    assert [h["sitemap_id"] for h in qp._names_first(KQ, _hits())] == [11, 14, 12, 13]
    assert len(db.by_id()) == 2 and not db.by_text()
    assert all(">= 1 AS value" in sql and p["ids"] == [11, 12, 13, 14] for sql, p in db.by_id())
    assert not [s for s in db.bound_strings() if "Paragraf" in s]


def test_ac2_a_whole_port_retrieve_binds_no_paragraph_text():
    """The id travels from search_l2 through the merge to the coverage and both subject tests."""
    db = FakeDB(ROWS)
    client = PortDenseClient(FakeRepo([ChunkHit(c, c, YMD, 0.9 - 0.01 * n) for n, c in enumerate(ROWS)]),
                             lambda t: [1.0, 0.0], lambda ts: [[1.0, 0.0] for _ in ts], db)
    cards = _processor(db, client=client).retrieve(CUE_QUESTION, Filters(), TODAY)
    assert [h["sitemap_id"] for h in cards][:2] == [11, 14]
    assert len(db.by_id()) >= 3, "coverage, the window's subject test and the name test"
    assert not [s for s in db.bound_strings() if "Paragraf" in s]


def test_ac2_a_chunk_deleted_between_search_and_score_is_scored_from_its_text():
    db = FakeDB(ROWS, deleted={11, 14})
    hits = _hits()
    qp = _processor(db, faiss_ds=_port())
    qp._complete_scores(QUESTION, KQ, hits)
    assert [h["keyword_score"] for h in hits] == pytest.approx([1.0, 0.4, 0.0, 0.6]), "never 0 for a gone chunk"
    (_, params), = db.by_text()
    assert params["texts"] == [ROWS[11][2], ROWS[14][2]], "only the gone chunks fall back, in order"
    db.statements.clear()
    assert [h["sitemap_id"] for h in qp._names_first(KQ, _hits())] == [11, 14, 12, 13]
    (_, params), = db.by_text()
    assert params["texts"] == [ROWS[11][2], ROWS[14][2]]


def test_ac2_hits_without_an_id_and_the_faiss_reader_are_scored_from_text():
    for faiss_ds, hits in ((_port(), _hits()[:2] + [_hit(None, ROWS[14][2])]),
                           (SimpleNamespace(), _hits())):
        db = FakeDB(ROWS)
        qp = _processor(db, faiss_ds=faiss_ds)
        qp._complete_scores(QUESTION, KQ, hits)
        qp._window_leaders(KQ, hits)
        qp._names_first(KQ, hits)
        assert not db.by_id() and len(db.by_text()) == 3


# ── AC2: no text request over 8,000 bytes ────────────────────────────────────

def _long_texts():
    # "é" is one character and two bytes: a budget counted in characters lets a request over 8,000 bytes
    return [f"Paragraf {n} " + ("danantara " if n % 3 == 0 else "") + "é " * 700 + "nikel" * (n % 2)
            for n in range(20)]


def test_ac2_every_text_statement_binds_under_8000_bytes_and_keeps_order():
    texts = _long_texts()
    db = FakeDB()
    got = _processor(db, faiss_ds=SimpleNamespace())._coverage(KQ, texts)
    batches = [p["texts"] for _, p in db.by_text()]
    assert len(batches) > 1
    assert [t for batch in batches for t in batch] == texts
    for batch in batches:
        assert sum(len(t.encode("utf-8")) for t in batch) < MAX_REQUEST_BYTES
    sql = db.by_text()[0][0]
    assert all(q == sql for q, _ in db.by_text()), "the statement itself is unchanged between batches"
    assert got == pytest.approx([_evaluate(sql, db.by_text()[0][1], t) for t in texts]), "one call's values"
    assert db.sessions == 1, "one session for all batches"


def test_ac2_the_subject_test_is_batched_too_and_an_oversized_text_goes_alone():
    huge = "danantara " + "x " * 6000
    texts = ["harga emas", huge, "danantara naik"]
    db = FakeDB()
    assert _processor(db, faiss_ds=SimpleNamespace())._holds_subject(KQ, texts) == [False, True, True]
    assert [p["texts"] for _, p in db.by_text()] == [["harga emas"], [huge], ["danantara naik"]]


def test_ac2_no_texts_is_still_one_statement_with_no_values():
    db = FakeDB()
    assert _processor(db, faiss_ds=SimpleNamespace())._coverage(KQ, []) == []


# ── AC3: headlines are encoded once, on the request's thread, while FTS runs ─

def _headline_world(n=24, headline=lambda i: f"Judul {'tentang' if i % 4 == 0 else 'lain'} {i}"):
    """`n` dense hits, best first, one article each."""
    rows = {100 + i: (100 + i, headline(i), _paragraph(100 + i, "danantara")) for i in range(n)}
    hits = [ChunkHit(c, rows[c][0], YMD, 0.95 - 0.005 * k) for k, c in enumerate(rows)]
    leads = {rows[c][0]: [0.0, 1.0] for c in rows}
    db = FakeDB(rows)
    enc = CountingEncoder()
    client = PortDenseClient(FakeRepo(hits, leads), enc.embed_query, enc.embed_documents, db)
    return SimpleNamespace(rows=rows, hits=hits, db=db, enc=enc, client=client)


def test_ac3_dense_headlines_are_encoded_on_the_request_thread_before_fts_is_awaited():
    w = _headline_world(headline=lambda i: f"Judul {i}")
    wanted = [f"Judul {i}" for i in range(RERANK_POOL_K)]
    encoded = threading.Event()
    seen_by_fts = {}
    done = set()

    def on_documents(texts):
        done.update(texts)
        if done >= set(wanted):
            encoded.set()

    def fts(*a, **k):
        seen_by_fts["encoded"] = encoded.wait(5)
        return []

    w.enc.on_documents = on_documents
    qp = _processor(w.db, client=w.client)
    qp._fts_search = fts
    qp.retrieve(QUESTION, Filters(), TODAY)
    assert seen_by_fts["encoded"], "FTS was still running and the headlines were not encoded"
    early = [(thread, texts) for thread, texts in w.enc.calls if set(texts) <= set(wanted)]
    assert all(thread == threading.get_ident() for thread, _ in w.enc.calls), "the request's own thread"
    assert [t for _, texts in early for t in texts][:RERANK_POOL_K] == wanted, "best hits first, capped"
    assert all(len(texts) <= 5 for _, texts in early), "in small chunks, so a finished FTS can stop it"


def test_ac3_only_headlines_that_can_reach_the_pool_are_encoded_early():
    """One per article, above the semantic floor, non-empty, at most RERANK_POOL_K."""
    rows = {1: (1, "Judul A", _paragraph(1)), 2: (1, "Judul A", _paragraph(2)), 3: (3, "", _paragraph(3)),
            4: (4, "Judul D", _paragraph(4)), 5: (5, "Judul E", _paragraph(5)), 6: (6, "Judul D", _paragraph(6))}
    scores = {1: 0.9, 2: 0.89, 3: 0.88, 4: 0.87, 5: RAG_MIN_SEMANTIC_SCORE - 0.01, 6: 0.86}
    hits = sorted((ChunkHit(c, rows[c][0], YMD, s) for c, s in scores.items()), key=lambda h: -h.score)
    db, enc = FakeDB(rows), CountingEncoder()
    client = PortDenseClient(FakeRepo(hits), enc.embed_query, enc.embed_documents, db)
    early = []
    real = client.encode_titles

    def spy(titles, stop=None):
        early.append(list(titles))
        return real(titles, stop=stop)

    client.encode_titles = spy
    _processor(db, client=client, kq=KQ).retrieve(QUESTION, Filters(), TODAY)
    assert early == [["Judul A", "Judul D"]]


def test_ac3_no_headline_is_encoded_twice_in_one_request():
    """A this-week question ranks twice; syndicated copies share a headline."""
    w = _headline_world(n=8, headline=lambda i: f"Judul {i % 6}")
    qp = _processor(w.db, client=w.client, kq=KQ)
    qp._window_leaders = lambda kq, in_window: []          # forces the unwindowed second ranking
    qp.retrieve(CUE_QUESTION, Filters(), TODAY)
    headlines = [t for t in w.enc.documents if t.startswith("Judul")]
    assert sorted(headlines) == sorted(f"Judul {i}" for i in range(6))


def test_ac3_the_order_equals_a_run_without_the_early_encode(monkeypatch):
    def run(early):
        w = _headline_world()
        if not early:
            monkeypatch.setattr(PortDenseClient, "encode_titles", lambda self, titles, stop=None: None,
                                raising=False)
        qp = _processor(w.db, client=w.client)
        cards = qp.retrieve(QUESTION, Filters(), TODAY)
        return [h["sitemap_id"] for h in cards], w

    early, w = run(True)
    assert any(len(texts) <= 5 for _, texts in w.enc.calls)
    plain, _ = run(False)
    assert early == plain
    assert early == [100, 104, 108, 112, 116], "the articles whose headline is about the question lead"


def test_ac3_a_second_identical_retrieve_encodes_the_headlines_again():
    w = _headline_world(n=6, headline=lambda i: f"Judul {i}")
    qp = _processor(w.db, client=w.client)
    qp.retrieve(QUESTION, Filters(), TODAY)
    first = sorted(w.enc.documents)
    qp.retrieve(QUESTION, Filters(), TODAY)
    assert sorted(w.enc.documents) == sorted(first + first) and first == [f"Judul {i}" for i in range(6)]


def test_ac3_a_failing_early_encode_costs_nothing_but_the_overlap(caplog):
    w = _headline_world(n=6)
    real = w.client.embed_documents
    failed = []

    def flaky(texts):
        if not failed:
            failed.append(True)
            raise RuntimeError("encoder hiccup")
        return real(texts)

    w.client.embed_documents = flaky
    cards = _processor(w.db, client=w.client).retrieve(QUESTION, Filters(), TODAY)
    assert failed and [h["sitemap_id"] for h in cards][:2] == [100, 104]


def test_ac3_encode_titles_is_request_scoped_stoppable_and_untimed(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(port_dense_client.time, "perf_counter", lambda: clock[0])
    enc = CountingEncoder()

    def slow(texts):
        clock[0] += 16.0
        return enc.embed_documents(texts)

    client = PortDenseClient(FakeRepo(), enc.embed_query, slow, FakeDB())
    titles = [f"Judul {i}" for i in range(12)]
    client.encode_titles(titles)
    assert enc.calls == [], "no request, nothing to keep it in"
    with client.request_scope() as dense:
        client.encode_titles(titles, stop=lambda: True)
        first = len(enc.documents)
        assert 0 <= first <= 5, "a finished FTS stops the encode after at most one chunk"
        client.encode_titles(titles)
        client.encode_titles(titles + ["", titles[0]])
        assert enc.documents == titles, "each once, the empty one never"
        assert sorted(dense.titles) == sorted(titles)
        assert (dense.dense_ms, dense.dense_calls) == (0, 0)
    with client.request_scope() as fresh:
        assert fresh.titles == {}
        fresh.shut("health_unavailable")
        client.encode_titles(titles)
        assert enc.documents == titles, "a shut gate means no dense work"


def test_ac3_opening_similarity_reuses_the_encoded_headlines():
    enc = CountingEncoder()
    client = PortDenseClient(FakeRepo(leads={1: [0.0, 1.0]}), enc.embed_query, enc.embed_documents, FakeDB())
    with client.request_scope():
        client.encode_titles(["Judul tentang"])
        got = client.opening_similarity((QUESTION,), ["Judul tentang", "Judul lain", "Judul lain"],
                                        ["", "lead tentang", ""], sitemap_ids=[1, 2, 3])
        again = client.opening_similarity((QUESTION,), ["Judul lain"], [""], sitemap_ids=[1])
    assert got == pytest.approx([1.0, 1.0, 0.0]) and again == pytest.approx([0.0])
    assert sorted(enc.documents) == ["Judul lain", "Judul tentang", "lead tentang"]


# ── AC4: scripts/experiments/time_rag_fts.py saves and compares chunk ids ────

def _exec(path, name):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_script(path, name):
    import dotenv
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
        return _exec(path, name)


@pytest.fixture
def fts_script(monkeypatch, tmp_path):
    mod = _load_script(REPO / "scripts" / "experiments" / "time_rag_fts.py", "time_rag_fts_sys307")
    questions = [{"query": f"tanya {i}"} for i in range(50)]
    queries = tmp_path / "queries.json"
    queries.write_text(json.dumps({"today": "2026-12-06", "queries": questions}), encoding="utf-8")
    ids = {f"tanya {i}": [i * 10 + 1, i * 10 + 2] for i in range(50)}

    class Processor:
        def __init__(self, *a, **k):
            pass

        def _keyword_query(self, question):
            return question

        def _fts_search(self, kq, k, filters, today, recent=False):
            return [{"chunk_id": c} for c in ids[kq]]

    monkeypatch.setattr(mod, "QueryProcessor", Processor)
    monkeypatch.setattr(mod, "SQLAlchemyClient", lambda: None)
    monkeypatch.setattr(mod, "QUERIES", str(queries))
    monkeypatch.setattr(mod, "OUT", str(tmp_path / "fts_{}.json"))
    return SimpleNamespace(mod=mod, ids=ids, dir=tmp_path)


def test_ac4_fts_timing_records_the_ids_and_prints_them_identical(fts_script, capsys):
    assert fts_script.mod.main(["--warm", "--label", "before"]) == 0
    saved = json.loads((fts_script.dir / "fts_before.json").read_text(encoding="utf-8"))
    assert saved["ids"] == fts_script.ids
    assert fts_script.mod.main(["--warm"]) == 0
    assert "ids identical 50/50" in capsys.readouterr().out
    assert json.loads((fts_script.dir / "fts_after.json").read_text(encoding="utf-8"))["ids"] == fts_script.ids


def test_ac4_a_different_id_or_order_fails_the_gate(fts_script, capsys):
    assert fts_script.mod.main(["--warm", "--label", "before"]) == 0
    fts_script.ids["tanya 3"] = list(reversed(fts_script.ids["tanya 3"]))
    fts_script.ids["tanya 4"] = [999, 998]      # the same count as before
    assert fts_script.mod.main(["--warm"]) == 1
    out = capsys.readouterr().out
    assert "ids identical 48/50" in out and "tanya 3" in out and "tanya 4" in out


def test_ac4_a_before_file_without_ids_is_not_called_identical(fts_script, capsys):
    (fts_script.dir / "fts_before.json").write_text(json.dumps(
        {"per_question_ms": {"tanya 0": [1.0]}, "hits": {f"tanya {i}": 2 for i in range(50)}}), encoding="utf-8")
    fts_script.mod.main(["--warm"])
    out = capsys.readouterr().out
    assert "ids identical" not in out and "no chunk ids" in out


# ── AC5: scripts/measure_rag_footprint.py --compare-cards <rev> ──────────────

def _page(sids, title="Judul"):
    cards = "".join(
        f'<li class="card" id="src-t1-{n}">\n<p class="card-title">{title} {sid}</p>\n'
        '<ul class="card-entities"><li><a class="entity-chip" href="/entitas/1">X</a></li></ul>\n'
        f'<a class="card-link" href="https://contoh.id/{sid}?a=1&amp;b=2" target="_blank">Baca</a>\n</li>\n'
        for n, sid in enumerate(sids, 1))
    return f'<article class="turn"><ol class="cards">{cards}</ol></article>'


class CardsRun:
    """One fake run of main(): the current tree's server, then the baseline tree's."""

    def __init__(self, monkeypatch, tmp_path):
        self.mod = _load_script(REPO / "scripts" / "measure_rag_footprint.py", "measure_rag_footprint_sys307")
        self.cards = lambda root, i: [i, i + 1000]
        self.chunk_ids = [100, 100]
        self.dense = lambda root: "ok"
        self.servers, self.revs, self.events = [], [], []
        self.baseline_tree = tmp_path / "baseline"
        run = self

        class Server:
            def __init__(self, port, log_path, root=None):
                self.port, self.root, self.log, self.served = port, root, "", 0
                self.last_page = ""
                run.servers.append(self)

            def start(self):
                run.events.append(("start", self.root))
                self.log = "INFO:newscrawler.web.app:RAG warm-up done in 9.0s\n"

            def exited(self):
                return None

            def health(self):
                return {"status": "ok", "dense": "ok"}

            def query(self, form):
                i = int(form["query"].split()[1])
                self.last_page = _page(run.cards(self.root, i))
                self.log += (f"rag retrieve ms=100 semantic=3 fts=2 articles=5 kept=5 filters= "
                             f"dense={run.dense(self.root)} dense_ms=50 dense_calls=3\n")
                self.served += 1
                return 200

            def log_text(self):
                return self.log

            def private_commit(self):
                return 2 * 1024 ** 3

            def stop(self):
                run.events.append(("stop", self.root))

        class DB:
            def web_usage(self):
                return 4, 0.01

            def max_chunk_id(self):
                return run.chunk_ids.pop(0)

            def sitemap_ids(self, links):
                return {link: int(link.split("/")[-1].split("?")[0]) for link in links}

        @contextmanager
        def tree(rev, repo=None):
            run.revs.append((rev, repo))
            yield run.baseline_tree

        turns = [SimpleNamespace(question=f"tanya {i}", filters=Filters(), history=()) for i in range(72)]
        monkeypatch.setattr(self.mod, "PrivateServer", Server)
        monkeypatch.setattr(self.mod, "Database", DB)
        monkeypatch.setattr(self.mod, "archived_tree", tree, raising=False)
        monkeypatch.setattr(self.mod, "standalone_turns", lambda: turns)
        monkeypatch.setattr(self.mod, "listener_pid", lambda port: None)
        monkeypatch.setattr(self.mod, "LOG_ROOT", tmp_path / "logs")
        monkeypatch.setattr(self.mod.run_lock, "holder", lambda *a: None)
        monkeypatch.setenv("PGOPTIONS", "")


def test_ac5_identical_cards_pass_against_a_server_of_the_baseline_tree(monkeypatch, tmp_path, capsys):
    run = CardsRun(monkeypatch, tmp_path)
    assert run.mod.main(["--compare-cards", "a0a8c30"]) == 0
    out = capsys.readouterr().out
    assert "cards identical 72/72" in out and out.rstrip().endswith("PASS")
    assert [rev for rev, _ in run.revs] == ["a0a8c30"]
    current, baseline = run.servers
    assert current.root in (None, run.mod.ROOT) and baseline.root == run.baseline_tree
    assert 8000 not in (current.port, baseline.port)
    assert current.served == 1 + 2 * 72 and baseline.served == 1 + 72
    assert [kind for kind, _ in run.events] == ["start", "stop", "start", "stop"], "one server at a time"


def test_ac5_a_changed_card_or_order_fails_and_names_the_turn(monkeypatch, tmp_path, capsys):
    run = CardsRun(monkeypatch, tmp_path)
    changed = {3: [1003, 3], 9: [9, 77]}
    run.cards = lambda root, i: changed.get(i, [i, i + 1000]) if root != run.baseline_tree else [i, i + 1000]
    assert run.mod.main(["--compare-cards", "a0a8c30"]) == 1
    out = capsys.readouterr().out
    assert "cards identical 70/72" in out and out.rstrip().endswith("FAIL")
    assert "tanya 3" in out and "[1003, 3]" in out and "tanya 9" in out and "[9, 1009]" in out


@pytest.mark.parametrize("breaks", ["corpus_changed", "no_cards", "baseline_not_dense"])
def test_ac5_a_comparison_that_cannot_be_trusted_exits_2(monkeypatch, tmp_path, capsys, breaks):
    run = CardsRun(monkeypatch, tmp_path)
    if breaks == "corpus_changed":
        run.chunk_ids = [100, 104]
    elif breaks == "no_cards":
        run.cards = lambda root, i: []
    else:
        run.dense = lambda root: "unavailable" if root == run.baseline_tree else "ok"
    assert run.mod.main(["--compare-cards", "a0a8c30"]) == 2
    out = capsys.readouterr().out
    assert "NOT MEASURED" in out and "PASS" not in out


def test_ac5_compare_cards_is_not_for_the_crawl_run(monkeypatch, tmp_path):
    run = CardsRun(monkeypatch, tmp_path)
    with pytest.raises(SystemExit) as raised:
        run.mod.main(["--compare-cards", "a0a8c30", "--during-crawl"])
    assert raised.value.code == 2 and run.servers == []


def test_ac5_card_keys_are_the_top_five_links_or_titles():
    mod = _load_script(REPO / "scripts" / "measure_rag_footprint.py", "measure_rag_footprint_sys307b")
    page = _page([7, 8, 9, 10, 11, 12])
    assert mod.card_keys(page) == [f"https://contoh.id/{i}?a=1&b=2" for i in (7, 8, 9, 10, 11)]
    no_link = page.replace('class="card-link"', 'class="other"')
    assert mod.card_keys(no_link)[:2] == ["title:Judul 7", "title:Judul 8"]
    assert mod.card_keys('<div class="empty">kosong</div>') == []


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "core.hooksPath=no-hooks", "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True)


def test_ac5_the_baseline_tree_is_a_git_archive_with_this_trees_env_and_is_removed(monkeypatch, tmp_path):
    mod = _load_script(REPO / "scripts" / "measure_rag_footprint.py", "measure_rag_footprint_sys307c")
    repo, here = tmp_path / "repo", tmp_path / "here"
    (repo / "newscrawler").mkdir(parents=True)
    here.mkdir()
    (repo / "newscrawler" / "a.py").write_text("OLD = 1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "one")
    (repo / "newscrawler" / "a.py").write_text("NEW = 1\n", encoding="utf-8")
    (here / ".env").write_text("X=1\n", encoding="utf-8")
    monkeypatch.setattr(mod, "ROOT", here)
    with mod.archived_tree("HEAD", repo) as tree:
        assert (tree / "newscrawler" / "a.py").read_text(encoding="utf-8").strip() == "OLD = 1"
        assert (tree / ".env").read_text(encoding="utf-8") == "X=1\n"
        assert os.path.realpath(tree) != os.path.realpath(repo)
    assert not tree.exists()
    with pytest.raises(mod.NotMeasured, match="--repo"):
        with mod.archived_tree("no-such-rev", repo):
            pass

