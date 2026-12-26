"""SYS-303 (#637, ADR-040 P2-b): which dense reader the web and the newsletter use, and the port-side builders.

`RAG_DENSE_BACKEND` (`qdrant`, the default) is read when a reader is built, so a restart picks up a
change. The `faiss` rollback retired in SYS-304 (ADR-040 P2-c): the crawl no longer writes the stores.
"""
import logging
import os
from datetime import date, timedelta
from typing import Callable, List, Sequence, Tuple

from newscrawler.core import safe_log
from newscrawler.core.constants import ARC_LOOKBACK_DAYS, EMBEDDING_MODEL_HF
from newscrawler.core.thread_finder import ymd
from newscrawler.core.utils.hf_cache import resolve_model
from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkSearchRepository,
    ChunkSearchUnavailable,
    SearchFilters,
)

logger = logging.getLogger(__name__)

QDRANT = "qdrant"
DEFAULT_QDRANT_URL = "http://127.0.0.1:6333"
# A read answers a waiting reader: a hung container must not hold a request for the reconciler's 30 s.
READ_TIMEOUT_S = 5.0


def backend() -> str:
    """`qdrant`. Anything else raises: `faiss` is retired (SYS-304), so a stale `.env` line fails
    loudly instead of serving an index the crawl no longer grows."""
    value = os.getenv("RAG_DENSE_BACKEND") or QDRANT
    if value == "faiss":
        raise ValueError("RAG_DENSE_BACKEND='faiss': retired in SYS-304 (ADR-040 P2-c); remove the line, "
                         f"dense reads use {QDRANT!r}")
    if value != QDRANT:
        raise ValueError(f"RAG_DENSE_BACKEND={value!r}: use {QDRANT!r}")
    return value


def build_read_repository() -> ChunkSearchRepository:
    """The Qdrant repository for reads; it does not connect until the first call."""
    from qdrant_client import QdrantClient

    from newscrawler.infrastructure.repositories.chunk_search.qdrant_chunk_search_repository import (
        QdrantChunkSearchRepository,
    )
    from newscrawler.tools.index_reconciler import build_encoder_record

    client = QdrantClient(url=os.getenv("QDRANT_URL") or DEFAULT_QDRANT_URL, timeout=READ_TIMEOUT_S,
                          check_compatibility=False)
    return QdrantChunkSearchRepository(client, build_encoder_record())


def load_encoder():
    """The encoder the stored vectors came from (`embed_query`, `embed_documents`)."""
    from langchain_community.embeddings import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(model_name=resolve_model(EMBEDDING_MODEL_HF),
                                 encode_kwargs={"batch_size": 64, "normalize_embeddings": True})


class L1PortSearch:
    """NEWS_L1 through the port, as `thread_finder`'s `search`, once the story's day is known."""

    def __init__(self, repo: ChunkSearchRepository, days: int = ARC_LOOKBACK_DAYS):
        self.repo = repo
        self.days = days

    def for_day(self, day: date) -> Callable[[Sequence[float], int], List[Tuple[int, int, float]]]:
        """search(vector, k) over the `days` before `day`, as find_thread's half-open window."""
        window = SearchFilters(posted_from=ymd(day - timedelta(days=self.days)),
                               posted_to=ymd(day - timedelta(days=1)))

        def search(vector: Sequence[float], k: int) -> List[Tuple[int, int, float]]:
            try:
                hits = self.repo.search(1, vector, k, window)
            except ChunkSearchUnavailable as e:
                # A raise here would cost the whole edition; the story is told without a timeline.
                logger.warning(f"NEWS_L1 search failed, no timeline: {safe_log.describe(e)}")
                return []
            return [(h.sitemap_id, h.posted_at, h.score) for h in hits if h.posted_at is not None]

        return search
