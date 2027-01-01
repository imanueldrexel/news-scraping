"""OPS-86 (#691) acceptance tests: unified top-5 fast-lane poller, WIB schedule, 429 backoff, RSS < 200 MB, lag checker."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List

import pytest

WIB = timezone(timedelta(hours=7))
REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_ORIGINATORS = frozenset({
    "KONTAN",
    "DETIK",
    "ANTARANEWS",
    "CNBC",
    "BLOOMBERGTECHNOZ",
})

_SITEMAP_INDEX_XML = {
    "KONTAN": """<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://investasi.kontan.co.id/news/sitemap.xml</loc></sitemap>
  <sitemap><loc>https://insight.kontan.co.id/news/sitemap.xml</loc></sitemap>
</sitemapindex>""",
    "DETIK": """<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://finance.detik.com/berita-ekonomi-bisnis/sitemap_news.xml</loc></sitemap>
</sitemapindex>""",
    "CNBC": """<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://www.cnbcindonesia.com/market/sitemap_news.xml</loc></sitemap>
</sitemapindex>""",
    "BLOOMBERGTECHNOZ": """<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://www.bloombergtechnoz.com/sitemap-market.xml</loc></sitemap>
  <sitemap><loc>https://www.bloombergtechnoz.com/sitemap-images.xml</loc></sitemap>
</sitemapindex>""",
}

_MOCK_RESPONSES = {
    "https://www.kontan.co.id/sitemap.xml": _SITEMAP_INDEX_XML["KONTAN"],
    "https://investasi.kontan.co.id/news/sitemap.xml": """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc>https://investasi.kontan.co.id/news/bank-sentral-tahan-suku-bunga-acuan</loc>
    <news:news>
      <news:publication_date>2026-12-19T09:05:00+07:00</news:publication_date>
      <news:title>Bank Sentral Tahan Suku Bunga Acuan di Level 6 Persen</news:title>
    </news:news>
  </url>
</urlset>""",
    "https://www.detik.com/sitemap.xml": _SITEMAP_INDEX_XML["DETIK"],
    "https://finance.detik.com/berita-ekonomi-bisnis/sitemap_news.xml": """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc>https://finance.detik.com/berita-ekonomi-bisnis/d-123456/bank-sentral-tahan-suku-bunga</loc>
    <news:news>
      <news:publication_date>2026-12-19T09:06:00+00:00</news:publication_date>
      <news:title>Bank Sentral Tahan Suku Bunga Acuan 6 Persen</news:title>
    </news:news>
  </url>
</urlset>""",
    "https://www.cnbcindonesia.com/sitemap.xml": _SITEMAP_INDEX_XML["CNBC"],
    "https://www.cnbcindonesia.com/market/sitemap_news.xml": """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc>https://www.cnbcindonesia.com/market/20261219090700-17-999/ihsg-dibuka-menguat</loc>
    <news:news>
      <news:publication_date>2026-12-19T09:07:00+07:00</news:publication_date>
      <news:title>IHSG Dibuka Menguat Didorong Saham Perbankan</news:title>
    </news:news>
  </url>
</urlset>""",
    "https://www.bloombergtechnoz.com/sitemap.xml": _SITEMAP_INDEX_XML["BLOOMBERGTECHNOZ"],
    "https://www.bloombergtechnoz.com/sitemap-market.xml": """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url>
    <loc>https://www.bloombergtechnoz.com/detail-news/77777/rupiah-menguat-pagi-ini</loc>
    <news:news>
      <news:publication_date>2026-12-19T09:08:00+07:00</news:publication_date>
      <news:title>Rupiah Menguat Pagi Ini Usai Keputusan Suku Bunga</news:title>
    </news:news>
  </url>
</urlset>""",
    "https://www.antaranews.com/rss/terkini.xml": """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>Pemerintah Umumkan Kebijakan Fiskal Baru 2027</title>
    <link>https://www.antaranews.com/berita/44444/kebijakan-fiskal-baru</link>
    <guid>https://www.antaranews.com/berita/44444/kebijakan-fiskal-baru</guid>
    <pubDate>Sat, 19 Dec 2026 09:09:00 +0700</pubDate>
  </item>
