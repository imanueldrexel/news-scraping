"""SYS-54 (#185): the crawl settles sitemaps as terminal (rejected_filter, or a
fetch failure at the cap) and must remove any chunk rows (and, through the queue,
vectors) they already had. 5,292 queued VIVA sitemaps carry vectors from the June article-gap
era; before this, each one the crawl rejected became a terminal orphan and the
run's own store check said STORE DIVERGENT.

SYS-57 (#191): the sitemaps to clean up come from the store (this source's
terminal sitemaps that still have chunk rows), not from one run's settle
events, so a source killed before its end is cleaned up by its next run.

Service tests use a MagicMock repository (what is discarded, and when). The
repository tests use a fake chunks table. SYS-304 (ADR-040 P2-c): the discard is
a row delete the queue triggers turn into point deletions, so the FAISS-order
tests (vectors first, flush, SYS-58 replay) retired with the FAISS stores.
TestAKilledSourceIsCleanedUpByItsNextRun runs the real service over the real
repository.
"""
import logging
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from newscrawler.core.importance_filter import FilterDecision
from newscrawler.infrastructure.datasource.scrapers.crawler import NewsDetailsBatch
from newscrawler.domain.dtos.dataflow.details.news_details_dto import NewsDetailsDTO
from newscrawler.domain.dtos.dataflow.details.site_map_dto import SitemapDTO
from newscrawler.domain.services.crawler_service_impl import CrawlerServiceImpl
from newscrawler.infrastructure.repositories.dataflow.data_flow_repository_impl import DataFlowRepositoryImpl

# ── the service: what it discards, and inside which block ────────────────────

def _sitemap(sid, category="news"):
    return SitemapDTO(sitemap_id=sid, headline="h%d" % sid, link="http://t/%d" % sid,
                      sources="TEST_SITE", category=category)


def _article(sid, text):
    return NewsDetailsDTO(sitemap_id=sid, extracted_text=text, meta_data={"title": "t"}, reporter=[])


@pytest.fixture
def service():
    with patch("newscrawler.domain.services.crawler_service_impl.SemanticImportanceFilter"):
        svc = CrawlerServiceImpl(data_flow_repo=MagicMock())
    svc.crawler_dict = {"TEST_SITE": MagicMock()}
    svc.data_flow_repo.get_saved_category_pairs.return_value = None
    svc.data_flow_repo.save_newsdetails_data.side_effect = lambda dtos: [d.sitemap_id for d in dtos]
    svc.data_flow_repo.save_chunk_data.side_effect = lambda chunks: sorted({c.sitemap_id for c in chunks})
    svc.data_flow_repo.discard_terminal_embeddings.return_value = 0
    events = []

    @contextmanager
    def deferred(website):
        events.append("block entered")
        yield svc.data_flow_repo
        events.append("block flushed")
    svc.data_flow_repo.deferred_embeddings.side_effect = deferred
    svc.data_flow_repo.discard_terminal_embeddings.side_effect = \
        lambda website: events.append(("discard", website)) or 0
    svc.data_flow_repo.increment_fetch_failures.side_effect = \
        lambda ids, error_msg=None: events.append(("fetch failures counted", tuple(sorted(ids))))
    svc.events = events
    return svc


def _crawl(service, queue, extracted, failures, verdicts):
    service.data_flow_repo.load_sitemap_data.return_value = queue
    by_id = {a.sitemap_id: a for a in extracted}

    def batch(news, website_name, throttle=None):
        mine = [by_id[s.sitemap_id] for s in news if s.sitemap_id in by_id]
        return NewsDetailsBatch(mine, failures={s.sitemap_id: failures[s.sitemap_id]
                                                for s in news if s.sitemap_id in failures})
    service.crawler_dict["TEST_SITE"].batch_crawling_details.side_effect = batch
    service.semantic_filter.classify.side_effect = lambda text, category=None, source=None: verdicts[text]
    service.crawl_newsdetails("TEST_SITE")


def _keep(flag):
    return FilterDecision(is_important=flag, gate="score", score_passed=flag)


