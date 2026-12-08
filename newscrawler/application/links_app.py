"""The link job's own composition root (SYS-122 #299).

`run_logged` is the one crawl_log bracket around an `extract_links` run, shared with
`CrawlerServiceImpl.extract_links` (task=extract_links). `build_links_repo()` builds only what the job
reads -- Postgres and the configured ExtractionProvider -- so `scripts/extract_links.py --limit N` does
not load FAISS or the news filter the way `init_crawler()` does.
"""
import logging

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

TASK = "extract_links"


def run_logged(repo, limit=None):
    """Run the link job between crawl_log's start and its completed or failed row. `repo` has
    log_crawl_start/complete/failed and extract_links(limit)."""
    logger.info(f"Starting link extraction{f' (limit {limit})' if limit is not None else ''}...")
    log_id = repo.log_crawl_start("ALL", TASK)
    try:
        result = repo.extract_links(limit)
    except Exception as e:
        repo.log_crawl_failed(log_id, str(e)[:500])
        raise
    repo.log_crawl_complete(log_id, int(result), note=result.note())
    return result


class LinksRepo:
    """What `run_logged` needs, from the light datasources."""

    def __init__(self, extractor, crawl_log):
        self.extractor = extractor
        self._crawl_log = crawl_log

    def extract_links(self, limit=None):
        return self.extractor.extract_all(limit)

    def log_crawl_start(self, website, task):
        return self._crawl_log.log_crawl_start(website, task)

    def log_crawl_complete(self, log_id, article_count=0, note=None):
        self._crawl_log.log_crawl_complete(log_id, article_count, note=note)

    def log_crawl_failed(self, log_id, error_msg):
        self._crawl_log.log_crawl_failed(log_id, error_msg)


def build_links_repo(client=None) -> LinksRepo:
    from newscrawler.core.link_extractor import LinkExtractor
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_articles_data_source import (
        SQLAlchemyArticleDataSource,
    )
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    client = client or SQLAlchemyClient()
    return LinksRepo(LinkExtractor(SQLAlchemyKnowledgeDataSource(client)), SQLAlchemyArticleDataSource(client))


__all__ = ["build_links_repo", "run_logged", "LinksRepo", "TASK"]
