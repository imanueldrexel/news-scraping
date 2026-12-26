"""The corpus line under the title and the portal list of the filter (SYS-101, SYS-100).

Both come from one cheap aggregate over `articles` (~0.3 s on 95k articles,
measured 2026-10-07), cached for CACHE_S so a page load costs nothing. A failed
query is cached briefly as "unknown": the page then shows the line without
numbers and only "Semua portal", never a zero that reads as an empty corpus.
"""
import logging
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

from sqlalchemy import text

from newscrawler.core import safe_log
from newscrawler.core.newsletter_copy import outlet

logger = logging.getLogger(__name__)

CACHE_S = 600
FAILURE_CACHE_S = 60
WIB = timedelta(hours=7)    # crawl_log timestamps are the DB container's NOW(), UTC


@dataclass(frozen=True)
class SiteStats:
    articles: Optional[int] = None
    portals: Optional[int] = None
    updated_wib: Optional[datetime] = None
    portal_options: Tuple[Tuple[str, str], ...] = ()     # (source value, outlet name), sorted by name
    rising_entities: Tuple = ()                          # SYS-267: cached rising EntityRow list
    active_portals: Optional[int] = None
    total_portals: Optional[int] = None


class SiteStatsCache:
    _PORTALS = text("""
        SELECT s.sources AS source, COUNT(*) AS n,
               MAX(s.posted_at) >= CAST(to_char(CURRENT_DATE - INTERVAL '7 days', 'YYYYMMDD') AS integer) AS active
        FROM articles a JOIN sitemaps s ON s.sitemap_id = a.sitemap_id
        GROUP BY s.sources
    """)
    # The last time new articles reached the store: the end of the latest completed article crawl.
    _UPDATED = text("""
        SELECT MAX(COALESCE(finished_at, started_at)) FROM crawl_log
        WHERE status = 'completed' AND task IN ('all', 'full_text')
    """)

    def __init__(self, client, clock=time.monotonic):
        self.client = client
        self._clock = clock
        self._lock = threading.Lock()
        self._value: Optional[SiteStats] = None
        self._expires = 0.0

    def get(self) -> SiteStats:
        with self._lock:
            if self._value is not None and self._clock() < self._expires:
                return self._value
        value, ttl = self._load()
        with self._lock:
            self._value, self._expires = value, self._clock() + ttl
        return value

    def _load(self) -> Tuple[SiteStats, float]:
        try:
            with self.client.get_session() as session:
                rows = session.execute(self._PORTALS).fetchall()
                updated = session.execute(self._UPDATED).scalar()
        except Exception as e:  # noqa: BLE001 -- the page renders without numbers
            logger.warning(f"Site stats unavailable: {safe_log.describe(e)}")
            return SiteStats(), FAILURE_CACHE_S
        counts: List[Tuple[str, int]] = [(r.source, r.n) for r in rows if r.source]
        total_portals = len(counts)
        active_portals = sum(1 for r in rows if r.source and bool(getattr(r, "active", True)))
        options = tuple(sorted(((s, outlet(s)) for s, _ in counts), key=lambda o: o[1].lower()))
        rising_rows: Tuple = ()
        try:
            from newscrawler.web import entity_pages
            rising_rows = tuple(entity_pages.rising(entity_pages.EntityStore(self.client), date.today()))
        except Exception as e:  # noqa: BLE001 -- corpus stats still render without the rising strip
            logger.warning(f"Rising entities unavailable: {safe_log.describe(e)}")
        return SiteStats(articles=sum(n for _, n in counts), portals=total_portals,
                         updated_wib=updated + WIB if updated else None, portal_options=options,
                         rising_entities=rising_rows, active_portals=active_portals,
                         total_portals=total_portals), CACHE_S
