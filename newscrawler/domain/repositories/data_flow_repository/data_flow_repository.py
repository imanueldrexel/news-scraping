from abc import abstractmethod
from datetime import date, datetime
from typing import Dict, List, Optional, Set, Tuple

from newscrawler.domain.dtos.dataflow.details.chunk_dto import ChunkDTO
from newscrawler.domain.dtos.dataflow.details.news_details_dto import NewsDetailsDTO
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.infrastructure.datasource.dataflow.model.news_information_model import (
    NewsInformationModel,
)


class DataFlowRepository:
    @abstractmethod
    def save_sitemap_data(self, sitemaps: List[SitemapDTO]) -> NewsInformationModel:
        raise NotImplementedError

    @abstractmethod
    def save_newsdetails_data(
        self, sitemaps: List[NewsDetailsDTO]
    ) -> List[int]:
        """Returns the sitemap_ids actually committed, not the ids handed in
        (SYS-04, #5) -- a row can be skipped (already has an article) or fail its
        own savepoint without raising here."""
        raise NotImplementedError

    def load_sitemap_data(self, website: str, n_limit: int) -> Dict[str, List[Tuple[int, str]]]:
        raise NotImplementedError

    def save_chunk_data(self, chunks: List[ChunkDTO]) -> List[int]:
        raise NotImplementedError

    def deferred_embeddings(self, website: Optional[str] = None):
        """DBT-10 / SYS-304: a context manager for one source's write block; on exit the
        chunks it saved or deleted are reconciled into the vector index. The default does nothing special."""
        from contextlib import nullcontext
        return nullcontext(self)

    def discard_terminal_embeddings(self, website: str) -> int:
        """SYS-54/SYS-57: remove the chunk rows of this source's sitemaps that can never get an
        article (the reconciler removes their points). The default has none."""
        return 0

    def mark_sitemaps_attempted(self, sitemap_ids: List[int]) -> None:
        raise NotImplementedError

    def mark_sitemaps_status(self, sitemap_ids: List[int], status: str) -> None:
        raise NotImplementedError

    def mark_sitemaps_premium(self, sitemap_ids: List[int]) -> None:
        """SRC-102: settle premium previews: never fetched again, reason `premium`."""
        raise NotImplementedError

    def increment_fetch_failures(self, sitemap_ids: List[int], error_msg: str = None) -> None:
        """SYS-09: bump the fetch-failure counter for sitemaps that produced no
        NewsDetailsDTO this run, so load_all_sitemaps can eventually exclude a
        permanently-dead URL instead of retrying it forever."""
        raise NotImplementedError

    def record_fetch_error(self, sitemap_ids: List[int], error_msg: str) -> None:
        """SYS-62: store a failure's reason and stamp the cooldown WITHOUT a
        strike -- a first transient failure (a connection burst, a 5xx)."""
        raise NotImplementedError

    def get_last_fetch_errors(self, sitemap_ids: List[int]) -> Dict[int, Optional[str]]:
        """SYS-62: sitemap_id -> the last recorded fetch failure reason (None if
        none), so a repeated transient failure can be told from a first one."""
        raise NotImplementedError

    def get_saved_category_pairs(self, website: str) -> Set[Tuple[str, str]]:
        """SYS-34: every (source, lower(category)) that has ever produced an
        articles row for this source -- the baseline for the never-seen-category
        WARNING in the crawl service."""
        raise NotImplementedError

    def update_sitemap_headlines(self, headlines_by_id: Dict[int, str]) -> int:
        """SYS-33: write the page's real title over a URL-slug placeholder
        headline once the page has been fetched. Returns rows changed."""
        raise NotImplementedError

    def update_sitemap_published_at(self, published_at_by_id: Dict[int, datetime]) -> int:
        raise NotImplementedError

    def extract_knowledge(self, batch_size: Optional[int] = None) -> int:
        raise NotImplementedError

    def extract_links(self, limit: Optional[int] = None) -> int:
        raise NotImplementedError

    def load_entities_for_query(
        self,
        entity_name: Optional[str] = None,
        ticker: Optional[str] = None,
        days: Optional[int] = None,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        event_type: Optional[str] = None,
    ) -> dict:
        raise NotImplementedError

    def seed_entity_aliases(self, seed_data: list) -> None:
        raise NotImplementedError

    def generate_newsletter(self, target_date=None) -> Optional[str]:
        raise NotImplementedError

    def get_stats(self) -> dict:
        raise NotImplementedError

    def log_crawl_start(self, website: str, task: str) -> Optional[int]:
        return None

    def log_crawl_complete(self, log_id: Optional[int], article_count: int = 0, note: Optional[str] = None) -> None:
        pass

    def log_crawl_failed(self, log_id: Optional[int], error_msg: str) -> None:
        pass