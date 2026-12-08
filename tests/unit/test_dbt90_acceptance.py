"""DBT-90 (#618): the parallel wall test names its cause when it fails, and its bound holds when a
served page finishes after 403s (the streak is "in a row" in completion order, SRC-55)."""
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from bs4 import BeautifulSoup

from tests.unit import test_source_throttle as t


def test_ac1_a_broken_bound_names_calls_attempted_ids_and_failures():
    repo = MagicMock()
    repo.mark_sitemaps_attempted([12, 3, 7])
    repo.log_crawl_complete(note="throttled (SRC-55): 10 x HTTP 403 in a row after 22 fetches; stopped")
    loader, crawler = SimpleNamespace(calls=40), SimpleNamespace(max_worker=4)
    failures = {13: "HTTP 403", 30: t.NOT_FETCHED_REASON}

    with pytest.raises(AssertionError) as exc:
        t._check_parallel_stop(loader, crawler, repo, failures)

    msg = str(exc.value)
    assert "loader.calls=40" in msg and "[3, 7, 12]" in msg and repr(failures) in msg, msg


class _LateServedLoader(t._WallLoader):
    """Served call 12 answers only once call 20 (the last row of batch 1) is handed out, so the
    batch-1 403s finish before it and the streak restarts in batch 2."""

    def __init__(self):
        super().__init__(served=12)
        self._last_of_batch_1 = threading.Event()

    def get_soup_with_reason(self, url):
        with self._lock:
            self.calls += 1
            n = self.calls
        if n == 20:
            self._last_of_batch_1.set()
        if n == 12:
            self._last_of_batch_1.wait(5)
        if n <= self.served:
            return BeautifulSoup("<p>isi berita</p>", "html.parser"), None
        return None, self.status


@patch("newscrawler.domain.services.crawler_service_impl.SOURCE_THROTTLE_STREAK", t.STREAK)
def test_ac2_bound_holds_when_a_served_page_finishes_after_the_403s():
    loader = _LateServedLoader()
    crawler = t._Crawler(loader, parallel=True)
    svc = t._service(crawler, t._sitemaps(200))
    failures = t._record_failures(crawler)

    svc.crawl_newsdetails("KUMPARAN")

    t._check_parallel_stop(loader, crawler, svc.data_flow_repo, failures)
