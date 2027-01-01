"""SYS-293 (#606, ADR-040 P1-c): the single reconciler that writes to Qdrant from chunk_index_queue.

Only this module calls `ChunkSearchRepository.upsert`/`set_payload`/`delete`
(guarded by tests/unit/test_vector_writer_guard.py). Never modifies `chunks.chunk_status`.
"""
import logging
import math
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from sqlalchemy import text

from newscrawler.core.constants import EMBEDDING_MODEL_HF, SITEMAP_MAX_FETCH_FAILURES
from newscrawler.core.utils.hf_cache import cached_revision, resolve_model
from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkPoint,
    ChunkSearchRepository,
    HEALTH_OK,
    ChunkSearchUnavailable,
    EncoderMismatchError,
    EncoderRecord,
)
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import (
    QUEUE_MISSING,
    queue_table_missing,
)
from newscrawler.infrastructure.repositories.chunk_search.qdrant_chunk_search_repository import (
    DIMENSION,
    QdrantChunkSearchRepository,
)

logger = logging.getLogger(__name__)

QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
DEFAULT_BATCH_SIZE = 256


@dataclass(frozen=True)
class ReconcileResult:
    upserted: int = 0
    payload_updated: int = 0
    deleted: int = 0
    drained: int = 0
    remaining: int = 0
    oldest_enqueued_at: Optional[datetime] = None
    error: Optional[str] = None
    batches: int = 0
    budget_exhausted: bool = False


@dataclass(frozen=True)
class BackfillRow:
    chunk_id: int
    sitemap_id: int
    posted_at: Optional[int]
    topic: Optional[str]
    source: str
    vector: Optional[Sequence[float]] = None
    text: Optional[str] = None


@dataclass(frozen=True)
class BackfillWrite:
    upserted: int
    reembedded: int
    embed_seconds: float


def is_terminal_chunk(articles_id, crawl_status, fetch_failures) -> bool:
    return articles_id is None and (
        crawl_status == "rejected_filter" or (fetch_failures or 0) >= SITEMAP_MAX_FETCH_FAILURES
    )


def build_encoder_record(model_name: str = EMBEDDING_MODEL_HF) -> EncoderRecord:
    return EncoderRecord(
        model=model_name,
        revision=cached_revision(model_name) or "unknown",
        runtime="pytorch",
        precision="fp32",
    )


def build_qdrant_repository(
    url: str = QDRANT_URL,
    encoder: Optional[EncoderRecord] = None,
    collections: Optional[Dict[int, str]] = None,
) -> QdrantChunkSearchRepository:
    """`collections` maps level -> collection name (SYS-305's restore drill); None keeps the live pair."""
    from qdrant_client import QdrantClient

    client = QdrantClient(url=url, timeout=30, check_compatibility=False)
    named = {} if collections is None else {"collections": collections}
    return QdrantChunkSearchRepository(client, encoder or build_encoder_record(), **named)


