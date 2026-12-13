import logging
from typing import Any, Callable, Dict, List, Optional, Sequence

import numpy as np
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkSearchRepository,
    ChunkSearchUnavailable,
    SearchFilters,
)

logger = logging.getLogger(__name__)

HIT_ROWS_SQL = text(
    "SELECT c.chunk_id, c.text_content, c.sitemap_id, s.headline, s.sources, s.posted_at, s.category "
    "FROM chunks c JOIN sitemaps s USING (sitemap_id) WHERE c.chunk_id = ANY(:ids)"
)


class PortDenseClient:
    pushes_filters = True

    def __init__(self, repo: ChunkSearchRepository, embed_query: Callable[[str], Sequence[float]],
                 embed_documents: Callable[[List[str]], List[Sequence[float]]], db_client,
                 query_cache: Optional[Dict[str, np.ndarray]] = None):
        self.repo = repo
        self.embed_query = embed_query
        self.embed_documents = embed_documents
        self.client = db_client
        self.query_cache = query_cache

    def query_vector(self, query_text: str) -> np.ndarray:
        if self.query_cache is not None and query_text in self.query_cache:
            return self.query_cache[query_text]
        vector = np.asarray(self.embed_query(query_text), dtype="float32")
        if self.query_cache is not None:
            self.query_cache[query_text] = vector
        return vector

    def search_l2(self, query_text: str, k: int = 10,
                  filters: Optional[SearchFilters] = None) -> List[Dict[str, Any]]:
        try:
            hits = self.repo.search(2, self.query_vector(query_text), k, filters)
            rows = self._rows([h.chunk_id for h in hits]) if hits else {}
        except (ChunkSearchUnavailable, SQLAlchemyError) as e:
            logger.warning(f"Dense search failed: {type(e).__name__}: {e}")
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
            })
        return out

    def similarity(self, query_text: str, texts: List[str],
                   embedding_ids: Optional[List[Optional[str]]] = None,
                   chunk_ids: Optional[List[Optional[int]]] = None) -> List[float]:
        if not texts:
            return []
        query = self.query_vector(query_text)
        ids = list(chunk_ids or [])[:len(texts)]
        stored = self._stored(lambda wanted: self.repo.vectors(2, wanted), ids)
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
        leads = self._stored(self.repo.lead_vectors, ids)
        l1_vecs: List[Optional[np.ndarray]] = [None] * n
        title_vecs: List[Optional[np.ndarray]] = [None] * n
        for i, sitemap_id in enumerate(ids):
            if sitemap_id is not None and int(sitemap_id) in leads:
                l1_vecs[i] = np.asarray(leads[int(sitemap_id)], dtype="float32")
        to_embed, slots = [], []
        for i in range(n):
            if titles[i]:
                to_embed.append(titles[i])
                slots.append((title_vecs, i))
            if l1_vecs[i] is None and i < len(l1_texts) and l1_texts[i]:
                to_embed.append(l1_texts[i])
                slots.append((l1_vecs, i))
        if to_embed:
            for (target, i), v in zip(slots, self.embed_documents(to_embed)):
                target[i] = np.asarray(v, dtype="float32")
        scores = []
        for i in range(n):
            vecs = [v for v in (l1_vecs[i], title_vecs[i]) if v is not None]
            scores.append(max(0.0, max(float(np.dot(v, q)) for q in qvecs for v in vecs)) if vecs else 0.0)
        return scores

    def _rows(self, chunk_ids: List[int]) -> Dict[int, Any]:
        with self.client.get_session() as session:
            found = session.execute(HIT_ROWS_SQL, {"ids": [int(c) for c in chunk_ids]}).fetchall()
        return {int(row.chunk_id): row for row in found}

    @staticmethod
    def _stored(read: Callable[[List[int]], Dict[int, List[float]]],
                ids: List[Optional[int]]) -> Dict[int, List[float]]:
        wanted = list(dict.fromkeys(int(i) for i in ids if i is not None))
        if not wanted:
            return {}
        try:
            return read(wanted)
        except ChunkSearchUnavailable as e:
            logger.warning(f"Stored vectors unavailable; embedding instead: {e}")
            return {}

    def _embed_missing(self, vectors: List[Optional[np.ndarray]], texts: List[str]) -> None:
        missing = [i for i, v in enumerate(vectors) if v is None]
        if missing:
            for i, v in zip(missing, self.embed_documents([texts[i] for i in missing])):
                vectors[i] = np.asarray(v, dtype="float32")
