#!/usr/bin/env python3
import argparse
import gc
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from fractions import Fraction
from types import SimpleNamespace
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dotenv import load_dotenv

load_dotenv(os.path.join(REPO_ROOT, ".env"))

import faiss
import numpy as np
from sqlalchemy import text

from newscrawler.core.constants import ARC_LOOKBACK_DAYS, EMBEDDING_MODEL_HF, VECTOR_DB_NAME_L1, VECTOR_DB_NAME_L2
from newscrawler.domain.repositories.chunk_search_repository import HEALTH_OK, ChunkSearchUnavailable, SearchFilters
from newscrawler.infrastructure.datasource.dataflow.write.faiss import index_generation
from newscrawler.infrastructure.repositories.chunk_search.faiss_chunk_search_repository import (
    FaissChunkSearchRepository,
)
from newscrawler.infrastructure.repositories.chunk_search.port_dense_client import PortDenseClient
from newscrawler.infrastructure.repositories.chunk_search.qdrant_chunk_search_repository import (
    QdrantChunkSearchRepository,
)
from newscrawler.tools import run_lock
from newscrawler.tools.crawl_windows import WIB, crawl_window
from newscrawler.tools.index_reconciler import QDRANT_URL, build_encoder_record, is_terminal_chunk
from newscrawler.web.filters import Filters
from newscrawler.web.query_processor import QueryProcessor, passes_floor

QUERIES_PATH = os.path.join(REPO_ROOT, "reports", "rag_latency", "queries_v1.json")
REPLAY_PATH = os.path.join(REPO_ROOT, "scripts", "experiments", "replay_rag_answers.py")
FAISS_DIRS = {
    1: os.path.join(REPO_ROOT, VECTOR_DB_NAME_L1),
    2: os.path.join(REPO_ROOT, VECTOR_DB_NAME_L2),
}
MMAP_FLAGS = faiss.IO_FLAG_MMAP_IFC | faiss.IO_FLAG_READ_ONLY
SLICES = ("l2_unfiltered", "l2_7d", "l2_topic", "l2_source", "l1_arc")
RECALL_K = 10
CARDS = 5
RECALL_BAR = Fraction(95, 100)
PARITY_BAR = Fraction(95, 100)
MAX_DISPLACED = 1
PAGE_SIZE = 20000

ROWS_SQL = text(
    "SELECT c.chunk_id, c.embedding_id, c.sitemap_id, s.posted_at, s.sources, a.topic, "
    "a.articles_id, s.crawl_status, s.fetch_failures "
    "FROM chunks c "
    "JOIN sitemaps s ON s.sitemap_id = c.sitemap_id "
    "LEFT JOIN articles a ON a.sitemap_id = c.sitemap_id "
    "WHERE c.chunk_level = :level AND c.chunk_id > :last_id "
    "ORDER BY c.chunk_id LIMIT :limit"
)
QUEUE_SQL = text("SELECT COUNT(*) FROM chunk_index_queue")

POSITIONS_CHILD = """
import os, pickle, sys
with open(sys.argv[1], "rb") as f:
    _, mapping = pickle.load(f)
with open(sys.argv[2], "w", encoding="utf-8") as out:
    for pos in range(len(mapping)):
        out.write(mapping[pos] + "\\n")
os._exit(0)
"""


class Refused(RuntimeError):
    pass


class WindowOpened(RuntimeError):
    def __init__(self, window: str):
        super().__init__(window)
        self.window = window


def window_check(now_fn: Callable[[], datetime]) -> Callable[[], None]:
    def check() -> None:
        window = crawl_window(now_fn())
        if window:
            raise WindowOpened(window)
    return check


def _no_check() -> None:
    return None


def ymd(d: date) -> int:
    return int(d.strftime("%Y%m%d"))



def recall_at_10(exact_ids: Sequence[int], approx_ids: Sequence[int]) -> Optional[float]:
    exact_top = list(exact_ids)[:RECALL_K]
    if not exact_top:
        return None
    return len(set(exact_top) & set(list(approx_ids)[:RECALL_K])) / len(exact_top)


