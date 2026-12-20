#!/usr/bin/env python3
"""SYS-335 (#699, ADR-049) / OPS-90 (#714): Nightly $0/day builder for `person_org_affiliations` and `article_quotes`.

Usage:
    venv\\Scripts\\python.exe scripts/build_affiliations_quotes.py --dry-run
    venv\\Scripts\\python.exe scripts/build_affiliations_quotes.py [--lookback-days 7] [--since-posted-at YYYYMMDD] [--no-comention-fallback]

Strictly $0/day LLM cost (zero network/LLM calls). Uses keyset-batched article scanning
(< 300 MB RSS, < 60 s), filters out unextracted articles lacking `entity_mentions`, and
upserts idempotently into `person_org_affiliations` and `article_quotes` (unless `--dry-run`).
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta
import gc
import hashlib
import os
from pathlib import Path
import sys
import time
from typing import Dict, List, Optional, Set

import psutil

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
    compute_5gram_shingles,
    extract_article_quotes,
)

DEFAULT_LOOKBACK_DAYS = 7
DEFAULT_BATCH_SIZE = 1000


@dataclass(frozen=True)
class BuildStats:
    affiliations_upserted: int
    quotes_upserted: int
    canonical_quotes: int
    abstained_quotes: int
    named_quotes: int = 0
    articles_scanned: int = 0
    peak_rss_mb: float = 0.0
    runtime_s: float = 0.0


def resolve_since_posted_at(
    since_posted_at: Optional[int],
    *,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    today: Optional[date] = None,
) -> Optional[int]:
    """Resolve YYYYMMDD lower bound: explicit `--since-posted-at` overrides `--lookback-days`."""
    if since_posted_at is not None:
        return int(since_posted_at)
    if lookback_days and int(lookback_days) > 0:
        d = (today or date.today()) - timedelta(days=int(lookback_days))
        return d.year * 10000 + d.month * 100 + d.day
    return None


def _connect(dry_run: bool = False):
    import psycopg2

    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )
    if dry_run:
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            cur.execute("SHOW transaction_read_only")
            if str(cur.fetchone()[0]).lower() != "on":
                raise RuntimeError("dry-run requires transaction_read_only = on")
    return conn


def _has_role_text_column(cur) -> bool:
    cur.execute(
        "SELECT EXISTS ("
        "  SELECT 1 FROM information_schema.columns "
        "  WHERE table_name = 'entity_mentions' AND column_name = 'role_text'"
        ")"
    )
    return bool(cur.fetchone()[0])


def _load_entities(cur, since_posted_at: Optional[int] = None) -> List[EntityNode]:
    if since_posted_at is not None:
        cur.execute(
            "SELECT DISTINCT e.entity_id, e.name, e.entity_type, e.ticker, e.subtype "
            "FROM entities e "
            "JOIN entity_mentions m ON m.entity_id = e.entity_id "
            "JOIN sitemaps s ON s.sitemap_id = m.sitemap_id "
            "WHERE e.entity_type = ANY(%s) AND s.posted_at >= %s",
            (list(CLEAN_ENTITY_TYPES), since_posted_at),
        )
    else:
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


def _load_comentions(cur, active_entity_ids: Optional[Set[int]] = None) -> List[ComentionInput]:
    cur.execute(
        "SELECT EXISTS ("
        "  SELECT 1 FROM information_schema.tables "
        "  WHERE table_name = 'entity_comentions'"
        ")"
    )
    if not cur.fetchone()[0]:
        return []
    if active_entity_ids is not None:
        if not active_entity_ids:
            return []
        ids_list = list(active_entity_ids)
        cur.execute(
            "SELECT entity_a, entity_b, n_articles, npmi "
            "FROM entity_comentions "
            "WHERE n_articles >= 3 AND npmi >= 0.35 "
            "  AND entity_a = ANY(%s) AND entity_b = ANY(%s)",
            (ids_list, ids_list),
        )
    else:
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
    tuples = [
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
        )
        for r in rows
    ]
    try:
        from psycopg2.extras import execute_values

        if hasattr(cur, "mogrify"):
            sql_bulk = """
                INSERT INTO person_org_affiliations (
                    person_entity_id, org_entity_id, role_label, is_former,
                    is_corsec_or_spokesperson, evidence_count, confidence,
                    first_seen, last_seen
                )
                VALUES %s
                ON CONFLICT (person_entity_id, org_entity_id, is_former)
                DO UPDATE SET
                    role_label = EXCLUDED.role_label,
                    is_corsec_or_spokesperson = EXCLUDED.is_corsec_or_spokesperson,
                    evidence_count = EXCLUDED.evidence_count,
                    confidence = EXCLUDED.confidence,
                    first_seen = LEAST(person_org_affiliations.first_seen, EXCLUDED.first_seen),
                    last_seen = GREATEST(person_org_affiliations.last_seen, EXCLUDED.last_seen)
            """
            execute_values(cur, sql_bulk, tuples, page_size=500)
            return len(rows)
    except ImportError:
        pass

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
    for t in tuples:
        cur.execute(sql, t)
    return len(rows)


def _upsert_quotes(cur, rows: List[ExtractedQuote]) -> int:
    if not rows:
        return 0
    tuples = [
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
        )
        for q in rows
    ]
    try:
        from psycopg2.extras import execute_values

        if hasattr(cur, "mogrify"):
            sql_bulk = """
                INSERT INTO article_quotes (
                    sitemap_id, event_id, speaker_entity_id, speaker_org_id,
                    is_former_speaker, quote_text, quote_5gram_hash,
                    is_canonical_quote, quote_verb, published_at
                )
                VALUES %s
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
            execute_values(cur, sql_bulk, tuples, page_size=500)
            return len(rows)
    except ImportError:
        pass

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
    for t in tuples:
        cur.execute(sql, t)
    return len(rows)


