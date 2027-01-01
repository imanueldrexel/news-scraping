#!/usr/bin/env python3
"""SYS-329 (#690, ADR-044): Nightly Journalist & Beat-Reporter Intelligence Graph builder.

    venv\\Scripts\\python.exe scripts/build_journalist_graph.py --dry-run
    venv\\Scripts\\python.exe scripts/build_journalist_graph.py --as-of 2026-12-19

Normalizes `articles.writer` JSONB arrays into `journalist_profiles` and computes
per-reporter beat counts, top `SYS-320`-clean entity IDs, timestamp-eligible
first-mover win rates (ADR-043 guard), and mandatory `outlet_byline_coverage_pct`
(including explicit `0.0%` disclosure rows on zero-byline portals) into
`journalist_beat_stats`.

With `--dry-run`, enforces a hard read-only Postgres session (`readonly=True`,
`autocommit=True`, asserting `SHOW transaction_read_only = on`) and performs zero writes.
"""
import argparse
import os
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core.byline_normalizer import (  # noqa: E402
    NO_BYLINE_DISCLOSURE_NAME,
    normalize_byline,
)
from newscrawler.core.clean_graph import (  # noqa: E402
    GraphNode,
    is_clean_node,
    load_credited_source_names,
)

DEFAULT_WINDOW_DAYS = 90
TIMESTAMP_WINDOW_DAYS = 30
TOP_ENTITIES_LIMIT = 10
MAX_RAW_VARIANTS = 25
MIN_TIMESTAMP_COVERAGE = 0.50
MAX_HOUR_ROUNDING_SKEW = 0.10


def enforce_readonly_connection(conn) -> None:
    """Configure a psycopg2 connection as read-only autocommit and verify transaction_read_only=on."""
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        row = cur.fetchone()
    if not row or str(row[0]).strip().lower() != "on":
        raise RuntimeError(f"expected transaction_read_only=on, got {row!r}")


def _connect(readonly: bool = False):
    import psycopg2

    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )
    if readonly:
        enforce_readonly_connection(conn)
    return conn


