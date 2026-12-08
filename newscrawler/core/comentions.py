"""SYS-228 (#500, ADR-034 §8) and SYS-234 (#507, amendment 2026-11-23): the co-mention pairs and rail v2.

Over the articles with a mention in the last WINDOW_DAYS days, a pair of entities is kept when it shares at least
MIN_ARTICLES articles from at least MIN_OUTLETS outlets, excluding market-wrap / data event_types and ORG-list
articles (>= 6 ORGs making up >= 60% of the article's entities). Marginals are unweighted over the whole window.
A LOCATION in at least HUB_SHARE of them (Jakarta, Indonesia) is in no pair; a person or an organisation is never
excluded for being frequent (Prabowo is signal).

`build_pairs` is pure and reads its articles twice: document frequencies first, then the pairs of the entities that
can still reach the floors. A pair's count and outlets share one int (count above an outlet bitmask), because the
90-day window holds ~1.8M distinct pairs. `rebuild` replaces the table in one transaction.

`select_rail` / `read_rail` rank an anchor's rail by NPMI * ln(1 + shared articles), drop contained names, shared
acronyms/aliases, venue names and credited sources, and return the named reason `credited_source` when the anchor is
itself in `data/rail_eval/credited_sources.json`."""
import json
import logging
import math
import re
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import AbstractSet, Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Sequence

from sqlalchemy import text

logger = logging.getLogger(__name__)

TASK = "comentions"
WINDOW_DAYS = 90
MIN_ARTICLES = 3
MIN_OUTLETS = 2
HUB_SHARE = 0.05

# SYS-234 (ADR-034 amendment 2026-11-23): frozen rail v2 rules (data/rail_eval/final_method.json)
EXCLUDED_EVENT_TYPES = frozenset({"market_movement", "commodity_price", "economic_data"})
ORG_LIST_MIN_ORGS = 6
ORG_LIST_MIN_SHARE = 0.6
DEFAULT_RAIL_LIMIT = 10
RAIL_CANDIDATE_FETCH = 100
CREDITED_SOURCES_PATH = Path(__file__).resolve().parents[2] / "data" / "rail_eval" / "credited_sources.json"
VENUE_RE = re.compile(r"^(gedung|kantor|kompleks|istana|balai|wisma|hotel|aula|ruang|graha|pendopo)\b", re.I)
LEGAL_RE = re.compile(r"\b(pt|tbk|persero|ri|republik indonesia|the)\b")
INITIALS_ONLY_RE = re.compile(r"^[A-Z](?:[\s.]*[A-Z]){0,2}\.?$")  # SYS-235: S, MF, A.B.
REASON_CREDITED_SOURCE = "credited_source"
REASON_INITIALS_ONLY = "initials_only"


class Article(NamedTuple):
    sitemap_id: int
    source: str
    entity_ids: Sequence[int]
    event_type: Optional[str] = None


class Pair(NamedTuple):
    entity_a: int           # the smaller id
    entity_b: int
    n_articles: int
    n_outlets: int
    npmi: float