class _LazyEmbedder:
    """Delays loading MiniLM until an upsert actually needs an embedding vector."""

    def __init__(self, model_name: str = EMBEDDING_MODEL_HF):
        self._model_name = model_name
        self._fn: Optional[Callable[[List[str]], List[List[float]]]] = None
        # The reconciler and the newsletter share one instance (DBT-02): two threads' first calls must
        # not both see `_fn is None` and both load ~1 GB of MiniLM.
        self._load_lock = threading.Lock()

    def __call__(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        fn = self._fn
        if fn is None:
            with self._load_lock:
                fn = self._fn
                if fn is None:
                    from langchain_community.embeddings import HuggingFaceEmbeddings

                    emb = HuggingFaceEmbeddings(
                        model_name=resolve_model(self._model_name),
                        encode_kwargs={"batch_size": 64, "normalize_embeddings": True},
                    )
                    fn = self._fn = emb.embed_documents
        return fn(texts)


def build_lazy_embedder(model_name: str = EMBEDDING_MODEL_HF) -> Callable[[List[str]], List[List[float]]]:
    """SYS-304: the one MiniLM of a process; it loads on the first non-empty call."""
    return _LazyEmbedder(model_name)


class IndexReconciler:
    def __init__(
        self,
        sql_alchemy_client,
        chunk_search: ChunkSearchRepository,
        embed_documents: Callable[[List[str]], List[List[float]]],
        batch_size: int = DEFAULT_BATCH_SIZE,
    ):
        self.sql_alchemy_client = sql_alchemy_client
        self.chunk_search = chunk_search
        self.embed_documents = embed_documents
        self.batch_size = max(1, int(batch_size))
        self._collections_ensured = False

    @staticmethod
    def _is_terminal(row) -> bool:
        return is_terminal_chunk(row.articles_id, row.crawl_status, row.fetch_failures)

    def ensure_collections(self) -> None:
        if not self._collections_ensured:
            self.chunk_search.ensure_collections()
            self._collections_ensured = True

    def qdrant_health(self) -> str:
        return self.chunk_search.health()

    def backfill(self, level: int, rows: Sequence[BackfillRow]) -> BackfillWrite:
        self.ensure_collections()
        unmapped = [r for r in rows if r.vector is None]
        embed_seconds = 0.0
        vecs: List[Sequence[float]] = []
        if unmapped:
            start = time.perf_counter()
            vecs = self.embed_documents([r.text or "" for r in unmapped])
            embed_seconds = time.perf_counter() - start
            if len(vecs) != len(unmapped):
                raise RuntimeError(f"embedder returned {len(vecs)} vectors for {len(unmapped)} texts")
        embedded = dict(zip((r.chunk_id for r in unmapped), vecs))
        points = [
            ChunkPoint(
                chunk_id=int(r.chunk_id),
                sitemap_id=int(r.sitemap_id),
                posted_at=r.posted_at,
                topic=r.topic,
                source=r.source,
                vector=r.vector if r.vector is not None else embedded[r.chunk_id],
            )
            for r in rows
        ]
        if points:
            self.chunk_search.upsert(level, points)
        return BackfillWrite(upserted=len(points), reembedded=len(unmapped), embed_seconds=embed_seconds)

    def collection_count(self, level: int) -> int:
        return self.chunk_search.count(level)

    def collection_point_ids(self, level: int, check: Callable[[], None] = lambda: None) -> Set[int]:
        ids: Set[int] = set()
        page = None
        while True:
            check()
            res = self.chunk_search.scroll(level, page=page, limit=1000)
            ids.update(int(p.chunk_id) for p in res.points)
            if res.next_page is None:
                return ids
            page = res.next_page

    def measure_embed_throughput(self, texts: Sequence[str], warmup: int = 16,
                                 check: Callable[[], None] = lambda: None) -> Tuple[int, float]:
        sample = list(texts)
        if len(sample) > warmup:
            check()
            self.embed_documents(sample[:warmup])
            sample = sample[warmup:]
        check()
        start = time.perf_counter()
        vecs = self.embed_documents(sample)
        seconds = time.perf_counter() - start
        if len(vecs) != len(sample) or any(len(v) != DIMENSION for v in vecs):
            raise RuntimeError(f"embedder returned {len(vecs)} vectors (want {len(sample)} of {DIMENSION}-d)")
        return len(sample), seconds

    def queue_stats(self) -> Tuple[int, Optional[datetime]]:
        with self.sql_alchemy_client.get_session() as session:
            row = session.execute(
                text("SELECT COUNT(*), MIN(enqueued_at) FROM chunk_index_queue")
            ).fetchone()
        if not row:
            return 0, None
        return int(row[0] or 0), row[1]

    def _fetch_queue_batch(self, chunk_ids: Optional[Sequence[int]], limit: int) -> list:
        with self.sql_alchemy_client.get_session() as session:
            if chunk_ids is not None:
                ids = [int(c) for c in chunk_ids]
                if not ids:
                    return []
                return session.execute(
                    text(
                        "SELECT chunk_id, chunk_level, enqueued_at "
                        "FROM chunk_index_queue "
                        "WHERE chunk_id = ANY(:ids) "
                        "ORDER BY enqueued_at ASC, chunk_id ASC "
                        "LIMIT :limit"
                    ),
                    {"ids": ids, "limit": limit},
                ).fetchall()
            return session.execute(
                text(
                    "SELECT chunk_id, chunk_level, enqueued_at "
                    "FROM chunk_index_queue "
                    "ORDER BY enqueued_at ASC, chunk_id ASC "
                    "LIMIT :limit"
                ),
                {"limit": limit},
            ).fetchall()

    def _load_chunk_state(self, ids: Sequence[int]) -> Dict[int, object]:
        if not ids:
            return {}
        with self.sql_alchemy_client.get_session() as session:
            rows = session.execute(
                text(
                    "SELECT c.chunk_id, c.sitemap_id, c.chunk_level, c.text_content, "
                    "s.posted_at, s.sources, s.crawl_status, s.fetch_failures, "
                    "a.articles_id, a.topic "
                    "FROM chunks c "
                    "JOIN sitemaps s ON s.sitemap_id = c.sitemap_id "
                    "LEFT JOIN articles a ON a.sitemap_id = c.sitemap_id "
                    "WHERE c.chunk_id = ANY(:ids)"
                ),
                {"ids": [int(c) for c in ids]},
            ).fetchall()
        return {int(r.chunk_id): r for r in rows}

    def _delete_queue_rows(self, pairs: Sequence[Tuple[int, datetime]]) -> None:
        if not pairs:
            return
        params = [{"chunk_id": int(cid), "enqueued_at": ts} for cid, ts in pairs]
        with self.sql_alchemy_client.get_session() as session:
            session.execute(
                text("DELETE FROM chunk_index_queue WHERE chunk_id = :chunk_id AND enqueued_at = :enqueued_at"),
                params,
            )
            session.commit()

    def reconcile(
        self,
        chunk_ids: Optional[Sequence[int]] = None,
        batch_size: Optional[int] = None,
        max_seconds: Optional[float] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> ReconcileResult:
        if max_seconds is not None and not math.isfinite(max_seconds):
            raise ValueError(f"max_seconds must be finite, got {max_seconds}")
        with self.sql_alchemy_client.get_session() as session:
            if queue_table_missing(session):
                return ReconcileResult(error=QUEUE_MISSING)
        deadline = (clock() + max_seconds) if max_seconds is not None else None
        batches = 0
        budget_exhausted = False
        limit = max(1, int(batch_size or self.batch_size))
        total_upserted = 0
        total_payload = 0
        total_deleted = 0
        total_drained = 0
        error: Optional[str] = None
        ensured = False
        pending_ids = list(dict.fromkeys(int(c) for c in chunk_ids)) if chunk_ids is not None else None

        while True:
            if deadline is not None and clock() >= deadline:
                budget_exhausted = True
                break
            if pending_ids is not None:
                if not pending_ids:
                    break
                slice_ids = pending_ids[:limit]
                pending_ids = pending_ids[limit:]
                queued = self._fetch_queue_batch(slice_ids, limit)
            else:
                queued = self._fetch_queue_batch(None, limit)
            if not queued:
                break

            try:
                if not ensured and hasattr(self.chunk_search, "ensure_collections"):
                    self.chunk_search.ensure_collections()
                    ensured = True

                q_ids = [int(q.chunk_id) for q in queued]
                states = self._load_chunk_state(q_ids)

                live_by_level: Dict[int, List[Tuple[object, object]]] = {}
                delete_by_level: Dict[int, List[Tuple[int, datetime]]] = {}
                for q in queued:
                    cid = int(q.chunk_id)
                    row = states.get(cid)
                    if row is None or self._is_terminal(row):
                        delete_by_level.setdefault(int(q.chunk_level), []).append((cid, q.enqueued_at))
                    else:
                        live_by_level.setdefault(int(row.chunk_level), []).append((q, row))

                ack_pairs: List[Tuple[int, datetime]] = []

                for level, items in sorted(live_by_level.items()):
                    item_ids = [int(r.chunk_id) for _, r in items]
                    existing = self.chunk_search.vectors(level, item_ids)
                    to_upsert = [(q, r) for q, r in items if int(r.chunk_id) not in existing]
                    to_payload = [(q, r) for q, r in items if int(r.chunk_id) in existing]

                    if to_upsert:
                        vecs = self.embed_documents([r.text_content for _, r in to_upsert])
                        pts = [
                            ChunkPoint(
                                chunk_id=int(r.chunk_id),
                                sitemap_id=int(r.sitemap_id),
                                posted_at=r.posted_at,
                                topic=r.topic,
                                source=r.sources,
                                vector=vec,
                            )
                            for (_, r), vec in zip(to_upsert, vecs)
                        ]
                        self.chunk_search.upsert(level, pts)
                        total_upserted += len(pts)
                        ack_pairs.extend((int(q.chunk_id), q.enqueued_at) for q, _ in to_upsert)

                    if to_payload:
                        pts = [
                            ChunkPoint(
                                chunk_id=int(r.chunk_id),
                                sitemap_id=int(r.sitemap_id),
                                posted_at=r.posted_at,
                                topic=r.topic,
                                source=r.sources,
                                vector=None,
                            )
                            for _, r in to_payload
                        ]
                        self.chunk_search.set_payload(level, pts)
                        total_payload += len(pts)
                        ack_pairs.extend((int(q.chunk_id), q.enqueued_at) for q, _ in to_payload)

                for level, del_items in sorted(delete_by_level.items()):
                    self.chunk_search.delete(level, [cid for cid, _ in del_items])
                    total_deleted += len(del_items)
                    ack_pairs.extend(del_items)

            except (ChunkSearchUnavailable, EncoderMismatchError) as exc:
                error = f"{type(exc).__name__}: {exc}"
                logger.error("Qdrant reconcile failed (queue rows kept): %s", error)
                break

            if not ack_pairs:
                break
            self._delete_queue_rows(ack_pairs)
            total_drained += len(ack_pairs)
            batches += 1

        remaining, oldest = self.queue_stats()
        budget_exhausted = budget_exhausted and remaining > 0
        return ReconcileResult(
            upserted=total_upserted,
            payload_updated=total_payload,
            deleted=total_deleted,
            drained=total_drained,
            remaining=remaining,
            oldest_enqueued_at=oldest,
            error=error,
            batches=batches,
            budget_exhausted=budget_exhausted,
        )


def build_reconciler(
    sql_alchemy_client=None,
    embed_documents: Optional[Callable[[List[str]], List[List[float]]]] = None,
    url: str = QDRANT_URL,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> IndexReconciler:
    if sql_alchemy_client is None:
        from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

        sql_alchemy_client = SQLAlchemyClient()
    return IndexReconciler(
        sql_alchemy_client=sql_alchemy_client,
        chunk_search=build_qdrant_repository(url=url),
        embed_documents=embed_documents or _LazyEmbedder(),
        batch_size=batch_size,
    )
