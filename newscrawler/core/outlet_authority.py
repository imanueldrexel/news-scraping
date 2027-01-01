"""SYS-328 (#689, ADR-043): Nightly beat-stratified first-mover, directed follower echo graph,
and empirical 38-portal authority scorecard.

Functional core + DB orchestration for `outlet_intelligence_stats`.
Zero LLM calls ($0/day). Zero AVE / PR-value calculations.
"""
import json
import math
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

from newscrawler.core.constants import SOURCE_AUTHORITY
from newscrawler.core.media_reach import load_media_groups

MIN_PUBLISHED_AT_COVERAGE = 0.50
MAX_HOUR_ROUNDING_SKEW = 0.10
ECHO_LAG_MIN_MINUTES = 1.0
ECHO_LAG_MAX_MINUTES = 120.0
DEFAULT_NEUTRAL_AUTHORITY = 1.0
DEFAULT_WINDOW_DAYS = 30
MAX_FOLLOWER_EDGES = 25

ALL_BEAT = "all"
CANONICAL_BEATS: Tuple[str, ...] = ("corporate", "markets", "policy", "legal", "general")

TOPIC_TO_BEAT: Dict[str, str] = {
    "corporate": "corporate",
    "consumer": "corporate",
    "markets": "markets",
    "commodities_energy": "markets",
    "macro_policy": "policy",
    "politics_government": "policy",
    "law_crime": "legal",
    "disaster_accident": "general",
    "international": "general",
    "tech_science": "general",
    "health_education": "general",
    "other_news": "general",
    "soft": "general",
    # Direct canonical beat names
    "policy": "policy",
    "legal": "legal",
    "general": "general",
}

EVENT_TYPE_TO_BEAT: Dict[str, str] = {
    "earnings_report": "corporate",
    "corporate_action": "corporate",
    "market_movement": "markets",
    "commodity_price": "markets",
    "economic_data": "markets",
    "policy_announcement": "policy",
    "regulation_law": "policy",
    "politics_election": "policy",
    "legal_case": "legal",
    "crime": "legal",
}

_BEAT_TIE_ORDER = {beat: idx for idx, beat in enumerate(CANONICAL_BEATS)}


class PortalTimestampCounts(NamedTuple):
    source: str
    total_articles: int
    non_null_count: int
    hour_rounded_count: int


class TimestampHealth(NamedTuple):
    source: str
    total_articles: int
    non_null_count: int
    coverage_rate: float
    hour_rounded_count: int
    hour_rounding_rate: float
    timestamp_excluded: bool
    exclusion_reason: str


class EventObservation(NamedTuple):
    event_id: int
    sitemap_id: int
    canonical_sitemap_id: int
    source: str
    published_at: Optional[datetime]
    topic: Optional[str] = None
    event_type: Optional[str] = None


class OutletStatRow(NamedTuple):
    as_of: date
    source: str
    beat: str
    events_participated: int
    first_mover_wins: int
    first_mover_rate: float
    exclusivity_rate: float
    follower_out_edges: Dict[str, float]
    empirical_authority: float
    timestamp_excluded: bool


class OutletBuildSummary(NamedTuple):
    as_of: date
    window_days: int
    dry_run: bool
    active_portals: int
    excluded_portals: Tuple[str, ...]
    rows_computed: int
    rows_written: int
    runtime_s: float
    peak_rss_mb: float


def _norm_source(source: Optional[str]) -> str:
    return (source or "").strip().upper()


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _peak_rss_mb() -> float:
    try:
        import psutil
        return psutil.Process().memory_info().rss / (1024.0 * 1024.0)
    except Exception:
        return 0.0


def map_article_beat(topic: Optional[str] = None, event_type: Optional[str] = None) -> Optional[str]:
    """Map an article's topic (primary) or event_type (fallback) to a canonical beat."""
    t_key = (topic or "").strip().lower()
    if t_key in TOPIC_TO_BEAT:
        return TOPIC_TO_BEAT[t_key]
    et_key = (event_type or "").strip().lower()
    if et_key in EVENT_TYPE_TO_BEAT:
        return EVENT_TYPE_TO_BEAT[et_key]
    return None


