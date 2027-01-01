import logging
import threading
import time
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence

import numpy as np
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from newscrawler.core import safe_log
from newscrawler.domain.repositories.chunk_search_repository import (
    HEALTH_ENCODER_MISMATCH,
    HEALTH_OK,
    HEALTH_UNAVAILABLE,
    ChunkSearchRepository,
    ChunkSearchUnavailable,
    SearchFilters,
)

logger = logging.getLogger(__name__)

HIT_ROWS_SQL = text(
    "SELECT c.chunk_id, c.text_content, c.sitemap_id, s.headline, s.sources, s.posted_at, s.category "
    "FROM chunks c JOIN sitemaps s USING (sitemap_id) WHERE c.chunk_id = ANY(:ids)"
)

STATUS_OK, STATUS_UNAVAILABLE = "ok", "unavailable"
SEARCH_FAILED = "search_failed"
HEALTH_REASONS = {HEALTH_UNAVAILABLE: "health_unavailable", HEALTH_ENCODER_MISMATCH: "encoder_mismatch"}
TITLE_BATCH = 5     # SYS-307: headlines per early encode call, so a finished keyword search stops it soon


class DenseRequest:
    """One request's dense state (SYS-303): whether the store answered, the time spent encoding the
    query and in Qdrant reads and health probes, and the query and headline vectors (SYS-307), which
    live no longer than the request."""

    def __init__(self):
        self.gate: Optional[str] = None         # why every Qdrant read is skipped, or None
        self.status = STATUS_OK
        self.reason: Optional[str] = None
        self.seconds = 0.0
        self.dense_calls = 0
        self.vectors: Dict[str, np.ndarray] = {}
        self.titles: Dict[str, np.ndarray] = {}

    @property
    def dense_ms(self) -> int:
        return int(self.seconds * 1000)

    def shut(self, gate: str) -> None:
        self.gate, self.status, self.reason = gate, STATUS_UNAVAILABLE, gate

    def fail(self) -> None:
        self.status, self.reason = STATUS_UNAVAILABLE, self.reason or SEARCH_FAILED