class TestTheServiceSweepsTheSource:
    def test_the_source_is_swept_when_its_block_opens_and_after_its_last_batch(self, service):
        queue = [_sitemap(1), _sitemap(2), _sitemap(3), _sitemap(4), _sitemap(5, "olahraga")]
        extracted = [_article(1, ["gosip selebriti"]), _article(2, ["berita ekonomi"]), _article(4, [])]
        with patch("newscrawler.domain.services.crawler_service_impl.build_check_text", lambda t, b: b):
            _crawl(service, queue, extracted, failures={3: "HTTP 404"},
                   verdicts={"gosip selebriti": _keep(False), "berita ekonomi": _keep(True)})
        assert service.events == [
            "block entered",
            ("discard", "TEST_SITE"),                 # SYS-57: what an earlier, killed run left
            ("fetch failures counted", (3,)),
            ("discard", "TEST_SITE"),                 # SYS-54: what this run settled, the cap included
            "block flushed",                          # both inside the block: the deletions reach disk
        ]

    def test_a_failed_discard_is_logged_and_the_source_still_completes(self, service, caplog):
        service.data_flow_repo.discard_terminal_embeddings.side_effect = OSError("db gone")
        with patch("newscrawler.domain.services.crawler_service_impl.build_check_text", lambda t, b: b):
            with caplog.at_level(logging.ERROR):
                _crawl(service, [_sitemap(1)], [_article(1, ["gosip"])], failures={},
                       verdicts={"gosip": _keep(False)})
        assert any("SYS-54" in r.message for r in caplog.records if r.levelno == logging.ERROR)
        service.data_flow_repo.log_crawl_complete.assert_called_once()

    def test_the_log_line_names_which_sweep_removed_chunk_rows(self, service, caplog):
        """SYS-54 is closed on the end-of-run line; SYS-57's has its own."""
        service.data_flow_repo.discard_terminal_embeddings.side_effect = [4, 6]
        with patch("newscrawler.domain.services.crawler_service_impl.build_check_text", lambda t, b: b):
            with caplog.at_level(logging.INFO):
                _crawl(service, [_sitemap(1)], [_article(1, ["gosip"])], failures={},
                       verdicts={"gosip": _keep(False)})
        lines = [r.message for r in caplog.records if "removed" in r.message]
        assert lines == ["TEST_SITE: removed 4 chunk row(s) of sitemaps an earlier run settled terminal (SYS-57)",
                         "TEST_SITE: removed 6 chunk row(s) of sitemaps settled terminal this run (SYS-54)"]


# ── the repository: rows out, queued, reconciled at the block's exit ────────

class ChunkTable:
    """chunks rows keyed (sitemap_id, level, index); the delete returns the ids the trigger queues."""

    def __init__(self, rows=()):
        self.rows = {key: 100 + n for n, key in enumerate(rows)}

    def delete_chunks_for_sitemaps(self, sitemap_ids):
        doomed = [k for k in self.rows if k[0] in set(sitemap_ids)]
        return [self.rows.pop(k) for k in doomed]


class Sitemaps:
    """terminal_with_chunks over a fixed set of terminal sitemap_ids: those of
    them that still have a row in the chunk table (the SQL's EXISTS chunks)."""

    def __init__(self, terminal, table):
        self.terminal, self.table = set(terminal), table

    def terminal_with_chunks(self, website):
        return {sid for sid in self.terminal if any(k[0] == sid for k in self.table.rows)}


def _repo_over(table, terminal):
    repo = DataFlowRepositoryImpl.__new__(DataFlowRepositoryImpl)
    repo.sql_alchemy_chunk_datasource = table
    repo.news_data_source = Sitemaps(terminal, table)
    reconciled = []
    repo.reconcile_index = lambda *a, **k: reconciled.append(sorted(repo.__dict__.pop("_queued_chunk_ids", set()))) or None
    repo.reconciled = reconciled
    return repo