def evaluate_timestamp_integrity(
    counts: Sequence[PortalTimestampCounts],
    min_coverage: float = MIN_PUBLISHED_AT_COVERAGE,
    max_hour_rounding_skew: float = MAX_HOUR_ROUNDING_SKEW,
) -> Dict[str, TimestampHealth]:
    """Flag portals with <50% non-null published_at or >10% :00:00 hour-rounding skew."""
    result: Dict[str, TimestampHealth] = {}
    for item in counts:
        src = _norm_source(item.source)
        if not src:
            continue
        total = max(0, int(item.total_articles))
        non_null = max(0, min(total, int(item.non_null_count)))
        hour_rounded = max(0, min(non_null, int(item.hour_rounded_count)))

        if total == 0:
            coverage = 0.0
            skew = 0.0
            excluded = True
            reason = "no_articles"
        else:
            coverage = non_null / total
            skew = (hour_rounded / non_null) if non_null > 0 else 0.0
            reasons = []
            if coverage < min_coverage:
                reasons.append(f"low_coverage({coverage:.3f}<{min_coverage:.2f})")
            if non_null > 0 and skew > max_hour_rounding_skew:
                reasons.append(f"hour_rounding_skew({skew:.3f}>{max_hour_rounding_skew:.2f})")
            excluded = bool(reasons)
            reason = ";".join(reasons) if reasons else "ok"

        result[src] = TimestampHealth(
            source=src,
            total_articles=total,
            non_null_count=non_null,
            coverage_rate=round(coverage, 6),
            hour_rounded_count=hour_rounded,
            hour_rounding_rate=round(skew, 6),
            timestamp_excluded=excluded,
            exclusion_reason=reason,
        )
    return result


def _collapse_event_observations(members: Sequence[EventObservation]) -> List[EventObservation]:
    """Collapse syndicated copies (canonical_sitemap_id) to one canonical observation per copy group."""
    by_canonical: Dict[int, List[EventObservation]] = {}
    for m in members:
        canon_id = int(m.canonical_sitemap_id) if m.canonical_sitemap_id is not None else int(m.sitemap_id)
        by_canonical.setdefault(canon_id, []).append(m)

    collapsed: List[EventObservation] = []
    for canon_id in sorted(by_canonical):
        group = by_canonical[canon_id]
        exact = [m for m in group if int(m.sitemap_id) == canon_id]
        if exact:
            collapsed.append(exact[0])
        else:
            collapsed.append(
                min(
                    group,
                    key=lambda m: (
                        m.published_at.timestamp() if m.published_at is not None else float("inf"),
                        int(m.sitemap_id),
                    ),
                )
            )
    return collapsed


def _event_beat(members: Sequence[EventObservation]) -> str:
    """Assign a single canonical beat to an event by majority vote across member articles."""
    votes: Counter = Counter()
    for m in members:
        beat = map_article_beat(m.topic, m.event_type)
        if beat is not None:
            votes[beat] += 1
    if not votes:
        return "general"
    return min(votes.keys(), key=lambda b: (-votes[b], _BEAT_TIE_ORDER.get(b, 99)))