class PortDenseClient:
    pushes_filters = True

    def __init__(self, repo: ChunkSearchRepository, embed_query: Callable[[str], Sequence[float]],
                 embed_documents: Callable[[List[str]], List[Sequence[float]]], db_client,
                 query_cache: Optional[Dict[str, np.ndarray]] = None, health_ttl_s: Optional[float] = None):
        self.repo = repo
        self.embed_query = embed_query
        self.embed_documents = embed_documents
        self.client = db_client
        self.query_cache = query_cache
        self.health_ttl_s = health_ttl_s        # None: repo.health() is never asked
        self._health: Optional[str] = None
        self._health_at = 0.0
        self._health_lock = threading.Lock()
        self._local = threading.local()

    @contextmanager
    def request_scope(self) -> Iterator[DenseRequest]:
        """One request on this thread: the health gate is decided once, each query is encoded once."""
        outer = self._request()
        if outer is not None:
            yield outer
            return
        request = DenseRequest()
        self._local.request = request
        try:
            gate = self._gate()     # with the request in place, so a health probe is timed
            if gate:
                request.shut(gate)
            yield request
        finally:
            self._local.request = None

    def query_vector(self, query_text: str) -> np.ndarray:
        cache = self.query_cache
        if cache is None:
            request = self._request()
            cache = request.vectors if request is not None else None
        if cache is not None and query_text in cache:
            return cache[query_text]
        with self._timed():
            vector = np.asarray(self.embed_query(query_text), dtype="float32")
        if cache is not None:
            cache[query_text] = vector
        return vector

    def search_l2(self, query_text: str, k: int = 10,
                  filters: Optional[SearchFilters] = None) -> List[Dict[str, Any]]:
        if self._closed():
            return []
        try:
            vector = self.query_vector(query_text)
            with self._timed():
                hits = self.repo.search(2, vector, k, filters)
            rows = self._rows([h.chunk_id for h in hits]) if hits else {}
        except (ChunkSearchUnavailable, SQLAlchemyError) as e:
            if isinstance(e, ChunkSearchUnavailable):
                self._failed()
            logger.warning(f"Dense search failed: {safe_log.describe(e)}")
            return []
        out = []
        for hit in hits:
            row = rows.get(int(hit.chunk_id))
            if row is None:
                continue
            out.append({
                "text_content": row.text_content,
                "semantic_score": max(0.0, float(hit.score)),
                "sitemap_id": row.sitemap_id,
                "source": row.sources if row.sources is not None else "",
                "posted_at": str(row.posted_at) if row.posted_at is not None else "",
                "title": row.headline if row.headline is not None else "",
                "category": row.category if row.category is not None else "",
                "chunk_level": 2,
                "chunk_id": int(hit.chunk_id),      # SYS-307: scored against its stored fts_vector
            })
        return out

    def similarity(self, query_text: str, texts: List[str],
                   embedding_ids: Optional[List[Optional[str]]] = None,
                   chunk_ids: Optional[List[Optional[int]]] = None) -> List[float]:
        if not texts:
            return []
        query = self.query_vector(query_text)
        ids = list(chunk_ids or [])[:len(texts)]
        stored = self._stored(self._chunk_vectors, ids)
        vectors: List[Optional[np.ndarray]] = [None] * len(texts)
        for i, chunk_id in enumerate(ids):
            if chunk_id is not None and int(chunk_id) in stored:
                vectors[i] = np.asarray(stored[int(chunk_id)], dtype="float32")
        self._embed_missing(vectors, texts)
        return [max(0.0, float(np.dot(v, query))) for v in vectors]

    def opening_similarity(self, queries: Sequence[str], titles: List[Optional[str]],
                           l1_texts: List[Optional[str]],
                           l1_embedding_ids: Optional[List[Optional[str]]] = None,
                           sitemap_ids: Optional[List[Optional[int]]] = None) -> List[float]:
        if not titles or not queries:
            return [0.0] * len(titles)
        qvecs = [self.query_vector(q) for q in queries]
        n = len(titles)
        ids = list(sitemap_ids or [])[:n]
        leads = self._stored(self.repo.lead_vectors, ids)    # not part of the dense path's time
        l1_vecs: List[Optional[np.ndarray]] = [None] * n
        title_vecs: List[Optional[np.ndarray]] = [None] * n
        for i, sitemap_id in enumerate(ids):
            if sitemap_id is not None and int(sitemap_id) in leads:
                l1_vecs[i] = np.asarray(leads[int(sitemap_id)], dtype="float32")
        request = self._request()
        known = request.titles if request is not None else {}   # SYS-307: no headline twice a request
        to_embed, slots = [], []                    # slots[j]: every (list, index) to_embed[j] fills
        queued: Dict[str, list] = {}
        for i in range(n):
            title = titles[i]
            if title:
                if title in known:
                    title_vecs[i] = known[title]
                elif title in queued:
                    queued[title].append((title_vecs, i))
                else:
                    queued[title] = [(title_vecs, i)]
                    to_embed.append(title)
                    slots.append(queued[title])
            if l1_vecs[i] is None and i < len(l1_texts) and l1_texts[i]:
                to_embed.append(l1_texts[i])
                slots.append([(l1_vecs, i)])
        if to_embed:
            for targets, v in zip(slots, self.embed_documents(to_embed)):
                vector = np.asarray(v, dtype="float32")
                for target, i in targets:
                    target[i] = vector
        known.update({title: title_vecs[targets[0][1]] for title, targets in queued.items()})
        scores = []
        for i in range(n):
            vecs = [v for v in (l1_vecs[i], title_vecs[i]) if v is not None]
            scores.append(max(0.0, max(float(np.dot(v, q)) for q in qvecs for v in vecs)) if vecs else 0.0)
        return scores

    def encode_titles(self, titles: Sequence[str], stop: Optional[Callable[[], bool]] = None) -> None:
        """SYS-307: encode headlines `opening_similarity` is likely to need, while the caller waits on
        something else; `stop()` is asked between chunks. They are kept for this request only, and not
        timed: `dense_ms` is the query encode and Qdrant (SYS-303)."""
        request = self._request()
        if request is None or request.gate:
            return
        missing = [t for t in dict.fromkeys(titles) if t and t not in request.titles]
        for start in range(0, len(missing), TITLE_BATCH):
            if start and stop is not None and stop():
                return
            batch = missing[start:start + TITLE_BATCH]
            for title, v in zip(batch, self.embed_documents(batch)):
                request.titles[title] = np.asarray(v, dtype="float32")

    def _rows(self, chunk_ids: List[int]) -> Dict[int, Any]:
        with self.client.get_session() as session:
            found = session.execute(HIT_ROWS_SQL, {"ids": [int(c) for c in chunk_ids]}).fetchall()
        return {int(row.chunk_id): row for row in found}

    def _stored(self, read: Callable[[List[int]], Dict[int, List[float]]],
                ids: List[Optional[int]]) -> Dict[int, List[float]]:
        wanted = list(dict.fromkeys(int(i) for i in ids if i is not None))
        if not wanted or self._closed():
            return {}
        try:
            return read(wanted)
        except ChunkSearchUnavailable as e:
            self._failed()
            logger.warning(f"Stored vectors unavailable; embedding instead: {safe_log.describe(e)}")
            return {}

    def _chunk_vectors(self, chunk_ids: List[int]) -> Dict[int, List[float]]:
        with self._timed():
            return self.repo.vectors(2, chunk_ids)

    def _request(self) -> Optional[DenseRequest]:
        return getattr(self._local, "request", None)

    def _closed(self) -> bool:
        request = self._request()
        return bool(request.gate if request is not None else self._gate())

    def _failed(self) -> None:
        request = self._request()
        if request is not None:
            request.fail()

    def _gate(self) -> Optional[str]:
        """Why Qdrant must not be read now, from `health()` asked at most once per `health_ttl_s`."""
        if self.health_ttl_s is None:
            return None
        with self._health_lock:
            if self._health is None or time.monotonic() - self._health_at >= self.health_ttl_s:
                try:
                    with self._timed(call=False):   # dense_calls counts searches and reads, not probes
                        self._health = self.repo.health()
                except Exception as e:  # noqa: BLE001 -- a failed probe is an unavailable store
                    logger.warning(f"Dense health probe failed: {safe_log.describe(e)}")
                    self._health = HEALTH_UNAVAILABLE
                self._health_at = time.monotonic()
                if self._health != HEALTH_OK:
                    logger.warning(f"Dense search is off for {self.health_ttl_s:.0f}s: Qdrant health is {self._health}")
            return HEALTH_REASONS.get(self._health)

    @contextmanager
    def _timed(self, call: bool = True) -> Iterator[None]:
        request = self._request()
        start = time.perf_counter()
        try:
            yield
        finally:
            if request is not None:
                request.seconds += time.perf_counter() - start
                request.dense_calls += int(call)

    def _embed_missing(self, vectors: List[Optional[np.ndarray]], texts: List[str]) -> None:
        missing = [i for i, v in enumerate(vectors) if v is None]
        if missing:
            for i, v in zip(missing, self.embed_documents([texts[i] for i in missing])):
                vectors[i] = np.asarray(v, dtype="float32")