</channel></rss>""",
}


def test_ac1_strictly_five_originators_and_no_duplicate_adr037_poller():
    from newscrawler.core.fast_lane import FAST_LANE_SOURCES, validate_sources

    assert frozenset(FAST_LANE_SOURCES) == EXPECTED_ORIGINATORS
    assert len(FAST_LANE_SOURCES) == 5

    for rejected in ("INVESTORID", "EMITENNEWS", "WARTAEKONOMI", "KOMPAS", "IDXCHANNEL", "BERITASATU"):
        with pytest.raises(ValueError):
            validate_sources([rejected])


def test_ac1_poll_cycle_writes_only_fast_lane_tables_and_no_lock(tmp_path):
    from newscrawler.core.fast_lane import FetchResult, InMemoryFastLaneStore
    from scripts.run_fast_lane_poller import FastLanePoller

    def mock_fetcher(url: str) -> FetchResult:
        if url in _MOCK_RESPONSES:
            return FetchResult(status_code=200, text=_MOCK_RESPONSES[url], headers={})
        return FetchResult(status_code=200, text="<rss><channel></channel></rss>", headers={})

    store = InMemoryFastLaneStore()
    now = datetime(2026, 12, 19, 9, 10, 0, tzinfo=WIB)
    log_path = tmp_path / "fast_lane.jsonl"
    lock_file = REPO_ROOT / ".scheduled_crawl.lock"
    lock_existed_before = lock_file.exists()

    poller = FastLanePoller(
        store=store,
        fetcher=mock_fetcher,
        clock=lambda: now,
        log_path=log_path,
    )
    summary = poller.run_once()

    assert set(summary["sources_polled"]) == EXPECTED_ORIGINATORS
    assert summary["items_inserted"] == 5
    assert set(store.tables_written) == {"fast_lane_items", "fast_lane_stories"}
    for forbidden in ("sitemaps", "articles", "chunks", "qdrant"):
        assert forbidden not in store.tables_written

    assert lock_file.exists() == lock_existed_before

    # KONTAN and DETIK share the "Bank Sentral Tahan Suku Bunga Acuan" story and merge
    assert len(store.items) == 5
    assert len(store.stories) == 4
    detik_item = next(i for i in store.items.values() if i.source == "DETIK")
    assert detik_item.published_at == datetime(2026, 12, 19, 9, 6, 0, tzinfo=WIB)


def test_ac1_zero_ml_imports():
    script = """
import json, sys
from datetime import datetime, timedelta, timezone
from newscrawler.core.fast_lane import FetchResult, InMemoryFastLaneStore
from scripts.run_fast_lane_poller import FastLanePoller
import scripts.check_fast_lane_lag

store = InMemoryFastLaneStore()
poller = FastLanePoller(
    store=store,
    fetcher=lambda url: FetchResult(200, "<sitemapindex></sitemapindex>", {}),
    clock=lambda: datetime(2026, 12, 19, 9, 0, tzinfo=timezone(timedelta(hours=7))),
)
poller.run_once()

forbidden = ("torch", "sentence_transformers", "faiss")
loaded = [m for m in sys.modules if any(m == f or m.startswith(f + ".") for f in forbidden)]
lock_mod = "newscrawler.tools.run_lock" in sys.modules
print(json.dumps({"forbidden_loaded": loaded, "run_lock_loaded": lock_mod}))
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    assert data["forbidden_loaded"] == []
    assert data["run_lock_loaded"] is False


def test_ac2_wib_schedule_cadence():
    from newscrawler.core.fast_lane import cadence_seconds, is_in_active_window

    cases = [
        (datetime(2026, 12, 19, 6, 29, tzinfo=WIB), False, None),
        (datetime(2026, 12, 19, 6, 30, tzinfo=WIB), True, 900),
        (datetime(2026, 12, 19, 6, 59, tzinfo=WIB), True, 900),
        (datetime(2026, 12, 19, 7, 0, tzinfo=WIB), True, 300),
        (datetime(2026, 12, 19, 12, 15, tzinfo=WIB), True, 300),
        (datetime(2026, 12, 19, 17, 29, tzinfo=WIB), True, 300),
        (datetime(2026, 12, 19, 17, 30, tzinfo=WIB), True, 900),
        (datetime(2026, 12, 19, 19, 59, tzinfo=WIB), True, 900),
        (datetime(2026, 12, 19, 20, 0, tzinfo=WIB), False, None),
        # UTC 02:00 == WIB 09:00 -> 5-min cadence
        (datetime(2026, 12, 19, 2, 0, tzinfo=timezone.utc), True, 300),
    ]
    for dt, active, expected_cadence in cases:
        assert is_in_active_window(dt) is active, f"failed active check for {dt}"
        assert cadence_seconds(dt) == expected_cadence, f"failed cadence for {dt}"