def _compute_slice_rows(
    events_in_beat: Sequence[Tuple[Set[str], Dict[str, datetime]]],
    beat: str,
    as_of: date,
    timestamp_health: Mapping[str, TimestampHealth],
    extra_sources: Iterable[str] = (),
) -> List[OutletStatRow]:
    """Compute per-portal stats for a single beat slice (or ALL_BEAT)."""
    participated: Counter = Counter()
    exclusive_counts: Counter = Counter()
    eligible_multi: Counter = Counter()
    first_mover_wins: Counter = Counter()
    co_events: Dict[Tuple[str, str], int] = defaultdict(int)
    echo_hits: Dict[Tuple[str, str], int] = defaultdict(int)

    all_sources: Set[str] = {_norm_source(s) for s in extra_sources if _norm_source(s)}

    for all_portals, eligible_ts in events_in_beat:
        if not all_portals:
            continue
        all_sources.update(all_portals)
        is_exclusive = len(all_portals) == 1
        for src in all_portals:
            participated[src] += 1
            if is_exclusive:
                exclusive_counts[src] += 1

        if len(eligible_ts) >= 2:
            min_ts = min(eligible_ts.values())
            for src, ts in eligible_ts.items():
                eligible_multi[src] += 1
                if ts == min_ts:
                    first_mover_wins[src] += 1

            ordered_eligible = sorted(eligible_ts.items(), key=lambda kv: (kv[1].timestamp(), kv[0]))
            n_el = len(ordered_eligible)
            for i in range(n_el):
                src_a, ts_a = ordered_eligible[i]
                for j in range(n_el):
                    if i == j:
                        continue
                    src_b, ts_b = ordered_eligible[j]
                    co_events[(src_a, src_b)] += 1
                    lag_min = (ts_b - ts_a).total_seconds() / 60.0
                    if ECHO_LAG_MIN_MINUTES <= lag_min <= ECHO_LAG_MAX_MINUTES:
                        echo_hits[(src_a, src_b)] += 1

    if not all_sources:
        return []

    max_events = max((participated[s] for s in all_sources), default=0)
    log_denom = math.log1p(max_events) if max_events > 0 else 0.0

    rows: List[OutletStatRow] = []
    for src in sorted(all_sources):
        health = timestamp_health.get(src)
        excluded = bool(health.timestamp_excluded) if health is not None else False

        n_part = int(participated[src])
        excl_rate = (exclusive_counts[src] / n_part) if n_part > 0 else 0.0

        if excluded:
            fm_wins = 0
            fm_rate = 0.0
            out_edges: Dict[str, float] = {}
        else:
            fm_wins = int(first_mover_wins[src])
            n_el_multi = int(eligible_multi[src])
            fm_rate = (fm_wins / n_el_multi) if n_el_multi > 0 else 0.0

            raw_edges: List[Tuple[str, float]] = []
            for (leader, follower), co_cnt in co_events.items():
                if leader != src or co_cnt <= 0:
                    continue
                hits = echo_hits.get((leader, follower), 0)
                if hits > 0:
                    raw_edges.append((follower, round(_clamp01(hits / co_cnt), 4)))
            raw_edges.sort(key=lambda kv: (-kv[1], kv[0]))
            out_edges = dict(raw_edges[:MAX_FOLLOWER_EDGES])

        volume_score = (math.log1p(n_part) / log_denom) if log_denom > 0 and n_part > 0 else 0.0
        if excluded:
            authority = 0.60 * excl_rate + 0.40 * volume_score
        else:
            top_ratios = sorted(out_edges.values(), reverse=True)[:5]
            influence_score = (sum(top_ratios) / len(top_ratios)) if top_ratios else 0.0
            authority = (
                0.40 * fm_rate
                + 0.25 * excl_rate
                + 0.20 * influence_score
                + 0.15 * volume_score
            )

        rows.append(
            OutletStatRow(
                as_of=as_of,
                source=src,
                beat=beat,
                events_participated=n_part,
                first_mover_wins=fm_wins,
                first_mover_rate=round(_clamp01(fm_rate), 6),
                exclusivity_rate=round(_clamp01(excl_rate), 6),
                follower_out_edges=out_edges,
                empirical_authority=round(_clamp01(authority), 4),
                timestamp_excluded=excluded,
            )
        )
    return rows


def compute_outlet_intelligence_stats(
    observations: Sequence[EventObservation],
    timestamp_health: Mapping[str, TimestampHealth],
    as_of: date,
    active_sources: Optional[Sequence[str]] = None,
) -> List[OutletStatRow]:
    """Compute per-portal, per-beat (plus ALL_BEAT) first-mover, echo-graph, exclusivity,
    and bounded [0.0, 1.0] empirical authority rows.
    """
    by_event: Dict[int, List[EventObservation]] = defaultdict(list)
    for obs in observations:
        by_event[int(obs.event_id)].append(obs)

    events_by_beat: Dict[str, List[Tuple[Set[str], Dict[str, datetime]]]] = defaultdict(list)
    all_events: List[Tuple[Set[str], Dict[str, datetime]]] = []

    for eid in sorted(by_event):
        canonical = _collapse_event_observations(by_event[eid])
        beat = _event_beat(canonical)

        all_portals: Set[str] = set()
        eligible_ts: Dict[str, datetime] = {}

        for m in canonical:
            src = _norm_source(m.source)
            if not src:
                continue
            all_portals.add(src)
            health = timestamp_health.get(src)
            excluded = bool(health.timestamp_excluded) if health is not None else False
            if not excluded and m.published_at is not None:
                prev = eligible_ts.get(src)
                if prev is None or m.published_at < prev:
                    eligible_ts[src] = m.published_at

        entry = (all_portals, eligible_ts)
        events_by_beat[beat].append(entry)
        all_events.append(entry)

    rows: List[OutletStatRow] = []
    for beat in sorted(events_by_beat):
        rows.extend(_compute_slice_rows(events_by_beat[beat], beat=beat, as_of=as_of, timestamp_health=timestamp_health))

    extra_all: Set[str] = set()
    if active_sources is not None:
        extra_all.update(_norm_source(s) for s in active_sources if _norm_source(s))
    rows.extend(
        _compute_slice_rows(
            all_events,
            beat=ALL_BEAT,
            as_of=as_of,
            timestamp_health=timestamp_health,
            extra_sources=extra_all,
        )
    )

    rows.sort(key=lambda r: (r.beat, r.source))
    return rows


