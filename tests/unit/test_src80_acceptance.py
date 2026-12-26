"""SRC-80 (#629): a served page that finishes after the wall's first 403s no longer restarts the
throttle streak, so those 403 rows are throttled, not cooldown-stamped; a 403 that finished before
a served page was requested is still SYS-62 evidence."""
from unittest.mock import patch

import pytest
from bs4 import BeautifulSoup

from newscrawler.core.page_loader.throttle import ThrottleGuard
from tests.unit import test_dbt90_acceptance as dbt90
from tests.unit import test_source_throttle as t


@pytest.mark.parametrize("attempt", range(20))
@patch("newscrawler.domain.services.crawler_service_impl.SOURCE_THROTTLE_STREAK", t.STREAK)
def test_ac1_late_served_page_leaves_the_wall_rows_untouched(attempt):
    loader = dbt90._LateServedLoader()
    crawler = t._Crawler(loader, parallel=True)
    svc = t._service(crawler, t._sitemaps(200))
    failures = t._record_failures(crawler)

    svc.crawl_newsdetails("KUMPARAN")

    repo = svc.data_flow_repo
    attempted = set(t._ids(repo.mark_sitemaps_attempted))
    note = repo.log_crawl_complete.call_args.kwargs["note"]
    walled = {sid for sid, reason in failures.items() if reason == "HTTP 403"}
    why = (f"loader.calls={loader.calls} attempted={sorted(attempted)} failures={failures!r} "
           f"struck={repo.increment_fetch_failures.call_args_list} "
           f"errors={repo.record_fetch_error.call_args_list} note={note!r}")
    repo.record_fetch_error.assert_not_called()
    repo.increment_fetch_failures.assert_not_called()
    assert len(attempted) == 12, why
    assert note.startswith("throttled (SRC-55): 10 x HTTP 403 in a row after 22 fetches"), why
    assert 22 <= loader.calls <= 25, why
    assert len(walled) == loader.calls - 12 and not walled & attempted, why
    assert f"{len(walled)} throttled and" in note, why


def _trip_at_22(g):
    g.record(21, "HTTP 403")
    assert not g.tripped
    g.record(22, "HTTP 403")
    assert g.tripped
    assert g.throttled_ids == set(range(13, 23))
    assert g.fetches_before_trip == 22
    assert g.trip_reason == "HTTP 403"


def test_ac1_guard_a_served_page_finishing_after_the_wall_does_not_restart_it():
    g = ThrottleGuard(t.STREAK)
    for sid in range(1, 12):
        assert g.begin(sid)
        g.record(sid, None)
    assert g.begin(12)
    for sid in range(13, 21):
        assert g.begin(sid)
        g.record(sid, "HTTP 403")
    g.record(12, None)
    for sid in (21, 22):
        assert g.begin(sid)
    _trip_at_22(g)


def test_ac1_guard_a_wall_request_that_began_first_but_reached_the_server_later():
    g = ThrottleGuard(t.STREAK)
    for sid in range(1, 12):
        assert g.begin(sid)
        g.record(sid, None)
    assert g.begin(13)
    assert g.begin(12)
    g.record(13, "HTTP 403")
    for sid in range(14, 21):
        assert g.begin(sid)
        g.record(sid, "HTTP 403")
    g.record(12, None)
    for sid in (21, 22):
        assert g.begin(sid)
    _trip_at_22(g)


def test_ac1_guard_begin_refuses_once_tripped():
    g = ThrottleGuard(2)
    assert g.begin(1) and g.begin(2) and g.begin(3)
    g.record(1, "HTTP 403")
    g.record(2, "HTTP 403")
    assert not g.begin(4)
    g.record(3, "HTTP 403")
    assert g.throttled_ids == {1, 2, 3}


def test_ac2_guard_403s_finished_before_a_served_page_began_stay_sys62_evidence():
    g = ThrottleGuard(t.STREAK)
    for sid in range(1, 4):
        assert g.begin(sid)
        g.record(sid, None)
    for sid in range(4, 7):
        assert g.begin(sid)
        g.record(sid, "HTTP 403")
    for sid in range(7, 12):
        assert g.begin(sid)
        g.record(sid, None)
    assert g.begin(12)
    for sid in range(13, 21):
        assert g.begin(sid)
        g.record(sid, "HTTP 403")
    g.record(12, None)
    for sid in (21, 22):
        assert g.begin(sid)
    _trip_at_22(g)
    assert not {4, 5, 6} & g.throttled_ids


@patch("newscrawler.domain.services.crawler_service_impl.SOURCE_THROTTLE_STREAK", t.STREAK)
def test_ac2_service_403s_between_served_pages_are_cooldown_stamped_and_the_wall_is_not():
    class Loader(t._WallLoader):
        def get_soup_with_reason(self, url):
            with self._lock:
                self.calls += 1
                n = self.calls
            if 4 <= n <= 6 or n >= 13:
                return None, "HTTP 403"
            return BeautifulSoup("<p>x</p>", "html.parser"), None

    loader = Loader(served=0)
    svc = t._service(t._Crawler(loader), t._sitemaps(50))

    svc.crawl_newsdetails("KUMPARAN")

    repo = svc.data_flow_repo
    assert loader.calls == 22
    assert sorted(t._ids(repo.record_fetch_error)) == [4, 5, 6]
    repo.increment_fetch_failures.assert_not_called()
    note = repo.log_crawl_complete.call_args.kwargs["note"]
    assert note.startswith("throttled (SRC-55): 10 x HTTP 403 in a row after 22 fetches"), note


def test_ac2_guard_records_without_begin_keep_the_sequential_streak():
    g = ThrottleGuard(t.STREAK)
    for sid in range(1, 10):
        g.record(sid, "HTTP 403")
    g.record(10, None)
    for sid in range(11, 20):
        g.record(sid, "HTTP 403")
    assert not g.tripped
    assert g.throttled_ids == set()
