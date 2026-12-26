"""ADR-040: the Qdrant adapter of ChunkSearchRepository.

Collections `news_l1`/`news_l2` (Decision 4): 384-d Cosine, HNSW M=32, int8
scalar quantization kept in RAM, original vectors on disk, rescoring on.
Point id = chunk_id; payload {sitemap_id, posted_at, topic, source}, each
indexed. The collection metadata records the encoder, and a write from any
other encoder is refused.
"""
import logging
from typing import Dict, List, Optional, Sequence

from qdrant_client import models

from newscrawler.core import safe_log
from newscrawler.domain.repositories.chunk_search_repository import (
    HEALTH_ENCODER_MISMATCH, HEALTH_OK, HEALTH_UNAVAILABLE, ChunkHit, ChunkPoint,
    ChunkSearchRepository, ChunkSearchUnavailable, EncoderMismatchError, EncoderRecord,
    ScrollPage, SearchFilters,
)

logger = logging.getLogger(__name__)

COLLECTIONS = {1: "news_l1", 2: "news_l2"}
DIMENSION = 384
PAYLOAD_INDEXES = {
    "sitemap_id": models.PayloadSchemaType.INTEGER,
    "posted_at": models.PayloadSchemaType.INTEGER,
    "topic": models.PayloadSchemaType.KEYWORD,
    "source": models.PayloadSchemaType.KEYWORD,
}
# Quantized scores are approximate and passes_floor thresholds the score, so
# the top candidates are always rescored against the original vectors.
SEARCH_PARAMS = models.SearchParams(quantization=models.QuantizationSearchParams(rescore=True))