def speed_leaderboard(rows: Sequence[OutletStatRow], beat: str = ALL_BEAT) -> List[OutletStatRow]:
    """Return speed-ranked portals for a beat, strictly excluding timestamp_excluded portals."""
    eligible = [r for r in rows if r.beat == beat and not r.timestamp_excluded]
    return sorted(
        eligible,
        key=lambda r: (-r.first_mover_rate, -r.first_mover_wins, -r.events_participated, r.source),
    )


def resolve_portal_authority(
    source: str,
    empirical_scores: Optional[Mapping[str, float]] = None,
    static_authority: Mapping[str, float] = SOURCE_AUTHORITY,
    neutral_weight: float = DEFAULT_NEUTRAL_AUTHORITY,
) -> float:
    """Resolve authority for a portal: empirical score if present, else per-portal deterministic
    fallback to static SOURCE_AUTHORITY, else neutral_weight (1.0).
    """
    key = _norm_source(source)
    if not key:
        return _clamp01(neutral_weight)

    if empirical_scores:
        val = empirical_scores.get(key)
        if val is None:
            # Handle un-normalized keys in caller-provided mapping gracefully
            for k, v in empirical_scores.items():
                if _norm_source(k) == key and v is not None:
                    val = v
                    break
        if val is not None:
            return _clamp01(val)

    if key in static_authority:
        return _clamp01(static_authority[key])
    return _clamp01(neutral_weight)


def build_authority_table(
    empirical_scores: Optional[Mapping[str, float]] = None,
    portals: Optional[Sequence[str]] = None,
    static_authority: Mapping[str, float] = SOURCE_AUTHORITY,
    neutral_weight: float = DEFAULT_NEUTRAL_AUTHORITY,
) -> Dict[str, float]:
    """Build a complete portal -> authority table combining empirical scores with per-portal fallback."""
    keys: Set[str] = set()
    if portals is not None:
        keys.update(_norm_source(p) for p in portals if _norm_source(p))
    else:
        keys.update(load_media_groups().keys())
        keys.update(_norm_source(k) for k in static_authority)
    if empirical_scores:
        keys.update(_norm_source(k) for k in empirical_scores if _norm_source(k))

    return {
        key: resolve_portal_authority(
            key,
            empirical_scores=empirical_scores,
            static_authority=static_authority,
            neutral_weight=neutral_weight,
        )
        for key in sorted(keys)
    }


def load_empirical_authority_scores(
    conn,
    as_of: Optional[date] = None,
    beat: str = ALL_BEAT,
) -> Dict[str, float]:
    """Load portal -> empirical_authority from `outlet_intelligence_stats` for the given (or latest) as_of.
    Returns an empty dict when the table has no matching rows so callers fall back cleanly.
    """
    with conn.cursor() as cur:
        target_as_of = as_of
        if target_as_of is None:
            cur.execute("SELECT MAX(as_of) FROM outlet_intelligence_stats WHERE beat = %s", (beat,))
            row = cur.fetchone()
            target_as_of = row[0] if row else None
        if target_as_of is None:
            return {}
        cur.execute(
            "SELECT source, empirical_authority "
            "FROM outlet_intelligence_stats "
            "WHERE as_of = %s AND beat = %s",
            (target_as_of, beat),
        )
        return {_norm_source(src): _clamp01(score) for src, score in cur.fetchall() if src and score is not None}


