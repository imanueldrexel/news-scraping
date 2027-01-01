#!/usr/bin/env python3
"""Multi-profile autonomous briefing compiler CLI (SYS-337 #701, ADR-050).

Resolves active briefing_profiles + watch_specs via watch_expander, shares
verified event summaries through event_summaries_cache, renders isolated
per-profile HTML/PDF/Telegram briefings under data/briefings/<profile_id>/,
and logs idempotent PG 12.2 briefing_deliveries rows.
"""
import argparse
from datetime import date
import logging
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(REPO_ROOT / ".env")
except Exception:
    pass

import psycopg2

from newscrawler.core.briefing_compiler import (
    PROMPT_VERSION,
    BriefingEvent,
    BriefingProfile,
    DisclosureCard,
    EventSummarizer,
    PostgresSummaryCache,
    SourceArticle,
    SumoPodEventSummarizer,
    compile_profile_briefing,
    write_profile_artifacts,
)
from newscrawler.core.watch_expander import (
    ComentionEdge,
    KseiEdge,
    WatchSpec,
    WeffEdge,
    expand_watch,
)

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _connect_db():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


def table_exists(conn: Any, table_name: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass(%s)", (f"public.{table_name}",))
        return cur.fetchone()[0] is not None


def load_optional_idx_disclosures(
    conn: Any,
    entity_ids: Sequence[int],
    digest_date: date,
) -> List[DisclosureCard]:
    """Read IDX disclosures when idx_disclosures exists; omit cleanly otherwise."""
    if not entity_ids or not table_exists(conn, "idx_disclosures"):
        return []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT ticker, title, filed_at, url
            FROM idx_disclosures
            WHERE entity_id = ANY(%s) AND filed_at::date = %s
            ORDER BY filed_at DESC
            LIMIT 10
            """,
            (list(entity_ids), digest_date),
        )
        return [
            DisclosureCard(ticker=str(r[0]), title=str(r[1]), filed_at=r[2], url=str(r[3] or ""))
            for r in cur.fetchall()
        ]


def load_active_profiles(
    conn: Any,
    profile_ids: Optional[Sequence[str]] = None,
) -> List[Tuple[BriefingProfile, WatchSpec]]:
    query = """
        SELECT bp.profile_id, bp.name, bp.watch_id, bp.persona, bp.delivery_mode,
               bp.is_owner_internal, bp.legal_clearance_ref, bp.schedule_cron,
               bp.channels, bp.output_dir, bp.enabled,
               ws.slug, ws.name, ws.mode, ws.seed_entity_ids, ws.expansion_rule,
               ws.facets, ws.delivery_channel
        FROM briefing_profiles bp
        JOIN watch_specs ws ON ws.watch_id = bp.watch_id
        WHERE bp.enabled = TRUE
    """
    params: List[Any] = []
    if profile_ids:
        query += " AND bp.profile_id = ANY(%s)"
        params.append(list(profile_ids))
    query += " ORDER BY bp.profile_id"

    results: List[Tuple[BriefingProfile, WatchSpec]] = []
    with conn.cursor() as cur:
        cur.execute(query, params)
        for row in cur.fetchall():
            profile = BriefingProfile(
                profile_id=str(row[0]),
                name=str(row[1]),
                watch_id=int(row[2]),
                persona=str(row[3]),
                delivery_mode=str(row[4]),
                is_owner_internal=bool(row[5]),
                legal_clearance_ref=row[6],
                schedule_cron=str(row[7]),
                channels=tuple(row[8] or ()),
                output_dir=str(row[9]),
                enabled=bool(row[10]),
            )
            watch = WatchSpec(
                watch_id=int(row[2]),
                slug=str(row[11]),
                name=str(row[12]),
                mode=str(row[13]),
                seed_entity_ids=tuple(int(x) for x in (row[14] or ())),
                expansion_rule=str(row[15]),
                facets=row[16] or {},
                delivery_channel=str(row[17] or "web"),
            )
            results.append((profile, watch))
    return results


def _expand_watch_entity_ids(conn: Any, watch: WatchSpec) -> List[int]:
    if not watch.seed_entity_ids:
        return []
    if watch.expansion_rule == "none":
        return sorted(set(watch.seed_entity_ids))

    seed_list = list(watch.seed_entity_ids)
    ksei_edges: List[KseiEdge] = []
    w_eff_edges: List[WeffEdge] = []
    comention_edges: List[ComentionEdge] = []
    candidate_ids = set(seed_list)

    with conn.cursor() as cur:
        if watch.expansion_rule in ("ksei_20pct", "controllers"):
            cur.execute(
                """
                SELECT subject_id, object_id, COALESCE(stake_pct, 0), holder_kind
                FROM entity_relations
                WHERE source = 'ksei' AND (subject_id = ANY(%s) OR object_id = ANY(%s))
                """,
                (seed_list, seed_list),
            )
            for s_id, o_id, pct, hkind in cur.fetchall():
                ksei_edges.append(KseiEdge(int(s_id), int(o_id), float(pct), holder_kind=hkind))
                candidate_ids.update((int(s_id), int(o_id)))
        elif watch.expansion_rule == "w_eff_5pct":
            cur.execute(
                """
                SELECT holder_entity_id, target_entity_id, effective_pct, hop_count
                FROM entity_effective_ownership
                WHERE holder_entity_id = ANY(%s) OR target_entity_id = ANY(%s)
                """,
                (seed_list, seed_list),
            )
            for h_id, t_id, eff_pct, hops in cur.fetchall():
                w_eff_edges.append(WeffEdge(int(h_id), int(t_id), float(eff_pct), int(hops)))
                candidate_ids.update((int(h_id), int(t_id)))
        elif watch.expansion_rule == "top_k_comention":
            cur.execute(
                """
                SELECT entity_a, entity_b, weight
                FROM entity_comentions
                WHERE entity_a = ANY(%s) OR entity_b = ANY(%s)
                """,
                (seed_list, seed_list),
            )
            for a_id, b_id, w in cur.fetchall():
                comention_edges.append(ComentionEdge(int(a_id), int(b_id), float(w)))
                candidate_ids.update((int(a_id), int(b_id)))

        cur.execute(
            "SELECT entity_id, name, entity_type, mention_count FROM entities WHERE entity_id = ANY(%s)",
            (list(candidate_ids),),
        )
        entity_map = {
            int(r[0]): {"name": r[1], "entity_type": r[2], "mention_count": r[3]}
            for r in cur.fetchall()
        }

    expanded = expand_watch(
        watch,
        entities=entity_map,
        ksei_edges=ksei_edges,
        w_eff_edges=w_eff_edges,
        comention_edges=comention_edges,
    )
    return [e.entity_id for e in expanded.entities] or sorted(set(watch.seed_entity_ids))


def load_events_for_entities(
    conn: Any,
    entity_ids: Sequence[int],
    digest_date: date,
    limit: int = 8,
) -> List[BriefingEvent]:
    if not entity_ids:
        return []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT e.event_id, e.event_date, COALESCE(e.label, ''), e.n_outlets,
                   ARRAY_AGG(DISTINCT ee.entity_id) AS eids,
                   MAX(ee.salience) AS max_salience
            FROM events e
            JOIN entity_events ee ON ee.event_id = e.event_id
            WHERE ee.entity_id = ANY(%s)
              AND e.event_date = %s
              AND e.status IN ('active', 'frozen')
            GROUP BY e.event_id, e.event_date, e.label, e.n_outlets
            ORDER BY e.n_outlets DESC, max_salience DESC, e.event_id ASC
            LIMIT %s
            """,
            (list(entity_ids), digest_date, limit),
        )
        event_rows = cur.fetchall()

    if not event_rows:
        return []

    event_ids = [int(r[0]) for r in event_rows]
    articles_by_event: Dict[int, List[SourceArticle]] = {eid: [] for eid in event_ids}
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT em.event_id, s.sitemap_id, s.headline, COALESCE(s.sources, ''),
                   s.link, s.published_at, COALESCE(a.extracted_text, ''), COALESCE(a.topic, 'news')
            FROM event_members em
            JOIN sitemaps s ON s.sitemap_id = em.canonical_sitemap_id
            LEFT JOIN articles a ON a.sitemap_id = s.sitemap_id
            WHERE em.event_id = ANY(%s)
            ORDER BY em.event_id, s.published_at DESC NULLS LAST, s.sitemap_id ASC
            """,
            (event_ids,),
        )
        seen_pairs = set()
        topic_by_event: Dict[int, str] = {}
        for row in cur.fetchall():
            eid = int(row[0])
            sid = int(row[1])
            if (eid, sid) in seen_pairs:
                continue
            seen_pairs.add((eid, sid))
            if eid not in topic_by_event and row[7]:
                topic_by_event[eid] = str(row[7])
            articles_by_event[eid].append(
                SourceArticle(
                    sitemap_id=sid,
                    headline=str(row[2]),
                    outlet=str(row[3]),
                    url=str(row[4]),
                    published_at=row[5],
                    extracted_text=str(row[6]),
                )
            )

    events: List[BriefingEvent] = []
    for eid, ev_date, label, n_outlets, eids, _sal in event_rows:
        eid_int = int(eid)
        arts = tuple(articles_by_event.get(eid_int, ()))
        display_label = label.strip() if label else (arts[0].headline if arts else f"Event #{eid_int}")
        events.append(
            BriefingEvent(
                event_id=eid_int,
                event_date=ev_date or digest_date,
                label=display_label,
                topic=topic_by_event.get(eid_int, "news"),
                entity_ids=tuple(int(x) for x in (eids or ())),
                media_group_count=max(1, int(n_outlets or len(arts) or 1)),
                articles=arts,
            )
        )
    return events


def record_delivery(
    conn: Any,
    profile_id: str,
    digest_date: date,
    kind: str,
    channel: str,
    artifact_path: str = "",
    status: str = "compiled",
) -> bool:
    """Insert a PG 12.2 NULL-safe idempotent briefing_deliveries row. Returns True if inserted."""
    safe_path = artifact_path or ""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO briefing_deliveries
                (profile_id, digest_date, kind, channel, artifact_path, status)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (profile_id, digest_date, kind, channel, artifact_path) DO NOTHING
            RETURNING delivery_id
            """,
            (profile_id, digest_date, kind, channel, safe_path, status),
        )
        inserted = cur.fetchone() is not None
    conn.commit()
    return inserted


