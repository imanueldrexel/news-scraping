"""SYS-133 (#310, ADR-034): /entitas, the search and the cross-portal page of a person or an organisation.

`EntityStore` reads Postgres only, never FAISS. `search` and `page` turn its rows into what the templates show:
the mentions of the last WEEKS weeks, the latest HEADLINES articles that name the entity in the title or the first
two paragraphs (the L1 chunk), the rail, and for a listed company its KSEI holders, owner group and sector."""
import math
import re
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Dict, FrozenSet, List, NamedTuple, Optional, Sequence
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from newscrawler.core import comentions
from newscrawler.web.i18n import copy
from newscrawler.core.comentions import WINDOW_DAYS
from newscrawler.core.constants import ENTITY_RAIL, TIMELINE_ENABLED
from newscrawler.core.entity_central import is_central
from newscrawler.core.entity_central import names_pattern as _names_pattern  # SYS-259: the rule lives in core
from newscrawler.core.entity_normalizer import EntityNormalizer
from newscrawler.core.link_graph import Edge, build_groups
from newscrawler.core.newsletter_copy import outlet
from newscrawler.core.utils.utils import unescape_headline
from newscrawler.web.query_processor import safe_link

PAGE_TYPES = ("PERSON", "ORGANIZATION")     # a location has no page (ADR-034 §1)
RAIL_MODES = ("comention", "same_story")
SEARCH_LIMIT = 50
MERGE_HOPS = 10             # SYS-390: the most open merges a dead /entitas id is followed through
RISING_LIMIT = 10
RISING_RECENT_DAYS = 7      # ADR-039 / SYS-265: burst of the last week against the 28 days before it
RISING_BASE_DAYS = 28
RISING_FLOOR = 20           # articles this week an entity needs to be a candidate
RISING_CANDIDATES = 80      # rows the store returns, best score first, before eligibility and the one-name-per-story merge
RISING_POOL = 40            # eligible candidates the merge looks at
RISING_SHARE = 0.7          # this share of the smaller one's last-7-day articles makes two names one story
CARD_ENTITY_LIMIT = 4
WEEKS = 26
HEADLINES = 20
HEADLINE_SCAN = 300     # the latest articles of the entity searched for its name in the title or L1 chunk
RAIL_SIZE = 10
RAIL_LINKS = 20         # shared articles listed under one rail entry, newest first; the count shows them all
TIMELINE_PAGE_SIZE = 20
INSPECTOR_TIMELINE_LIMIT = 5
INSPECTOR_PAIR_LIMIT = 6
OMNI_LIMIT = 8
DISCOVERY_TABS = ("emiten", "makro")
LISTED_ISSUERS_LIMIT = 40
MACRO_LEADERS_LIMIT = 20
TIMELINE_OFF_FLAG = Path(__file__).resolve().parents[2] / "timeline_off.flag"

if ENTITY_RAIL not in RAIL_MODES:
    raise ValueError(f"ENTITY_RAIL={ENTITY_RAIL!r}; expected one of {RAIL_MODES}")


class ArticleRow(NamedTuple):
    sitemap_id: int
    headline: str
    link: str
    source: str
    posted_at: date
    l1_text: str


