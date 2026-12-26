"""Unified top-5 originator fast-lane functional core (OPS-86 / ADR-045, superseding ADR-037)."""
import codecs
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import math
import re
from typing import Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple
import xml.etree.ElementTree as ET

from newscrawler.core.ticker_badges import is_paywall_url
from newscrawler.domain.utils.date_time_reader import parse_published_at

WIB = timezone(timedelta(hours=7))

ACTIVE_START_HM = (6, 30)
ACTIVE_END_HM = (20, 0)
PEAK_START_HM = (7, 0)
PEAK_END_HM = (17, 30)
PEAK_CADENCE_SECONDS = 300
OFFPEAK_CADENCE_SECONDS = 900

DEFAULT_RETRY_AFTER_SECONDS = 60.0
MAX_RETRY_AFTER_SECONDS = 3600.0
STORY_MERGE_JACCARD_THRESHOLD = 0.45
STORY_MERGE_WINDOW_HOURS = 24
LAG_P90_LIMIT_MINUTES = 30.0


@dataclass(frozen=True)
class OriginatorConfig:
    name: str
    mode: str
    entry_urls: Tuple[str, ...]


ORIGINATOR_CONFIGS: Dict[str, OriginatorConfig] = {
    "KONTAN": OriginatorConfig(
        name="KONTAN",
        mode="sitemap_index",
        entry_urls=("https://www.kontan.co.id/sitemap.xml",),
    ),
    "DETIK": OriginatorConfig(
        name="DETIK",
        mode="sitemap_index",
        entry_urls=("https://www.detik.com/sitemap.xml",),
    ),
    "ANTARANEWS": OriginatorConfig(
        name="ANTARANEWS",
        mode="rss_list",
        entry_urls=(
            "https://www.antaranews.com/rss/terkini.xml",
            "https://www.antaranews.com/rss/top-news.xml",
            "https://www.antaranews.com/rss/ekonomi-finansial.xml",
            "https://www.antaranews.com/rss/ekonomi-bisnis.xml",
            "https://www.antaranews.com/rss/ekonomi-bursa.xml",
        ),
    ),
    "CNBC": OriginatorConfig(
        name="CNBC",
        mode="sitemap_index",
        entry_urls=("https://www.cnbcindonesia.com/sitemap.xml",),
    ),
    "BLOOMBERGTECHNOZ": OriginatorConfig(
        name="BLOOMBERGTECHNOZ",
        mode="sitemap_index",
        entry_urls=("https://www.bloombergtechnoz.com/sitemap.xml",),
    ),
}

FAST_LANE_SOURCES: Tuple[str, ...] = tuple(ORIGINATOR_CONFIGS.keys())

_KONTAN_SKIP_SUBSTRINGS = (
    "insight",
    "edsus",
    "exportexpert",
    "kilaskementerian",
    "kilaskorporasi",
    "pialaeropa",
)
# OPS-94 (#732): listed in KONTAN's sitemap index but broken on KONTAN's side (live 2026-12-25):
# tv answers 404; pressrelease answers 302 to 'https://.kontan.co.id/news/' (LocationParseError).
# The full crawl still requests both and reports them as gone (SRC-58).
_KONTAN_DEAD_HOSTS = (
    "//tv.kontan.co.id/",
    "//pressrelease.kontan.co.id/",
)
_DETIK_BRANCH_RE = re.compile(r"https?://([a-z0-9-]+\.detik\.com)/(.+)/sitemap_news\.xml$")
_DETIK_UTC_LABEL_RE = re.compile(r"\+00:00$")
_CNBC_BRANCH_RE = re.compile(r"https?://www\.cnbcindonesia\.com/([^/]+)/.*sitemap_news")
_BBT_CHILD_RE = re.compile(r"/sitemap-([a-z0-9_]+)\.xml$")
_BBT_SKIP_BRANCHES = frozenset({"web", "images", "tag", "z_zone", "infografis"})
_ANTARA_FEED_RE = re.compile(r"/rss/([a-z0-9-]+)\.xml$")

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_ID_STOPWORDS = frozenset({
    "yang", "dan", "di", "ke", "dari", "ini", "itu", "untuk", "pada", "dengan",
    "oleh", "akan", "telah", "sudah", "bisa", "atau", "juga", "dalam", "ada",
    "atas", "bagi", "saat", "usai", "kata", "tak", "tidak", "jadi", "baru",
    "hari", "ini", "tahun", "persen", "level", "rp", "idr", "usd",
})