def _assert_read_only(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        state = str(cur.fetchone()[0]).strip().lower()
    if state != "on":
        raise RuntimeError(
            f"Hard read-only guard failed: expected transaction_read_only='on', got {state!r}"
        )


def _resolve_as_of(conn, as_of: Optional[date]) -> date:
    if as_of is not None:
        return as_of
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(posted_at) FROM sitemaps WHERE posted_at IS NOT NULL")
        row = cur.fetchone()
    if row and row[0]:
        raw = int(row[0])
        return date(raw // 10000, (raw // 100) % 100, raw % 100)
    return date.today()


def run_outlet_intelligence_build(
    conn,
    as_of: Optional[date] = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    dry_run: bool = False,
) -> OutletBuildSummary:
    """Run the nightly beat-stratified outlet intelligence scorecard build.

    When `dry_run=True`, asserts `SHOW transaction_read_only == 'on'` and performs 0 writes.
    """
    t_start = time.perf_counter()
    if dry_run:
        _assert_read_only(conn)

    ref_date = _resolve_as_of(conn, as_of)
    window_days = max(1, int(window_days))
    start_date = ref_date - timedelta(days=window_days - 1)
    start_ymd = int(start_date.strftime("%Y%m%d"))
    end_ymd = int(ref_date.strftime("%Y%m%d"))

    with conn.cursor() as cur:
        # 1. Per-portal timestamp coverage and :00:00 hour-rounding skew in trailing window
        cur.execute(
            """
            SELECT UPPER(TRIM(sources)) AS source,
                   COUNT(*) AS total_articles,
                   COUNT(published_at) AS non_null_count,
                   COUNT(*) FILTER (
                       WHERE published_at IS NOT NULL
                         AND EXTRACT(MINUTE FROM published_at) = 0
                         AND EXTRACT(SECOND FROM published_at) = 0
                   ) AS hour_rounded_count
            FROM sitemaps
            WHERE posted_at BETWEEN %s AND %s
              AND sources IS NOT NULL
              AND TRIM(sources) <> ''
            GROUP BY UPPER(TRIM(sources))
            ORDER BY source
            """,
            (start_ymd, end_ymd),
        )
        ts_counts = [
            PortalTimestampCounts(
                source=r[0],
                total_articles=int(r[1]),
                non_null_count=int(r[2]),
                hour_rounded_count=int(r[3]),
            )
            for r in cur.fetchall()
        ]

        # 2. Event members + article topics in trailing window
        cur.execute(
            """
            SELECT em.event_id,
                   em.sitemap_id,
                   em.canonical_sitemap_id,
                   UPPER(TRIM(s.sources)) AS source,
                   s.published_at,
                   a.topic
            FROM event_members em
            JOIN events e ON e.event_id = em.event_id
            JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
            LEFT JOIN articles a ON a.sitemap_id = em.sitemap_id
            WHERE e.status IN ('active', 'frozen')
              AND s.posted_at BETWEEN %s AND %s
              AND s.sources IS NOT NULL
              AND TRIM(s.sources) <> ''
            ORDER BY em.event_id, s.published_at NULLS LAST, em.sitemap_id
            """,
            (start_ymd, end_ymd),
        )
        observations = [
            EventObservation(
                event_id=int(r[0]),
                sitemap_id=int(r[1]),
                canonical_sitemap_id=int(r[2]),
                source=r[3],
                published_at=r[4],
                topic=r[5],
            )
            for r in cur.fetchall()
        ]

    health = evaluate_timestamp_integrity(ts_counts)
    active_sources = sorted(src for src, h in health.items() if h.total_articles > 0)
    excluded_portals = tuple(sorted(src for src, h in health.items() if h.timestamp_excluded))

    rows = compute_outlet_intelligence_stats(
        observations=observations,
        timestamp_health=health,
        as_of=ref_date,
        active_sources=active_sources,
    )

    rows_written = 0
    if not dry_run:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM outlet_intelligence_stats WHERE as_of = %s", (ref_date,))
            for row in rows:
                cur.execute(
                    """
                    INSERT INTO outlet_intelligence_stats (
                        as_of, source, beat, events_participated, first_mover_wins,
                        first_mover_rate, exclusivity_rate, follower_out_edges,
                        empirical_authority, timestamp_excluded
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                    ON CONFLICT (as_of, source, beat) DO UPDATE SET
                        events_participated = EXCLUDED.events_participated,
                        first_mover_wins    = EXCLUDED.first_mover_wins,
                        first_mover_rate    = EXCLUDED.first_mover_rate,
                        exclusivity_rate    = EXCLUDED.exclusivity_rate,
                        follower_out_edges  = EXCLUDED.follower_out_edges,
                        empirical_authority = EXCLUDED.empirical_authority,
                        timestamp_excluded  = EXCLUDED.timestamp_excluded
                    """,
                    (
                        row.as_of,
                        row.source,
                        row.beat,
                        row.events_participated,
                        row.first_mover_wins,
                        row.first_mover_rate,
                        row.exclusivity_rate,
                        json.dumps(row.follower_out_edges, sort_keys=True),
                        row.empirical_authority,
                        row.timestamp_excluded,
                    ),
                )
        conn.commit()
        rows_written = len(rows)

    return OutletBuildSummary(
        as_of=ref_date,
        window_days=window_days,
        dry_run=dry_run,
        active_portals=len(active_sources),
        excluded_portals=excluded_portals,
        rows_computed=len(rows),
        rows_written=rows_written,
        runtime_s=round(time.perf_counter() - t_start, 3),
        peak_rss_mb=round(_peak_rss_mb(), 1),
    )