def _top5(exact_ids: Sequence, approx_ids: Sequence) -> Tuple[int, int]:
    exact_top, approx_top = list(exact_ids)[:CARDS], list(approx_ids)[:CARDS]
    return len(set(exact_top) & set(approx_top)), max(len(exact_top), len(approx_top))


def top5_overlap(exact_ids: Sequence, approx_ids: Sequence) -> float:
    shared, denom = _top5(exact_ids, approx_ids)
    return shared / denom if denom else 1.0


def displaced_count(exact_ids: Sequence, approx_ids: Sequence) -> int:
    shared, denom = _top5(exact_ids, approx_ids)
    return denom - shared


def exact_mean(vals: Sequence[float]) -> Optional[Fraction]:
    if not vals:
        return None
    return sum(Fraction(x).limit_denominator(1_000_000) for x in vals) / len(vals)


def meets_bar(mean: Optional[Fraction], bar: Fraction) -> bool:
    return mean is not None and mean >= bar


def _as_float(value: Optional[Fraction]) -> Optional[float]:
    return None if value is None else float(value)


def _fmt(value: Optional[float], digits: int = 2) -> str:
    return "skip" if value is None else f"{value:.{digits}f}"



@dataclass
class RecallReport:
    scores: Dict[str, List[float]]
    skips: Dict[str, int]
    means: Dict[str, Optional[float]]
    passed: bool


def _ids(hits) -> List[int]:
    return [int(h.chunk_id) for h in hits]


def _derived_topic(hits, describe) -> Optional[str]:
    return next((t for t in (describe(h.chunk_id)[0] for h in hits[:RECALL_K]) if t), None)


def _derived_source(hits, describe) -> Optional[str]:
    source = describe(hits[0].chunk_id)[1] if hits else None
    return source.upper() if source else None


def run_recall(queries: Sequence[dict], today: date, exact, approx, encode: Callable[[str], Sequence[float]],
               describe: Callable[[int], Tuple[Optional[str], Optional[str]]], check: Callable[[], None] = _no_check,
               out: Callable[[str], None] = print) -> RecallReport:
    week = SearchFilters(posted_from=ymd(today - timedelta(days=6)), posted_to=ymd(today))
    arc = SearchFilters(posted_from=ymd(today - timedelta(days=ARC_LOOKBACK_DAYS)),
                        posted_to=ymd(today - timedelta(days=1)))
    scores: Dict[str, List[float]] = {s: [] for s in SLICES}
    skips = {s: 0 for s in SLICES}

    def pair(level, vector, filters):
        exact_hits = exact.search(level, vector, RECALL_K, filters)
        approx_hits = approx.search(level, vector, RECALL_K, filters)
        return exact_hits, approx_hits

    for i, q in enumerate(queries, 1):
        check()
        vector = encode(q["query"])
        base_exact, base_approx = pair(2, vector, None)
        got = {"l2_unfiltered": recall_at_10(_ids(base_exact), _ids(base_approx))}
        got["l2_7d"] = recall_at_10(*map(_ids, pair(2, vector, week)))
        topic = q.get("topic") or _derived_topic(base_exact, describe)
        got["l2_topic"] = recall_at_10(*map(_ids, pair(2, vector, SearchFilters(topics=[topic])))) if topic else None
        source = _derived_source(base_exact, describe)
        got["l2_source"] = (recall_at_10(*map(_ids, pair(2, vector, SearchFilters(sources=[source]))))
                            if source else None)
        got["l1_arc"] = recall_at_10(*map(_ids, pair(1, vector, arc)))
        for name in SLICES:
            if got[name] is None:
                skips[name] += 1
            else:
                scores[name].append(got[name])
        out(f"recall q{i:02d} " + " ".join(f"{name}={_fmt(got[name])}" for name in SLICES)
            + f" topic={topic} source={source} query={q['query']!r}")
    exact = {name: exact_mean(v) for name, v in scores.items()}
    means = {name: _as_float(m) for name, m in exact.items()}
    for name in SLICES:
        out(f"recall {name} mean={_fmt(means[name], 4)} n={len(scores[name])} skipped={skips[name]}")
    passed = all(meets_bar(m, RECALL_BAR) for m in exact.values())
    out(f"RECALL: {'PASS' if passed else 'FAIL'}")
    return RecallReport(scores, skips, means, passed)