@dataclass(frozen=True)
class FetchResult:
    status_code: int
    text: str
    headers: Mapping[str, str] = field(default_factory=dict)
    error: Optional[str] = None


@dataclass(frozen=True)
class FastLaneFeedItem:
    source: str
    link: str
    headline: str
    category: Optional[str]
    published_at: Optional[datetime]
    first_seen_at: datetime
    is_paywall: bool = False
    tickers: Tuple[str, ...] = ()
    badges: Tuple[str, ...] = ()


@dataclass
class FastLaneStoryRecord:
    story_id: int
    story_key: str
    canonical_headline: str
    primary_item_id: Optional[int]
    sources: List[str]
    item_count: int
    first_seen_at: datetime
    last_seen_at: datetime


@dataclass(frozen=True)
class LagReport:
    sample_count: int
    p50_minutes: Optional[float]
    p90_minutes: Optional[float]
    p95_minutes: Optional[float]
    block_count: int
    lock_collisions: int
    per_source: Dict[str, Dict[str, Optional[float]]]
    passed: bool


def validate_sources(sources: Optional[Sequence[str]]) -> Tuple[str, ...]:
    if not sources:
        return FAST_LANE_SOURCES
    normalised: List[str] = []
    for raw in sources:
        name = (raw or "").strip().upper()
        if name not in ORIGINATOR_CONFIGS:
            raise ValueError(
                f"Source {raw!r} is not in the unified top-5 fast-lane set {FAST_LANE_SOURCES}"
            )
        if name not in normalised:
            normalised.append(name)
    return tuple(normalised)


def to_wib(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=WIB)
    return dt.astimezone(WIB)


def is_in_active_window(dt: datetime) -> bool:
    wib_dt = to_wib(dt)
    hm = (wib_dt.hour, wib_dt.minute)
    return ACTIVE_START_HM <= hm < ACTIVE_END_HM


def cadence_seconds(dt: datetime) -> Optional[int]:
    wib_dt = to_wib(dt)
    hm = (wib_dt.hour, wib_dt.minute)
    if not (ACTIVE_START_HM <= hm < ACTIVE_END_HM):
        return None
    if PEAK_START_HM <= hm < PEAK_END_HM:
        return PEAK_CADENCE_SECONDS
    return OFFPEAK_CADENCE_SECONDS


def seconds_until_next_active_window(dt: datetime) -> float:
    wib_dt = to_wib(dt)
    if is_in_active_window(wib_dt):
        return 0.0
    target = wib_dt.replace(hour=ACTIVE_START_HM[0], minute=ACTIVE_START_HM[1], second=0, microsecond=0)
    if target <= wib_dt:
        target += timedelta(days=1)
    return max(1.0, (target - wib_dt).total_seconds())


def parse_retry_after(
    header_value: Optional[str],
    now: datetime,
    default_seconds: float = DEFAULT_RETRY_AFTER_SECONDS,
    max_seconds: float = MAX_RETRY_AFTER_SECONDS,
) -> float:
    if not header_value:
        return default_seconds
    raw = str(header_value).strip()
    if not raw:
        return default_seconds
    try:
        delay = float(raw)
        return max(0.0, min(delay, max_seconds))
    except ValueError:
        pass
    try:
        target = parsedate_to_datetime(raw)
        if target.tzinfo is None:
            target = target.replace(tzinfo=timezone.utc)
        now_aware = to_wib(now)
        delay = (target - now_aware).total_seconds()
        return max(0.0, min(delay, max_seconds))
    except (TypeError, ValueError, OverflowError):
        return default_seconds