def _yyyymmdd_to_date(val: Optional[int]) -> Optional[date]:
    if not val:
        return None
    v = int(val)
    try:
        return date(v // 10000, (v // 100) % 100, v % 100)
    except ValueError:
        return None


def _date_to_yyyymmdd(d: date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


def compute_journalist_graph(
    conn,
    as_of: date,
    window_days: int = DEFAULT_WINDOW_DAYS,
) -> dict:
    """Compute journalist_profiles and journalist_beat_stats strictly in-memory from Postgres."""
    start_date = as_of - timedelta(days=window_days)
    start_int = _date_to_yyyymmdd(start_date)
    end_int = _date_to_yyyymmdd(as_of)
    ts_start_int = _date_to_yyyymmdd(as_of - timedelta(days=TIMESTAMP_WINDOW_DAYS))

    credited_names = load_credited_source_names()

    # 1. Scan articles + sitemaps in the 90d window
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT s.sitemap_id,
                   COALESCE(UPPER(TRIM(s.sources)), '') AS source,
                   s.posted_at,
                   s.published_at,
                   a.writer,
                   a.topic
            FROM sitemaps s
            JOIN articles a ON a.sitemap_id = s.sitemap_id
            WHERE s.posted_at BETWEEN %s AND %s
              AND s.sources IS NOT NULL
              AND length(trim(s.sources)) > 0
            """,
            (start_int, end_int),
        )
        article_rows = cur.fetchall()

    # Per-outlet coverage (90d) & timestamp eligibility stats (ADR-043 trailing 30d window)
    outlet_total: Counter = Counter()
    outlet_with_writer: Counter = Counter()
    outlet_ts_total: Counter = Counter()
    outlet_with_pub: Counter = Counter()
    outlet_hour_rounded: Counter = Counter()

    # Track normalized profiles and article -> journalist mappings
    # key = (source, canonical_name)
    profile_is_desk: Dict[Tuple[str, str], bool] = {}
    profile_variants: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
    profile_sitemaps: Dict[Tuple[str, str], Set[int]] = defaultdict(set)
    profile_first_seen: Dict[Tuple[str, str], date] = {}
    profile_last_seen: Dict[Tuple[str, str], date] = {}

    article_journalists: Dict[int, List[Tuple[str, str]]] = {}
    article_meta: Dict[int, Tuple[str, Optional[datetime], Optional[str]]] = {}

    for sid, src, posted_at, pub_at, writer, topic in article_rows:
        sid = int(sid)
        outlet_total[src] += 1
        article_meta[sid] = (src, pub_at, topic)

        if posted_at is not None and int(posted_at) >= ts_start_int:
            outlet_ts_total[src] += 1
            if pub_at is not None:
                outlet_with_pub[src] += 1
                if pub_at.minute == 0 and pub_at.second == 0:
                    outlet_hour_rounded[src] += 1

        has_nonempty_writer = isinstance(writer, list) and any(
            x is not None and str(x).strip() for x in writer
        )
        if has_nonempty_writer:
            outlet_with_writer[src] += 1

        normalized = normalize_byline(writer, src, credited_names=credited_names)
        if not normalized:
            continue

        art_date = _yyyymmdd_to_date(posted_at) or as_of
        keys_for_article: List[Tuple[str, str]] = []
        for nb in normalized:
            key = (nb.outlet, nb.canonical_name)
            if key not in profile_is_desk:
                profile_is_desk[key] = nb.is_desk_or_wire
            else:
                profile_is_desk[key] = profile_is_desk[key] or nb.is_desk_or_wire
            if len(profile_variants[key]) < MAX_RAW_VARIANTS:
                profile_variants[key].add(nb.raw_variant)
            profile_sitemaps[key].add(sid)
            if key not in profile_first_seen or art_date < profile_first_seen[key]:
                profile_first_seen[key] = art_date
            if key not in profile_last_seen or art_date > profile_last_seen[key]:
                profile_last_seen[key] = art_date
            keys_for_article.append(key)

        article_journalists[sid] = keys_for_article

    outlet_coverage_pct: Dict[str, float] = {}
    outlet_timestamp_excluded: Dict[str, bool] = {}
    for src, total in outlet_total.items():
        cov = (100.0 * outlet_with_writer[src] / total) if total > 0 else 0.0
        outlet_coverage_pct[src] = round(max(0.0, min(100.0, cov)), 4)

        ts_total = outlet_ts_total[src]
        pub_cov = (outlet_with_pub[src] / ts_total) if ts_total > 0 else 0.0
        skew = (outlet_hour_rounded[src] / outlet_with_pub[src]) if outlet_with_pub[src] > 0 else 1.0
        outlet_timestamp_excluded[src] = (pub_cov < MIN_TIMESTAMP_COVERAGE) or (skew > MAX_HOUR_ROUNDING_SKEW)

    # Explicit 0% disclosure profiles for zero-byline portals
    zero_byline_portals: List[str] = []
    for src in sorted(outlet_total):
        if outlet_coverage_pct[src] == 0.0:
            zero_byline_portals.append(src)
            key = (src, NO_BYLINE_DISCLOSURE_NAME)
            profile_is_desk[key] = True
            profile_variants[key] = set()
            profile_sitemaps[key] = set()

    # 2. Scan entity_mentions + entities for articles with normalized journalists
    article_beats: Dict[int, Set[str]] = defaultdict(set)
    # (source, canonical_name, beat) -> Counter(entity_id -> set of sitemaps)
    beat_articles: Dict[Tuple[str, str, str], Set[int]] = defaultdict(set)
    beat_entity_articles: Dict[Tuple[str, str, str], Dict[int, Set[int]]] = defaultdict(lambda: defaultdict(set))

    if article_journalists:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT m.sitemap_id,
                       m.event_type,
                       e.entity_id,
                       e.name,
                       e.entity_type,
                       e.ticker,
                       e.subtype
                FROM entity_mentions m
                JOIN entities e ON e.entity_id = m.entity_id
                JOIN sitemaps s ON s.sitemap_id = m.sitemap_id
                WHERE s.posted_at BETWEEN %s AND %s
                """,
                (start_int, end_int),
            )
            mention_rows = cur.fetchall()

        for sid, etype, eid, ename, ent_type, ticker, subtype in mention_rows:
            sid = int(sid)
            if sid not in article_journalists:
                continue
            beat = (etype or "").strip() or (article_meta[sid][2] or "").strip() or "other"
            article_beats[sid].add(beat)

            node = GraphNode(
                entity_id=int(eid),
                name=ename or "",
                entity_type=ent_type or "",
                ticker=ticker,
                subtype=subtype,
            )
            clean = is_clean_node(node, credited_names=credited_names)
            for key in article_journalists[sid]:
                bkey = (key[0], key[1], beat)
                beat_articles[bkey].add(sid)
                if clean:
                    beat_entity_articles[bkey][int(eid)].add(sid)

    # Ensure articles without entity_mentions still get counted under topic / "other"
    for sid, keys in article_journalists.items():
        if not article_beats[sid]:
            fallback_beat = (article_meta[sid][2] or "").strip() or "other"
            article_beats[sid].add(fallback_beat)
            for key in keys:
                beat_articles[(key[0], key[1], fallback_beat)].add(sid)

    # 3. Compute first-mover wins/eligible on timestamp-eligible portals over multi-outlet events
    beat_fm_eligible_events: Dict[Tuple[str, str, str], Set[int]] = defaultdict(set)
    beat_fm_win_events: Dict[Tuple[str, str, str], Set[int]] = defaultdict(set)

    if article_journalists:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT em.event_id,
                       em.sitemap_id,
                       COALESCE(UPPER(TRIM(s.sources)), '') AS source,
                       s.published_at
                FROM event_members em
                JOIN events ev ON ev.event_id = em.event_id
                JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
                WHERE ev.status IN ('active', 'frozen')
                  AND s.posted_at BETWEEN %s AND %s
                  AND s.published_at IS NOT NULL
                """,
                (start_int, end_int),
            )
            event_rows = cur.fetchall()

        events_eligible_members: Dict[int, List[Tuple[int, str, datetime]]] = defaultdict(list)
        for ev_id, sid, src, pub_at in event_rows:
            if outlet_timestamp_excluded.get(src, True):
                continue
            events_eligible_members[int(ev_id)].append((int(sid), src, pub_at))

        for ev_id, members in events_eligible_members.items():
            distinct_outlets = {m[1] for m in members}
            if len(distinct_outlets) < 2:
                continue
            min_pub = min(m[2] for m in members)
            for sid, src, pub_at in members:
                if sid not in article_journalists:
                    continue
                is_win = pub_at == min_pub
                for key in article_journalists[sid]:
                    if outlet_timestamp_excluded.get(key[0], True):
                        continue
                    for beat in article_beats.get(sid, ()):
                        bkey = (key[0], key[1], beat)
                        beat_fm_eligible_events[bkey].add(ev_id)
                        if is_win:
                            beat_fm_win_events[bkey].add(ev_id)

    # 4. Assemble profile rows and beat_stats rows
    profiles: List[dict] = []
    for key in sorted(profile_is_desk):
        src, canon = key
        profiles.append(
            {
                "source": src,
                "canonical_name": canon,
                "raw_variants": sorted(profile_variants[key]),
                "is_desk_or_wire": bool(profile_is_desk[key]),
                "articles_90d": len(profile_sitemaps[key]),
                "first_seen": profile_first_seen.get(key),
                "last_seen": profile_last_seen.get(key),
            }
        )

    beat_stats: List[dict] = []
    for bkey in sorted(beat_articles):
        src, canon, beat = bkey
        excluded = outlet_timestamp_excluded.get(src, True)
        if excluded:
            fm_elig = 0
            fm_wins = 0
            fm_rate = None
        else:
            fm_elig = len(beat_fm_eligible_events.get(bkey, ()))
            fm_wins = len(beat_fm_win_events.get(bkey, ()))
            fm_rate = (fm_wins / fm_elig) if fm_elig > 0 else None

        ent_counts = beat_entity_articles.get(bkey, {})
        top_eids = [
            eid
            for eid, _sids in sorted(
                ent_counts.items(),
                key=lambda kv: (-len(kv[1]), kv[0]),
            )[:TOP_ENTITIES_LIMIT]
        ]
        beat_stats.append(
            {
                "as_of": as_of,
                "source": src,
                "canonical_name": canon,
                "beat": beat,
                "articles_90d": len(beat_articles[bkey]),
                "first_mover_wins": fm_wins,
                "first_mover_eligible": fm_elig,
                "first_mover_rate": fm_rate,
                "top_entity_ids": top_eids,
                "outlet_byline_coverage_pct": outlet_coverage_pct.get(src, 0.0),
            }
        )

    # Add 0.0% disclosure beat_stats row for each zero-byline portal
    for src in zero_byline_portals:
        beat_stats.append(
            {
                "as_of": as_of,
                "source": src,
                "canonical_name": NO_BYLINE_DISCLOSURE_NAME,
                "beat": "all",
                "articles_90d": 0,
                "first_mover_wins": 0,
                "first_mover_eligible": 0,
                "first_mover_rate": None,
                "top_entity_ids": [],
                "outlet_byline_coverage_pct": 0.0,
            }
        )

    return {
        "as_of": as_of,
        "window_days": window_days,
        "profiles": profiles,
        "beat_stats": beat_stats,
        "outlet_coverage_pct": outlet_coverage_pct,
        "outlet_timestamp_excluded": outlet_timestamp_excluded,
        "zero_byline_portals": zero_byline_portals,
    }


def build_journalist_graph(
    conn,
    as_of: Optional[date] = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    dry_run: bool = False,
) -> dict:
    """Compute and (unless dry_run) persist journalist_profiles and journalist_beat_stats."""
    target_date = as_of or date.today()
    if dry_run:
        enforce_readonly_connection(conn)

    data = compute_journalist_graph(conn, as_of=target_date, window_days=window_days)
    profiles = data["profiles"]
    beat_stats = data["beat_stats"]

    if dry_run:
        indiv = sum(1 for p in profiles if not p["is_desk_or_wire"])
        desk = sum(1 for p in profiles if p["is_desk_or_wire"])
        return {
            "dry_run": True,
            "as_of": target_date.isoformat(),
            "profiles_computed": len(profiles),
            "individual_profiles": indiv,
            "desk_or_wire_profiles": desk,
            "beat_stats_computed": len(beat_stats),
            "zero_byline_portals": len(data["zero_byline_portals"]),
            "profiles_written": 0,
            "beat_stats_written": 0,
        }

    from psycopg2.extras import execute_values

    key_to_id: Dict[Tuple[str, str], int] = {}
    with conn.cursor() as cur:
        if profiles:
            rows = [
                (
                    p["source"],
                    p["canonical_name"],
                    p["raw_variants"],
                    p["is_desk_or_wire"],
                    p["articles_90d"],
                    p["first_seen"],
                    p["last_seen"],
                )
                for p in profiles
            ]
            returned = execute_values(
                cur,
                """
                INSERT INTO journalist_profiles (
                    source, canonical_name, raw_variants, is_desk_or_wire,
                    articles_90d, first_seen, last_seen
                )
                VALUES %s
                ON CONFLICT (source, canonical_name) DO UPDATE SET
                    raw_variants = EXCLUDED.raw_variants,
                    is_desk_or_wire = EXCLUDED.is_desk_or_wire,
                    articles_90d = EXCLUDED.articles_90d,
                    first_seen = LEAST(COALESCE(journalist_profiles.first_seen, EXCLUDED.first_seen), EXCLUDED.first_seen),
                    last_seen = GREATEST(COALESCE(journalist_profiles.last_seen, EXCLUDED.last_seen), EXCLUDED.last_seen)
                RETURNING source, canonical_name, journalist_id
                """,
                rows,
                fetch=True,
            )
            for src, canon, jid in returned:
                key_to_id[(src, canon)] = int(jid)

        cur.execute("DELETE FROM journalist_beat_stats WHERE as_of = %s", (target_date,))
        if beat_stats:
            b_rows = [
                (
                    b["as_of"],
                    key_to_id[(b["source"], b["canonical_name"])],
                    b["beat"],
                    b["articles_90d"],
                    b["first_mover_wins"],
                    b["first_mover_eligible"],
                    b["first_mover_rate"],
                    b["top_entity_ids"],
                    b["outlet_byline_coverage_pct"],
                )
                for b in beat_stats
                if (b["source"], b["canonical_name"]) in key_to_id
            ]
            execute_values(
                cur,
                """
                INSERT INTO journalist_beat_stats (
                    as_of, journalist_id, beat, articles_90d,
                    first_mover_wins, first_mover_eligible, first_mover_rate,
                    top_entity_ids, outlet_byline_coverage_pct
                )
                VALUES %s
                """,
                b_rows,
            )
    conn.commit()

    indiv = sum(1 for p in profiles if not p["is_desk_or_wire"])
    desk = sum(1 for p in profiles if p["is_desk_or_wire"])
    return {
        "dry_run": False,
        "as_of": target_date.isoformat(),
        "profiles_written": len(profiles),
        "individual_profiles": indiv,
        "desk_or_wire_profiles": desk,
        "beat_stats_written": len(beat_stats),
        "zero_byline_portals": len(data["zero_byline_portals"]),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build journalist_profiles and journalist_beat_stats (ADR-044).")
    parser.add_argument("--as-of", type=str, default="", help="As-of date YYYY-MM-DD (default: today)")
    parser.add_argument("--window-days", type=int, default=DEFAULT_WINDOW_DAYS, help="Rolling window in days (default: 90)")
    parser.add_argument("--dry-run", action="store_true", help="Hard read-only computation with zero DB writes")
    args = parser.parse_args(argv)

    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    conn = _connect(readonly=args.dry_run)
    try:
        summary = build_journalist_graph(conn, as_of=as_of, window_days=args.window_days, dry_run=args.dry_run)
    finally:
        conn.close()

    mode = "DRY-RUN" if args.dry_run else "OK"
    p_cnt = summary["profiles_computed"] if args.dry_run else summary["profiles_written"]
    b_cnt = summary["beat_stats_computed"] if args.dry_run else summary["beat_stats_written"]
    print(
        f"journalist_graph [{mode}] as_of={summary['as_of']} "
        f"profiles={p_cnt} "
        f"(individual={summary['individual_profiles']}, desk_or_wire={summary['desk_or_wire_profiles']}) "
        f"beat_stats={b_cnt} "
        f"zero_byline_portals={summary['zero_byline_portals']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
