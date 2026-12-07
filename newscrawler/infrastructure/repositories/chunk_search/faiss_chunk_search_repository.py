"""ADR-040 Phase 1: a read-only ChunkSearchRepository over the loaded NEWS_L1/NEWS_L2
FAISS stores, for the Phase 2 shadow comparison against Qdrant. It is retired
with the files.

FAISS keys are LangChain UUIDs (the chunk rows' `embedding_id`) and the docstore
holds no chunk_id or topic, so `keys` supplies them from the chunk rows:
  keys.by_embedding(level, embedding_ids) -> {embedding_id: (chunk_id, topic)}
  keys.by_chunk(level, chunk_ids)         -> {chunk_id: embedding_id}
A vector with no chunk row is left out of search and scroll, as the readers drop
a hit without a row; `count` is the vectors stored.

Filters follow the Qdrant adapter: every condition must hold, the posted_at
range is inclusive, a missing posted_at or topic fails its condition. The
search is exact: it widens the candidate list until k hits pass the filters or
the index is exhausted.
"""
from typing import Dict, List, Optional, Sequence

import numpy as np

from newscrawler.domain.repositories.chunk_search_repository import (
    HEALTH_OK, HEALTH_UNAVAILABLE, ChunkHit, ChunkPoint, ChunkSearchRepository, ScrollPage, SearchFilters,
)

READ_ONLY = "the FAISS adapter is read-only (ADR-040): only the reconciler writes, to Qdrant"


class FaissChunkSearchRepository(ChunkSearchRepository):
    def __init__(self, stores: Dict[int, object], keys):
        """`stores` maps level -> a loaded LangChain FAISS store; `keys` as in the module docstring."""
        self.stores = stores
        self.keys = keys
        self._positions: Dict[int, tuple] = {}
        self._leads: Optional[tuple] = None

    def search(self, level: int, vector: Sequence[float], k: int,
               filters: Optional[SearchFilters] = None) -> List[ChunkHit]:
        vs = self.stores[level]
        total = vs.index.ntotal
        if k <= 0 or total == 0:
            return []
        query = np.asarray([vector], dtype="float32")
        fetch = k
        while True:
            fetch = min(fetch, total)
            distances, positions = vs.index.search(query, fetch)
            pairs = [(int(p), float(d)) for p, d in zip(positions[0], distances[0]) if p >= 0]
            eids = [vs.index_to_docstore_id[p] for p, _ in pairs]
            rows = self.keys.by_embedding(level, eids)
            hits = []
            for (_, d), eid in zip(pairs, eids):
                row = rows.get(eid)
                if row is None:
                    continue
                meta = vs.docstore.search(eid).metadata
                posted_at = _yyyymmdd(meta.get("posted_at"))
                if not _passes(filters, posted_at, meta.get("source"), row[1]):
                    continue
                # Squared L2 of unit vectors: d = 2 - 2cos (SYS-110).
                hits.append(ChunkHit(int(row[0]), int(meta["sitemap_id"]), posted_at, 1.0 - d / 2.0))
                if len(hits) == k:
                    return hits
            if fetch >= total:
                return hits
            fetch *= 4

    def vectors(self, level: int, chunk_ids: Sequence[int]) -> Dict[int, List[float]]:
        vs = self.stores[level]
        positions = self._position_map(level)
        out = {}
        for chunk_id, eid in self.keys.by_chunk(level, list(chunk_ids)).items():
            pos = positions.get(eid)
            if pos is not None:
                out[int(chunk_id)] = vs.index.reconstruct(int(pos)).tolist()
        return out

    def lead_vectors(self, sitemap_ids: Sequence[int]) -> Dict[int, List[float]]:
        vs = self.stores[1]
        if self._leads is None or self._leads[0] is not vs:
            by_eid = self._position_map(1)
            leads = {}
            for eid, doc in vs.docstore._dict.items():
                sid = doc.metadata.get("sitemap_id")
                if sid is not None and eid in by_eid:
                    leads[int(sid)] = by_eid[eid]
            self._leads = (vs, leads)
        leads = self._leads[1]
        return {int(s): vs.index.reconstruct(int(leads[int(s)])).tolist() for s in sitemap_ids if int(s) in leads}

    def scroll(self, level: int, page: Optional[int] = None, limit: int = 1000) -> ScrollPage:
        vs = self.stores[level]
        start = page or 0
        end = min(start + limit, vs.index.ntotal)
        eids = [vs.index_to_docstore_id[p] for p in range(start, end)]
        rows = self.keys.by_embedding(level, eids)
        points = []
        for eid in eids:
            row = rows.get(eid)
            if row is None:
                continue
            meta = vs.docstore.search(eid).metadata
            points.append(ChunkPoint(chunk_id=int(row[0]), sitemap_id=int(meta["sitemap_id"]),
                                     posted_at=_yyyymmdd(meta.get("posted_at")), topic=row[1],
                                     source=meta.get("source")))
        return ScrollPage(points, end if end < vs.index.ntotal else None)

    def count(self, level: int) -> int:
        return int(self.stores[level].index.ntotal)

    def health(self) -> str:
        try:
            for level in (1, 2):
                self.stores[level].index.ntotal
        except (KeyError, AttributeError):
            return HEALTH_UNAVAILABLE
        return HEALTH_OK

    def upsert(self, level: int, points: Sequence[ChunkPoint]) -> None:
        raise NotImplementedError(READ_ONLY)

    def delete(self, level: int, chunk_ids: Sequence[int]) -> None:
        raise NotImplementedError(READ_ONLY)

    def set_payload(self, level: int, points: Sequence[ChunkPoint]) -> None:
        raise NotImplementedError(READ_ONLY)

    def _position_map(self, level: int) -> Dict[str, int]:
        """embedding_id -> position in the level's store, built once per loaded store."""
        vs = self.stores[level]
        cached = self._positions.get(level)
        if cached is None or cached[0] is not vs:
            cached = (vs, {eid: pos for pos, eid in vs.index_to_docstore_id.items()})
            self._positions[level] = cached
        return cached[1]


def _yyyymmdd(value) -> Optional[int]:
    """FAISS metadata keeps posted_at as text ('' when unknown)."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _passes(filters: Optional[SearchFilters], posted_at: Optional[int], source, topic) -> bool:
    if filters is None:
        return True
    if filters.posted_from is not None or filters.posted_to is not None:
        if posted_at is None:
            return False
        if filters.posted_from is not None and posted_at < filters.posted_from:
            return False
        if filters.posted_to is not None and posted_at > filters.posted_to:
            return False
    if filters.sources and source not in filters.sources:
        return False
    if filters.topics and topic not in filters.topics:
        return False
    return True
