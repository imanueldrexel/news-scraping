#!/usr/bin/env python3
"""SYS-336 (#700, ADR-049): Event voice-balance tracker & SILENCE_GAP corporate crisis detector.

Usage:
    venv\\Scripts\\python.exe scripts/detect_silence_gaps.py --dry-run
    venv\\Scripts\\python.exe scripts/detect_silence_gaps.py [--lookback-days 7] [--as-of ISO8601]

Strictly $0/day LLM cost (zero network/LLM calls). Reads active/frozen events involving watched
issuers (`watch_specs.seed_entity_ids`), evaluates canonical `article_quotes`, `person_org_affiliations`,
and official issuer statements, and idempotently upserts `event_voice_balance`.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import time
from typing import Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core.media_reach import load_media_groups  # noqa: E402
from newscrawler.core.silence_gap import (  # noqa: E402
    ArticleStatementInput,
    EventVoiceBalanceRecord,
    EventVoiceInput,
    QuoteVoiceInput,
    compute_event_voice_balance,
    load_alert_eligible_event_types,
)

DEFAULT_LOOKBACK_DAYS = 7


@dataclass(frozen=True)
class DetectStats:
    events_evaluated: int
    rows_upserted: int
    triggered_count: int
    suppressed_self_count: int
    runtime_s: float = 0.0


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


def _load_watched_issuer_ids(cur) -> Set[int]:
    cur.execute(
        "SELECT EXISTS ("
        "  SELECT 1 FROM information_schema.tables WHERE table_name = 'watch_specs'"
        ")"
    )
    if not cur.fetchone()[0]:
        return set()
    cur.execute("SELECT DISTINCT unnest(seed_entity_ids) FROM watch_specs")
    return {int(row[0]) for row in cur.fetchall() if row[0] is not None}


def _load_candidate_pairs(
    cur,
    watched_ids: Set[int],
    *,
    lookback_days: Optional[int] = None,
    as_of: Optional[datetime] = None,
    only_post_role_text: bool = False,
) -> Dict[Tuple[int, int], dict]:
    if not watched_ids:
        return {}
    id_list = sorted(watched_ids)
    clauses = [
        "ev.status IN ('active', 'frozen')",
        "em_ent.entity_id = ANY(%s)",
        "ent.entity_type = 'ORGANIZATION'",
    ]
    params: List[object] = [id_list]

    if lookback_days and int(lookback_days) > 0:
        ref = as_of or datetime.now(timezone.utc)
        cutoff = (ref - timedelta(days=int(lookback_days))).date()
        clauses.append("ev.last_date >= %s")
        params.append(cutoff)

    if only_post_role_text:
        clauses.append(
            "EXISTS ("
            "  SELECT 1 FROM entity_mentions rm "
            "  JOIN event_members rem ON rem.sitemap_id = rm.sitemap_id "
            "  WHERE rem.event_id = ev.event_id "
            "    AND rm.role_text IS NOT NULL AND btrim(rm.role_text) <> ''"
            ")"
        )

    where_sql = " AND ".join(clauses)
    cur.execute(
        f"""
        SELECT DISTINCT
            ev.event_id,
            em_ent.entity_id,
            ent.name,
            ent.ticker,
            COALESCE(ev.label, ''),
            s.headline,
            em_ent.event_type
        FROM events ev
        JOIN event_members em ON em.event_id = ev.event_id
        JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
        JOIN entity_mentions em_ent ON em_ent.sitemap_id = em.sitemap_id
        JOIN entities ent ON ent.entity_id = em_ent.entity_id
        WHERE {where_sql}
        ORDER BY ev.event_id, em_ent.entity_id
        """,
        tuple(params),
    )

    pairs: Dict[Tuple[int, int], dict] = {}
    for eid, tid, name, ticker, label, headline, ev_type in cur.fetchall():
        key = (int(eid), int(tid))
        entry = pairs.setdefault(
            key,
            {
                "name": name or "",
                "ticker": ticker,
                "label": label or "",
                "headlines": [],
                "event_types": set(),
            },
        )
        if headline:
            entry["headlines"].append(headline)
        if ev_type:
            entry["event_types"].add(ev_type)
    return pairs


def _load_quotes_by_event(cur, event_ids: Sequence[int]) -> Dict[int, List[QuoteVoiceInput]]:
    if not event_ids:
        return {}
    cur.execute(
        """
        SELECT
            aq.event_id,
            aq.sitemap_id,
            COALESCE(s.sources, ''),
            aq.speaker_entity_id,
            aq.speaker_org_id,
            COALESCE(org.name, ''),
            COALESCE(poa.role_label, ''),
            aq.is_former_speaker OR COALESCE(poa.is_former, false),
            COALESCE(poa.is_corsec_or_spokesperson, false),
            aq.is_canonical_quote,
            aq.quote_text,
            COALESCE(aq.published_at, s.published_at)
        FROM article_quotes aq
        JOIN sitemaps s ON s.sitemap_id = aq.sitemap_id
        LEFT JOIN entities org ON org.entity_id = aq.speaker_org_id
        LEFT JOIN person_org_affiliations poa
               ON poa.person_entity_id = aq.speaker_entity_id
              AND poa.org_entity_id = aq.speaker_org_id
              AND poa.is_former = aq.is_former_speaker
        WHERE aq.event_id = ANY(%s)
        ORDER BY aq.event_id, aq.quote_id
        """,
        (list(event_ids),),
    )
    by_event: Dict[int, List[QuoteVoiceInput]] = defaultdict(list)
    for (
        eid, sid, src, sp_id, sp_org_id, org_name, role_label,
        is_former, is_corsec, is_canon, qtxt, pub_at,
    ) in cur.fetchall():
        by_event[int(eid)].append(
            QuoteVoiceInput(
                sitemap_id=int(sid),
                source=src or "",
                speaker_entity_id=int(sp_id) if sp_id is not None else None,
                speaker_org_id=int(sp_org_id) if sp_org_id is not None else None,
                speaker_org_name=org_name or "",
                speaker_role=role_label or "",
                is_former_speaker=bool(is_former),
                is_corsec_or_spokesperson=bool(is_corsec),
                is_canonical_quote=bool(is_canon),
                quote_text=qtxt or "",
                published_at=pub_at,
            )
        )
    return by_event


def _load_articles_by_event(cur, event_ids: Sequence[int]) -> Dict[int, List[ArticleStatementInput]]:
    if not event_ids:
        return {}
    cur.execute(
        """
        SELECT em.event_id, em.sitemap_id, COALESCE(s.sources, ''), a.extracted_text, s.published_at
        FROM event_members em
        JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
        JOIN articles a ON a.sitemap_id = em.sitemap_id
        WHERE em.event_id = ANY(%s)
        ORDER BY em.event_id, em.sitemap_id
        """,
        (list(event_ids),),
    )
    by_event: Dict[int, List[ArticleStatementInput]] = defaultdict(list)
    for eid, sid, src, text, pub_at in cur.fetchall():
        by_event[int(eid)].append(
            ArticleStatementInput(
                sitemap_id=int(sid),
                source=src or "",
                text=text or "",
                published_at=pub_at,
            )
        )
    return by_event


def _upsert_voice_balance(cur, records: Sequence[EventVoiceBalanceRecord]) -> int:
    if not records:
        return 0
    tuples = [
        (
            r.event_id,
            r.target_entity_id,
            r.self_quote_count,
            r.regulator_quote_count,
            r.external_quote_count,
            r.independent_portal_count,
            r.first_external_at,
            r.first_self_at,
            r.silence_gap_hours,
            r.silence_gap_triggered,
        )
        for r in records
    ]
    sql_bulk = """
        INSERT INTO event_voice_balance (
            event_id, target_entity_id, self_quote_count, regulator_quote_count,
            external_quote_count, independent_portal_count, first_external_at,
            first_self_at, silence_gap_hours, silence_gap_triggered, updated_at
        )
        VALUES %s
        ON CONFLICT (event_id, target_entity_id)
        DO UPDATE SET
            self_quote_count = EXCLUDED.self_quote_count,
            regulator_quote_count = EXCLUDED.regulator_quote_count,
            external_quote_count = EXCLUDED.external_quote_count,
            independent_portal_count = EXCLUDED.independent_portal_count,
            first_external_at = EXCLUDED.first_external_at,
            first_self_at = EXCLUDED.first_self_at,
            silence_gap_hours = EXCLUDED.silence_gap_hours,
            silence_gap_triggered = EXCLUDED.silence_gap_triggered,
            updated_at = now()
    """
    from psycopg2.extras import execute_values

    execute_values(
        cur,
        sql_bulk,
        tuples,
        template="(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())",
        page_size=500,
    )
    return len(records)


def evaluate_silence_gaps(
    conn,
    *,
    as_of: Optional[datetime] = None,
    lookback_days: Optional[int] = None,
    only_post_role_text: bool = False,
) -> List[EventVoiceBalanceRecord]:
    """Read-only evaluation of voice balance & SILENCE_GAP triggers for watched issuers."""
    ref_time = as_of or datetime.now(timezone.utc)
    media_groups = load_media_groups()
    alert_eligible_types = load_alert_eligible_event_types()

    with conn.cursor() as cur:
        watched_ids = _load_watched_issuer_ids(cur)
        pairs = _load_candidate_pairs(
            cur,
            watched_ids,
            lookback_days=lookback_days,
            as_of=ref_time,
            only_post_role_text=only_post_role_text,
        )
        if not pairs:
            return []

        event_ids = sorted({eid for eid, _ in pairs})
        quotes_by_event = _load_quotes_by_event(cur, event_ids)
        articles_by_event = _load_articles_by_event(cur, event_ids)

    records: List[EventVoiceBalanceRecord] = []
    for (eid, tid), meta in sorted(pairs.items()):
        headline_combined = " | ".join(meta["headlines"])
        ev_input = EventVoiceInput(
            event_id=eid,
            target_entity_id=tid,
            target_entity_name=meta["name"],
            target_ticker=meta["ticker"],
            is_watched=True,
            event_types=sorted(meta["event_types"]),
            headline=headline_combined,
            event_label=meta["label"],
            quotes=quotes_by_event.get(eid, ()),
            articles=articles_by_event.get(eid, ()),
            as_of=ref_time,
        )
        records.append(
            compute_event_voice_balance(
                ev_input,
                media_groups=media_groups,
                alert_eligible_types=alert_eligible_types,
            )
        )
    return records


def run_detect_silence_gaps(
    conn,
    *,
    as_of: Optional[datetime] = None,
    lookback_days: Optional[int] = None,
    dry_run: bool = False,
) -> DetectStats:
    """Compute and idempotently upsert `event_voice_balance` at $0/day LLM cost."""
    t0 = time.perf_counter()
    records = evaluate_silence_gaps(conn, as_of=as_of, lookback_days=lookback_days)
    upserted = 0
    if not dry_run and records:
        with conn.cursor() as cur:
            upserted = _upsert_voice_balance(cur, records)
        conn.commit()

    triggered = sum(1 for r in records if r.silence_gap_triggered)
    suppressed = sum(1 for r in records if r.self_quote_count > 0)
    return DetectStats(
        events_evaluated=len(records),
        rows_upserted=upserted,
        triggered_count=triggered,
        suppressed_self_count=suppressed,
        runtime_s=round(time.perf_counter() - t0, 2),
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SYS-336 Event voice-balance tracker & SILENCE_GAP detector ($0/day).")
    parser.add_argument("--lookback-days", type=int, default=DEFAULT_LOOKBACK_DAYS, help="Trailing event lookback window in days (0 = all active/frozen)")
    parser.add_argument("--as-of", type=str, default=None, help="Optional ISO-8601 UTC timestamp for deterministic evaluation")
    parser.add_argument("--dry-run", action="store_true", help="Read-only mode (transaction_read_only = on); persist nothing")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    as_of_dt = datetime.fromisoformat(args.as_of) if args.as_of else None
    conn = _connect(dry_run=args.dry_run)
    try:
        stats = run_detect_silence_gaps(
            conn,
            as_of=as_of_dt,
            lookback_days=args.lookback_days if args.lookback_days > 0 else None,
            dry_run=args.dry_run,
        )
        mode = "dry-run" if args.dry_run else "write"
        print(
            f"SYS-336 detect_silence_gaps [{mode}] evaluated={stats.events_evaluated} "
            f"upserted={stats.rows_upserted} triggered={stats.triggered_count} "
            f"suppressed_self={stats.suppressed_self_count} runtime_s={stats.runtime_s} llm_cost=$0.0000"
        )
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