class Turn(NamedTuple):
    kind: str
    label: str
    question: str
    filters: Filters
    history: Tuple[dict, ...] = ()


class ParityRow(NamedTuple):
    turn: Turn
    exact_ids: List[int]
    approx_ids: List[int]
    overlap: float
    displaced: int


@dataclass
class ParityReport:
    rows: List[ParityRow]
    mean: Optional[float]
    max_displaced: int
    passed: bool


def load_replay_questions() -> List[dict]:
    spec = importlib.util.spec_from_file_location("replay_rag_answers", REPLAY_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return [dict(q) for q in mod.QUESTIONS]


def build_turns(queries: Sequence[dict], questions: Sequence[dict]) -> Tuple[List[Turn], str]:
    turns = [Turn("unfiltered", f"q{i:02d}", q["query"], Filters()) for i, q in enumerate(queries, 1)]
    framed = [(i, q) for i, q in enumerate(queries, 1) if q.get("topic") or q.get("days")]
    turns += [Turn("filtered", f"q{i:02d}+f", q["query"], Filters(topic=q.get("topic"), days=q.get("days")))
              for i, q in framed]
    for i, q in enumerate(questions, 1):
        filters = Filters(topic=q.get("topic"), days=int(q["rentang"]) if q.get("rentang") else None)
        turns.append(Turn("replay", f"r{i:02d}", q["query"], filters))
        if q.get("followup"):
            turns.append(Turn("replay", f"r{i:02d}>", q["followup"], filters, ({"question": q["query"]},)))
    note = (f"note: {len(queries) - len(framed)} of the {len(queries)} queries carry no frozen filters; "
            "their filtered run is their unfiltered run and is not repeated")
    return turns, note


def top5_cards(processor: QueryProcessor, turn: Turn, today: date) -> List[int]:
    ranked, _ = processor.candidates(turn.question, turn.filters, today, list(turn.history))
    return [h.get("sitemap_id") for h in ranked if passes_floor(h)][:CARDS]


def run_parity(turns: Sequence[Turn], today: date, exact_qp: QueryProcessor, approx_qp: QueryProcessor,
               check: Callable[[], None] = _no_check, out: Callable[[str], None] = print) -> ParityReport:
    rows = []
    for t in turns:
        check()
        exact_ids = top5_cards(exact_qp, t, today)
        approx_ids = top5_cards(approx_qp, t, today)
        row = ParityRow(t, exact_ids, approx_ids, top5_overlap(exact_ids, approx_ids),
                        displaced_count(exact_ids, approx_ids))
        rows.append(row)
        line = (f"parity {t.label} overlap={row.overlap:.2f} displaced={row.displaced} "
                f"filters={t.filters.describe()} query={t.question!r}")
        if t.history:
            line += f" after={t.history[0]['question']!r}"
        if row.displaced:
            line += f" exact={exact_ids} approx={approx_ids}"
        out(line)
    exact = exact_mean([r.overlap for r in rows])
    mean = _as_float(exact)
    max_displaced = max((r.displaced for r in rows), default=0)
    passed = meets_bar(exact, PARITY_BAR) and max_displaced <= MAX_DISPLACED
    out(f"parity turns={len(rows)} mean_top5_overlap={_fmt(mean, 4)} max_displaced={max_displaced}")
    out(f"PARITY: {'PASS' if passed else 'FAIL'}")
    return ParityReport(rows, mean, max_displaced, passed)



def _refuse_unsettled(db_dir: str) -> None:
    if os.path.isdir(index_generation.journal_dir(db_dir)):
        raise Refused(f"{db_dir}: a save interrupted after its commit point was not rolled forward "
                      f"({index_generation.journal_dir(db_dir)})")
    if not all(os.path.isfile(os.path.join(db_dir, name)) for name in index_generation.INDEX_FILES):
        raise Refused(f"{db_dir} holds no FAISS index")


def _faiss_ntotal(level: int) -> int:
    db_dir = FAISS_DIRS[level]
    with index_generation.save_lock(db_dir):
        _refuse_unsettled(db_dir)
        index = faiss.read_index(os.path.join(db_dir, "index.faiss"), MMAP_FLAGS)
        ntotal = int(index.ntotal)
        del index
    return ntotal


def read_positions(db_dir: str) -> List[str]:
    scratch = tempfile.mkdtemp(prefix="shadow_rag_positions_")
    out_path = os.path.join(scratch, "positions.txt")
    try:
        done = subprocess.run([sys.executable, "-I", "-c", POSITIONS_CHILD, os.path.join(db_dir, "index.pkl"),
                               out_path], cwd=scratch, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if done.returncode != 0:
            raise Refused(f"{db_dir}: index.pkl positions could not be read: "
                          f"{done.stderr.decode('utf-8', 'replace').strip()[-500:]}")
        with open(out_path, encoding="utf-8") as fh:
            return [line.rstrip("\n") for line in fh]
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


class _Codes:
    def __init__(self):
        self.values: List[str] = []
        self._index: Dict[str, int] = {}

    def code(self, value: Optional[str]) -> int:
        if value is None:
            return -1
        found = self._index.get(value)
        if found is None:
            found = self._index[value] = len(self.values)
            self.values.append(value)
        return found

    def value(self, code: int) -> Optional[str]:
        return None if code < 0 else self.values[code]


class _Positions:
    def __init__(self, eids: List[str]):
        self.eids = eids

    def __getitem__(self, pos: int) -> str:
        return self.eids[pos]

    def __len__(self) -> int:
        return len(self.eids)

    def items(self):
        return enumerate(self.eids)


class _Doc(NamedTuple):
    metadata: dict


class SlimStore:
    def __init__(self, index, eids: List[str], sources: _Codes, topics: _Codes):
        n = len(eids)
        self.index = index
        self.index_to_docstore_id = _Positions(eids)
        self.eid_pos = {eid: pos for pos, eid in enumerate(eids)}
        self.sources, self.topics = sources, topics
        self.chunk_id = np.full(n, -1, dtype=np.int64)
        self.sitemap_id = np.full(n, -1, dtype=np.int64)
        self.posted_at = np.zeros(n, dtype=np.int32)
        self.source = np.full(n, -1, dtype=np.int16)
        self.topic = np.full(n, -1, dtype=np.int16)
        self._chunks = np.zeros(0, dtype=np.int64)
        self._chunk_pos = np.zeros(0, dtype=np.int64)
        self.docstore = SimpleNamespace(search=self._doc, _dict=SimpleNamespace(items=self._docs))

    def assign(self, pos: int, row) -> None:
        self.chunk_id[pos] = int(row.chunk_id)
        self.sitemap_id[pos] = int(row.sitemap_id)
        self.posted_at[pos] = int(row.posted_at) if row.posted_at is not None else 0
        self.source[pos] = self.sources.code(row.sources)
        self.topic[pos] = self.topics.code(row.topic)

    def seal(self) -> None:
        live = np.nonzero(self.chunk_id >= 0)[0]
        order = np.argsort(self.chunk_id[live], kind="stable")
        self._chunks = self.chunk_id[live][order]
        self._chunk_pos = live[order]

    def position_of_chunk(self, chunk_id: int) -> Optional[int]:
        i = int(np.searchsorted(self._chunks, chunk_id))
        if i < len(self._chunks) and int(self._chunks[i]) == chunk_id:
            return int(self._chunk_pos[i])
        return None

    def row(self, pos: int) -> Optional[Tuple[int, Optional[str]]]:
        if self.chunk_id[pos] < 0:
            return None
        return int(self.chunk_id[pos]), self.topics.value(int(self.topic[pos]))

    def describe(self, pos: int) -> Tuple[Optional[str], Optional[str]]:
        return self.topics.value(int(self.topic[pos])), self.sources.value(int(self.source[pos]))

    def _meta(self, pos: int) -> dict:
        if self.chunk_id[pos] < 0:
            return {"sitemap_id": None, "posted_at": None, "source": None}
        posted = int(self.posted_at[pos])
        return {"sitemap_id": int(self.sitemap_id[pos]), "posted_at": posted or None,
                "source": self.sources.value(int(self.source[pos]))}

    def _doc(self, eid: str) -> _Doc:
        return _Doc(self._meta(self.eid_pos[eid]))

    def _docs(self):
        for pos, eid in enumerate(self.index_to_docstore_id.eids):
            yield eid, _Doc(self._meta(pos))


class SlimKeys:
    def __init__(self, stores: Dict[int, SlimStore]):
        self.stores = stores

    def by_embedding(self, level: int, eids: Sequence[str]) -> Dict[str, Tuple[int, Optional[str]]]:
        store = self.stores[level]
        out = {}
        for eid in eids:
            pos = store.eid_pos.get(eid)
            row = store.row(pos) if pos is not None else None
            if row is not None:
                out[eid] = row
        return out

    def by_chunk(self, level: int, chunk_ids: Sequence[int]) -> Dict[int, str]:
        store = self.stores[level]
        out = {}
        for chunk_id in chunk_ids:
            pos = store.position_of_chunk(int(chunk_id))
            if pos is not None:
                out[int(chunk_id)] = store.index_to_docstore_id[pos]
        return out


@dataclass
class ExactArm:
    repo: FaissChunkSearchRepository
    stores: Dict[int, SlimStore]

    def describe(self, chunk_id: int) -> Tuple[Optional[str], Optional[str]]:
        for level in (2, 1):
            store = self.stores.get(level)
            pos = store.position_of_chunk(int(chunk_id)) if store is not None else None
            if pos is not None:
                return store.describe(pos)
        return None, None

    def close(self) -> None:
        _release(self.stores)
        self.repo.stores.clear()


def _release(stores: Dict[int, SlimStore]) -> None:
    for store in stores.values():
        store.index = None
    stores.clear()
    gc.collect()


def _open_level(level: int) -> Tuple[object, List[str]]:
    db_dir = FAISS_DIRS[level]
    expected = build_encoder_record()
    with index_generation.save_lock(db_dir):
        _refuse_unsettled(db_dir)
        enc = index_generation.read_encoder(db_dir)
        if enc is None or (enc.get("model"), enc.get("revision")) != (expected.model, expected.revision):
            raise Refused(f"{db_dir} encoder {enc} is not this process's encoder "
                          f"{expected.model}@{expected.revision}")
        eids = read_positions(db_dir)
        index = faiss.read_index(os.path.join(db_dir, "index.faiss"), MMAP_FLAGS)
        if int(index.ntotal) != len(eids):
            raise Refused(f"{db_dir}: index.faiss holds {index.ntotal} vectors but index.pkl maps {len(eids)}")
    return index, eids


def _fill(level: int, store: SlimStore, sql, check: Callable[[], None], page_size: int) -> None:
    last_id = 0
    while True:
        check()
        with sql.get_session() as session:
            rows = session.execute(ROWS_SQL, {"level": level, "last_id": last_id, "limit": page_size}).fetchall()
        if not rows:
            break
        for r in rows:
            if is_terminal_chunk(r.articles_id, r.crawl_status, r.fetch_failures):
                continue
            pos = store.eid_pos.get(r.embedding_id) if r.embedding_id else None
            if pos is not None:
                store.assign(pos, r)
        last_id = int(rows[-1].chunk_id)
    store.seal()


def open_exact_arm(sql, check: Callable[[], None], page_size: int = PAGE_SIZE) -> ExactArm:
    sources, topics = _Codes(), _Codes()
    stores: Dict[int, SlimStore] = {}
    try:
        for level in (2, 1):
            index, eids = _open_level(level)
            stores[level] = SlimStore(index, eids, sources, topics)
            del index, eids
            gc.collect()
            _fill(level, stores[level], sql, check, page_size)
    except BaseException:
        _release(stores)
        raise
    repo = FaissChunkSearchRepository(dict(stores), SlimKeys(stores))
    return ExactArm(repo, stores)



@dataclass
class Arms:
    exact: object
    approx: object
    encode: Callable[[str], Sequence[float]]
    describe: Callable[[int], Tuple[Optional[str], Optional[str]]]
    exact_qp: QueryProcessor
    approx_qp: QueryProcessor
    close: Callable[[], None]


@dataclass
class CorpusCounts:
    queue: int
    qdrant: Dict[int, int]
    faiss: Dict[int, int]

    def line(self, label: str) -> str:
        return (f"corpus {label}: chunk_index_queue={self.queue} qdrant_l1={self.qdrant[1]} "
                f"qdrant_l2={self.qdrant[2]} faiss_l1={self.faiss[1]} faiss_l2={self.faiss[2]}")


def _sql_client():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    return SQLAlchemyClient()


def _queue_count(sql) -> int:
    with sql.get_session() as session:
        return int(session.execute(QUEUE_SQL).scalar() or 0)


def _qdrant_repository(search_params) -> QdrantChunkSearchRepository:
    from qdrant_client import QdrantClient
    client = QdrantClient(url=QDRANT_URL, timeout=30, check_compatibility=False)
    return QdrantChunkSearchRepository(client, build_encoder_record(), search_params=search_params)


def _load_encoder():
    from langchain_community.embeddings import HuggingFaceEmbeddings

    from newscrawler.core.utils.hf_cache import resolve_model
    model = HuggingFaceEmbeddings(model_name=resolve_model(EMBEDDING_MODEL_HF),
                                  encode_kwargs={"batch_size": 64, "normalize_embeddings": True})
    return model.embed_query, model.embed_documents


def build_arms(sql, qdrant, check: Callable[[], None]) -> Arms:
    exact = open_exact_arm(sql, check)
    try:
        embed_query, embed_documents = _load_encoder()
    except BaseException:
        exact.close()
        raise
    cache: Dict[str, np.ndarray] = {}
    exact_client = PortDenseClient(exact.repo, embed_query, embed_documents, sql, query_cache=cache)
    approx_client = PortDenseClient(qdrant, embed_query, embed_documents, sql, query_cache=cache)
    return Arms(
        exact=exact.repo, approx=qdrant, encode=exact_client.query_vector, describe=exact.describe,
        exact_qp=QueryProcessor(exact_client, sql, summarizer=None, usage=None, rewriter=None),
        approx_qp=QueryProcessor(approx_client, sql, summarizer=None, usage=None, rewriter=None),
        close=exact.close,
    )


def _search_params(hnsw_ef: Optional[int], oversampling: Optional[float]):
    if hnsw_ef is None and oversampling is None:
        return None
    from qdrant_client import models
    return models.SearchParams(hnsw_ef=hnsw_ef,
                               quantization=models.QuantizationSearchParams(rescore=True, oversampling=oversampling))


def _describe_params(params) -> str:
    if params is None:
        return "search_params: adapter default (rescore=True, collection hnsw_ef)"
    return (f"search_params: hnsw_ef={params.hnsw_ef} oversampling={params.quantization.oversampling} "
            f"rescore={params.quantization.rescore}")


def _corpus_counts(sql, qdrant) -> CorpusCounts:
    return CorpusCounts(queue=_queue_count(sql), qdrant={level: int(qdrant.count(level)) for level in (1, 2)},
                        faiss={level: _faiss_ntotal(level) for level in (1, 2)})


def _preflight(now_fn: Callable[[], datetime], search_params):
    held = run_lock.holder()
    if held is not None:
        raise Refused(f".scheduled_crawl.lock is held by live pid {held.get('pid')} "
                      f"({held.get('purpose', 'unknown purpose')}, since {held.get('started_at')})")
    window = crawl_window(now_fn())
    if window:
        raise Refused(f"inside the {window}; run outside the crawl windows")
    sql = _sql_client()
    queued = _queue_count(sql)
    if queued:
        raise Refused(f"chunk_index_queue holds {queued} rows; drain it (reconcile_index.py) first")
    qdrant = _qdrant_repository(search_params)
    try:
        health = qdrant.health()
        if health != HEALTH_OK:
            raise Refused(f"Qdrant health is {health}")
        counts = _corpus_counts(sql, qdrant)
    except ChunkSearchUnavailable as exc:
        raise Refused(f"Qdrant is unavailable: {exc}") from exc
    for level in (1, 2):
        if counts.qdrant[level] != counts.faiss[level]:
            raise Refused(f"Qdrant count(level={level})={counts.qdrant[level]} differs from FAISS "
                          f"ntotal={counts.faiss[level]}")
    return sql, qdrant, counts


def check_search_args(hnsw_ef: Optional[int], oversampling: Optional[float]) -> None:
    if hnsw_ef is not None and hnsw_ef < 1:
        raise Refused(f"--hnsw-ef must be at least 1, got {hnsw_ef}")
    if oversampling is not None and (not math.isfinite(oversampling) or oversampling < 1.0):
        raise Refused(f"--oversampling must be a finite number of at least 1.0, got {oversampling}")


def load_queries(path: str) -> Tuple[date, List[dict]]:
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except OSError as exc:
        raise Refused(f"--queries {path} cannot be read: {exc}") from exc
    except ValueError as exc:
        raise Refused(f"--queries {path} is not valid JSON: {exc}") from exc
    if not isinstance(doc, dict):
        raise Refused(f"--queries {path} must hold a JSON object, got {type(doc).__name__}")
    today = doc.get("today")
    try:
        parsed = date.fromisoformat(today) if isinstance(today, str) else None
    except ValueError:
        parsed = None
    if parsed is None:
        raise Refused(f"--queries {path} needs \"today\" as an ISO date string, got {today!r}")
    queries = doc.get("queries")
    if not isinstance(queries, list) or not queries:
        raise Refused(f"--queries {path} needs a non-empty \"queries\" list")
    bad = [i for i, q in enumerate(queries, 1)
           if not isinstance(q, dict) or not isinstance(q.get("query"), str) or not q["query"].strip()]
    if bad:
        raise Refused(f"--queries {path}: entries {bad[:5]} lack a non-empty \"query\" string")
    return parsed, queries


def _memory_line() -> str:
    import psutil
    info = psutil.Process().memory_info()
    peak = getattr(info, "peak_wset", None) or info.rss
    private = getattr(info, "private", None)
    line = f"memory: rss_mb={info.rss / 2 ** 20:.0f} peak_rss_mb={peak / 2 ** 20:.0f}"
    return line + (f" private_mb={private / 2 ** 20:.0f}" if private else "")


def main(argv=None, now_fn: Optional[Callable[[], datetime]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Shadow-compare RAG dense retrieval: Qdrant vs exact FAISS (SYS-302, ADR-040 P2-a). Read-only.",
        epilog="Exit 0 when RECALL and PARITY both pass, 1 when either fails, 2 when a pre-flight guard refuses, "
               "3 when a crawl window opens mid-run.")
    ap.add_argument("--hnsw-ef", type=int, default=None, help="Qdrant search-time hnsw_ef (default: collection's)")
    ap.add_argument("--oversampling", type=float, default=None, help="Qdrant rescoring oversampling")
    ap.add_argument("--queries", default=QUERIES_PATH, help="frozen query set (default: queries_v1.json)")
    args = ap.parse_args(argv)
    now_fn = now_fn or (lambda: datetime.now(WIB))
    try:
        check_search_args(args.hnsw_ef, args.oversampling)
        today, queries = load_queries(args.queries)
        params = _search_params(args.hnsw_ef, args.oversampling)
        sql, qdrant, start = _preflight(now_fn, params)
    except Refused as exc:
        print(f"refusing: {exc}")
        return 2
    print(_describe_params(params))
    print(start.line("start"))
    turns, note = build_turns(queries, load_replay_questions())
    check = window_check(now_fn)
    arms = None
    try:
        arms = build_arms(sql, qdrant, check)
        recall = run_recall(queries, today, arms.exact, arms.approx, arms.encode, arms.describe, check)
        print(note)
        parity = run_parity(turns, today, arms.exact_qp, arms.approx_qp, check)
    except WindowOpened as exc:
        print(f"stopped: the {exc.window} opened; FAISS handles released, re-run after it")
        return 3
    except Refused as exc:
        print(f"refusing: {exc}")
        return 2
    except ChunkSearchUnavailable as exc:
        print(f"failed: {exc}")
        return 1
    finally:
        if arms is not None:
            arms.close()
        gc.collect()
    try:
        print(_corpus_counts(sql, qdrant).line("end"))
    except (Refused, ChunkSearchUnavailable) as exc:
        print(f"corpus end: unavailable ({exc})")
    print(_memory_line())
    return 0 if recall.passed and parity.passed else 1


if __name__ == "__main__":
    sys.exit(main())