class RailCandidate(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    n_articles: int
    npmi: float
    aliases: Sequence[str] = ()


class RailEntry(NamedTuple):
    entity_id: int
    name: str
    entity_type: str
    n_articles: int
    score: float


class RailResult(NamedTuple):
    entries: List[RailEntry]
    reason: Optional[str] = None


def npmi(n_xy: int, n_x: int, n_y: int, n: int) -> float:
    """Normalised PMI of two entities over n articles; 1.0 when they share every article."""
    p_xy = n_xy / n
    if p_xy >= 1.0:
        return 1.0
    return math.log(p_xy / ((n_x / n) * (n_y / n))) / -math.log(p_xy)


def rail_score(pair_npmi: float, n_articles: int) -> float:
    """Rail v2 score: NPMI * ln(1 + shared articles)."""
    return pair_npmi * math.log1p(n_articles)


def is_excluded_article(article: Article, entity_types: Dict[int, str]) -> bool:
    """True when the article is a market-wrap/data release or an ORG-heavy list (SYS-234 evorg2)."""
    if article.event_type in EXCLUDED_EVENT_TYPES:
        return True
    uniq = set(article.entity_ids)
    n_org = sum(entity_types.get(e) == "ORGANIZATION" for e in uniq)
    return n_org >= ORG_LIST_MIN_ORGS and n_org >= ORG_LIST_MIN_SHARE * len(uniq)


def is_initials_only(name: str) -> bool:
    """True when a person name is only 1-3 uppercase initials such as 'S', 'MF' or 'A.B.' (SYS-235)."""
    return bool(name and INITIALS_ONLY_RE.match(name.strip()))


def norm_name(name: str) -> str:
    return " ".join(LEGAL_RE.sub(" ", re.sub(r"[^\w ]", " ", name.lower())).split())


def acronyms(name: str) -> set:
    out = {a.lower() for a in re.findall(r"\(([A-Za-z]{2,10})\)", name)}
    if re.fullmatch(r"[A-Z]{2,10}", name.strip()):
        out.add(name.strip().lower())
    return out


@lru_cache(maxsize=4)
def load_credited_source_ids(path: str = str(CREDITED_SOURCES_PATH)) -> FrozenSet[int]:
    with open(path, encoding="utf-8") as f:
        return frozenset(s["entity_id"] for s in json.load(f)["sources"])


def _contained(na: str, acrs_a: AbstractSet[str], nb: str, acrs_b: AbstractSet[str]) -> bool:
    if not na or not nb:
        return False
    if na in nb or nb in na:
        return True
    wa, wb = set(na.split()), set(nb.split())
    return (wa <= wb and bool(wa & acrs_b)) or (wb <= wa and bool(wb & acrs_a))


def select_rail(anchor_id: int, anchor_name: str, candidates: Iterable[RailCandidate],
                limit: int = DEFAULT_RAIL_LIMIT,
                credited_ids: Optional[AbstractSet[int]] = None,
                anchor_type: Optional[str] = None) -> RailResult:
    """Rank and deduplicate an anchor's co-mention rail (SYS-234/SYS-235: npmi_log + names2 + credited + initials)."""
    credited = load_credited_source_ids() if credited_ids is None else credited_ids
    if anchor_id in credited:
        return RailResult([], reason=REASON_CREDITED_SOURCE)
    if anchor_type == "PERSON" and is_initials_only(anchor_name):
        return RailResult([], reason=REASON_INITIALS_ONLY)
    scored = sorted(((rail_score(c.npmi, c.n_articles), c) for c in candidates),
                    key=lambda t: (-t[0], t[1].entity_id))
    anchor_norm, anchor_acrs = norm_name(anchor_name), acronyms(anchor_name)
    seen = [(anchor_norm, anchor_acrs)]
    seen_acr = set(anchor_acrs)
    out: List[RailEntry] = []
    for score, c in scored:
        if (c.entity_id in credited or VENUE_RE.match(c.name)
                or (c.entity_type == "PERSON" and is_initials_only(c.name))):
            continue
        nb, c_acrs = norm_name(c.name), acronyms(c.name)
        ab = c_acrs | {norm_name(a) for a in c.aliases} - {""}
        if any(_contained(nb, c_acrs, x, x_acrs) for x, x_acrs in seen) or (ab & seen_acr) or (nb and nb in seen_acr):
            continue
        seen.append((nb, c_acrs))
        seen_acr |= ab | ({nb} if nb else set())
        out.append(RailEntry(c.entity_id, c.name, c.entity_type, c.n_articles, score))
        if len(out) == limit:
            break
    return RailResult(out, reason=None)


def _fetch_rail_candidates(session, entity_id: int, fetch_limit: Optional[int]) -> List[RailCandidate]:
    limit_sql = " LIMIT :lim" if fetch_limit is not None else ""
    params = {"id": entity_id} if fetch_limit is None else {"id": entity_id, "lim": fetch_limit}
    # SYS-133 (#510): rank and limit before joining entities so a hub avoids a full entities hash join + temp spill.
    rows = session.execute(text(
        "SELECT e.entity_id, e.name, e.entity_type, p.n_articles, p.npmi FROM ("
        "  SELECT other, n_articles, npmi FROM ("
        "    SELECT entity_b AS other, n_articles, npmi FROM entity_comentions WHERE entity_a = :id"
        "    UNION ALL SELECT entity_a AS other, n_articles, npmi FROM entity_comentions WHERE entity_b = :id"
        "  ) raw"
        f"  ORDER BY raw.npmi * ln(1 + raw.n_articles) DESC, raw.other{limit_sql}"
        ") p "
        "JOIN entities e ON e.entity_id = p.other "
        "ORDER BY p.npmi * ln(1 + p.n_articles) DESC, e.entity_id"), params).fetchall()
    if not rows:
        return []
    aliases: Dict[int, List[str]] = {}
    for eid, alias in session.execute(text(
            "SELECT entity_id, alias_name FROM entity_aliases WHERE entity_id = ANY(:ids)"),
            {"ids": [r.entity_id for r in rows]}).fetchall():
        aliases.setdefault(eid, []).append(alias)
    return [RailCandidate(r.entity_id, r.name, r.entity_type, r.n_articles, r.npmi,
                          tuple(aliases.get(r.entity_id, ()))) for r in rows]


def read_rail(session, entity_id: int, limit: int = DEFAULT_RAIL_LIMIT,
              anchor_name: Optional[str] = None,
              credited_ids: Optional[AbstractSet[int]] = None,
              anchor_type: Optional[str] = None) -> RailResult:
    """Read an anchor's rail v2 from Postgres (`entity_comentions` + `entities` + `entity_aliases`)."""
    credited = load_credited_source_ids() if credited_ids is None else credited_ids
    if entity_id in credited:
        return RailResult([], reason=REASON_CREDITED_SOURCE)
    if anchor_name is None or anchor_type is None:
        row = session.execute(text("SELECT name, entity_type FROM entities WHERE entity_id = :id"),
                              {"id": entity_id}).fetchone()
        if row is None:
            return RailResult([], reason=None)
        anchor_name, anchor_type = row[0], row[1]
    if anchor_type == "PERSON" and is_initials_only(anchor_name):
        return RailResult([], reason=REASON_INITIALS_ONLY)
    fetch_limit = max(limit * 10, RAIL_CANDIDATE_FETCH)
    candidates = _fetch_rail_candidates(session, entity_id, fetch_limit)
    result = select_rail(entity_id, anchor_name, candidates, limit=limit, credited_ids=credited,
                         anchor_type=anchor_type)
    if len(result.entries) < limit and len(candidates) == fetch_limit:
        candidates = _fetch_rail_candidates(session, entity_id, None)
        result = select_rail(entity_id, anchor_name, candidates, limit=limit, credited_ids=credited,
                             anchor_type=anchor_type)
    return result


def build_pairs(articles: Iterable[Article], entity_types: Dict[int, str]) -> List[Pair]:
    """The kept pairs, best NPMI first. `articles` is iterated twice; `entity_types` maps an id to its type."""
    n, df, outlets = 0, Counter(), {}
    for article in articles:
        n += 1
        df.update(set(article.entity_ids))
        outlets.setdefault(article.source, len(outlets))
    if not n:
        return []
    keep = {e for e, c in df.items()
            if c >= MIN_ARTICLES and not (entity_types.get(e) == "LOCATION" and c >= HUB_SHARE * n)}
    width = len(outlets)
    one, mask = 1 << width, (1 << width) - 1
    counts: Dict[int, int] = {}
    for article in articles:
        if is_excluded_article(article, entity_types):
            continue
        bit = 1 << outlets[article.source]
        ids = sorted({e for e in article.entity_ids if e in keep})
        for i, x in enumerate(ids):
            for y in ids[i + 1:]:
                key = x << 32 | y
                counts[key] = (counts.get(key, 0) + one) | bit
    pairs = []
    for key, value in counts.items():
        n_xy, n_outlets = value >> width, bin(value & mask).count("1")
        if n_xy >= MIN_ARTICLES and n_outlets >= MIN_OUTLETS:
            x, y = key >> 32, key & 0xFFFFFFFF
            pairs.append(Pair(x, y, n_xy, n_outlets, npmi(n_xy, df[x], df[y], n)))
    return sorted(pairs, key=lambda p: (-p.npmi, p.entity_a, p.entity_b))


class _WindowArticles:
    """The window's articles, one query per iteration (build_pairs reads them twice, in one snapshot)."""

    def __init__(self, session, since: date):
        self.session, self.since = session, since

    def __iter__(self):
        rows = self.session.execute(text(
            "SELECT sitemap_id, min(source) AS source, array_agg(DISTINCT entity_id) AS ids, "
            "min(event_type) AS event_type FROM entity_mentions "
            "WHERE posted_at >= :since GROUP BY sitemap_id").execution_options(stream_results=True),
            {"since": self.since})
        for r in rows:
            yield Article(r.sitemap_id, r.source or "", r.ids, r.event_type)


def _insert(session, pairs: List[Pair]) -> None:
    session.execute(text(
        "INSERT INTO entity_comentions (entity_a, entity_b, n_articles, n_outlets, npmi) "
        "SELECT * FROM unnest(CAST(:a AS bigint[]), CAST(:b AS bigint[]), CAST(:n AS int[]), CAST(:o AS int[]), "
        "CAST(:p AS float8[]))"),
        {"a": [p.entity_a for p in pairs], "b": [p.entity_b for p in pairs], "n": [p.n_articles for p in pairs],
         "o": [p.n_outlets for p in pairs], "p": [p.npmi for p in pairs]})


def rebuild(client, today: Optional[date] = None) -> int:
    """Replace entity_comentions with the pairs of the window ending `today`; returns how many were written."""
    since = (today or date.today()) - timedelta(days=WINDOW_DAYS)
    with client.get_session() as session:
        # both passes and the replace see one snapshot of entity_mentions
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        types = dict(session.execute(text("SELECT entity_id, entity_type FROM entities")).fetchall())
        pairs = build_pairs(_WindowArticles(session, since), types)
        session.execute(text("DELETE FROM entity_comentions"))
        _insert(session, pairs)
        session.commit()
    logger.info(f"co-mentions: {len(pairs)} pairs over the mentions since {since}")
    return len(pairs)


def _vacuum_mentions(client) -> None:
    """SYS-283: PG 12 has no insert-triggered autovacuum; refresh entity_mentions' visibility map so
    idx_mentions_entity_posted stays an index-only scan on cold buffers."""
    session_factory = getattr(client, "Session", None)
    engine = session_factory.kw.get("bind") if session_factory is not None and hasattr(session_factory, "kw") else None
    if engine is None:
        return
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("VACUUM ANALYZE entity_mentions"))


def run(client, today: Optional[date] = None) -> int:
    """`rebuild` bracketed by its crawl_log row (task 'comentions'); a failure is recorded and re-raised."""
    with client.get_session() as session:
        log_id = session.execute(text("INSERT INTO crawl_log (website, task, status, started_at) "
                                      "VALUES ('ALL', :t, 'started', NOW()) RETURNING log_id"), {"t": TASK}).scalar()
        session.commit()
    try:
        count = rebuild(client, today)
        _vacuum_mentions(client)
    except Exception as e:
        _finish(client, log_id, "failed", None, f"{type(e).__name__}: {e}"[:500])
        raise
    _finish(client, log_id, "completed", count, None)
    return count


def _finish(client, log_id: int, status: str, count: Optional[int], error: Optional[str]) -> None:
    with client.get_session() as session:
        session.execute(text("UPDATE crawl_log SET status = :s, article_count = :c, error_msg = :e, "
                             "finished_at = NOW() WHERE log_id = :i"),
                        {"s": status, "c": count, "e": error, "i": log_id})
        session.commit()