class QdrantChunkSearchRepository(ChunkSearchRepository):
    def __init__(self, client, encoder: EncoderRecord, collections: Optional[Dict[int, str]] = None,
                 search_params: Optional[models.SearchParams] = None):
        """`client` is a qdrant_client.QdrantClient; `encoder` is the one this process embeds
        with; `collections` maps level -> collection name (tests use throwaway names);
        `search_params` replaces SEARCH_PARAMS for every search."""
        self.client = client
        self.encoder = encoder
        self.collections = dict(collections or COLLECTIONS)
        self.search_params = search_params or SEARCH_PARAMS

    def ensure_collections(self) -> None:
        """Create each missing collection with the ADR-040 settings and payload indexes.
        An existing collection is left as it is."""
        for name in self.collections.values():
            if self._call(self.client.collection_exists, collection_name=name):
                continue
            self._call(
                self.client.create_collection,
                collection_name=name,
                vectors_config=models.VectorParams(size=DIMENSION, distance=models.Distance.COSINE, on_disk=True),
                hnsw_config=models.HnswConfigDiff(m=32),
                quantization_config=models.ScalarQuantization(
                    scalar=models.ScalarQuantizationConfig(type=models.ScalarType.INT8, always_ram=True)),
                metadata=self.encoder.as_dict(),
            )
            for field, schema in PAYLOAD_INDEXES.items():
                self._call(self.client.create_payload_index, collection_name=name, field_name=field,
                           field_schema=schema, wait=True)
            logger.info(f"Created Qdrant collection {name} ({self.encoder.model} {self.encoder.revision})")

    # ── reads ────────────────────────────────────────────────────────────────

    def search(self, level: int, vector: Sequence[float], k: int,
               filters: Optional[SearchFilters] = None) -> List[ChunkHit]:
        res = self._call(
            self.client.query_points,
            collection_name=self.collections[level],
            query=[float(x) for x in vector],
            limit=k,
            query_filter=_filter(filters),
            search_params=self.search_params,
            with_payload=["sitemap_id", "posted_at"],
        )
        return [ChunkHit(int(p.id), int(p.payload["sitemap_id"]), p.payload.get("posted_at"), float(p.score))
                for p in res.points]

    def vectors(self, level: int, chunk_ids: Sequence[int]) -> Dict[int, List[float]]:
        if not chunk_ids:
            return {}
        records = self._call(self.client.retrieve, collection_name=self.collections[level],
                             ids=[int(c) for c in chunk_ids], with_payload=False, with_vectors=True)
        return {int(r.id): list(r.vector) for r in records}

    def lead_vectors(self, sitemap_ids: Sequence[int]) -> Dict[int, List[float]]:
        if not sitemap_ids:
            return {}
        flt = models.Filter(must=[models.FieldCondition(
            key="sitemap_id", match=models.MatchAny(any=[int(s) for s in sitemap_ids]))])
        out: Dict[int, List[float]] = {}
        offset = None
        while True:
            records, offset = self._call(self.client.scroll, collection_name=self.collections[1],
                                         scroll_filter=flt, limit=len(sitemap_ids), offset=offset,
                                         with_payload=["sitemap_id"], with_vectors=True)
            for r in records:
                out[int(r.payload["sitemap_id"])] = list(r.vector)
            if offset is None:
                return out

    def scroll(self, level: int, page: Optional[int] = None, limit: int = 1000) -> ScrollPage:
        records, next_page = self._call(self.client.scroll, collection_name=self.collections[level],
                                        limit=limit, offset=page, with_payload=True, with_vectors=False)
        points = [ChunkPoint(chunk_id=int(r.id), sitemap_id=int(r.payload["sitemap_id"]),
                             posted_at=r.payload.get("posted_at"), topic=r.payload.get("topic"),
                             source=r.payload.get("source"))
                  for r in records]
        return ScrollPage(points, None if next_page is None else int(next_page))

    def count(self, level: int) -> int:
        return int(self._call(self.client.count, collection_name=self.collections[level], exact=True).count)

    def health(self) -> str:
        try:
            recorded = [self._recorded_encoder(name) for name in self.collections.values()]
        except Exception as e:  # noqa: BLE001 -- the probe reports any failure as unavailable
            logger.warning(f"Qdrant health: unavailable ({safe_log.describe(e)})")
            return HEALTH_UNAVAILABLE
        if any(r is None for r in recorded):
            return HEALTH_UNAVAILABLE
        if any(r != self.encoder.as_dict() for r in recorded):
            return HEALTH_ENCODER_MISMATCH
        return HEALTH_OK

    # ── writes: the reconciler only ──────────────────────────────────────────

    def upsert(self, level: int, points: Sequence[ChunkPoint]) -> None:
        name = self._writable(level)
        self._call(self.client.upsert, collection_name=name, wait=True, points=[
            models.PointStruct(id=int(p.chunk_id), vector=[float(x) for x in p.vector], payload=_payload(p))
            for p in points])

    def delete(self, level: int, chunk_ids: Sequence[int]) -> None:
        name = self._writable(level)
        self._call(self.client.delete, collection_name=name, wait=True,
                   points_selector=models.PointIdsList(points=[int(c) for c in chunk_ids]))

    def set_payload(self, level: int, points: Sequence[ChunkPoint]) -> None:
        name = self._writable(level)
        for p in points:
            self._call(self.client.set_payload, collection_name=name, payload=_payload(p),
                       points=[int(p.chunk_id)], wait=True)

    # ── helpers ──────────────────────────────────────────────────────────────

    def _writable(self, level: int) -> str:
        """The collection of `level`, once its recorded encoder is this process's."""
        name = self.collections[level]
        recorded = self._call(self._recorded_encoder, name)
        if recorded is None:
            raise ChunkSearchUnavailable(f"Qdrant collection {name} does not exist")
        if recorded != self.encoder.as_dict():
            raise EncoderMismatchError(f"{name} holds vectors of {recorded}; this process embeds with "
                                       f"{self.encoder.as_dict()}")
        return name

    def _recorded_encoder(self, name: str) -> Optional[Dict[str, str]]:
        """The collection's {model, revision, runtime, precision}, or None when it does not exist."""
        if not self.client.collection_exists(collection_name=name):
            return None
        metadata = self.client.get_collection(collection_name=name).config.metadata or {}
        return {field: metadata.get(field) for field in ("model", "revision", "runtime", "precision")}

    @staticmethod
    def _call(fn, *args, **kwargs):
        """Run one client call; a client or transport error leaves as ChunkSearchUnavailable,
        so no qdrant_client exception crosses the port."""
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            raise ChunkSearchUnavailable(f"Qdrant {getattr(fn, '__name__', 'call')} failed: "
                                         f"{type(e).__name__}: {e}") from e


def _payload(p: ChunkPoint) -> dict:
    return {"sitemap_id": int(p.sitemap_id), "posted_at": p.posted_at, "topic": p.topic, "source": p.source}


def _filter(filters: Optional[SearchFilters]) -> Optional[models.Filter]:
    if filters is None:
        return None
    must = []
    if filters.posted_from is not None or filters.posted_to is not None:
        must.append(models.FieldCondition(key="posted_at", range=models.Range(gte=filters.posted_from,
                                                                              lte=filters.posted_to)))
    if filters.sources:
        must.append(models.FieldCondition(key="source", match=models.MatchAny(any=list(filters.sources))))
    if filters.topics:
        must.append(models.FieldCondition(key="topic", match=models.MatchAny(any=list(filters.topics))))
    if filters.sitemap_ids:
        must.append(models.FieldCondition(key="sitemap_id",
                                          match=models.MatchAny(any=[int(s) for s in filters.sitemap_ids])))
    return models.Filter(must=must) if must else None
