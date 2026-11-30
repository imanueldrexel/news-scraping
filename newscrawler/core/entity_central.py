"""SYS-259 (#549, ADR-036): the one rule for "this article is central to this entity" -- the entity is named in the
headline or in the lead (the first two paragraphs), by a whole-word, case-folded match on its name or any alias.

/entitas (`web/entity_pages._headlines`) and the timeline (`core/timeline_build`, and `entity_events` after it) read
the rule from here, so a headline row on the page and a member of an entity's moment are the same article. The rule
moved from `web/entity_pages._names_pattern` and SYS-250's `timeline_eval.load_rows` unchanged (owner decision 5,
SYS-250); `scripts/check_entity_central_parity.py` compares this module with the research loader.
"""
import re
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence, Set

from sqlalchemy import text

LEAD_PARAGRAPHS = 2             # an article's lead: its first two paragraphs (what NEWS_L1 embeds)


class CentralArticle(NamedTuple):
    sitemap_id: int
    source: str
    published_at: object        # tz-aware datetime
    headline: str
    body: str
    lead: str


def names_pattern(names: Sequence[str]) -> Optional["re.Pattern"]:
    names = sorted({n.casefold().strip() for n in names if n and n.strip()}, key=len, reverse=True)
    if not names:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(n) for n in names) + r")(?!\w)")


def lead_of(body: Optional[str]) -> str:
    paragraphs = [p.strip() for p in (body or "").split("\n") if p.strip()]
    return " ".join(paragraphs[:LEAD_PARAGRAPHS])


def is_central(pattern: "re.Pattern", headline: Optional[str], lead: Optional[str]) -> bool:
    return bool(pattern.search((headline or "").casefold()) or pattern.search((lead or "").casefold()))


def central_entity_ids(headline: Optional[str], body: Optional[str],
                       names_by_entity: Mapping[int, Sequence[str]]) -> Set[int]:
    """The entities among `names_by_entity` (entity_id -> its name and aliases) this article is central to."""
    lead = lead_of(body)
    out = set()
    for entity_id, names in names_by_entity.items():
        pattern = names_pattern(names)
        if pattern is not None and is_central(pattern, headline, lead):
            out.add(entity_id)
    return out


def central_articles(session, entity_id: int, days: int) -> List[CentralArticle]:
    """The entity's central articles of the last `days` days by `posted_at`, earliest first. An article placed by its
    posted_at date alone is put at that date's WIB midnight, as OPS-57's anchors do (`published_at` has no backfill)."""
    rows = session.execute(text(
        "SELECT DISTINCT s.sitemap_id, s.sources, COALESCE(s.published_at, to_timestamp(CAST(s.posted_at AS text) "
        "|| ' +07', 'YYYYMMDD TZH')) AS published_at, s.headline, a.extracted_text FROM entity_mentions m "
        "JOIN sitemaps s ON s.sitemap_id = m.sitemap_id JOIN articles a ON a.sitemap_id = s.sitemap_id "
        "WHERE m.entity_id = :e AND s.posted_at >= CAST(to_char(now() - make_interval(days => :d), 'YYYYMMDD') "
        "AS integer)"), {"e": entity_id, "d": days}).fetchall()
    if not rows:
        return []
    pattern = names_pattern([r[0] for r in session.execute(text(
        "SELECT name FROM entities WHERE entity_id = :e "
        "UNION SELECT alias_name FROM entity_aliases WHERE entity_id = :e"), {"e": entity_id})])
    if pattern is None:
        raise ValueError(f"entity {entity_id} has no name or alias to tell a central article by")
    out = [CentralArticle(r.sitemap_id, r.sources, r.published_at, r.headline or "", r.extracted_text or "",
                          lead_of(r.extracted_text))
           for r in rows if is_central(pattern, r.headline, lead_of(r.extracted_text))]
    return sorted(out, key=lambda r: (r.published_at, r.sitemap_id))


def central_sitemap_ids(session, entity_id: int, days: int) -> Set[int]:
    return {r.sitemap_id for r in central_articles(session, entity_id, days)}


def names_of(session, entity_ids: Sequence[int]) -> Dict[int, List[str]]:
    """entity_id -> its name and aliases, for `central_entity_ids`."""
    out: Dict[int, List[str]] = {}
    if not entity_ids:
        return out
    for eid, name in session.execute(text(
            "SELECT entity_id, name FROM entities WHERE entity_id = ANY(:ids) "
            "UNION SELECT entity_id, alias_name FROM entity_aliases WHERE entity_id = ANY(:ids)"),
            {"ids": list(entity_ids)}):
        out.setdefault(eid, []).append(name)
    return out