def run_nightly_build(
    conn,
    *,
    since_posted_at: Optional[int] = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    allow_comention_fallback: bool = True,
    dry_run: bool = False,
) -> BuildStats:
    """Build and idempotently upsert person_org_affiliations and article_quotes at $0/day LLM cost."""
    t0 = time.perf_counter()
    proc = psutil.Process()
    peak_rss = proc.memory_info().rss / (1024.0 * 1024.0)
    step = max(1, int(batch_size))

    with conn.cursor() as cur:
        entities = _load_entities(cur, since_posted_at=since_posted_at)
        mentions = _load_mentions(cur, since_posted_at=since_posted_at)
        active_ids = {e.entity_id for e in entities} if since_posted_at is not None else None
        comentions = _load_comentions(cur, active_entity_ids=active_ids)

        affiliations = build_affiliations(
            entities=entities,
            mentions=mentions,
            comentions=comentions,
            allow_comention_fallback=allow_comention_fallback,
        )
        aff_count = 0 if dry_run else _upsert_affiliations(cur, affiliations)

        # Build lookup: best affiliation per person_entity_id (prefer non-former, highest confidence/evidence)
        best_aff: Dict[int, AffiliationRecord] = {}
        for a in sorted(
            affiliations,
            key=lambda r: (r.is_former, -r.confidence, -r.evidence_count, r.org_entity_id),
        ):
            if a.person_entity_id not in best_aff:
                best_aff[a.person_entity_id] = a

        person_by_id = {e.entity_id: e for e in entities if e.entity_type == "PERSON"}
        mentions_by_sitemap: Dict[int, List[MentionInput]] = defaultdict(list)
        for m in mentions:
            if m.entity_id in person_by_id:
                mentions_by_sitemap[m.sitemap_id].append(m)

        # Free intermediate structures before scanning articles
        del mentions, comentions, entities, affiliations
        gc.collect()
        peak_rss = max(peak_rss, proc.memory_info().rss / (1024.0 * 1024.0))

        date_clause = "AND s.posted_at >= %s " if since_posted_at is not None else ""
        sql_articles = (
            "SELECT a.sitemap_id, em.event_id, a.extracted_text, s.published_at "
            "FROM articles a "
            "JOIN sitemaps s ON s.sitemap_id = a.sitemap_id "
            "LEFT JOIN event_members em ON em.sitemap_id = a.sitemap_id "
            "WHERE (a.knowledge_extracted = 1 "
            "       OR EXISTS (SELECT 1 FROM entity_mentions m WHERE m.sitemap_id = a.sitemap_id)) "
            f"{date_clause}"
            "AND a.sitemap_id > %s "
            "ORDER BY a.sitemap_id "
            "LIMIT %s"
        )

        # Compact 8-byte shingle digests per event_id keep streaming 5-gram dedup under < 300 MB RSS
        seen_shingles_by_event: Dict[int, Set[bytes]] = {}
        q_count = 0
        canonical_count = 0
        abstained_count = 0
        named_count = 0
        articles_scanned = 0
        last_sid = 0

        while True:
            params = (since_posted_at, last_sid, step) if since_posted_at is not None else (last_sid, step)
            cur.execute(sql_articles, params)
            rows = cur.fetchall()
            if not rows:
                break

            batch_quotes: List[ExtractedQuote] = []
            for sid, ev_id, text, pub_at in rows:
                sid_i = int(sid)
                if sid_i > last_sid:
                    last_sid = sid_i
                articles_scanned += 1
                cands: List[EntityCandidate] = []
                for m in mentions_by_sitemap.get(sid_i, ()):
                    ent = person_by_id[m.entity_id]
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
                for q in qs:
                    is_canon = True
                    if q.event_id is not None:
                        shingles = compute_5gram_shingles(q.quote_text)
                        digests = {
                            hashlib.blake2b(" ".join(s).encode("utf-8"), digest_size=8).digest()
                            for s in shingles
                        }
                        seen = seen_shingles_by_event.setdefault(q.event_id, set())
                        if digests and any(d in seen for d in digests):
                            is_canon = False
                        else:
                            seen.update(digests)
                    slim = replace(q, context_excerpt="", is_canonical_quote=is_canon)
                    batch_quotes.append(slim)

            if batch_quotes:
                canonical_count += sum(1 for q in batch_quotes if q.is_canonical_quote)
                named_count += sum(1 for q in batch_quotes if q.speaker_entity_id is not None)
                abstained_count += sum(1 for q in batch_quotes if q.speaker_entity_id is None)
                if not dry_run:
                    q_count += _upsert_quotes(cur, batch_quotes)

            peak_rss = max(peak_rss, proc.memory_info().rss / (1024.0 * 1024.0))
            if len(rows) < step:
                break

    if not dry_run:
        conn.commit()
    peak_rss = max(peak_rss, proc.memory_info().rss / (1024.0 * 1024.0))
    return BuildStats(
        affiliations_upserted=aff_count,
        quotes_upserted=q_count,
        canonical_quotes=canonical_count,
        abstained_quotes=abstained_count,
        named_quotes=named_count,
        articles_scanned=articles_scanned,
        peak_rss_mb=round(peak_rss, 2),
        runtime_s=round(time.perf_counter() - t0, 2),
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nightly $0/day affiliation & quote builder (SYS-335 / OPS-90).")
    parser.add_argument("--since-posted-at", type=int, default=None, help="Optional YYYYMMDD lower bound (overrides --lookback-days)")
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=DEFAULT_LOOKBACK_DAYS,
        help=f"Incremental trailing lookback window in days (default: {DEFAULT_LOOKBACK_DAYS}; 0 = full scan)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Keyset batch size for article scanning (default: {DEFAULT_BATCH_SIZE})",
    )
    parser.add_argument("--no-comention-fallback", action="store_true", help="Require role_text match only")
    parser.add_argument("--dry-run", action="store_true", help="Read-only mode (transaction_read_only = on); persist nothing")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    since_val = resolve_since_posted_at(args.since_posted_at, lookback_days=args.lookback_days)

    conn = _connect(dry_run=args.dry_run)
    try:
        stats = run_nightly_build(
            conn,
            since_posted_at=since_val,
            batch_size=args.batch_size,
            allow_comention_fallback=not args.no_comention_fallback,
            dry_run=args.dry_run,
        )
        mode = "dry-run" if args.dry_run else "write"
        print(
            f"SYS-335 nightly build [{mode}] since={since_val} articles={stats.articles_scanned} "
            f"affiliations={stats.affiliations_upserted} quotes_written={stats.quotes_upserted} "
            f"named={stats.named_quotes} abstained={stats.abstained_quotes} canonical={stats.canonical_quotes} "
            f"peak_rss_mb={stats.peak_rss_mb} runtime_s={stats.runtime_s} llm_cost=$0.00"
        )
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