class SourceBackoffTracker:
    def __init__(self) -> None:
        self._backoff_until: Dict[str, datetime] = {}
        self._consecutive_429: Dict[str, int] = {}

    def record_429(
        self,
        source: str,
        now: datetime,
        retry_after_header: Optional[str] = None,
    ) -> datetime:
        now_wib = to_wib(now)
        streak = self._consecutive_429.get(source, 0) + 1
        self._consecutive_429[source] = streak
        if retry_after_header:
            delay = parse_retry_after(retry_after_header, now_wib)
        else:
            delay = min(DEFAULT_RETRY_AFTER_SECONDS * (2 ** (streak - 1)), MAX_RETRY_AFTER_SECONDS)
        until = now_wib + timedelta(seconds=delay)
        self._backoff_until[source] = until
        return until

    def record_success(self, source: str) -> None:
        self._consecutive_429[source] = 0
        self._backoff_until.pop(source, None)

    def is_backed_off(self, source: str, now: datetime) -> bool:
        until = self._backoff_until.get(source)
        if until is None:
            return False
        return to_wib(now) < until

    def remaining_seconds(self, source: str, now: datetime) -> float:
        until = self._backoff_until.get(source)
        if until is None:
            return 0.0
        return max(0.0, (until - to_wib(now)).total_seconds())


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1].lower()
    return tag.lower()


def _child_text(elem: ET.Element, target_local: str) -> Optional[str]:
    for child in elem:
        if _local_tag(child.tag) == target_local:
            text = (child.text or "").strip()
            if text:
                return text
    return None


def _descendant_text(elem: ET.Element, target_local: str) -> Optional[str]:
    for node in elem.iter():
        if _local_tag(node.tag) == target_local:
            text = (node.text or "").strip()
            if text:
                return text
    return None


def is_feed_body(text: str) -> bool:
    """True when a fetched body parses as XML that is not an HTML page. A valid empty sitemap or feed is one;
    a 200 error or block page is not (OPS-95)."""
    try:
        root = ET.fromstring((text or "").encode("utf-8"))
    except ET.ParseError:
        return False
    return _local_tag(root.tag) != "html"


def repair_feed_text(text: str, content: bytes) -> str:
    """OPS-97: the parsers read the client's decoded text. Where that is no XML but the bytes are (byte-order
    mark, UTF-16, space before the declaration), the document written out again from the bytes. A body whose
    text parses today is returned as it is."""
    try:
        if is_feed_body(text):
            return text
        root = ET.fromstring((content or b"").removeprefix(codecs.BOM_UTF8).lstrip())
    except (ET.ParseError, LookupError, ValueError):  # the last two: an encoding the parser does not have
        return text
    return text if _local_tag(root.tag) == "html" else ET.tostring(root, encoding="unicode")


def parse_sitemap_index(xml_text: str, source: str) -> Dict[str, str]:
    if not xml_text or not xml_text.strip():
        return {}
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        return {}

    branches: Dict[str, str] = {}
    for elem in root.iter():
        if _local_tag(elem.tag) != "sitemap":
            continue
        loc = _child_text(elem, "loc")
        if not loc:
            continue
        branch = _classify_branch(source, loc)
        if branch is not None:
            branches[branch] = loc
    return branches


