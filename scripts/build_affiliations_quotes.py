#!/usr/bin/env python3
"""SYS-335 (#699, ADR-049): Nightly $0/day builder for `person_org_affiliations` and `article_quotes`.

Usage:
    venv\\Scripts\\python.exe scripts/build_affiliations_quotes.py [--since-posted-at YYYYMMDD] [--no-comention-fallback]

Strictly $0/day LLM cost (zero network/LLM calls). Upserts idempotently into
`person_org_affiliations` and `article_quotes`.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES  # noqa: E402
from newscrawler.core.person_affiliations import (  # noqa: E402
    AffiliationRecord,
    ComentionInput,
    EntityNode,
    MentionInput,
    build_affiliations,
)
from newscrawler.core.quote_parser import (  # noqa: E402
    ArticleQuoteInput,
    EntityCandidate,
    ExtractedQuote,
    deduplicate_event_quotes,
    extract_article_quotes,
)


@dataclass(frozen=True)
class BuildStats:
    affiliations_upserted: int
    quotes_upserted: int
    canonical_quotes: int
    abstained_quotes: int


def _has_role_text_column(cur) -> bool:
    cur.execute(
        "SELECT EXISTS ("
        "  SELECT 1 FROM information_schema.columns "
        "  WHERE table_name = 'entity_mentions' AND column_name = 'role_text'"
        ")"
    )
    return bool(cur.fetchone()[0])


def _load_entities(cur) -> List[EntityNode]:
    cur.execute(
        "SELECT entity_id, name, entity_type, ticker, subtype "
        "FROM entities WHERE entity_type = ANY(%s)",
        (list(CLEAN_ENTITY_TYPES),),
    )
    return [
        EntityNode(
            entity_id=int(eid),
            name=name or "",
            entity_type=etype or "",
            ticker=ticker,
            subtype=subtype,
        )
        for eid, name, etype, ticker, subtype in cur.fetchall()
    ]


def _load_mentions(cur, since_posted_at: Optional[int]) -> List[MentionInput]:
    has_role = _has_role_text_column(cur)
    role_expr = "m.role_text" if has_role else "NULL::text AS role_text"
    where = "WHERE s.posted_at >= %s" if since_posted_at is not None else ""
    params = (since_posted_at,) if since_posted_at is not None else ()
    cur.execute(
        f"SELECT m.sitemap_id, m.entity_id, {role_expr}, m.posted_at "
        f"FROM entity_mentions m JOIN sitemaps s ON s.sitemap_id = m.sitemap_id {where}",
        params,
    )
    return [
        MentionInput(
            sitemap_id=int(sid),
            entity_id=int(eid),
            role_text=role_text,
            posted_at=posted_at,
        )
        for sid, eid, role_text, posted_at in cur.fetchall()
    ]


def _load_comentions(cur) -> List[ComentionInput]:
    cur.execute(
        "SELECT EXISTS ("
        "  SELECT 1 FROM information_schema.tables "
        "  WHERE table_name = 'entity_comentions'"
        ")"
    )
    if not cur.fetchone()[0]:
        return []
    cur.execute(
        "SELECT entity_a, entity_b, n_articles, npmi "
        "FROM entity_comentions WHERE n_articles >= 3 AND npmi >= 0.35"
    )
    return [
        ComentionInput(
            entity_a=int(a),
            entity_b=int(b),
            co_count=int(cnt),
            npmi=float(npmi),
        )
        for a, b, cnt, npmi in cur.fetchall()
    ]


def _upsert_affiliations(cur, rows: List[AffiliationRecord]) -> int:
    if not rows:
        return 0
    sql = """
        INSERT INTO person_org_affiliations (
            person_entity_id, org_entity_id, role_label, is_former,
            is_corsec_or_spokesperson, evidence_count, confidence,
            first_seen, last_seen
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (person_entity_id, org_entity_id, is_former)
        DO UPDATE SET
            role_label = EXCLUDED.role_label,
            is_corsec_or_spokesperson = EXCLUDED.is_corsec_or_spokesperson,
            evidence_count = EXCLUDED.evidence_count,
            confidence = EXCLUDED.confidence,
            first_seen = LEAST(person_org_affiliations.first_seen, EXCLUDED.first_seen),
            last_seen = GREATEST(person_org_affiliations.last_seen, EXCLUDED.last_seen)
    """
    for r in rows:
        cur.execute(
            sql,
            (
                r.person_entity_id,
                r.org_entity_id,
                r.role_label,
                r.is_former,
                r.is_corsec_or_spokesperson,
                r.evidence_count,
                r.confidence,
                r.first_seen,
                r.last_seen,
            ),
        )
    return len(rows)


def _upsert_quotes(cur, rows: List[ExtractedQuote]) -> int:
    if not rows:
        return 0
    sql = """
        INSERT INTO article_quotes (
            sitemap_id, event_id, speaker_entity_id, speaker_org_id,
            is_former_speaker, quote_text, quote_5gram_hash,
            is_canonical_quote, quote_verb, published_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (sitemap_id, quote_5gram_hash)
        DO UPDATE SET
            event_id = EXCLUDED.event_id,
            speaker_entity_id = EXCLUDED.speaker_entity_id,
            speaker_org_id = EXCLUDED.speaker_org_id,
            is_former_speaker = EXCLUDED.is_former_speaker,
            quote_text = EXCLUDED.quote_text,
            is_canonical_quote = EXCLUDED.is_canonical_quote,
            quote_verb = EXCLUDED.quote_verb,
            published_at = EXCLUDED.published_at
    """
    for q in rows:
        cur.execute(
            sql,
            (
                q.sitemap_id,
                q.event_id,
                q.speaker_entity_id,
                q.speaker_org_id,
                q.is_former_speaker,
                q.quote_text,
                q.quote_5gram_hash,
                q.is_canonical_quote,
                q.quote_verb,
                q.published_at,
            ),
        )
    return len(rows)


def run_nightly_build(
    conn,
    *,
    since_posted_at: Optional[int] = None,
    allow_comention_fallback: bool = True,
) -> BuildStats:
    """Build and idempotently upsert person_org_affiliations and article_quotes at $0/day LLM cost."""
    with conn.cursor() as cur:
        entities = _load_entities(cur)
        mentions = _load_mentions(cur, since_posted_at=since_posted_at)
        comentions = _load_comentions(cur)

        affiliations = build_affiliations(
            entities=entities,
            mentions=mentions,
            comentions=comentions,
            allow_comention_fallback=allow_comention_fallback,
        )
        aff_count = _upsert_affiliations(cur, affiliations)

        # Build lookup: best affiliation per person_entity_id (prefer non-former, highest confidence/evidence)
        best_aff: Dict[int, AffiliationRecord] = {}
        for a in sorted(
            affiliations,
            key=lambda r: (r.is_former, -r.confidence, -r.evidence_count, r.org_entity_id),
        ):
            if a.person_entity_id not in best_aff:
                best_aff[a.person_entity_id] = a

        ent_by_id = {e.entity_id: e for e in entities}
        mentions_by_sitemap: Dict[int, List[MentionInput]] = defaultdict(list)
        for m in mentions:
            if m.entity_id in ent_by_id and ent_by_id[m.entity_id].entity_type == "PERSON":
                mentions_by_sitemap[m.sitemap_id].append(m)

        where_art = "WHERE s.posted_at >= %s" if since_posted_at is not None else ""
        params_art = (since_posted_at,) if since_posted_at is not None else ()
        cur.execute(
            f"""
            SELECT a.sitemap_id, em.event_id, a.extracted_text, s.published_at
            FROM articles a
            JOIN sitemaps s ON s.sitemap_id = a.sitemap_id
            LEFT JOIN event_members em ON em.sitemap_id = a.sitemap_id
            {where_art}
            ORDER BY s.published_at NULLS LAST, a.sitemap_id
            """,
            params_art,
        )

        all_quotes: List[ExtractedQuote] = []
        for sid, ev_id, text, pub_at in cur.fetchall():
            sid_i = int(sid)
            cands: List[EntityCandidate] = []
            for m in mentions_by_sitemap.get(sid_i, ()):
                ent = ent_by_id[m.entity_id]
                aff = best_aff.get(m.entity_id)
                cands.append(
                    EntityCandidate(
                        entity_id=ent.entity_id,
                        name=ent.name,
                        entity_type=ent.entity_type,
                        role_text=m.role_text or (aff.role_label if aff else None),
                        org_entity_id=aff.org_entity_id if aff else None,
                        is_former=aff.is_former if aff else False,
                    )
                )
            qs = extract_article_quotes(
                ArticleQuoteInput(
                    sitemap_id=sid_i,
                    event_id=int(ev_id) if ev_id is not None else None,
                    text=text or "",
                    published_at=pub_at,
                    entities=cands,
                )
            )
            all_quotes.extend(qs)

        deduped = deduplicate_event_quotes(all_quotes)
        q_count = _upsert_quotes(cur, deduped)

    conn.commit()
    return BuildStats(
        affiliations_upserted=aff_count,
        quotes_upserted=q_count,
        canonical_quotes=sum(1 for q in deduped if q.is_canonical_quote),
        abstained_quotes=sum(1 for q in deduped if q.speaker_entity_id is None),
    )


def main(argv: Optional[List[str]] = None) -> int:
    import psycopg2

    parser = argparse.ArgumentParser(description="Nightly $0/day affiliation & quote builder (SYS-335).")
    parser.add_argument("--since-posted-at", type=int, default=None, help="Optional YYYYMMDD lower bound")
    parser.add_argument("--no-comention-fallback", action="store_true", help="Require role_text match only")
    args = parser.parse_args(argv)

    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )
    try:
        stats = run_nightly_build(
            conn,
            since_posted_at=args.since_posted_at,
            allow_comention_fallback=not args.no_comention_fallback,
        )
        print(
            f"SYS-335 nightly build OK: affiliations={stats.affiliations_upserted} "
            f"quotes={stats.quotes_upserted} canonical={stats.canonical_quotes} "
            f"abstained={stats.abstained_quotes}"
        )
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
