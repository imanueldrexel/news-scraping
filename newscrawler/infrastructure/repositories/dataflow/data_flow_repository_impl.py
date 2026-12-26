import logging
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime
from typing import Dict, List, Optional, Set, Tuple, Union

from newscrawler.core.constants import KNOWLEDGE_BATCH_SIZE
from newscrawler.core.knowledge_extractor import KnowledgeExtractor
from newscrawler.domain.dtos.dataflow.details.chunk_dto import ChunkDTO
from newscrawler.domain.dtos.dataflow.details.news_details_dto import NewsDetailsDTO
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO, posted_at_datetime
from newscrawler.domain.repositories.data_flow_repository.data_flow_repository import (
    DataFlowRepository,
)
from newscrawler.infrastructure.datasource.dataflow.model.chunk_model import ChunkModel
from newscrawler.infrastructure.datasource.dataflow.model.news_data_model import (
    NewsSitemapModel,
    SitemapSaveResult,
)
from newscrawler.infrastructure.datasource.dataflow.model.news_details_model import (
    NewsDetailsModel,
)
from newscrawler.infrastructure.datasource.dataflow.write.news_data_source import (
    NewsDataSource,
)
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_chunk_data_source import SQLAlchemyChunkDataSource
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import SQLAlchemyKnowledgeDataSource
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_newsletter_data_source import SQLAlchemyNewsletterDataSource
from newscrawler.core.newsletter_generator import NewsletterGenerator
from newscrawler.infrastructure.repositories.chunk_search import dense_backend
from newscrawler.core.disk_full import is_disk_full
from newscrawler.tools.run_lock import RunLockHeld, reconcile_lock

logger = logging.getLogger(__name__)