def _classify_branch(source: str, loc: str) -> Optional[str]:
    if source == "KONTAN":
        if any(skip in loc for skip in _KONTAN_SKIP_SUBSTRINGS):
            return None
        if "/news/" not in loc or any(host in loc for host in _KONTAN_DEAD_HOSTS):
            return None
        branch = re.sub(r"(.*)(//)(.*)(\.kontan)(.*)", r"\3", loc)
        if branch == "www":
            branch = re.sub(r"(https://www\.kontan\.co\.id/)(.*)(/news/sitemap\.xml)", r"\2", loc).strip()
        return branch or "news"
    if source == "DETIK":
        if "sitemap_news" not in loc:
            return None
        m = _DETIK_BRANCH_RE.match(loc)
        # OPS-93: host + path, because paths such as "berita" repeat across detik.com hosts.
        return f"{m.group(1).strip()}/{m.group(2).strip()}" if m else None
    if source == "CNBC":
        if "sitemap_news" not in loc:
            return None
        m = _CNBC_BRANCH_RE.match(loc)
        return m.group(1).strip() if m else "news"
    if source == "BLOOMBERGTECHNOZ":
        m = _BBT_CHILD_RE.search(loc)
        if m and m.group(1) not in _BBT_SKIP_BRANCHES:
            return m.group(1)
        return None
    return None


