"""SYS-328 (#689, ADR-043) unit acceptance tests: timestamp-integrity guard (AC2),
empirical authority lookup with per-portal fallback (AC3), and pure beat-stratified
first-mover / follower-echo / exclusivity computation.
"""
from datetime import date, datetime, timedelta, timezone

import pytest

from newscrawler.core.constants import SOURCE_AUTHORITY
from newscrawler.core.media_reach import load_media_groups
from newscrawler.core.outlet_authority import (
    ALL_BEAT,
    DEFAULT_NEUTRAL_AUTHORITY,
    EventObservation,
    PortalTimestampCounts,
    build_authority_table,
    compute_outlet_intelligence_stats,
    evaluate_timestamp_integrity,
    resolve_portal_authority,
    speed_leaderboard,
)

WIB = timezone(timedelta(hours=7))


def test_ac2_timestamp_integrity_excludes_low_coverage_and_hour_rounded_portals():
    """AC2: portals with <50% non-null published_at or >10% :00:00 skew are flagged
    timestamp_excluded=True and excluded from first-mover ranking.
    """
    counts = [
        # < 50% non-null published_at (pre-SRC-95 portals + boundary)
        PortalTimestampCounts("INVESTORID", total_articles=100, non_null_count=0, hour_rounded_count=0),
        PortalTimestampCounts("EMITENNEWS", total_articles=100, non_null_count=10, hour_rounded_count=0),
        PortalTimestampCounts("OKEZONE", total_articles=100, non_null_count=49, hour_rounded_count=0),
        # Exact 50.0% non-null coverage boundary -> NOT excluded
        PortalTimestampCounts("BOUNDARY50", total_articles=100, non_null_count=50, hour_rounded_count=5),
        # > 10% :00:00 hour-rounding skew (ADR-043 real baselines)
        PortalTimestampCounts("DETIK", total_articles=1000, non_null_count=1000, hour_rounded_count=197),
        PortalTimestampCounts("PIKIRANRAKYAT", total_articles=1000, non_null_count=1000, hour_rounded_count=112),
        PortalTimestampCounts("JPNN", total_articles=1000, non_null_count=1000, hour_rounded_count=101),
        # Exact 10.0% hour-rounding boundary -> NOT excluded
        PortalTimestampCounts("BOUNDARY10", total_articles=1000, non_null_count=1000, hour_rounded_count=100),
        # Clean portals
        PortalTimestampCounts("KONTAN", total_articles=500, non_null_count=500, hour_rounded_count=8),
        PortalTimestampCounts("ANTARANEWS", total_articles=500, non_null_count=500, hour_rounded_count=9),
        PortalTimestampCounts("CNBC", total_articles=500, non_null_count=500, hour_rounded_count=10),
    ]

    health = evaluate_timestamp_integrity(counts)

    for excluded in ("INVESTORID", "EMITENNEWS", "OKEZONE", "DETIK", "PIKIRANRAKYAT", "JPNN"):
        assert health[excluded].timestamp_excluded is True, f"{excluded} must be timestamp_excluded"

    for clean in ("BOUNDARY50", "BOUNDARY10", "KONTAN", "ANTARANEWS", "CNBC"):
        assert health[clean].timestamp_excluded is False, f"{clean} must NOT be timestamp_excluded"

    # Build events where DETIK (hour-rounded 09:00:00) and INVESTORID (None) appear earlier
    # than KONTAN (09:05:12) and CNBC (09:20:33). Excluded portals must NOT steal first-mover
    # wins and must be omitted from the speed leaderboard.
    t_round = datetime(2026, 12, 19, 9, 0, 0, tzinfo=WIB)
    observations = [
        EventObservation(1, 101, 101, "DETIK", t_round, topic="corporate"),
        EventObservation(1, 102, 102, "INVESTORID", None, topic="corporate"),
        EventObservation(1, 103, 103, "KONTAN", t_round + timedelta(minutes=5, seconds=12), topic="corporate"),
        EventObservation(1, 104, 104, "CNBC", t_round + timedelta(minutes=20, seconds=33), topic="corporate"),
    ]

    rows = compute_outlet_intelligence_stats(
        observations=observations,
        timestamp_health=health,
        as_of=date(2026, 12, 19),
    )
    by_key = {(r.source, r.beat): r for r in rows}

    assert by_key[("DETIK", "corporate")].timestamp_excluded is True
    assert by_key[("DETIK", "corporate")].first_mover_wins == 0
    assert by_key[("DETIK", "corporate")].first_mover_rate == 0.0
    assert by_key[("INVESTORID", "corporate")].timestamp_excluded is True
    assert by_key[("INVESTORID", "corporate")].first_mover_wins == 0

    # KONTAN wins first mover among clean timestamp-eligible portals (beats CNBC)
    assert by_key[("KONTAN", "corporate")].timestamp_excluded is False
    assert by_key[("KONTAN", "corporate")].first_mover_wins == 1
    assert by_key[("KONTAN", "corporate")].first_mover_rate == pytest.approx(1.0)
    assert by_key[("CNBC", "corporate")].first_mover_wins == 0
    assert by_key[("CNBC", "corporate")].first_mover_rate == pytest.approx(0.0)

    board = speed_leaderboard(rows, beat="corporate")
    board_sources = [r.source for r in board]
    assert "DETIK" not in board_sources
    assert "INVESTORID" not in board_sources
    assert board_sources == ["KONTAN", "CNBC"]


