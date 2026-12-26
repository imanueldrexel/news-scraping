#!/usr/bin/env python3
"""OPS-86 (#691): Unified top-5 originator fast-lane sitemap/RSS poller (ADR-045 / ADR-037 isolated lane)."""
import argparse
from collections import Counter
from datetime import datetime, timedelta
import json
import logging
import os
from pathlib import Path
import sys
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
except Exception:
    pass

import psutil
import requests

from newscrawler.core.fast_lane import (
    FAST_LANE_SOURCES,
    ORIGINATOR_CONFIGS,
    STORY_MERGE_WINDOW_HOURS,
    WIB,
    FastLaneFeedItem,
    FastLaneStoryRecord,
    FetchResult,
    InMemoryFastLaneStore,
    SourceBackoffTracker,
    StoryIndex,
    cadence_seconds,
    is_feed_body,
    make_story_key,
    parse_news_sitemap,
    parse_rss_feed,
    repair_feed_text,
    parse_sitemap_index,
    seconds_until_next_active_window,
    to_wib,
    validate_sources,
)

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

DEFAULT_LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "fast_lane_poller.jsonl"
DEFAULT_TIMEOUT_S = 15.0
USER_AGENT = "NewsAggregatorFastLane/1.0 (+https://github.com/imanueldrexel/news-scraping)"


def http_fetch(url: str, timeout: float = DEFAULT_TIMEOUT_S) -> FetchResult:
    try:
        resp = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
        return FetchResult(
            status_code=resp.status_code,
            text=repair_feed_text(resp.text or "", resp.content),
            headers=dict(resp.headers),
        )
    except Exception as exc:  # OPS-93: urllib3 LocationParseError etc. are not RequestException
        return FetchResult(status_code=0, text="", headers={}, error=f"{type(exc).__name__}: {exc}")


def current_rss_mb() -> float:
    return psutil.Process(os.getpid()).memory_info().rss / (1024.0 * 1024.0)


def _connect_db():
    import psycopg2

    return psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=os.getenv("POSTGRES_DB_PORT", 5431),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


class PostgresFastLaneStore:
    def __init__(self, conn) -> None:
        self._conn = conn

    def _load_recent_stories(self, cur, reference_time: datetime) -> List[FastLaneStoryRecord]:
        cutoff = to_wib(reference_time) - timedelta(hours=STORY_MERGE_WINDOW_HOURS)
        cur.execute(
            """
            SELECT story_id, story_key, canonical_headline, primary_item_id,
                   sources, item_count, first_seen_at, last_seen_at
            FROM fast_lane_stories
            WHERE first_seen_at >= %s
            ORDER BY first_seen_at DESC
            """,
            (cutoff,),
        )
        rows = []
        for r in cur.fetchall():
            rows.append(
                FastLaneStoryRecord(
                    story_id=int(r[0]),
                    story_key=str(r[1]),
                    canonical_headline=str(r[2]),
                    primary_item_id=int(r[3]) if r[3] is not None else None,
                    sources=list(r[4] or []),
                    item_count=int(r[5]),
                    first_seen_at=r[6],
                    last_seen_at=r[7],
                )
            )
        return rows

    def save_items(self, items: Sequence[FastLaneFeedItem]) -> int:
        if not items:
            return 0
        inserted = 0
        with self._conn.cursor() as cur:
            recent_stories = self._load_recent_stories(cur, items[0].first_seen_at)
            index = StoryIndex(recent_stories)
            for item in items:
                cur.execute("SELECT 1 FROM fast_lane_items WHERE link = %s", (item.link,))
                if cur.fetchone() is not None:
                    continue

                story = index.find(item.headline, item.first_seen_at)
                if story is None:
                    story_key = make_story_key(item.headline, item.first_seen_at)
                    cur.execute(
                        """
                        INSERT INTO fast_lane_stories (
                            story_key, canonical_headline, sources, item_count, first_seen_at, last_seen_at
                        )
                        VALUES (%s, %s, %s::json, 1, %s, %s)
                        ON CONFLICT (story_key) DO UPDATE
                            SET item_count = fast_lane_stories.item_count + 1,
                                last_seen_at = GREATEST(fast_lane_stories.last_seen_at, EXCLUDED.last_seen_at)
                        RETURNING story_id
                        """,
                        (
                            story_key,
                            item.headline,
                            json.dumps([item.source]),
                            item.first_seen_at,
                            item.first_seen_at,
                        ),
                    )
                    story_id = int(cur.fetchone()[0])
                    story = FastLaneStoryRecord(
                        story_id=story_id,
                        story_key=story_key,
                        canonical_headline=item.headline,
                        primary_item_id=None,
                        sources=[item.source],
                        item_count=1,
                        first_seen_at=item.first_seen_at,
                        last_seen_at=item.first_seen_at,
                    )
                    index.add(story)
                else:
                    story_id = story.story_id
                    if item.source not in story.sources:
                        story.sources.append(item.source)
                    story.item_count += 1
                    if item.first_seen_at > story.last_seen_at:
                        story.last_seen_at = item.first_seen_at
                    cur.execute(
                        """
                        UPDATE fast_lane_stories
                        SET sources = %s::json,
                            item_count = %s,
                            last_seen_at = GREATEST(last_seen_at, %s)
                        WHERE story_id = %s
                        """,
                        (json.dumps(story.sources), story.item_count, item.first_seen_at, story_id),
                    )

                cur.execute(
                    """
                    INSERT INTO fast_lane_items (
                        story_id, source, link, headline, category,
                        published_at, first_seen_at, is_paywall, tickers, badges
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::json, %s::json)
                    ON CONFLICT (link) DO NOTHING
                    RETURNING item_id
                    """,
                    (
                        story_id,
                        item.source,
                        item.link,
                        item.headline,
                        item.category,
                        item.published_at,
                        item.first_seen_at,
                        item.is_paywall,
                        json.dumps(list(item.tickers)),
                        json.dumps(list(item.badges)),
                    ),
                )
                row = cur.fetchone()
                if row is not None:
                    item_id = int(row[0])
                    inserted += 1
                    if story.primary_item_id is None:
                        story.primary_item_id = item_id
                        cur.execute(
                            "UPDATE fast_lane_stories SET primary_item_id = %s WHERE story_id = %s AND primary_item_id IS NULL",
                            (item_id, story_id),
                        )
        self._conn.commit()
        return inserted