def _parse_source_published_at(source: str, raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    text = raw.strip()
    if source == "DETIK":
        # SRC-66 (#547): DETIK labels WIB wall-clock timestamps as +00:00.
        text = _DETIK_UTC_LABEL_RE.sub("+07:00", text)
    return parse_published_at(text)


def parse_news_sitemap(
    xml_text: str,
    source: str,
    first_seen_at: datetime,
    category: Optional[str] = None,
) -> List[FastLaneFeedItem]:
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        return []

    seen_wib = to_wib(first_seen_at)
    items: List[FastLaneFeedItem] = []
    for elem in root.iter():
        if _local_tag(elem.tag) != "url":
            continue
        link = _child_text(elem, "loc")
        headline = _descendant_text(elem, "title")
        if not link or not headline:
            continue
        pub_raw = _descendant_text(elem, "publication_date") or _child_text(elem, "lastmod")
        published_at = _parse_source_published_at(source, pub_raw)
        items.append(
            FastLaneFeedItem(
                source=source,
                link=link,
                headline=" ".join(headline.split()),
                category=category,
                published_at=published_at,
                first_seen_at=seen_wib,
                is_paywall=is_paywall_url(link),
            )
        )
    return items


def parse_rss_feed(
    xml_text: str,
    source: str,
    first_seen_at: datetime,
    feed_url: str = "",
) -> List[FastLaneFeedItem]:
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        return []

    category = None
    m = _ANTARA_FEED_RE.search(feed_url or "")
    if m:
        category = m.group(1)

    seen_wib = to_wib(first_seen_at)
    items: List[FastLaneFeedItem] = []
    for elem in root.iter():
        if _local_tag(elem.tag) != "item":
            continue
        link = _child_text(elem, "guid") or _child_text(elem, "link")
        headline = _child_text(elem, "title")
        if not link or not headline:
            continue
        pub_raw = _child_text(elem, "pubdate")
        published_at = parse_published_at(pub_raw) if pub_raw else None
        items.append(
            FastLaneFeedItem(
                source=source,
                link=link,
                headline=" ".join(headline.split()),
                category=category,
                published_at=published_at,
                first_seen_at=seen_wib,
                is_paywall=is_paywall_url(link),
            )
        )
    return items


def normalize_title_tokens(headline: str) -> FrozenSet[str]:
    tokens = _TOKEN_RE.findall((headline or "").lower())
    return frozenset(t for t in tokens if len(t) > 1 and t not in _ID_STOPWORDS)


def title_jaccard(a: str, b: str) -> float:
    ta = normalize_title_tokens(a)
    tb = normalize_title_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def make_story_key(headline: str, seen_at: datetime) -> str:
    tokens = sorted(normalize_title_tokens(headline))
    day = to_wib(seen_at).strftime("%Y%m%d")
    raw = f"{day}|{' '.join(tokens)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:24]


def find_matching_story(
    headline: str,
    seen_at: datetime,
    recent_stories: Sequence[FastLaneStoryRecord],
    threshold: float = STORY_MERGE_JACCARD_THRESHOLD,
) -> Optional[FastLaneStoryRecord]:
    cutoff = to_wib(seen_at) - timedelta(hours=STORY_MERGE_WINDOW_HOURS)
    best_story: Optional[FastLaneStoryRecord] = None
    best_score = 0.0
    for story in recent_stories:
        if to_wib(story.first_seen_at) < cutoff:
            continue
        score = title_jaccard(headline, story.canonical_headline)
        if score >= threshold and score > best_score:
            best_score = score
            best_story = story
    return best_story


class StoryIndex:
    """Exact inverted index over story headlines (OPS-93).

    Returns the same story as find_matching_story over the same ordered list: the
    first story reaching the highest Jaccard >= threshold within the 24h window.
    Every story token is indexed. A match with Jaccard >= t shares at least
    ceil(t*|A|) tokens with the probe A, so at most |A|-ceil(t*|A|) of A's tokens
    are missing from it; probing the |A|-ceil(t*|A|)+1 tokens with the shortest
    posting lists therefore reaches every match. Candidates are scored exactly.
    """

    def __init__(self, stories: Sequence[FastLaneStoryRecord] = (), threshold: float = STORY_MERGE_JACCARD_THRESHOLD) -> None:
        self._threshold = threshold
        self._stories: List[FastLaneStoryRecord] = []
        self._tokens: List[FrozenSet[str]] = []
        self._postings: Dict[str, List[int]] = {}
        for story in stories:
            self.add(story)

    def add(self, story: FastLaneStoryRecord) -> None:
        ordinal = len(self._stories)
        tokens = normalize_title_tokens(story.canonical_headline)
        self._stories.append(story)
        self._tokens.append(tokens)
        for tok in tokens:
            self._postings.setdefault(tok, []).append(ordinal)

    def find(self, headline: str, seen_at: datetime) -> Optional[FastLaneStoryRecord]:
        tokens = normalize_title_tokens(headline)
        if not tokens:
            return None
        cutoff = to_wib(seen_at) - timedelta(hours=STORY_MERGE_WINDOW_HOURS)
        candidates: Set[int] = set()
        n = len(tokens)
        probe_count = n - int(math.ceil(self._threshold * n - 1e-9)) + 1
        empty: List[int] = []
        rarest = sorted(tokens, key=lambda t: len(self._postings.get(t, empty)))[:max(1, probe_count)]
        for tok in rarest:
            candidates.update(self._postings.get(tok, empty))
        best: Optional[FastLaneStoryRecord] = None
        best_score = 0.0
        for ordinal in sorted(candidates):
            story = self._stories[ordinal]
            if to_wib(story.first_seen_at) < cutoff:
                continue
            other = self._tokens[ordinal]
            score = len(tokens & other) / float(len(tokens | other))
            if score >= self._threshold and score > best_score:
                best_score = score
                best = story
        return best


class InMemoryFastLaneStore:
    def __init__(self) -> None:
        self.items: Dict[str, FastLaneFeedItem] = {}
        self.item_story_ids: Dict[str, int] = {}
        self.stories: Dict[int, FastLaneStoryRecord] = {}
        self.tables_written: Set[str] = set()
        self._next_story_id = 1
        self._next_item_id = 1
        self._index = StoryIndex()

    def save_items(self, items: Sequence[FastLaneFeedItem]) -> int:
        inserted = 0
        for item in items:
            if item.link in self.items:
                continue
            item_id = self._next_item_id
            self._next_item_id += 1
            story = self._index.find(item.headline, item.first_seen_at)
            if story is None:
                story_id = self._next_story_id
                self._next_story_id += 1
                story = FastLaneStoryRecord(
                    story_id=story_id,
                    story_key=make_story_key(item.headline, item.first_seen_at),
                    canonical_headline=item.headline,
                    primary_item_id=item_id,
                    sources=[item.source],
                    item_count=1,
                    first_seen_at=item.first_seen_at,
                    last_seen_at=item.first_seen_at,
                )
                self.stories[story_id] = story
                self._index.add(story)
            else:
                story.item_count += 1
                if item.source not in story.sources:
                    story.sources.append(item.source)
                if item.first_seen_at > story.last_seen_at:
                    story.last_seen_at = item.first_seen_at
            self.tables_written.add("fast_lane_stories")
            self.items[item.link] = item
            self.item_story_ids[item.link] = story.story_id
            self.tables_written.add("fast_lane_items")
            inserted += 1
        return inserted


def _percentile(sorted_vals: Sequence[float], pct: float) -> Optional[float]:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    rank = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = rank - lo
    return float(sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo]))


