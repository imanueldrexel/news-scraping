"""SYS-285 (#594, ADR-040 Phase 0): FTS with JIT off, and dense + FTS retrieval in parallel."""
import threading
from datetime import date
from unittest.mock import MagicMock

from newscrawler.web import keywords
from newscrawler.web.filters import Filters
from newscrawler.web.query_processor import QueryProcessor

TODAY = date(2026, 12, 6)
PARA = "Danantara mengumumkan rencana investasi baru di sektor hilirisasi nikel pada rapat pekan ini di Jakarta."
KQ = keywords.KeywordQuery(words=["danantara"], weights={"danantara": 1.0}, anchors=["danantara"],
                           names=["danantara"], need=1)


class _Session:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        self.log.append(("enter", id(self)))
        return self

    def __exit__(self, *a):
        self.log.append(("exit", id(self)))
        return False

    def execute(self, sql, params=None):
        self.log.append(("execute", id(self), str(sql)))
        return MagicMock(fetchall=MagicMock(return_value=[]))

    def commit(self):
        self.log.append(("commit", id(self)))

    def rollback(self):
        self.log.append(("rollback", id(self)))


def test_ac1_fts_search_sets_jit_off_before_the_fts_statement_in_the_same_transaction():
    log = []
    qp = QueryProcessor.__new__(QueryProcessor)
    qp.client = MagicMock()
    qp.client.get_session.side_effect = lambda: _Session(log)

    assert qp._fts_search(KQ, 20, Filters(), TODAY) == []

    executes = [e for e in log if e[0] == "execute"]
    jit = [i for i, e in enumerate(log) if e[0] == "execute" and "jit" in e[2].lower()]
    fts = [i for i, e in enumerate(log) if e[0] == "execute" and "to_tsquery" in e[2]]
    assert len(jit) == 1, f"one SET LOCAL jit statement expected, got {executes}"
    assert " ".join(log[jit[0]][2].split()).upper() == "SET LOCAL JIT = OFF"
    assert len(fts) == 1 and jit[0] < fts[0], "SET LOCAL jit = off must run before the FTS statement"
    assert log[jit[0]][1] == log[fts[0]][1], "both statements must run on the same session"
    between = log[jit[0] + 1:fts[0]]
    assert not any(e[0] in ("commit", "rollback", "exit") for e in between), \
        "SET LOCAL only lasts to the end of its transaction: no commit/rollback between the two"


def _hit(sid, semantic=0.0, keyword=0.0):
    return {"sitemap_id": sid, "chunk_id": sid, "semantic_score": semantic, "keyword_score": keyword,
            "posted_at": "20261205", "title": f"t{sid}", "text_content": PARA}


SEMANTIC = [_hit(1, semantic=0.82), _hit(2, semantic=0.71), _hit(3, semantic=0.55)]
FTS = [_hit(2, keyword=1.0), _hit(4, keyword=0.9), _hit(5, keyword=0.6)]


def _qp(barrier=None, events=None, broken=None):
    """A QueryProcessor whose dense and FTS searches return the fixtures above. With a barrier,
    each search waits on it the first time it is entered: a sequential `_ranked` breaks it."""
    events = events if events is not None else []
    broken = broken if broken is not None else []
    lock = threading.Lock()
    entered = set()

    def meet(name):
        with lock:
            events.append(("enter", name))
            first = name not in entered
            entered.add(name)
        if barrier is not None and first:
            try:
                barrier.wait()
            except threading.BrokenBarrierError:
                broken.append(name)
        with lock:
            events.append(("return", name))

    def dense(q, k=None):
        meet("dense")
        return [dict(h) for h in SEMANTIC]

    def fts(kq, k, filters, today, recent=False):
        meet("fts")
        return [dict(h) for h in FTS]

    qp = QueryProcessor.__new__(QueryProcessor)
    qp.faiss_ds = MagicMock()
    qp.faiss_ds.search_l2.side_effect = dense
    qp.faiss_ds.similarity.side_effect = lambda q, texts, ids=None: [0.3] * len(texts)
    qp.faiss_ds.opening_similarity.side_effect = lambda queries, titles, l1, ids: [0.6] * len(titles)
    qp.client = MagicMock()
    qp._fts_search = MagicMock(side_effect=fts)
    qp._coverage = MagicMock(side_effect=lambda kq, texts: [0.2] * len(texts))
    qp._title_coverage = MagicMock(side_effect=lambda kq, titles: [0.0] * len(titles))
    qp._holds_subject = MagicMock(side_effect=lambda kq, texts: [True] * len(texts))
    qp._attach_metadata = lambda hits: hits
    return qp


def _summary(ranked):
    return [(h["sitemap_id"], h.get("origin"), round(h.get("final_score", 0.0), 9)) for h in ranked]


def test_ac2_dense_and_fts_run_in_parallel_and_rank_as_a_sequential_run():
    events, broken = [], []
    barrier = threading.Barrier(2, timeout=3)
    qp = _qp(barrier, events, broken)

    ranked, counts = qp._ranked("Apa rencana Danantara?", KQ, Filters(), TODAY, None)

    assert not broken, f"a search waited alone on the barrier ({broken}): dense and FTS ran one after the other"
    first_return = next(i for i, e in enumerate(events) if e[0] == "return")
    entered_before = {e[1] for e in events[:first_return] if e[0] == "enter"}
    assert entered_before == {"dense", "fts"}, f"both searches must be entered before either returns: {events}"

    sequential, seq_counts = _qp()._ranked("Apa rencana Danantara?", KQ, Filters(), TODAY, None)
    assert _summary(ranked) == _summary(sequential)
    assert counts == seq_counts


def test_ac4_support_fts_search_sets_work_mem_before_the_fts_statement_in_the_same_transaction():
    """Added after red (owner 2026-12-06, ADR-040 D6 addendum): AC4's p95 needs the bitmap to stay exact."""
    log = []
    qp = QueryProcessor.__new__(QueryProcessor)
    qp.client = MagicMock()
    qp.client.get_session.side_effect = lambda: _Session(log)

    qp._fts_search(KQ, 20, Filters(), TODAY)

    wm = [i for i, e in enumerate(log) if e[0] == "execute" and "work_mem" in e[2]]
    fts = [i for i, e in enumerate(log) if e[0] == "execute" and "to_tsquery" in e[2]]
    assert len(wm) == 1 and " ".join(log[wm[0]][2].split()) == "SET LOCAL work_mem = '64MB'"
    assert len(fts) == 1 and wm[0] < fts[0] and log[wm[0]][1] == log[fts[0]][1]
    assert not any(e[0] in ("commit", "rollback", "exit") for e in log[wm[0] + 1:fts[0]])