def test_ac3_empirical_authority_lookup_active_portals_and_deterministic_fallback():
    """AC3: active portals (36/38, excluding inactive BISNIS/TEMPO) return empirical scores
    in [0.0, 1.0]; inactive/missing portals or empty table fall back per-portal
    deterministically to static SOURCE_AUTHORITY or neutral weight 1.0.
    """
    all_portals = sorted(load_media_groups().keys())
    inactive = {"BISNIS", "TEMPO"}
    active_portals = [p for p in all_portals if p not in inactive]
    assert len(active_portals) >= 36

    # Assign deterministic empirical scores in [0.0, 1.0] for every active portal
    empirical_scores = {
        p: round(0.25 + 0.65 * (idx / max(1, len(active_portals) - 1)), 4)
        for idx, p in enumerate(active_portals)
    }

    # Active portals resolve to their empirical score (even when also in SOURCE_AUTHORITY)
    for portal in active_portals:
        score = resolve_portal_authority(portal, empirical_scores=empirical_scores)
        assert score == pytest.approx(empirical_scores[portal])
        assert 0.0 <= score <= 1.0

    # Case-insensitive & whitespace-tolerant normalization
    assert resolve_portal_authority("  kontan ", empirical_scores=empirical_scores) == pytest.approx(
        empirical_scores["KONTAN"]
    )

    # Inactive portals in SOURCE_AUTHORITY fall back per-portal to static SOURCE_AUTHORITY
    assert resolve_portal_authority("BISNIS", empirical_scores=empirical_scores) == pytest.approx(
        SOURCE_AUTHORITY["BISNIS"]
    )
    assert resolve_portal_authority("TEMPO", empirical_scores=empirical_scores) == pytest.approx(
        SOURCE_AUTHORITY["TEMPO"]
    )

    # Unknown / missing portal not in empirical_scores and not in SOURCE_AUTHORITY -> neutral 1.0
    assert resolve_portal_authority("UNKNOWN_NEW_PORTAL", empirical_scores=empirical_scores) == pytest.approx(
        DEFAULT_NEUTRAL_AUTHORITY
    )
    assert DEFAULT_NEUTRAL_AUTHORITY == pytest.approx(1.0)

    # Empty table ({} or None) falls back deterministically for every portal
    for empty in ({}, None):
        for static_portal, static_weight in SOURCE_AUTHORITY.items():
            assert resolve_portal_authority(static_portal, empirical_scores=empty) == pytest.approx(static_weight)
        assert resolve_portal_authority("SUARA", empirical_scores=empty) == pytest.approx(1.0)
        assert resolve_portal_authority("UNKNOWN_NEW_PORTAL", empirical_scores=empty) == pytest.approx(1.0)

    # Batch table builder covers active + inactive cleanly
    table = build_authority_table(empirical_scores=empirical_scores, portals=all_portals)
    assert table["BISNIS"] == pytest.approx(SOURCE_AUTHORITY["BISNIS"])
    assert table["TEMPO"] == pytest.approx(SOURCE_AUTHORITY["TEMPO"])
    assert table["KONTAN"] == pytest.approx(empirical_scores["KONTAN"])
    assert all(0.0 <= v <= 1.0 for v in table.values())