class EntityRow(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    mention_count: int
    ticker: Optional[str]


class RisingRow(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    ticker: Optional[str]
    r7: int                 # articles naming it in the last RISING_RECENT_DAYS days
    base: int               # ... in the RISING_BASE_DAYS days before that


class RisingContextRow(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    mention_count: int
    ticker: Optional[str]
    trigger_headline: str = ""


class ListedIssuerRow(NamedTuple):
    entity_id: int
    name: str
    ticker: str
    sector: str
    mention_count: int


class PairRow(NamedTuple):
    entity_id: int          # the other entity of the pair
    name: str
    entity_type: str
    n_articles: int


class HolderRow(NamedTuple):
    name: str
    stake_pct: float
    as_of: date


class AngleRow(NamedTuple):
    atom_key: str
    sitemap_id: int
    headline: str
    link: str
    source: str
    posted_at: date


class MomentRow(NamedTuple):
    event_id: int
    event_date: date
    first_date: date
    last_date: date
    label: Optional[str]
    n_articles: int
    n_outlets: int
    angles: tuple


class Page(NamedTuple):
    entity: EntityRow
    weeks: List[dict]       # {"start", "count", "height"}, oldest first
    headlines: List[dict]
    rail_mode: str
    pairs: List[dict]       # comention: {"entity_id", "name", "linked", "n", "articles"}
    stories: List[dict]     # same_story: {"judul", "articles"}
    listed: Optional[dict]  # {"ticker", "sector", "holders", "as_of", "group"} for a listed company;
    #                         a holder is {"name", "stake", "width"}, width its stake clamped to 0..100
    timeline: Optional[dict] = None


def search(store, q: str, kind: str = "") -> List[EntityRow]:
    """Persons and organisations whose name or alias contains `q`, most-mentioned first.

    `kind` (SYS-279) keeps PERSON or ORGANIZATION only; "" keeps both."""
    if not q.strip():
        return []
    rows = [r for r in store.search(q.strip()) if r.entity_type in PAGE_TYPES and kind in ("", r.entity_type)]
    return sorted(rows, key=lambda r: (-r.mention_count, r.name))[:SEARCH_LIMIT]


def omni_search(store, q: str, limit: int = OMNI_LIMIT) -> List[EntityRow]:
    """SYS-315: Postgres-only instant entity/IDX ticker matches for Cmd+K omni-router."""
    cleaned = q.strip()
    if not cleaned:
        return []
    upper = cleaned.upper()
    rows = search(store, cleaned)
    return sorted(rows, key=lambda r: (0 if (r.ticker or "").upper() == upper else 1, -r.mention_count, r.name))[:limit]


def _eligible(row: EntityRow, credited) -> bool:
    """SYS-244: canonical person/org eligible for discovery strips and source-card chips."""
    return (row.entity_type in PAGE_TYPES
            and row.entity_id not in credited
            and not (row.entity_type == "PERSON" and comentions.is_initials_only(row.name)))


def rising_score(r7: int, base: int) -> float:
    """SYS-267 (ADR-039): log of this week's daily rate over the base daily rate, weighted by ln(1 + r7)."""
    return (math.log(((r7 + 1) / RISING_RECENT_DAYS) / ((base + 1) / RISING_BASE_DAYS)) * math.log(1 + r7))


def _one_story(a: RisingRow, b: RisingRow, articles: Dict[int, set]) -> bool:
    """Names that contain one another, or that share RISING_SHARE of the smaller one's last-week articles."""
    if comentions._contained(comentions.norm_name(a.name), comentions.acronyms(a.name),
                             comentions.norm_name(b.name), comentions.acronyms(b.name)):
        return True
    sa, sb = articles.get(a.entity_id, set()), articles.get(b.entity_id, set())
    return bool(sa and sb) and len(sa & sb) / min(len(sa), len(sb)) >= RISING_SHARE


def rising(store, today: date, limit: int = RISING_LIMIT, kind: str = "") -> List[EntityRow]:
    """SYS-267: persons/organisations whose last week is a burst against the 28 days before it, one name per story.

    Empty when nothing reaches RISING_FLOOR; there is no all-time fallback (a standing name is not rising).
    `kind` (SYS-279) keeps one type after the story merge, before the limit."""
    credited = comentions.load_credited_source_ids()
    pool = [r for r in store.rising_entities(today)
            if r.r7 >= RISING_FLOOR and _eligible(EntityRow(r.entity_id, r.name, r.entity_type, r.r7, r.ticker), credited)]
    pool = sorted(pool, key=lambda r: (-rising_score(r.r7, r.base), r.entity_id))[:RISING_POOL]
    if not pool:
        return []
    articles = store.recent_article_ids([r.entity_id for r in pool], today)
    stories: List[RisingRow] = []       # the best scored name of each story, in score order
    for r in pool:
        if not any(_one_story(r, kept, articles) for kept in stories):
            stories.append(r)
    stories = [r for r in stories if kind in ("", r.entity_type)]
    return [EntityRow(r.entity_id, r.name, r.entity_type, r.r7, r.ticker) for r in stories[:limit]]


def rising_with_context(store, today: date, limit: int = RISING_LIMIT, kind: str = "") -> List[RisingContextRow]:
    """SYS-316: ADR-039 bursts enriched with latest 7d trigger headline (Postgres-only)."""
    rows = rising(store, today, limit=limit, kind=kind)
    if not rows:
        return []
    headlines: Dict[int, str] = {}
    if hasattr(store, "latest_headlines_for_entities"):
        headlines = store.latest_headlines_for_entities([r.entity_id for r in rows], today)
    return [
        RisingContextRow(r.entity_id, r.name, r.entity_type, r.mention_count, r.ticker, headlines.get(r.entity_id, ""))
        for r in rows
    ]


def listed_issuers(store, limit: int = LISTED_ISSUERS_LIMIT) -> List[ListedIssuerRow]:
    """SYS-316: Listed KSEI/IDX issuers with ticker and sector badges (Postgres-only)."""
    if not hasattr(store, "listed_issuers"):
        return []
    return list(store.listed_issuers(limit=limit))


def macro_leaders_7d(store, today: date, limit: int = MACRO_LEADERS_LIMIT, kind: str = "") -> List[EntityRow]:
    """SYS-316: 7-day volume leaders across eligible PERSON/ORGANIZATION entities (Postgres-only)."""
    if not hasattr(store, "macro_leaders_7d"):
        return []
    credited = comentions.load_credited_source_ids()
    rows = store.macro_leaders_7d(today, limit=limit, kind=kind)
    return [r for r in rows if _eligible(r, credited) and kind in ("", r.entity_type)][:limit]


def article_entities(store, sitemap_ids: Sequence[int],
                     limit_per_article: int = CARD_ENTITY_LIMIT) -> Dict[int, List[dict]]:
    """SYS-244: eligible person/organisation chips per article, capped at `limit_per_article`."""
    if not sitemap_ids or not hasattr(store, "entities_for_articles"):
        return {}
    credited = comentions.load_credited_source_ids()
    raw = store.entities_for_articles(list(sitemap_ids))
    out: Dict[int, List[dict]] = {}
    for sid, rows in raw.items():
        seen = set()
        picked = []
        for r in sorted((r for r in rows if _eligible(r, credited)), key=lambda item: (-item.mention_count, item.name)):
            if r.entity_id not in seen:
                seen.add(r.entity_id)
                picked.append({"entity_id": r.entity_id, "name": r.name, "entity_type": r.entity_type})
            if len(picked) >= limit_per_article:
                break
        if picked:
            out[sid] = picked
    return out


def page(store, entity_id: int, today: date) -> Optional[Page]:
    """The page of a person or organisation; None for an unknown id or a location."""
    entity = store.entity(entity_id)
    if entity is None or entity.entity_type not in PAGE_TYPES:
        return None
    since = today - timedelta(days=WINDOW_DAYS)
    if ENTITY_RAIL == "same_story":
        rail_mode, pairs, stories = "same_story", [], _same_story(store, entity_id, since)
    else:
        rail_mode, pairs, stories = _rail(store, entity, since)
    return Page(entity, _weeks(store, entity_id, today), _headlines(store, entity_id), rail_mode, pairs, stories,
                _listed(store, entity) if entity.entity_type == "ORGANIZATION" else None,
                timeline_page(store, entity_id))


def survivor(store, entity_id: int) -> Optional[int]:
    """SYS-390 (ADR-058): the person or organisation that an id with no entity was merged into; None when the open
    merges end nowhere, at a location, loop, or are longer than MERGE_HOPS."""
    seen = {entity_id}
    for _ in range(MERGE_HOPS):
        entity_id = store.merged_into(entity_id)
        if entity_id is None or entity_id in seen:
            return None
        entity = store.entity(entity_id)
        if entity is not None:
            return entity_id if entity.entity_type in PAGE_TYPES else None
        seen.add(entity_id)
    return None


def inspector(store, entity_id: int, today: date) -> Optional[Page]:
    """SYS-315: Postgres-only live Entity/KSEI inspector payload; None for unknown or LOCATION."""
    entity = store.entity(entity_id)
    if entity is None or entity.entity_type not in PAGE_TYPES:
        return None
    since = today - timedelta(days=WINDOW_DAYS)
    if ENTITY_RAIL == "same_story":
        rail_mode, pairs, stories = "same_story", [], _same_story(store, entity_id, since)[:INSPECTOR_PAIR_LIMIT]
    else:
        rail_mode, pairs, stories = _rail(store, entity, since)
        pairs = pairs[:INSPECTOR_PAIR_LIMIT]
        stories = stories[:INSPECTOR_PAIR_LIMIT]
    return Page(entity, _weeks(store, entity_id, today), [], rail_mode, pairs, stories,
                _listed(store, entity) if entity.entity_type == "ORGANIZATION" else None,
                timeline_page(store, entity_id, limit=INSPECTOR_TIMELINE_LIMIT))


def timeline_enabled() -> bool:
    """True only when TIMELINE_ENABLED is on and the monitor's off flag is absent (SYS-262)."""
    return bool(TIMELINE_ENABLED) and not Path(TIMELINE_OFF_FLAG).exists()


def _is_undefined_table(exc: Exception) -> bool:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "pgcode", None) == "42P01" or type(orig).__name__ == "UndefinedTable"


def _timeline_moment(m: MomentRow) -> dict:
    angles = [{
        "atom_key": a.atom_key,
        "sitemap_id": a.sitemap_id,
        "headline": a.headline,
        "link": safe_link(a.link),
        "outlet": outlet(a.source),
        "date": copy.tanggal_kartu(a.posted_at),
    } for a in m.angles]
    raw_label = (m.label or "").strip()
    is_single_dup = (
        len(angles) == 1
        and (not raw_label or raw_label == angles[0]["headline"].strip())
    )
    label = "" if is_single_dup else (raw_label or (angles[0]["headline"] if angles else ""))
    return {
        "event_id": m.event_id,
        "date_range": copy.rentang_tanggal(m.first_date, m.last_date, m.event_date),
        "label": label,
        "counts": copy.ENTITY_TIMELINE_COUNTS.format(
            articles=copy.angka(m.n_articles), portals=copy.angka(m.n_outlets)
        ),
        "angles": angles,
    }


def timeline_page(store, entity_id: int, before_date: Optional[date] = None,
                  before_id: Optional[int] = None, limit: Optional[int] = None) -> Optional[dict]:
    """One keyset page of an entity's Linimasa, or None when disabled, flagged off, unbuilt or empty."""
    if not timeline_enabled() or not hasattr(store, "timeline"):
        return None
    page_size = TIMELINE_PAGE_SIZE if limit is None else limit
    try:
        rows = store.timeline(entity_id, before_date=before_date, before_id=before_id, limit=page_size + 1)
    except ProgrammingError as exc:
        if _is_undefined_table(exc):
            return None
        raise
    if not rows:
        return None
    has_more = len(rows) > page_size
    shown_rows = rows[:page_size]
    next_url = None
    if has_more:
        last = shown_rows[-1]
        next_url = f"/entitas/{entity_id}/linimasa?" + urlencode({
            "before_date": last.event_date.isoformat(),
            "before_id": last.event_id,
        })
    moments = []
    # The cursor is the previous page's last moment, so a month split across pages keeps one divider (SYS-281).
    prev_month = (before_date.year, before_date.month) if before_date else None
    for m in shown_rows:
        moment = _timeline_moment(m)
        month = (m.event_date.year, m.event_date.month)
        moment["month"] = copy.bulan_tahun(m.event_date) if month != prev_month else None
        prev_month = month
        moments.append(moment)
    return {"moments": moments, "next_url": next_url}


def _article(a: ArticleRow) -> dict:
    return {"sitemap_id": a.sitemap_id, "headline": a.headline, "link": safe_link(a.link),
            "outlet": outlet(a.source), "date": copy.tanggal_kartu(a.posted_at)}


def _weeks(store, entity_id: int, today: date) -> List[dict]:
    first = today - timedelta(days=today.weekday()) - timedelta(weeks=WEEKS - 1)     # Monday weeks
    counts = dict(store.weekly_mentions(entity_id, first))
    weeks = [(first + timedelta(weeks=k), counts.get(first + timedelta(weeks=k), 0)) for k in range(WEEKS)]
    top = max((n for _, n in weeks), default=0) or 1
    return [{"start": start, "count": n, "height": round(100 * n / top)} for start, n in weeks]


def _headlines(store, entity_id: int) -> List[dict]:
    pattern = _names_pattern(store.names(entity_id))
    if pattern is None:
        return []
    named = [a for a in store.recent_articles(entity_id, HEADLINE_SCAN)
             if is_central(pattern, a.headline, a.l1_text)]
    return [_article(a) for a in named[:HEADLINES]]


def _rail(store, entity: EntityRow, since: date) -> tuple:
    if hasattr(store, "comention_rail"):
        result = store.comention_rail(entity, RAIL_SIZE)
        if result.reason is not None:
            return "same_story", [], _same_story(store, entity.entity_id, since)
        pairs = result.entries
    else:
        if (entity.entity_id in comentions.load_credited_source_ids()
                or (entity.entity_type == "PERSON" and comentions.is_initials_only(entity.name))):
            return "same_story", [], _same_story(store, entity.entity_id, since)
        pairs = store.comention_pairs(entity.entity_id, RAIL_SIZE)
    shared = store.shared_articles(entity.entity_id, [p.entity_id for p in pairs], since) if pairs else {}
    return "comention", [
        {"entity_id": p.entity_id, "name": p.name, "linked": p.entity_type in PAGE_TYPES, "n": p.n_articles,
         "articles": [_article(a) for a in shared.get(p.entity_id, [])[:RAIL_LINKS]]} for p in pairs
    ], []


def _same_story(store, entity_id: int, since: date) -> List[dict]:
    """The newsletter's top stories (newsletter_digests `_edition.stories`, SYS-151) holding one of the entity's
    articles, newest first, each with the articles the edition showed under it."""
    mine = store.entity_sitemap_ids(entity_id, since)
    picked = []
    for _day, stories in store.edition_stories(since):
        for story in stories or []:
            members = set(story.get("cluster_ids") or []) | set(story.get("terkait_ids") or [])
            if members & mine and len(picked) < RAIL_SIZE:
                picked.append(story)
    rows = store.articles_by_id(sorted({s for story in picked for s in story.get("terkait_ids") or []}))
    return [{"judul": story.get("judul", ""),
             "articles": [_article(rows[s]) for s in story.get("terkait_ids") or [] if s in rows]}
            for story in picked]


def _listed(store, entity: EntityRow) -> Optional[dict]:
    listed = store.listed(entity.entity_id)
    if listed is None:
        return None
    ticker, sector = listed
    holders = store.ksei_holders(entity.entity_id)
    if hasattr(store, "ksei_group_for"):
        group = store.ksei_group_for(entity.entity_id)
    else:
        group = next((g for g in build_groups([Edge(*e) for e in store.ksei_edges()]).groups
                      if entity.entity_id in g), frozenset())
    members = store.listed_entities(sorted(group - {entity.entity_id}))
    return {"ticker": ticker, "sector": sector,
            "holders": [{"name": h.name, "stake": copy.persen(h.stake_pct),
                         "width": max(0.0, min(100.0, h.stake_pct))} for h in holders],   # SYS-282 bar
            "as_of": copy.tanggal_singkat(holders[0].as_of) if holders else "",
            "group": [{"entity_id": eid, "name": name, "ticker": t}
                      for eid, (name, t) in sorted(members.items(), key=lambda m: m[1][1])]}


_ARTICLE_COLUMNS = "s.sitemap_id, s.headline, s.link, s.sources"


def _row(r, posted_at, l1_text="") -> ArticleRow:
    return ArticleRow(r.sitemap_id, unescape_headline(r.headline or ""), r.link or "", r.sources or "", posted_at,
                      l1_text or "")


class EntityStore:
    """The /entitas reads. Only SELECTs; one session per call."""

    KSEI_GROUPS_TTL_S = 300.0
    KSEI_GROUPS_EMPTY_TTL_S = 60.0

    def __init__(self, client, ksei_ttl_s: float = KSEI_GROUPS_TTL_S, clock: Callable[[], float] = time.monotonic):
        self.client = client
        self._ksei_ttl_s = float(ksei_ttl_s)
        self._clock = clock
        self._ksei_lock = threading.Lock()
        self._ksei_groups_index: Optional[Dict[int, FrozenSet[int]]] = None
        self._ksei_groups_expires: float = 0.0

    def _all(self, sql: str, **params) -> list:
        with self.client.get_session() as session:
            return session.execute(text(sql), params).fetchall()

    def search(self, q: str) -> List[EntityRow]:
        # entities.normalized_name and entity_aliases.normalized_alias hold EntityNormalizer's form
        like = "%" + re.sub(r"([\\%_])", r"\\\1", EntityNormalizer().normalize(q)) + "%"
        ticker_like = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip().upper()) + "%"
        rows = self._all(
            "SELECT entity_id, name, entity_type, mention_count, ticker FROM entities "
            "WHERE entity_type = ANY(:types) AND (normalized_name LIKE :like "
            "OR UPPER(COALESCE(ticker, '')) LIKE :ticker_like OR entity_id IN "
            "(SELECT entity_id FROM entity_aliases WHERE normalized_alias LIKE :like)) "
            "ORDER BY mention_count DESC, name LIMIT :limit",
            types=list(PAGE_TYPES), like=like, ticker_like=ticker_like, limit=SEARCH_LIMIT)
        return [EntityRow(*r) for r in rows]

    def rising_entities(self, as_of: date) -> List[RisingRow]:
        """SYS-267 (ADR-039): candidates with >= RISING_FLOOR articles in [as_of-7, as_of), best burst first.

        One pass over the last week, then the base window only for those that clear the floor, index-only on
        idx_mentions_entity_posted (SYS-133); UNIQUE (entity_id, sitemap_id) makes count(*) a distinct count."""
        params = {"as_of": as_of, "s7": as_of - timedelta(days=RISING_RECENT_DAYS),
                  "s_base": as_of - timedelta(days=RISING_RECENT_DAYS + RISING_BASE_DAYS), "floor": RISING_FLOOR,
                  "limit": RISING_CANDIDATES, "recent_days": RISING_RECENT_DAYS, "base_days": RISING_BASE_DAYS,
                  "types": list(PAGE_TYPES), "credited": sorted(comentions.load_credited_source_ids())}
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))    # JIT compile was ~800 of the query's 1,380 ms
            rows = session.execute(text(
                "WITH recent AS MATERIALIZED ("
                " SELECT m.entity_id, count(*) AS r7 FROM entity_mentions m"
                " WHERE m.posted_at >= :s7 AND m.posted_at < :as_of"
                " GROUP BY m.entity_id HAVING count(*) >= :floor"
                "), cand AS ("
                " SELECT e.entity_id, e.name, e.entity_type, e.ticker, r.r7 FROM recent r"
                " JOIN entities e ON e.entity_id = r.entity_id"
                " WHERE e.entity_type = ANY(:types) AND e.entity_id <> ALL(:credited)"
                ") "
                "SELECT c.entity_id, c.name, c.entity_type, c.ticker, c.r7, b.base FROM cand c "
                "CROSS JOIN LATERAL (SELECT count(*) AS base FROM entity_mentions b"
                " WHERE b.entity_id = c.entity_id AND b.posted_at >= :s_base AND b.posted_at < :s7) b "
                "ORDER BY ln(((c.r7 + 1)::float / :recent_days) / ((b.base + 1)::float / :base_days))"
                " * ln(1 + c.r7) DESC, c.entity_id LIMIT :limit"), params).fetchall()
        return [RisingRow(r.entity_id, r.name, r.entity_type, r.ticker, int(r.r7), int(r.base)) for r in rows]

    def recent_article_ids(self, entity_ids: Sequence[int], as_of: date) -> Dict[int, set]:
        """SYS-267: the articles of the last RISING_RECENT_DAYS days that name each entity (a story's cast)."""
        rows = self._all(
            "SELECT entity_id, sitemap_id FROM entity_mentions WHERE entity_id = ANY(:ids) "
            "AND posted_at >= :s7 AND posted_at < :as_of",
            ids=list(entity_ids), s7=as_of - timedelta(days=RISING_RECENT_DAYS), as_of=as_of)
        out: Dict[int, set] = {i: set() for i in entity_ids}
        for entity_id, sitemap_id in rows:
            out[entity_id].add(sitemap_id)
        return out

    def latest_headlines_for_entities(self, entity_ids: Sequence[int], as_of: date) -> Dict[int, str]:
        """SYS-316: latest 7-day headline per entity using idx_mentions_entity_posted."""
        if not entity_ids:
            return {}
        rows = self._all(
            "SELECT x.entity_id, s.headline "
            "FROM unnest(CAST(:ids AS bigint[])) AS t(eid) "
            "CROSS JOIN LATERAL ("
            "  SELECT m.entity_id, m.sitemap_id FROM entity_mentions m "
            "  WHERE m.entity_id = t.eid AND m.posted_at >= :s7 AND m.posted_at < :as_of "
            "  ORDER BY m.posted_at DESC, m.sitemap_id DESC LIMIT 1"
            ") x "
            "JOIN sitemaps s ON s.sitemap_id = x.sitemap_id",
            ids=list(entity_ids), s7=as_of - timedelta(days=RISING_RECENT_DAYS), as_of=as_of)
        return {int(r.entity_id): unescape_headline(r.headline or "") for r in rows if r.headline}

    def listed_issuers(self, limit: int = LISTED_ISSUERS_LIMIT) -> List[ListedIssuerRow]:
        """SYS-316: Listed IDX/KSEI companies ordered by corpus mention volume."""
        rows = self._all(
            "SELECT e.entity_id, e.name, lc.ticker, lc.sector, e.mention_count "
            "FROM entities e JOIN listed_companies lc ON lc.ticker = e.ticker "
            "WHERE e.entity_type = 'ORGANIZATION' "
            "ORDER BY e.mention_count DESC, lc.ticker ASC LIMIT :limit",
            limit=limit)
        return [
            ListedIssuerRow(int(r.entity_id), r.name, r.ticker, copy.sector_name(r.sector), int(r.mention_count or 0))
            for r in rows
        ]

    def macro_leaders_7d(self, as_of: date, limit: int = MACRO_LEADERS_LIMIT, kind: str = "") -> List[EntityRow]:
        """SYS-316: 7-day volume leaders across PERSON/ORGANIZATION entities (Postgres-only)."""
        types = [kind] if kind in PAGE_TYPES else list(PAGE_TYPES)
        params = {
            "as_of": as_of,
            "s7": as_of - timedelta(days=RISING_RECENT_DAYS),
            "types": types,
            "credited": sorted(comentions.load_credited_source_ids()),
            "limit": limit,
        }
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))
            rows = session.execute(text(
                "SELECT e.entity_id, e.name, e.entity_type, count(*) AS r7, e.ticker "
                "FROM entity_mentions m JOIN entities e ON e.entity_id = m.entity_id "
                "WHERE m.posted_at >= :s7 AND m.posted_at < :as_of "
                "  AND e.entity_type = ANY(:types) AND e.entity_id <> ALL(:credited) "
                "GROUP BY e.entity_id, e.name, e.entity_type, e.ticker "
                "ORDER BY count(*) DESC, e.entity_id ASC LIMIT :limit"
            ), params).fetchall()
        return [EntityRow(int(r.entity_id), r.name, r.entity_type, int(r.r7), r.ticker) for r in rows]

    def entities_for_articles(self, sitemap_ids: Sequence[int]) -> Dict[int, List[EntityRow]]:
        """SYS-244: entities mentioned in `sitemap_ids`, using idx_mentions_sitemap_id."""
        if not sitemap_ids:
            return {}
        rows = self._all(
            "SELECT m.sitemap_id, e.entity_id, e.name, e.entity_type, e.mention_count, e.ticker "
            "FROM entity_mentions m JOIN entities e ON e.entity_id = m.entity_id "
            "WHERE m.sitemap_id = ANY(:ids) AND e.entity_type = ANY(:types) "
            "ORDER BY e.mention_count DESC, e.name",
            ids=list(sitemap_ids), types=list(PAGE_TYPES))
        out: Dict[int, List[EntityRow]] = {}
        for r in rows:
            out.setdefault(r.sitemap_id, []).append(EntityRow(r.entity_id, r.name, r.entity_type, r.mention_count, r.ticker))
        return out

    def entity(self, entity_id: int) -> Optional[EntityRow]:
        rows = self._all("SELECT entity_id, name, entity_type, mention_count, ticker FROM entities "
                         "WHERE entity_id = :id", id=entity_id)
        return EntityRow(*rows[0]) if rows else None

    def merged_into(self, entity_id: int) -> Optional[int]:
        """SYS-390: the survivor of the open merge that removed this id."""
        rows = self._all("SELECT survivor_id FROM entity_merges WHERE undone_at IS NULL "
                         "AND (merged_entity->>'entity_id')::bigint = :id ORDER BY merge_id DESC LIMIT 1",
                         id=entity_id)
        return rows[0][0] if rows else None

    def names(self, entity_id: int) -> List[str]:
        return [r[0] for r in self._all(
            "SELECT name FROM entities WHERE entity_id = :id "
            "UNION SELECT alias_name FROM entity_aliases WHERE entity_id = :id", id=entity_id)]

    def weekly_mentions(self, entity_id: int, since: date) -> list:
        return [(r.week, r.n) for r in self._all(
            "SELECT date_trunc('week', posted_at)::date AS week, count(*) AS n FROM entity_mentions "
            "WHERE entity_id = :id AND posted_at >= :since GROUP BY 1 ORDER BY 1", id=entity_id, since=since)]

    def recent_articles(self, entity_id: int, limit: int) -> List[ArticleRow]:
        rows = self._all(
            # SYS-133 (#510): index-only scan backward on idx_mentions_entity_posted (entity_id, posted_at, sitemap_id)
            f"SELECT {_ARTICLE_COLUMNS}, m.posted_at, c.text_content AS l1_text FROM ("
            "  SELECT sitemap_id, posted_at FROM entity_mentions WHERE entity_id = :id "
            "  ORDER BY posted_at DESC, sitemap_id DESC LIMIT :limit) m "
            "JOIN articles a ON a.sitemap_id = m.sitemap_id JOIN sitemaps s ON s.sitemap_id = m.sitemap_id "
            "LEFT JOIN chunks c ON c.sitemap_id = m.sitemap_id AND c.chunk_level = 1 "
            "ORDER BY m.posted_at DESC, m.sitemap_id DESC",
            id=entity_id, limit=limit)
        return [_row(r, r.posted_at, r.l1_text) for r in rows]

    def comention_rail(self, entity: EntityRow, limit: int) -> comentions.RailResult:
        with self.client.get_session() as session:
            return comentions.read_rail(session, entity.entity_id, limit=limit, anchor_name=entity.name,
                                        anchor_type=entity.entity_type)

    def comention_pairs(self, entity_id: int, limit: int) -> List[PairRow]:
        with self.client.get_session() as session:
            result = comentions.read_rail(session, entity_id, limit=limit)
        return [PairRow(e.entity_id, e.name, e.entity_type, e.n_articles) for e in result.entries]

    def shared_articles(self, entity_id: int, others: Sequence[int], since: date,
                        per_pair: int = RAIL_LINKS) -> Dict[int, List[ArticleRow]]:
        if not others:
            return {}
        # SYS-283: drive each pair from the smaller entity with a parameterized Nested Loop so tail x hub pairs stop at
        # LIMIT instead of hash-joining tens of thousands of hub mentions.
        sql = (
            "WITH pairs AS MATERIALIZED ("
            "  SELECT t.other,"
            "         CASE WHEN COALESCE(eo.mention_count, 0) < COALESCE(es.mention_count, 0)"
            "              THEN t.other ELSE :id END AS small_id,"
            "         CASE WHEN COALESCE(eo.mention_count, 0) < COALESCE(es.mention_count, 0)"
            "              THEN :id ELSE t.other END AS big_id"
            "  FROM unnest(CAST(:others AS bigint[])) AS t(other)"
            "  LEFT JOIN entities es ON es.entity_id = :id"
            "  LEFT JOIN entities eo ON eo.entity_id = t.other"
            ") "
            f"SELECT x.other, {_ARTICLE_COLUMNS}, x.posted_at "
            "FROM pairs p "
            "CROSS JOIN LATERAL ("
            "  SELECT p.other, o.sitemap_id, o.posted_at FROM entity_mentions o "
            "  WHERE o.entity_id = p.small_id AND o.posted_at >= :since AND EXISTS ("
            "    SELECT 1 FROM entity_mentions m "
            "    WHERE m.entity_id = p.big_id AND m.sitemap_id = o.sitemap_id)"
            "  ORDER BY o.posted_at DESC, o.sitemap_id DESC LIMIT :per_pair"
            ") x "
            "JOIN articles a ON a.sitemap_id = x.sitemap_id "
            "JOIN sitemaps s ON s.sitemap_id = x.sitemap_id "
            "ORDER BY x.posted_at DESC, s.sitemap_id DESC"
        )
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL enable_hashjoin = off"))
            session.execute(text("SET LOCAL enable_mergejoin = off"))
            session.execute(text("SET LOCAL enable_material = off"))
            rows = session.execute(
                text(sql),
                {"id": entity_id, "others": list(others), "since": since, "per_pair": per_pair},
            ).fetchall()
        out: Dict[int, List[ArticleRow]] = {}
        for r in rows:
            out.setdefault(r.other, []).append(_row(r, r.posted_at))
        return out

    def listed(self, entity_id: int) -> Optional[tuple]:
        """(ticker, the sector's reader name) of a listed company; None otherwise."""
        rows = self._all("SELECT lc.ticker, lc.sector FROM entities e JOIN listed_companies lc ON lc.ticker = e.ticker "
                         "WHERE e.entity_id = :id", id=entity_id)
        return (rows[0].ticker, copy.sector_name(rows[0].sector)) if rows else None

    def ksei_holders(self, entity_id: int) -> List[HolderRow]:
        """The company's holders in its latest KSEI file, largest stake first."""
        return [HolderRow(*r) for r in self._all(
            "SELECT e.name, r.stake_pct::float, r.as_of FROM entity_relations r "
            "JOIN entities e ON e.entity_id = r.subject_id "
            "WHERE r.source = 'ksei' AND r.object_id = :id AND r.as_of = "
            "(SELECT max(as_of) FROM entity_relations WHERE source = 'ksei' AND object_id = :id) "
            "ORDER BY r.stake_pct DESC, e.name", id=entity_id)]

    def ksei_edges(self) -> list:
        """(holder, issuer, stake_pct, holder_kind, holder name) of the latest KSEI as_of, as the newsletter's
        groups (SYS-135)."""
        return [tuple(r) for r in self._all(
            "SELECT r.subject_id, r.object_id, r.stake_pct::float, r.holder_kind, h.name FROM entity_relations r "
            "JOIN entities h ON h.entity_id = r.subject_id "
            "WHERE r.source = 'ksei' AND r.as_of = (SELECT max(as_of) FROM entity_relations WHERE source = 'ksei')")]

    def ksei_group_for(self, entity_id: int) -> FrozenSet[int]:
        """Return the cached KSEI conglomerate group containing `entity_id` (empty frozenset if none).

        KSEI ownership snapshots update monthly; caching the built union-find index for KSEI_GROUPS_TTL_S
        avoids fetching all ~7k KSEI edges and rebuilding the graph on every `/entitas/{id}` request (SYS-326).
        """
        if self._ksei_ttl_s <= 0:
            groups = build_groups([Edge(*e) for e in self.ksei_edges()]).groups
            return next((g for g in groups if entity_id in g), frozenset())

        now = self._clock()
        with self._ksei_lock:
            if self._ksei_groups_index is not None and now < self._ksei_groups_expires:
                return self._ksei_groups_index.get(entity_id, frozenset())

        edges = self.ksei_edges()
        index: Dict[int, FrozenSet[int]] = {}
        if edges:
            for g in build_groups([Edge(*e) for e in edges]).groups:
                fg = frozenset(g)
                for eid in fg:
                    index[eid] = fg

        ttl = self._ksei_ttl_s if index else min(self._ksei_ttl_s, self.KSEI_GROUPS_EMPTY_TTL_S)
        store_now = self._clock()
        with self._ksei_lock:
            self._ksei_groups_index = index
            self._ksei_groups_expires = store_now + ttl
        return index.get(entity_id, frozenset())

    def listed_entities(self, ids: Sequence[int]) -> Dict[int, tuple]:
        """{entity_id: (name, ticker)} of the listed companies among `ids`."""
        if not ids:
            return {}
        return {r.entity_id: (r.name, r.ticker) for r in self._all(
            "SELECT e.entity_id, e.name, e.ticker FROM entities e JOIN listed_companies lc ON lc.ticker = e.ticker "
            "WHERE e.entity_id = ANY(:ids)", ids=list(ids))}

    def entity_sitemap_ids(self, entity_id: int, since: date) -> set:
        return {r[0] for r in self._all("SELECT sitemap_id FROM entity_mentions WHERE entity_id = :id "
                                        "AND posted_at >= :since", id=entity_id, since=since)}

    def edition_stories(self, since: date) -> list:
        return [(r.digest_date, r.stories) for r in self._all(
            "SELECT digest_date, categories -> '_edition' -> 'stories' AS stories FROM newsletter_digests "
            "WHERE digest_date >= :since AND jsonb_typeof(categories -> '_edition' -> 'stories') = 'array' "
            "ORDER BY digest_date DESC", since=since)]

    def articles_by_id(self, ids: Sequence[int]) -> Dict[int, ArticleRow]:
        if not ids:
            return {}
        rows = self._all(
            f"SELECT {_ARTICLE_COLUMNS}, to_date(s.posted_at::text, 'YYYYMMDD') AS posted_at FROM sitemaps s "
            "JOIN articles a ON a.sitemap_id = s.sitemap_id WHERE s.sitemap_id = ANY(:ids)", ids=list(ids))
        return {r.sitemap_id: _row(r, r.posted_at) for r in rows}

    def timeline(self, entity_id: int, before_date: Optional[date] = None,
                 before_id: Optional[int] = None, limit: int = TIMELINE_PAGE_SIZE) -> List[MomentRow]:
        """SYS-262 (ADR-036): one SELECT on entity_events joined to events and one representative per angle."""
        sql = (
            "WITH page AS ("
            "  SELECT e.event_id, e.first_date, e.last_date, e.event_date, e.label, e.n_articles, e.n_outlets"
            "  FROM entity_events ee JOIN events e ON e.event_id = ee.event_id"
            "  WHERE ee.entity_id = :id AND ee.shown AND e.status <> 'retired' AND e.event_date IS NOT NULL"
            "    AND (CAST(:before_date AS date) IS NULL"
            "         OR (CAST(:before_id AS bigint) IS NOT NULL"
            "             AND (e.event_date, e.event_id) < (CAST(:before_date AS date), CAST(:before_id AS bigint)))"
            "         OR (CAST(:before_id AS bigint) IS NULL AND e.event_date < CAST(:before_date AS date)))"
            "  ORDER BY e.event_date DESC, e.event_id DESC LIMIT :limit"
            ") "
            "SELECT p.event_id, p.first_date, p.last_date, p.event_date, p.label, p.n_articles, p.n_outlets, "
            "a.atom_key, a.sitemap_id, a.headline, a.link, a.sources, a.posted_at "
            "FROM page p LEFT JOIN LATERAL ("
            "  SELECT DISTINCT ON (em.atom_key)"
            "         em.atom_key, s.sitemap_id, s.headline, s.link, s.sources,"
            "         COALESCE((s.published_at AT TIME ZONE 'Asia/Jakarta')::date,"
            "                  to_date(CAST(s.posted_at AS text), 'YYYYMMDD')) AS posted_at,"
            "         COALESCE(s.published_at,"
            "                  to_timestamp(CAST(s.posted_at AS text) || ' +07', 'YYYYMMDD TZH')) AS pub_ts"
            "  FROM event_members em JOIN sitemaps s ON s.sitemap_id = em.sitemap_id"
            "  WHERE em.event_id = p.event_id"
            "  ORDER BY em.atom_key, (em.sitemap_id <> em.canonical_sitemap_id), pub_ts ASC, s.sitemap_id ASC"
            ") a ON TRUE "
            "ORDER BY p.event_date DESC, p.event_id DESC, a.pub_ts ASC, a.sitemap_id ASC"
        )
        try:
            rows = self._all(sql, id=entity_id, before_date=before_date, before_id=before_id, limit=limit)
        except ProgrammingError as exc:
            if _is_undefined_table(exc):
                return []
            raise
        moments: Dict[int, tuple] = {}
        angles_by_event: Dict[int, List[AngleRow]] = {}
        for r in rows:
            if r.event_id not in moments:
                moments[r.event_id] = (
                    r.event_date,
                    r.first_date,
                    r.last_date,
                    unescape_headline(r.label) if r.label else None,
                    r.n_articles,
                    r.n_outlets,
                )
                angles_by_event[r.event_id] = []
            if r.sitemap_id is not None:
                angles_by_event[r.event_id].append(AngleRow(
                    r.atom_key,
                    r.sitemap_id,
                    unescape_headline(r.headline or ""),
                    r.link or "",
                    r.sources or "",
                    r.posted_at,
                ))
        return [
            MomentRow(eid, *meta, tuple(angles_by_event[eid]))
            for eid, meta in moments.items()
        ]