class DataFlowRepositoryImpl(DataFlowRepository):
    def __init__(self, sql_alchemy_client):
        self.news_data_source             = NewsDataSource(sql_alchemy_client)
        self.sql_alchemy_chunk_datasource = SQLAlchemyChunkDataSource(sql_alchemy_client)
        self.knowledge_datasource         = SQLAlchemyKnowledgeDataSource(sql_alchemy_client)
        self.knowledge_extractor          = KnowledgeExtractor(self.knowledge_datasource)
        self.newsletter_datasource        = SQLAlchemyNewsletterDataSource(sql_alchemy_client)
        from newscrawler.tools.index_reconciler import build_lazy_embedder, build_reconciler
        # SYS-304 (ADR-040 P2-c): the reconciler is the one embedder. One lazy MiniLM per process (DBT-02):
        # the reconciler and the newsletter share it, and it loads on the first embed, not here.
        self._embed = build_lazy_embedder()
        self.index_reconciler = build_reconciler(sql_alchemy_client, embed_documents=self._embed)
        try:
            dense_backend.backend()
        except ValueError as e:
            # The web and the newsletter refuse a retired or mistyped value; the crawl and store_repair must run.
            logger.warning(f"{e}; this process reads NEWS_L1 from Qdrant")
        search_l1 = dense_backend.L1PortSearch(self.index_reconciler.chunk_search)
        # SYS-68 / ADR-001: the summarizer's calls are counted in api_usage_log
        # through the same datasource knowledge extraction uses.
        self.newsletter_generator         = NewsletterGenerator(
            self.newsletter_datasource, embed_documents=self._embed,
            usage=self.knowledge_datasource, search_l1=search_l1)

    def load_sitemap_data(self, website: str, n_limit: int) -> List[NewsDetailsDTO]:
        news_sitemap_model =  self.news_data_source.load_sitemap(website=website, n_limit=n_limit)
        news_sitemap_dto = [self._to_sitemap_dto(news) for news in news_sitemap_model]
        return news_sitemap_dto

    def save_sitemap_data(self, sitemaps: List[NewsDetailsDTO]) -> List[SitemapDTO]:
        news_sitemap_model = self.to_news_information_model(sitemaps)
        saved_models = self.news_data_source.save_sitemap(news_sitemap_model)
        dtos = [self._to_sitemap_dto(m) for m in saved_models] if saved_models else []
        # SYS-07: carry the new-vs-existing count across the DTO conversion (a plain
        # list comprehension would otherwise drop it) so crawl_log.article_count can
        # reflect real new-row counts.
        return SitemapSaveResult(dtos, new_count=getattr(saved_models, "new_count", len(dtos)))

    def save_newsdetails_data(self, newsdetails: List[NewsDetailsDTO]) -> List[int]:
        newsdetail_model = self.to_news_information_model(newsdetails)
        return self.news_data_source.save_newsdetails(newsdetail_model)

    def save_chunk_data(self, chunks: List[ChunkDTO]) -> List[int]:
        if not chunks:
            return []
        all_sitemap_ids = {c.sitemap_id for c in chunks}
        # SYS-17 / SYS-25: dedup against SQL, keyed on (sitemap_id, chunk_level): a level counts as saved
        # when any of its rows exists. SYS-304 (ADR-040 P2-c): a row no longer carries an embedding_id,
        # so "saved" is never read from it; the insert's DO NOTHING on the DBT-09 key backs this check.
        already_saved_pairs = self.sql_alchemy_chunk_datasource.get_existing_sitemap_level_pairs(all_sitemap_ids)
        to_process = [c for c in chunks if (c.sitemap_id, c.chunk_level) not in already_saved_pairs]

        if to_process:
            # The reconciler embeds from the queue the insert fills in the same transaction. The row is
            # written 'embedded' with no embedding_id (ADR-040 Decision 2): the DTO default,
            # 'pending_embedding', would otherwise grow check_store_consistency's count every crawl.
            new_models = [self._to_chunk_model(replace(c, embedding_id=None, chunk_status="embedded"))
                          for c in to_process]
            saved_ids = self.sql_alchemy_chunk_datasource.save_chunks(new_models)
            if isinstance(saved_ids, (list, tuple, set)) and saved_ids:
                self.__dict__.setdefault("_queued_chunk_ids", set()).update(saved_ids)

        return list(all_sitemap_ids)

    @contextmanager
    def deferred_embeddings(self, website: Optional[str] = None):
        """A source's write block. The chunk rows it saves, and the rows its SYS-54 discards delete, are
        queued by the same transactions; on exit, even after an exception, the outermost block reconciles
        exactly those ids to Qdrant (SYS-298), and the failure note, if any, waits in `pop_reconcile_note`.
        An exception that is a full disk (OPS-81) skips the reconcile: the rows stay queued in Postgres, and
        the drain or the next run embeds them, so nothing writes to the full disk and nothing replaces the
        `DiskFullError` in the crawl log. A note never outlives its block: the outermost entry clears one a
        previous source left. `website` is kept for the interface."""
        depth = self.__dict__.get("_deferred_depth", 0)
        if depth == 0:
            self.__dict__.pop("_reconcile_note", None)
        self.__dict__["_deferred_depth"] = depth + 1
        unwinding = None
        try:
            yield self
        except BaseException as exc:
            unwinding = exc
            raise
        finally:
            self.__dict__["_deferred_depth"] = depth
            if depth == 0:
                if unwinding is not None and is_disk_full(unwinding):
                    self.__dict__.pop("_queued_chunk_ids", None)
                else:
                    note = self.reconcile_index()
                    if note:
                        self.__dict__["_reconcile_note"] = note

    def reconcile_index(self, chunk_ids: Optional[List[int]] = None, drain: bool = False) -> Optional[str]:
        """SYS-293 (ADR-040 P1-c): reconcile queued chunks to Qdrant; returns a failure note without raising.
        Whatever the reconcile raises (the lazy embedder's model load, a Postgres error) is a note too: the
        rows stay queued, and an error must not replace the exception the caller is unwinding."""
        reconciler = getattr(self, "index_reconciler", None)
        if reconciler is None:
            return None
        ids = list(chunk_ids) if chunk_ids is not None else sorted(self.__dict__.pop("_queued_chunk_ids", set()))
        if not ids and not drain:
            return None
        try:
            with reconcile_lock():
                res = reconciler.reconcile(chunk_ids=None if drain else ids)
        except RunLockHeld as exc:
            return f"Qdrant reconcile skipped (rows stay queued, SYS-301): {exc}"
        except Exception as exc:  # noqa: BLE001 -- see the docstring
            logger.error(f"Qdrant reconcile failed (rows stay queued): {type(exc).__name__}: {exc}")
            return f"Qdrant reconcile failed (rows stay queued): {type(exc).__name__}: {exc}"
        if res.error:
            return f"Qdrant reconcile failed (rows stay queued): {res.error}"
        return None

    def pop_reconcile_note(self) -> Optional[str]:
        return self.__dict__.pop("_reconcile_note", None)

    def discard_terminal_embeddings(self, website: str) -> int:
        """SYS-54 (#185): delete the chunk rows of every sitemap of this source that is terminal (no
        article, and rejected_filter or at the fetch cap) and still has chunk rows. The crawl settles
        such sitemaps itself; one that already had chunks (the June article-gap VIVA rows) would
        otherwise keep points in Qdrant. SYS-57 (#191): the sitemaps come from the store, so one a
        killed run settled is found by the next run.

        The DELETE queues each row (trigger and `enqueue_chunks`), and the ids join this run's reconcile
        set (SYS-298), so the reconciler removes the points when the block exits. Returns the number of
        chunk rows deleted."""
        terminal = self.news_data_source.terminal_with_chunks(website)
        if not terminal:
            return 0
        return self._delete_chunk_rows(terminal)

    def _delete_chunk_rows(self, sitemap_ids) -> int:
        """SYS-298: the deleted ids join this run's reconcile set, so the flush never drains the whole queue."""
        deleted_ids = self.sql_alchemy_chunk_datasource.delete_chunks_for_sitemaps(sitemap_ids)
        self.__dict__.setdefault("_queued_chunk_ids", set()).update(deleted_ids)
        return len(deleted_ids)

    def mark_sitemaps_attempted(self, sitemap_ids: List[int]) -> None:
        self.news_data_source.mark_sitemaps_attempted(sitemap_ids)

    def mark_sitemaps_status(self, sitemap_ids: List[int], status: str) -> None:
        self.news_data_source.mark_sitemaps_status(sitemap_ids, status)

    def mark_sitemaps_premium(self, sitemap_ids: List[int]) -> None:
        self.news_data_source.mark_sitemaps_premium(sitemap_ids)

    def increment_fetch_failures(self, sitemap_ids: List[int], error_msg: str = None) -> None:
        self.news_data_source.increment_fetch_failures(sitemap_ids, error_msg)

    def record_fetch_error(self, sitemap_ids: List[int], error_msg: str) -> None:
        self.news_data_source.record_fetch_error(sitemap_ids, error_msg)

    def get_last_fetch_errors(self, sitemap_ids: List[int]) -> Dict[int, Optional[str]]:
        return self.news_data_source.get_last_fetch_errors(sitemap_ids)

    def get_saved_category_pairs(self, website: str) -> Set[Tuple[str, str]]:
        return self.news_data_source.get_saved_category_pairs(website)

    def update_sitemap_headlines(self, headlines_by_id: Dict[int, str]) -> int:
        return self.news_data_source.update_sitemap_headlines(headlines_by_id)

    def update_sitemap_published_at(self, published_at_by_id: Dict[int, datetime]) -> int:
        return self.news_data_source.update_sitemap_published_at(published_at_by_id)

    @staticmethod
    def _to_chunk_model(chunk: ChunkDTO) -> ChunkModel:
        return ChunkModel(
            sitemap_id=chunk.sitemap_id,
            chunk_level=chunk.chunk_level,
            chunk_index=chunk.chunk_index,
            chunk_total=chunk.chunk_total,
            is_first_chunk=chunk.is_first_chunk,
            is_last_chunk=chunk.is_last_chunk,
            text_content=chunk.text_content,
            token_count=chunk.token_count,
            embedding_id=chunk.embedding_id,
            chunk_status=chunk.chunk_status,
        )

    def to_news_information_model(
        self, news_information: List[Union[NewsDetailsDTO, SitemapDTO]]
    ) -> List[Union[NewsSitemapModel, NewsDetailsModel]]:
        if isinstance(news_information[0], SitemapDTO):
            sitemap_model = [
                self._to_sitemap_data_model(news) for news in news_information
            ]
            return sitemap_model
        elif isinstance(news_information[0], NewsDetailsDTO):
            newsdetail_model = [
                self._to_newsdetail_data_model(news) for news in news_information
            ]
            return newsdetail_model

    @staticmethod
    def _to_sitemap_data_model(
        sitemap_detail: SitemapDTO,
    ) -> NewsSitemapModel:
        return NewsSitemapModel(
            headline=sitemap_detail.headline,
            link=sitemap_detail.link,
            sources=sitemap_detail.sources,
            category=sitemap_detail.category,
            posted_at=sitemap_detail.timestamp,
            keywords=sitemap_detail.keywords,
            sitemap_id=getattr(sitemap_detail, "sitemap_id", None),  # Pass id if present
            published_at=sitemap_detail.published_at,
        )

    @staticmethod
    def _to_sitemap_dto(
        sitemap_model: NewsSitemapModel,
    ) -> SitemapDTO:
        return SitemapDTO(
            headline=sitemap_model.headline,
            link=sitemap_model.link,
            sources=sitemap_model.sources,
            category=sitemap_model.category,
            timestamp=posted_at_datetime(sitemap_model.posted_at),   # SYS-90: int yyyymmdd, not Unix seconds
            keywords=sitemap_model.keywords,
            sitemap_id=getattr(sitemap_model, "sitemap_id", None),  # Pass id if present
        )

    @staticmethod
    def _to_newsdetail_data_model(
        news_details: NewsDetailsDTO,
    ) -> NewsDetailsModel:
        meta_data = dict(news_details.meta_data) if news_details.meta_data else {}
        posted_at = meta_data.get('posted_at')

        if posted_at is not None and not isinstance(posted_at, int):
            try:
                # Convert to int in yyyyMMdd format if not already int
                meta_data['posted_at'] = int(posted_at.strftime('%Y%m%d'))
            except Exception:
                meta_data.pop('posted_at', None)

        return NewsDetailsModel(
            sitemap_id=news_details.sitemap_id,
            topic=getattr(news_details, "topic", None),
            topic_confidence=getattr(news_details, "topic_confidence", None),
            extracted_text=news_details.extracted_text,
            reporter=news_details.reporter,
            meta_data=meta_data,
            # DBT-11 (#46): CrawlerServiceImpl only hands save_newsdetails_data the
            # articles whose chunks save_chunk_data just saved (`to_save` is filtered by
            # embedded_sitemap_ids), so every row that reaches this mapper has its chunks.
            # The column stays for the schema; nothing reads it as a work queue.
            is_embedded=True,
        )

    # ── Knowledge extraction (Phase 2) ───────────────────────────────────────

    def extract_knowledge(self, batch_size: Optional[int] = None) -> int:
        return self.knowledge_extractor.extract_all()

    def extract_links(self, limit: Optional[int] = None) -> int:
        from newscrawler.core.link_extractor import LinkExtractor
        return LinkExtractor(self.knowledge_datasource).extract_all(limit)

    def load_entities_for_query(
        self,
        entity_name: Optional[str] = None,
        ticker: Optional[str] = None,
        days: Optional[int] = None,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        event_type: Optional[str] = None,
    ) -> dict:
        return self.knowledge_datasource.query_entity_mentions(
            entity_name=entity_name,
            ticker=ticker,
            days=days,
            from_date=from_date,
            to_date=to_date,
            event_type=event_type,
        )

    def seed_entity_aliases(self, seed_data: list) -> None:
        self.knowledge_datasource.seed_aliases(seed_data)

    def generate_newsletter(self, target_date=None):
        return self.newsletter_generator.generate(target_date)

    def get_stats(self) -> dict:
        return self.newsletter_datasource.get_stats()

    def log_crawl_start(self, website: str, task: str) -> Optional[int]:
        return self.news_data_source.sql_alchemy_article.log_crawl_start(website, task)

    def log_crawl_complete(self, log_id: Optional[int], article_count: int = 0, note: Optional[str] = None) -> None:
        self.news_data_source.sql_alchemy_article.log_crawl_complete(log_id, article_count, note=note)

    def log_crawl_failed(self, log_id: Optional[int], error_msg: str) -> None:
        self.news_data_source.sql_alchemy_article.log_crawl_failed(log_id, error_msg)