def test_core_beat_stratified_echo_ratios_exclusivity_and_bounds():
    """Verify beat stratification, 1-120 min follower echo ratios, exclusivity share,
    syndication collapse, and bounded [0.0, 1.0] empirical authority.
    """
    counts = [
        PortalTimestampCounts("ANTARANEWS", 100, 100, 1),
        PortalTimestampCounts("METROTVNEWS", 100, 100, 1),
        PortalTimestampCounts("KONTAN", 100, 100, 1),
    ]
    health = evaluate_timestamp_integrity(counts)
    t0 = datetime(2026, 12, 19, 10, 15, 0, tzinfo=WIB)

    observations = [
        # Event 1 (policy): ANTARANEWS leads, METROTVNEWS follows at +20m (inside 1-120m)
        EventObservation(1, 1, 1, "ANTARANEWS", t0, topic="macro_policy"),
        EventObservation(1, 2, 2, "METROTVNEWS", t0 + timedelta(minutes=20), topic="macro_policy"),
        # Syndicated duplicate of sitemap 2 should collapse and not double-count
        EventObservation(1, 3, 2, "METROTVNEWS", t0 + timedelta(minutes=25), topic="macro_policy"),
        # Event 2 (policy): ANTARANEWS leads, METROTVNEWS follows at +180m (OUTSIDE 1-120m)
        EventObservation(2, 4, 4, "ANTARANEWS", t0 + timedelta(hours=3), topic="macro_policy"),
        EventObservation(2, 5, 5, "METROTVNEWS", t0 + timedelta(hours=6), topic="macro_policy"),
        # Event 3 (corporate): KONTAN exclusive single-outlet story
        EventObservation(3, 6, 6, "KONTAN", t0 + timedelta(hours=1), topic="corporate"),
    ]

    rows = compute_outlet_intelligence_stats(
        observations=observations,
        timestamp_health=health,
        as_of=date(2026, 12, 19),
    )
    by_key = {(r.source, r.beat): r for r in rows}

    # Policy beat: ANTARANEWS won 2/2 first-mover; METROTVNEWS echoed in 1/2 co-events (0.5)
    antara_policy = by_key[("ANTARANEWS", "policy")]
    assert antara_policy.events_participated == 2
    assert antara_policy.first_mover_wins == 2
    assert antara_policy.first_mover_rate == pytest.approx(1.0)
    assert antara_policy.exclusivity_rate == pytest.approx(0.0)
    assert antara_policy.follower_out_edges.get("METROTVNEWS") == pytest.approx(0.5)
    assert 0.0 <= antara_policy.empirical_authority <= 1.0

    # Corporate beat: KONTAN has 100% exclusivity
    kontan_corp = by_key[("KONTAN", "corporate")]
    assert kontan_corp.events_participated == 1
    assert kontan_corp.exclusivity_rate == pytest.approx(1.0)
    assert 0.0 <= kontan_corp.empirical_authority <= 1.0

    # Aggregate ALL_BEAT row exists for every participating portal
    for src in ("ANTARANEWS", "METROTVNEWS", "KONTAN"):
        row = by_key[(src, ALL_BEAT)]
        assert 0.0 <= row.empirical_authority <= 1.0