class TestTheRepositoryDeletesRowsAndTheBlockReconcilesThem:
    def test_a_rejected_sitemap_loses_its_rows_and_they_are_this_run_s_reconcile_set(self):
        table = ChunkTable([(7, 1, 0), (7, 2, 0), (7, 2, 1), (8, 1, 0)])
        repo = _repo_over(table, terminal={7})
        with repo.deferred_embeddings("VIVA"):
            assert repo.discard_terminal_embeddings("VIVA") == 3
            assert set(table.rows) == {(8, 1, 0)}
            assert sorted(repo.__dict__["_queued_chunk_ids"]) == [100, 101, 102]
        assert repo.reconciled == [[100, 101, 102]]          # the exit reconciles exactly those

    def test_nothing_terminal_touches_nothing(self):
        table = ChunkTable([(8, 1, 0)])
        repo = _repo_over(table, terminal=set())
        with repo.deferred_embeddings("VIVA"):
            assert repo.discard_terminal_embeddings("VIVA") == 0
        assert set(table.rows) == {(8, 1, 0)} and repo.reconciled == [[]]

    def test_a_sitemap_whose_rows_are_gone_is_not_found_again(self):
        table = ChunkTable([(7, 1, 0)])
        repo = _repo_over(table, terminal={7})
        assert repo.discard_terminal_embeddings("VIVA") == 1
        assert repo.discard_terminal_embeddings("VIVA") == 0

    def test_a_block_inside_a_block_reconciles_once_at_the_outer_exit(self):
        table = ChunkTable([(7, 1, 0)])
        repo = _repo_over(table, terminal={7})
        with repo.deferred_embeddings("VIVA"):
            with repo.deferred_embeddings("VIVA"):
                repo.discard_terminal_embeddings("VIVA")
            assert repo.reconciled == []
        assert repo.reconciled == [[100]]

    def test_an_exception_in_the_block_still_reconciles_what_it_saved(self):
        table = ChunkTable([(7, 1, 0)])
        repo = _repo_over(table, terminal={7})
        with pytest.raises(RuntimeError):
            with repo.deferred_embeddings("VIVA"):
                repo.discard_terminal_embeddings("VIVA")
                raise RuntimeError("batch failed")
        assert repo.reconciled == [[100]]


# ── SYS-57: the real service over the real repository, killed mid-source ─────

class SitemapStore:
    """The sitemaps table as the service and the repository see it: status per
    sitemap_id, no articles (the June rows never got one)."""

    def __init__(self, queue, table):
        self.status = {s.sitemap_id: "pending" for s in queue}
        self.queue, self.table = list(queue), table

    def load(self, website, n_limit):
        return [s for s in self.queue if self.status[s.sitemap_id] == "pending"]

    def mark(self, ids, status):
        self.status.update({i: status for i in ids})

    def terminal_with_chunks(self, website):
        return {sid for sid, st in self.status.items()
                if st == "rejected_filter" and any(k[0] == sid for k in self.table.rows)}


class TestAKilledSourceIsCleanedUpByItsNextRun:
    """SYS-57's Done-when: batch 1 settles sitemap 7 (June chunk rows) as
    rejected_filter, batch 2 kills the worker, so the end-of-source sweep never
    runs. The next run of the source must still remove 7's rows (the queue then
    removes its points), although 7 is terminal and never offered again."""

    def _service(self, repo, store):
        with patch("newscrawler.domain.services.crawler_service_impl.SemanticImportanceFilter"):
            svc = CrawlerServiceImpl(data_flow_repo=MagicMock())
        mock = svc.data_flow_repo
        mock.get_saved_category_pairs.return_value = None
        mock.load_sitemap_data.side_effect = store.load
        mock.mark_sitemaps_status.side_effect = store.mark
        mock.deferred_embeddings.side_effect = repo.deferred_embeddings
        mock.discard_terminal_embeddings.side_effect = repo.discard_terminal_embeddings
        svc.crawler_dict = {"VIVA": MagicMock()}
        svc.semantic_filter.classify.side_effect = lambda text, category=None, source=None: _keep(False)
        return svc

    def test_the_next_run_removes_the_rows_the_killed_run_settled(self):
        table = ChunkTable([(7, 1, 0), (7, 2, 0), (7, 2, 1)])
        store = SitemapStore([_sitemap(7), _sitemap(8)], table)
        repo = _repo_over(table, terminal=set())
        repo.news_data_source = store
        svc = self._service(repo, store)

        def batch(news, website_name, throttle=None):
            if news[0].sitemap_id == 8:
                raise SystemExit("OPS-22 timeout kill")
            return NewsDetailsBatch([_article(7, ["gosip"])], failures={})
        svc.crawler_dict["VIVA"].batch_crawling_details.side_effect = batch

        with patch("newscrawler.domain.services.crawler_service_impl.build_check_text", lambda t, b: b):
            with pytest.raises(SystemExit):
                svc.crawl_newsdetails("VIVA")
            assert store.status[7] == "rejected_filter", "settled in SQL by batch 1"
            assert len(table.rows) == 3, "the killed run cleaned nothing up"

            repo = _repo_over(table, terminal=set())       # the respawned worker
            repo.news_data_source = store
            svc = self._service(repo, store)
            svc.crawler_dict["VIVA"].batch_crawling_details.side_effect = \
                lambda news, website_name, throttle=None: NewsDetailsBatch([], failures={})
            svc.crawl_newsdetails("VIVA")

        assert not table.rows
        assert repo.reconciled == [[100, 101, 102]]
