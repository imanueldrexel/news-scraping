"""OPS-93 (#722) acceptance tests (frozen at the red commit)."""
import importlib.util
import json
import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import pytest
import requests
import urllib3.exceptions

from newscrawler.core.fast_lane import (
    WIB,
    FastLaneFeedItem,
    FastLaneStoryRecord,
    FetchResult,
    InMemoryFastLaneStore,
    find_matching_story,
    make_story_key,
    parse_sitemap_index,
)

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "run_fast_lane_poller.py"
_spec = importlib.util.spec_from_file_location("run_fast_lane_poller_ops93", _SCRIPT)
poller_mod = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = poller_mod
_spec.loader.exec_module(poller_mod)

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=WIB)


# ---------------------------------------------------------------- AC1
@pytest.mark.parametrize(
    "exc",
    [
        urllib3.exceptions.LocationParseError("https://.kontan.co.id/news/"),
        RuntimeError("boom"),
        ValueError("odd"),
    ],
)
def test_ac1_http_fetch_swallows_non_request_exceptions(exc):
    assert not isinstance(exc, requests.RequestException)
    with mock.patch.object(poller_mod.requests, "get", side_effect=exc):
        res = poller_mod.http_fetch("https://pressrelease.kontan.co.id/news/sitemap.xml")
    assert isinstance(res, FetchResult)
    assert res.status_code == 0
    assert res.error


# ---------------------------------------------------------------- AC2
def _item(source, n):
    return FastLaneFeedItem(
        source=source,
        link=f"https://{source.lower()}.example/a{n}",
        headline=f"Unique {source} headline number{n} alpha{n}",
        category="x",
        published_at=NOW,
        first_seen_at=NOW,
    )


class _Poller(poller_mod.FastLanePoller):
    def _poll_source(self, source, now, events):
        if source == "KONTAN":
            raise RuntimeError("kontan exploded")
        events.append({"ts": now.isoformat(), "source": source, "url": "u", "status_code": 200})
        return [_item(source, 1), _item(source, 2)], 0, 0


def test_ac2_one_source_raising_does_not_lose_the_cycle(tmp_path):
    store = InMemoryFastLaneStore()
    log = tmp_path / "log.jsonl"
    p = _Poller(store=store, log_path=log, clock=lambda: NOW)
    summary = p.run_once()
    assert len(p.sources) == 5
    assert "KONTAN" in summary["failed_sources"]
    assert len(summary["failed_sources"]) == 1
    sources_in_store = {i.source for i in store.items.values()}
    assert sources_in_store == {"DETIK", "ANTARANEWS", "CNBC", "BLOOMBERGTECHNOZ"}
    assert len(store.items) == 8
    lines = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()]
    assert any(l.get("event") == "cycle_summary" for l in lines)
    assert any(l.get("source") == "CNBC" for l in lines)


def test_ac2_failed_sources_empty_when_all_ok(tmp_path):
    class Ok(poller_mod.FastLanePoller):
        def _poll_source(self, source, now, events):
            return [], 0, 0

    summary = Ok(store=InMemoryFastLaneStore(), log_path=tmp_path / "l.jsonl", clock=lambda: NOW).run_once()
    assert summary["failed_sources"] == []


# ---------------------------------------------------------------- AC3
_VOCAB = [f"kata{i}" for i in range(60)]


def _fixture_200():
    rng = random.Random(9322)
    items = []
    bases = [rng.sample(_VOCAB, 6) for _ in range(40)]
    for n in range(200):
        words = list(rng.choice(bases))
        if rng.random() < 0.6:
            words[rng.randrange(6)] = rng.choice(_VOCAB)
        if rng.random() < 0.3:
            words.append(rng.choice(_VOCAB))
        items.append(
            FastLaneFeedItem(
                source=rng.choice(["KONTAN", "DETIK", "CNBC"]),
                link=f"https://ex.example/{n}",
                headline=" ".join(words),
                category=None,
                published_at=None,
                first_seen_at=NOW + timedelta(minutes=n * 13),  # spans > 24h
            )
        )
    return items


def _brute_force(items):
    stories, assignment, next_id = [], {}, 1
    for it in items:
        s = find_matching_story(it.headline, it.first_seen_at, stories)
        if s is None:
            s = FastLaneStoryRecord(
                story_id=next_id,
                story_key=make_story_key(it.headline, it.first_seen_at),
                canonical_headline=it.headline,
                primary_item_id=None,
                sources=[it.source],
                item_count=1,
                first_seen_at=it.first_seen_at,
                last_seen_at=it.first_seen_at,
            )
            next_id += 1
            stories.append(s)
        else:
            s.item_count += 1
        assignment[it.link] = s.story_id
    return assignment


def test_ac3_merges_match_brute_force_on_frozen_fixture():
    items = _fixture_200()
    expected = _brute_force(items)
    assert len(set(expected.values())) < 200  # fixture really merges
    assert len(set(expected.values())) > 10
    store = InMemoryFastLaneStore()
    store.save_items(items)
    assert store.item_story_ids == expected


def test_ac3_25k_distinct_items_under_20s():
    items = [
        FastLaneFeedItem(
            source="DETIK",
            link=f"https://detik.example/{n}",
            headline=f"Berita pemerintah {n} tentang topik{n % 97} kejadian{n} wilayah{n % 13}",
            category=None,
            published_at=None,
            first_seen_at=NOW,
        )
        for n in range(25000)
    ]
    store = InMemoryFastLaneStore()
    t0 = time.perf_counter()
    store.save_items(items)
    elapsed = time.perf_counter() - t0
    assert len(store.items) == 25000
    assert elapsed < 20.0, elapsed


# ---------------------------------------------------------------- AC4
def _detik_index_fixture():
    rows = []
    hosts = ["news", "finance", "oto", "sport", "health", "travel", "hot", "inet", "food", "edu", "wolipop"]
    n = 0
    # 261 unique host+path entries; many paths repeat across hosts (the collision class)
    shared = ["berita", "sehat", "insight", "foto", "video", "terbaru", "internasional", "nusakini"]
    for h in hosts:
        for p in shared:
            rows.append(f"https://{h}.detik.com/{p}/sitemap_news.xml")
    while len(rows) < 261:
        rows.append(f"https://extra{n}.detik.com/unik-{n}/sitemap_news.xml")
        n += 1
    assert len(set(rows)) == 261
    return rows


def test_ac4_detik_branch_keys_do_not_collide():
    locs = _detik_index_fixture()
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<sitemap><loc>{u}</loc></sitemap>" for u in locs)
        + "</sitemapindex>"
    )
    branches = parse_sitemap_index(xml, "DETIK")
    assert len(branches) == 261
    assert set(branches.values()) == set(locs)
    assert "https://news.detik.com/berita/sitemap_news.xml" in branches.values()
    assert "https://oto.detik.com/berita/sitemap_news.xml" in branches.values()