def active_window_lag_minutes(published_at: datetime, first_seen_at: datetime) -> float:
    """Lag from the moment the poller could first see the item (OPS-86 AC3, owner 2026-12-24).

    lag = first_seen_at - max(published_at, start of the active window first_seen_at falls in);
    the window start is the latest 06:30 WIB at or before first_seen_at, so overnight
    (20:00-06:30 WIB) time is not counted.
    """
    seen = to_wib(first_seen_at)
    start = seen.replace(hour=ACTIVE_START_HM[0], minute=ACTIVE_START_HM[1], second=0, microsecond=0)
    if start > seen:
        start -= timedelta(days=1)
    visible_from = max(to_wib(published_at), start)
    return max(0.0, (seen - visible_from).total_seconds() / 60.0)


def compute_lag_report(
    items: Iterable[Mapping[str, object]],
    poll_events: Iterable[Mapping[str, object]] = (),
    lock_collisions: int = 0,
    lag_p90_limit_min: float = LAG_P90_LIMIT_MINUTES,
    lag_fn=None,
) -> LagReport:
    all_lags: List[float] = []
    by_source: Dict[str, List[float]] = {s: [] for s in FAST_LANE_SOURCES}

    for row in items:
        pub = row.get("published_at")
        seen = row.get("first_seen_at")
        if not isinstance(pub, datetime) or not isinstance(seen, datetime):
            continue
        if lag_fn is None:
            lag_min = max(0.0, (to_wib(seen) - to_wib(pub)).total_seconds() / 60.0)
        else:
            lag_min = lag_fn(pub, seen)
        all_lags.append(lag_min)
        src = str(row.get("source") or "").upper()
        if src in by_source:
            by_source[src].append(lag_min)

    all_lags.sort()
    p50 = _percentile(all_lags, 50.0)
    p90 = _percentile(all_lags, 90.0)
    p95 = _percentile(all_lags, 95.0)

    block_count = 0
    for ev in poll_events:
        code = ev.get("status_code")
        if code in (403, 429):
            block_count += 1

    per_source: Dict[str, Dict[str, Optional[float]]] = {}
    for src, vals in by_source.items():
        vals.sort()
        per_source[src] = {
            "count": float(len(vals)),
            "p50_minutes": round(_percentile(vals, 50.0), 2) if vals else None,
            "p90_minutes": round(_percentile(vals, 90.0), 2) if vals else None,
        }

    passed = (
        len(all_lags) > 0
        and p90 is not None
        and p90 <= lag_p90_limit_min
        and block_count == 0
        and lock_collisions == 0
    )
    return LagReport(
        sample_count=len(all_lags),
        p50_minutes=round(p50, 2) if p50 is not None else None,
        p90_minutes=round(p90, 2) if p90 is not None else None,
        p95_minutes=round(p95, 2) if p95 is not None else None,
        block_count=block_count,
        lock_collisions=lock_collisions,
        per_source=per_source,
        passed=passed,
    )


def compute_active_lag_report(
    items: Iterable[Mapping[str, object]],
    poll_events: Iterable[Mapping[str, object]] = (),
    lock_collisions: int = 0,
    lag_p90_limit_min: float = LAG_P90_LIMIT_MINUTES,
) -> LagReport:
    """OPS-86 AC3 (owner 2026-12-24): same gate as compute_lag_report, lag excludes the overnight pause."""
    return compute_lag_report(
        items,
        poll_events=poll_events,
        lock_collisions=lock_collisions,
        lag_p90_limit_min=lag_p90_limit_min,
        lag_fn=active_window_lag_minutes,
    )