def test_ac2_http_429_retry_after_per_source_backoff(tmp_path):
    from newscrawler.core.fast_lane import FetchResult, InMemoryFastLaneStore
    from scripts.run_fast_lane_poller import FastLanePoller

    current_time = [datetime(2026, 12, 19, 10, 0, 0, tzinfo=WIB)]
    calls: List[str] = []

    def mock_fetcher(url: str) -> FetchResult:
        calls.append(url)
        if "kontan.co.id" in url and current_time[0] == datetime(2026, 12, 19, 10, 0, 0, tzinfo=WIB):
            return FetchResult(status_code=429, text="Too Many Requests", headers={"Retry-After": "180"})
        if url in _MOCK_RESPONSES:
            return FetchResult(status_code=200, text=_MOCK_RESPONSES[url], headers={})
        return FetchResult(status_code=200, text="<rss><channel></channel></rss>", headers={})

    store = InMemoryFastLaneStore()
    poller = FastLanePoller(
        store=store,
        fetcher=mock_fetcher,
        clock=lambda: current_time[0],
        log_path=tmp_path / "backoff.jsonl",
    )

    s1 = poller.run_once()
    assert s1["http_429_count"] >= 1
    assert "KONTAN" in s1["backed_off_sources"]

    # 60s later: KONTAN must still be skipped, other 4 sources must still poll
    calls.clear()
    current_time[0] = datetime(2026, 12, 19, 10, 1, 0, tzinfo=WIB)
    s2 = poller.run_once()
    assert not any("kontan.co.id" in u for u in calls)
    assert "KONTAN" in s2["skipped_backoff_sources"]
    assert set(s2["sources_polled"]) == EXPECTED_ORIGINATORS - {"KONTAN"}

    # 181s after the 429: KONTAN resumes
    calls.clear()
    current_time[0] = datetime(2026, 12, 19, 10, 3, 1, tzinfo=WIB)
    s3 = poller.run_once()
    assert any("kontan.co.id" in u for u in calls)
    assert "KONTAN" in s3["sources_polled"]


def test_ac2_peak_rss_under_200mb():
    script = """
import json, os, psutil
from datetime import datetime, timedelta, timezone
from newscrawler.core.fast_lane import FetchResult, InMemoryFastLaneStore
from scripts.run_fast_lane_poller import FastLanePoller

WIB = timezone(timedelta(hours=7))
t = [datetime(2026, 12, 19, 9, 0, 0, tzinfo=WIB)]
store = InMemoryFastLaneStore()
poller = FastLanePoller(
    store=store,
    fetcher=lambda url: FetchResult(200, "<sitemapindex></sitemapindex>", {}),
    clock=lambda: t[0],
)
peak_mb = 0.0
proc = psutil.Process(os.getpid())
for _ in range(3):
    poller.run_once()
    rss_mb = proc.memory_info().rss / (1024 * 1024)
    if rss_mb > peak_mb:
        peak_mb = rss_mb
    t[0] += timedelta(minutes=5)
print(json.dumps({"peak_rss_mb": round(peak_mb, 2)}))
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    assert data["peak_rss_mb"] < 200.0, f"Peak RSS {data['peak_rss_mb']} MB >= 200 MB"


def test_ac3_lag_checker_computes_p90_blocks_and_lock_collisions():
    from newscrawler.core.fast_lane import compute_lag_report

    base = datetime(2026, 12, 19, 10, 0, 0, tzinfo=WIB)
    items = [
        {"source": "KONTAN", "published_at": base, "first_seen_at": base + timedelta(minutes=4)},
        {"source": "DETIK", "published_at": base, "first_seen_at": base + timedelta(minutes=6)},
        {"source": "ANTARANEWS", "published_at": base, "first_seen_at": base + timedelta(minutes=8)},
        {"source": "CNBC", "published_at": base, "first_seen_at": base + timedelta(minutes=10)},
        {"source": "BLOOMBERGTECHNOZ", "published_at": base, "first_seen_at": base + timedelta(minutes=12)},
    ]
    ok = compute_lag_report(items, poll_events=[{"status_code": 200}], lock_collisions=0)
    assert ok.passed is True
    assert ok.p90_minutes <= 30.0
    assert ok.block_count == 0
    assert ok.lock_collisions == 0

    slow_items = items + [
        {"source": "KONTAN", "published_at": base, "first_seen_at": base + timedelta(minutes=45)},
        {"source": "DETIK", "published_at": base, "first_seen_at": base + timedelta(minutes=50)},
    ]
    fail_lag = compute_lag_report(slow_items, poll_events=[{"status_code": 200}], lock_collisions=0)
    assert fail_lag.passed is False
    assert fail_lag.p90_minutes > 30.0

    fail_block = compute_lag_report(items, poll_events=[{"status_code": 429}, {"status_code": 403}], lock_collisions=0)
    assert fail_block.passed is False
    assert fail_block.block_count == 2

    fail_lock = compute_lag_report(items, poll_events=[{"status_code": 200}], lock_collisions=1)
    assert fail_lock.passed is False
    assert fail_lock.lock_collisions == 1
