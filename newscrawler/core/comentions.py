"""SYS-228 (#500, ADR-034 §8): the co-mention pairs the /entitas rail reads, rebuilt nightly after extraction.

Over the articles with a mention in the last WINDOW_DAYS days, a pair of entities is kept when it shares at least
MIN_ARTICLES articles from at least MIN_OUTLETS outlets, and is ranked by NPMI over those articles. A LOCATION in
at least HUB_SHARE of them (Jakarta, Indonesia) is in no pair; a person or an organisation is never excluded for
being frequent (Prabowo is signal). The bar and the floors were fixed before any result (ADR-034 §9).

`build_pairs` is pure and reads its articles twice: document frequencies first, then the pairs of the entities that
can still reach the floors. A pair's count and outlets share one int (count above an outlet bitmask), because the
90-day window holds ~1.8M distinct pairs. `rebuild` replaces the table in one transaction."""
import logging
import math
from collections import Counter
from datetime import date, timedelta
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence

from sqlalchemy import text

logger = logging.getLogger(__name__)

TASK = "comentions"
WINDOW_DAYS = 90
MIN_ARTICLES = 3
MIN_OUTLETS = 2
HUB_SHARE = 0.05


class Article(NamedTuple):
    sitemap_id: int
    source: str
    entity_ids: Sequence[int]


class Pair(NamedTuple):
    entity_a: int           # the smaller id
    entity_b: int
    n_articles: int
    n_outlets: int
    npmi: float


def npmi(n_xy: int, n_x: int, n_y: int, n: int) -> float:
    """Normalised PMI of two entities over n articles; 1.0 when they share every article."""
    p_xy = n_xy / n
    if p_xy >= 1.0:
        return 1.0
    return math.log(p_xy / ((n_x / n) * (n_y / n))) / -math.log(p_xy)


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
            "SELECT sitemap_id, min(source) AS source, array_agg(DISTINCT entity_id) AS ids FROM entity_mentions "
            "WHERE posted_at >= :since GROUP BY sitemap_id").execution_options(stream_results=True),
            {"since": self.since})
        for r in rows:
            yield Article(r.sitemap_id, r.source or "", r.ids)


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


def run(client, today: Optional[date] = None) -> int:
    """`rebuild` bracketed by its crawl_log row (task 'comentions'); a failure is recorded and re-raised."""
    with client.get_session() as session:
        log_id = session.execute(text("INSERT INTO crawl_log (website, task, status, started_at) "
                                      "VALUES ('ALL', :t, 'started', NOW()) RETURNING log_id"), {"t": TASK}).scalar()
        session.commit()
    try:
        count = rebuild(client, today)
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
