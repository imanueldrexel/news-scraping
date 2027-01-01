"""ADR-040 Decision 3: the one port for dense chunk search.

It takes vectors, never text (encoding stays in the encoder), and returns the
types below; no Qdrant or FAISS type crosses it. Levels are the chunk levels:
1 (lead paragraph, NEWS_L1) and 2 (paragraph windows, NEWS_L2). Scores are on
the cosine scale (`1 - d/2` of FAISS's squared distance, SYS-110), so ADR-007's
floors and weights do not change.

Only the reconciler writes (`upsert`, `delete`, `set_payload`); the guard is
tests/unit/test_vector_writer_guard.py.
"""
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Dict, List, NamedTuple, Optional, Sequence

HEALTH_OK = "ok"
HEALTH_UNAVAILABLE = "unavailable"
HEALTH_ENCODER_MISMATCH = "encoder_mismatch"


class EncoderMismatchError(RuntimeError):
    """A write from an encoder other than the one the collection records (ADR-040 Decision 4)."""


class ChunkSearchUnavailable(RuntimeError):
    """The vector store could not be reached or answered with an error."""


@dataclass(frozen=True)
class EncoderRecord:
    """The encoder a collection's vectors come from (SYS-61, extended by ADR-040)."""
    model: str
    revision: str
    runtime: str
    precision: str

    def as_dict(self) -> Dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class SearchFilters:
    """All given conditions must hold. `posted_from`/`posted_to` are inclusive int yyyymmdd;
    `sources`/`topics`/`sitemap_ids` match any of the listed values. None or empty means no condition."""
    posted_from: Optional[int] = None
    posted_to: Optional[int] = None
    sources: Optional[Sequence[str]] = None
    topics: Optional[Sequence[str]] = None
    sitemap_ids: Optional[Sequence[int]] = None


class ChunkHit(NamedTuple):
    chunk_id: int
    sitemap_id: int
    posted_at: Optional[int]
    score: float


@dataclass(frozen=True)
class ChunkPoint:
    """One chunk in the index: the payload, and the vector when it is written or read."""
    chunk_id: int
    sitemap_id: int
    posted_at: Optional[int]
    topic: Optional[str]
    source: str
    vector: Optional[Sequence[float]] = None


@dataclass(frozen=True)
class ScrollPage:
    points: List[ChunkPoint]
    next_page: Optional[int]  # None after the last page


class ChunkSearchRepository(ABC):
    @abstractmethod
    def search(self, level: int, vector: Sequence[float], k: int,
               filters: Optional[SearchFilters] = None) -> List[ChunkHit]:
        """The k nearest chunks of `level` that pass `filters`, best first."""

    @abstractmethod
    def vectors(self, level: int, chunk_ids: Sequence[int]) -> Dict[int, List[float]]:
        """Stored vectors by chunk_id; a chunk with no vector is absent."""

    @abstractmethod
    def lead_vectors(self, sitemap_ids: Sequence[int]) -> Dict[int, List[float]]:
        """The stored L1 (lead) vector of each sitemap; a sitemap with none is absent."""

    @abstractmethod
    def upsert(self, level: int, points: Sequence[ChunkPoint]) -> None:
        """Write points (vector and payload) keyed by chunk_id. Reconciler only."""

    @abstractmethod
    def delete(self, level: int, chunk_ids: Sequence[int]) -> None:
        """Remove points by chunk_id. Reconciler only."""

    @abstractmethod
    def set_payload(self, level: int, points: Sequence[ChunkPoint]) -> None:
        """Replace the payload of existing points; their vectors are ignored. Reconciler only."""

    @abstractmethod
    def scroll(self, level: int, page: Optional[int] = None, limit: int = 1000) -> ScrollPage:
        """Every point of `level` in chunk order, without vectors; pass `next_page` back for the next page."""

    @abstractmethod
    def count(self, level: int) -> int:
        """Points stored for `level`."""

    @abstractmethod
    def health(self) -> str:
        """HEALTH_OK, HEALTH_UNAVAILABLE or HEALTH_ENCODER_MISMATCH."""
