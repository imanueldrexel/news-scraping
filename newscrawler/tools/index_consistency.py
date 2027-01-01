"""OPS-77 (ADR-040): read-only Postgres-against-Qdrant consistency check, streamed so memory stays flat.

Each level is a merge-join of two ascending chunk_id streams: live chunks from a keyset scan
(no chunk text) and Qdrant points from `scroll`. A difference whose chunk is still queued is
counted as `queued_diffs`, not as drift: the next reconcile repairs it (the ADR's "or is queued").
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import chain
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

from sqlalchemy import text

from newscrawler.domain.repositories.chunk_search_repository import ChunkSearchRepository
from newscrawler.tools.index_reconciler import is_terminal_chunk

PAYLOAD_FIELDS = ("sitemap_id", "posted_at", "topic", "source")
LEVELS = (1, 2)
SAMPLE_LIMIT = 20
QUEUE_LOOKUP_BATCH = 1000

LIVE_PAGE_SQL = text(
    "SELECT c.chunk_id, c.sitemap_id, s.posted_at, s.sources, s.crawl_status, s.fetch_failures, "
    "a.articles_id, a.topic "
    "FROM chunks c "
    "JOIN sitemaps s ON s.sitemap_id = c.sitemap_id "
    "LEFT JOIN articles a ON a.sitemap_id = c.sitemap_id "
    "WHERE c.chunk_level = :level AND c.chunk_id > :last_id "
    "ORDER BY c.chunk_id LIMIT :limit"
)


@dataclass(frozen=True)
class LiveChunk:
    chunk_id: int
    sitemap_id: int
    posted_at: Optional[int]
    topic: Optional[str]
    source: str


@dataclass
class LevelDiff:
    level: int
    live_chunks: int
    qdrant_count: int
    missing: int
    extra: int
    payload_mismatch: Dict[str, int]
    queued_diffs: int
    samples: Dict[str, list] = field(default_factory=dict)

    @property
    def drift(self) -> int:
        return self.missing + self.extra + sum(self.payload_mismatch.values())


def age_hours(oldest: Optional[datetime], now: Optional[datetime] = None) -> float:
    if oldest is None:
        return 0.0
    if oldest.tzinfo is None:
        oldest = oldest.replace(tzinfo=timezone.utc)
    return max(0.0, ((now or datetime.now(timezone.utc)) - oldest).total_seconds() / 3600)


def live_chunk_pages(sql_client, level: int, page_size: int = 5000) -> Iterator[List[LiveChunk]]:
    """Live chunks of `level` in chunk_id order, one keyset page at a time; terminal chunks dropped."""
    last_id = -1
    while True:
        with sql_client.get_session() as session:
            rows = session.execute(LIVE_PAGE_SQL, {"level": level, "last_id": last_id, "limit": page_size}).fetchall()
        if not rows:
            return
        last_id = int(rows[-1].chunk_id)
        yield [
            LiveChunk(int(r.chunk_id), int(r.sitemap_id), r.posted_at, r.topic, r.sources)
            for r in rows
            if not is_terminal_chunk(r.articles_id, r.crawl_status, r.fetch_failures)
        ]
        if len(rows) < page_size:
            return


def point_pages(chunk_search: ChunkSearchRepository, level: int, limit: int = 2000) -> Iterator[list]:
    page = None
    while True:
        res = chunk_search.scroll(level, page=page, limit=limit)
        yield res.points
        if res.next_page is None:
            return
        page = res.next_page


def compare_level(
    level: int,
    pg_pages: Iterable[Sequence],
    qdrant_pages: Iterable[Sequence],
    qdrant_count: int,
    is_queued: Callable[[List[int]], Set[int]],
    on_unqueued: Optional[Callable[[str, int], None]] = None,
) -> LevelDiff:
    """Merge-join two ascending chunk_id streams; memory holds one page of each plus pending diffs.
    `on_unqueued(kind, chunk_id)` (OPS-83) is called for every counted difference, not only the samples."""
    diff = LevelDiff(level=level, live_chunks=0, qdrant_count=qdrant_count, missing=0, extra=0,
                     payload_mismatch={f: 0 for f in PAYLOAD_FIELDS}, queued_diffs=0,
                     samples={"missing": [], "extra": [], "payload_mismatch": []})
    pending: List[Tuple[str, int, Tuple[str, ...]]] = []

    def settle():
        queued = is_queued([cid for _, cid, _ in pending]) if pending else set()
        for kind, cid, fields in pending:
            if cid in queued:
                diff.queued_diffs += 1
                continue
            if kind == "missing":
                diff.missing += 1
            elif kind == "extra":
                diff.extra += 1
            else:
                for f in fields:
                    diff.payload_mismatch[f] += 1
            if len(diff.samples[kind]) < SAMPLE_LIMIT:
                diff.samples[kind].append(cid)
            if on_unqueued is not None:
                on_unqueued(kind, cid)
        pending.clear()

    pg = chain.from_iterable(pg_pages)
    qd = chain.from_iterable(qdrant_pages)
    p, q = next(pg, None), next(qd, None)
    while p is not None or q is not None:
        if q is None or (p is not None and p.chunk_id < q.chunk_id):
            diff.live_chunks += 1
            pending.append(("missing", p.chunk_id, ()))
            p = next(pg, None)
        elif p is None or q.chunk_id < p.chunk_id:
            pending.append(("extra", q.chunk_id, ()))
            q = next(qd, None)
        else:
            diff.live_chunks += 1
            fields = tuple(f for f in PAYLOAD_FIELDS if getattr(p, f) != getattr(q, f))
            if fields:
                pending.append(("payload_mismatch", p.chunk_id, fields))
            p, q = next(pg, None), next(qd, None)
        if len(pending) >= QUEUE_LOOKUP_BATCH:
            settle()
    settle()
    return diff


def queue_stats(session) -> Tuple[int, Optional[datetime]]:
    row = session.execute(text("SELECT COUNT(*), MIN(enqueued_at) FROM chunk_index_queue")).fetchone()
    if not row:
        return 0, None
    return int(row[0] or 0), row[1]


def queued_lookup(sql_client) -> Callable[[List[int]], Set[int]]:
    def is_queued(ids: List[int]) -> Set[int]:
        with sql_client.get_session() as session:
            rows = session.execute(
                text("SELECT chunk_id FROM chunk_index_queue WHERE chunk_id = ANY(:ids)"),
                {"ids": [int(i) for i in ids]},
            ).fetchall()
        return {int(r[0]) for r in rows}

    return is_queued


def gather_qdrant_counts(sql_client, chunk_search: ChunkSearchRepository,
                         levels: Sequence[int] = LEVELS) -> Tuple[List[LevelDiff], int, Optional[datetime]]:
    """Per-level diffs, then the queue's size and oldest enqueued_at."""
    is_queued = queued_lookup(sql_client)
    diffs = [
        compare_level(level, live_chunk_pages(sql_client, level), point_pages(chunk_search, level),
                      chunk_search.count(level), is_queued)
        for level in levels
    ]
    with sql_client.get_session() as session:
        queued, oldest = queue_stats(session)
    return diffs, queued, oldest


def collect_unqueued_mismatches(sql_client, chunk_search: ChunkSearchRepository,
                                levels: Sequence[int] = LEVELS) -> Dict[int, Dict[str, List[int]]]:
    """OPS-83: every counted (not queued) difference per level, by kind, as chunk_ids; read-only, uncapped."""
    is_queued = queued_lookup(sql_client)
    found: Dict[int, Dict[str, List[int]]] = {}
    for level in levels:
        kinds: Dict[str, List[int]] = {"missing": [], "extra": [], "payload_mismatch": []}
        compare_level(level, live_chunk_pages(sql_client, level), point_pages(chunk_search, level),
                      chunk_search.count(level), is_queued, on_unqueued=lambda kind, cid, k=kinds: k[kind].append(cid))
        found[level] = kinds
    return found