def compile_profiles_from_db(
    conn: Any,
    digest_date: date,
    base_output_dir: Path = REPO_ROOT / "data" / "briefings",
    summarizer: Optional[EventSummarizer] = None,
    profile_ids: Optional[Sequence[str]] = None,
    events_per_profile: int = 8,
    prompt_version: str = PROMPT_VERSION,
) -> Dict[str, Any]:
    """Compile all enabled profiles for digest_date using shared PostgresSummaryCache."""
    cache = PostgresSummaryCache(conn)
    profiles = load_active_profiles(conn, profile_ids=profile_ids)

    total_llm_calls = 0
    total_llm_cost_usd = 0.0
    total_cache_hits = 0
    deliveries_inserted = 0
    compiled_count = 0

    for profile, watch in profiles:
        entity_ids = _expand_watch_entity_ids(conn, watch)
        events = load_events_for_entities(conn, entity_ids, digest_date, limit=events_per_profile)
        disclosures = load_optional_idx_disclosures(conn, entity_ids, digest_date)

        compiled = compile_profile_briefing(
            profile=profile,
            digest_date=digest_date,
            events=events,
            summary_cache=cache,
            summarizer=summarizer,
            idx_disclosures=disclosures,
            prompt_version=prompt_version,
        )
        total_llm_calls += compiled.llm_calls
        total_llm_cost_usd += compiled.llm_cost_usd
        total_cache_hits += compiled.cache_hits
        compiled_count += 1

        want_html = "daily_html" in profile.channels
        want_pdf = "daily_pdf" in profile.channels
        written = write_profile_artifacts(
            compiled,
            base_output_dir=base_output_dir,
            write_pdf=want_pdf,
            write_html=want_html,
        )

        if want_html and "daily_html" in written:
            if record_delivery(conn, profile.profile_id, digest_date, "daily_html", "file", written["daily_html"]):
                deliveries_inserted += 1
        if want_pdf and "daily_pdf" in written:
            if record_delivery(conn, profile.profile_id, digest_date, "daily_pdf", "file", written["daily_pdf"]):
                deliveries_inserted += 1
        if "telegram_digest" in profile.channels:
            if record_delivery(conn, profile.profile_id, digest_date, "telegram_digest", "telegram", ""):
                deliveries_inserted += 1

    return {
        "profiles_compiled": compiled_count,
        "llm_calls": total_llm_calls,
        "llm_cost_usd": total_llm_cost_usd,
        "cache_hits": total_cache_hits,
        "deliveries_inserted": deliveries_inserted,
    }


def _build_default_summarizer() -> Optional[EventSummarizer]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return None
    return SumoPodEventSummarizer(
        model_name=os.getenv("OPENAI_MODEL", "deepseek-v4-flash"),
        api_key=api_key,
        base_url=os.getenv("OPENAI_BASE_URL", "https://ai.sumopod.com/v1"),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default=date.today().isoformat(), help="Digest date YYYY-MM-DD")
    parser.add_argument("--output-dir", default=str(REPO_ROOT / "data" / "briefings"))
    parser.add_argument("--profile-id", action="append", dest="profile_ids", default=None)
    parser.add_argument("--events-per-profile", type=int, default=8)
    args = parser.parse_args()

    digest_date = date.fromisoformat(args.date)
    conn = _connect_db()
    try:
        summary = compile_profiles_from_db(
            conn=conn,
            digest_date=digest_date,
            base_output_dir=Path(args.output_dir),
            summarizer=_build_default_summarizer(),
            profile_ids=args.profile_ids,
            events_per_profile=args.events_per_profile,
        )
        logger.info("Compiled briefings: %s", summary)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