class FastLanePoller:
    def __init__(
        self,
        store,
        sources: Optional[Sequence[str]] = None,
        fetcher: Callable[[str], FetchResult] = http_fetch,
        clock: Callable[[], datetime] = lambda: datetime.now(WIB),
        sleeper: Callable[[float], None] = time.sleep,
        log_path: Optional[Path] = None,
    ) -> None:
        self.store = store
        self.sources = validate_sources(sources)
        self.fetcher = fetcher
        self.clock = clock
        self.sleeper = sleeper
        self.log_path = Path(log_path) if log_path is not None else None
        self.backoff = SourceBackoffTracker()

    def _append_events(self, events: Sequence[Dict[str, object]]) -> None:
        if not self.log_path or not events:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8", newline="\n") as f:
            for ev in events:
                f.write(json.dumps(ev, default=str) + "\n")

    def _poll_source(
        self,
        source: str,
        now: datetime,
        events: List[Dict[str, object]],
    ) -> Tuple[List[FastLaneFeedItem], int, int]:
        cfg = ORIGINATOR_CONFIGS[source]
        items: List[FastLaneFeedItem] = []
        count_429 = 0
        count_403 = 0

        def _fetch_checked(url: str) -> Optional[FetchResult]:
            nonlocal count_429, count_403
            res = self.fetcher(url)
            events.append({
                "ts": to_wib(now).isoformat(),
                "source": source,
                "url": url,
                "status_code": res.status_code,
                "error": res.error,
                "lock_collision": False,
            })
            if res.status_code == 429:
                count_429 += 1
                retry_hdr = None
                for k, v in (res.headers or {}).items():
                    if k.lower() == "retry-after":
                        retry_hdr = v
                        break
                self.backoff.record_429(source, now, retry_hdr)
                return None
            if res.status_code == 403:
                count_403 += 1
                return None
            if res.status_code != 200:
                return None
            if not is_feed_body(res.text):  # OPS-95: the parsers read it as an empty feed
                events[-1].update(bad_body=True, error="response is not an XML feed")
            return res

        if cfg.mode == "rss_list":
            any_ok = False
            for feed_url in cfg.entry_urls:
                res = _fetch_checked(feed_url)
                if res is None:
                    if self.backoff.is_backed_off(source, now):
                        break
                    continue
                any_ok = True
                items.extend(parse_rss_feed(res.text, source, now, feed_url=feed_url))
            if any_ok and not self.backoff.is_backed_off(source, now):
                self.backoff.record_success(source)
            return items, count_429, count_403

        idx_res = _fetch_checked(cfg.entry_urls[0])
        if idx_res is None:
            return items, count_429, count_403

        branches = parse_sitemap_index(idx_res.text, source)
        any_ok = True
        for branch_name, branch_url in branches.items():
            if self.backoff.is_backed_off(source, now):
                break
            b_res = _fetch_checked(branch_url)
            if b_res is None:
                continue
            items.extend(parse_news_sitemap(b_res.text, source, now, category=branch_name))

        if any_ok and not self.backoff.is_backed_off(source, now):
            self.backoff.record_success(source)
        return items, count_429, count_403

    def run_once(self) -> Dict[str, object]:
        now = to_wib(self.clock())
        events: List[Dict[str, object]] = []
        sources_polled: List[str] = []
        skipped_backoff: List[str] = []
        backed_off_after: List[str] = []
        failed_sources: List[str] = []
        collected: List[FastLaneFeedItem] = []
        total_429 = 0
        total_403 = 0

        for source in self.sources:
            if self.backoff.is_backed_off(source, now):
                skipped_backoff.append(source)
                continue
            sources_polled.append(source)
            try:
                src_items, c429, c403 = self._poll_source(source, now, events)
            except Exception as exc:  # OPS-93: one broken source must not lose the cycle
                logger.exception("Fast-lane source %s failed", source)
                failed_sources.append(source)
                events.append({
                    "ts": now.isoformat(),
                    "source": source,
                    "event": "source_failed",
                    "error": f"{type(exc).__name__}: {exc}",
                })
                continue
            collected.extend(src_items)
            total_429 += c429
            total_403 += c403
            if self.backoff.is_backed_off(source, now):
                backed_off_after.append(source)

        inserted = self.store.save_items(collected) if self.store is not None else 0
        rss_mb = round(current_rss_mb(), 2)
        # OPS-94: any non-200 fetch (OPS-95: or a 200 that is no feed), including ones that leave the source out of
        # failed_sources.
        failed_fetches = dict(Counter(
            e["source"] for e in events if e.get("status_code", 200) != 200 or e.get("bad_body")))
        events.append({
            "ts": now.isoformat(),
            "event": "cycle_summary",
            "sources_polled": sources_polled,
            "failed_sources": failed_sources,
            "failed_fetches": failed_fetches,
            "items_seen": len(collected),
            "items_inserted": inserted,
            "http_429_count": total_429,
            "http_403_count": total_403,
            "rss_mb": rss_mb,
            "lock_collision": False,
        })
        self._append_events(events)
        return {
            "ts": now.isoformat(),
            "sources_polled": sources_polled,
            "failed_sources": failed_sources,
            "failed_fetches": failed_fetches,
            "skipped_backoff_sources": skipped_backoff,
            "backed_off_sources": backed_off_after,
            "items_seen": len(collected),
            "items_inserted": inserted,
            "http_429_count": total_429,
            "http_403_count": total_403,
            "rss_mb": rss_mb,
        }

    def run_loop(self, max_cycles: Optional[int] = None) -> List[Dict[str, object]]:
        summaries: List[Dict[str, object]] = []
        cycles = 0
        while max_cycles is None or cycles < max_cycles:
            now = to_wib(self.clock())
            interval = cadence_seconds(now)
            if interval is None:
                wait_s = seconds_until_next_active_window(now)
                self.sleeper(wait_s)
                if max_cycles is not None:
                    cycles += 1
                continue
            summaries.append(self.run_once())
            cycles += 1
            if max_cycles is None or cycles < max_cycles:
                self.sleeper(float(interval))
        return summaries


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="OPS-86 unified top-5 originator fast-lane poller")
    parser.add_argument("--once", action="store_true", help="Run a single poll cycle and exit")
    parser.add_argument("--loop", action="store_true", help="Run scheduled WIB polling loop")
    parser.add_argument("--max-cycles", type=int, default=None, help="Optional max cycles for --loop")
    parser.add_argument("--sources", nargs="*", default=None, help=f"Subset of {FAST_LANE_SOURCES}")
    parser.add_argument("--dry-run", action="store_true", help="Poll and parse without writing to DB")
    parser.add_argument("--log-path", type=str, default=str(DEFAULT_LOG_PATH), help="JSONL telemetry log path")
    args = parser.parse_args(argv)

    sources = validate_sources(args.sources)
    conn = None
    try:
        if args.dry_run:
            store = InMemoryFastLaneStore()
        else:
            conn = _connect_db()
            store = PostgresFastLaneStore(conn)

        poller = FastLanePoller(
            store=store,
            sources=sources,
            log_path=Path(args.log_path),
        )
        if args.loop and not args.once:
            summaries = poller.run_loop(max_cycles=args.max_cycles)
            logger.info("Completed %d fast-lane cycle(s).", len(summaries))
        else:
            summary = poller.run_once()
            logger.info("Fast-lane cycle complete: %s", json.dumps(summary))
        return 0
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    sys.exit(main())
