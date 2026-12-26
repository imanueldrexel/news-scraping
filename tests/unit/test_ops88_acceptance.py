"""Acceptance tests for OPS-88 (#704, ADR-051):
One-way private read-only newsaggregator -> Stock Signal 2.0 shadow export contract
and broadened price-free CI boundary guard.
"""
from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from scripts.export_springboard_features import (
    FORBIDDEN_BOUNDARY_TERMS,
    PRICE_BOUNDARY_ALLOWLIST,
    ForbiddenColumnError,
    LookaheadViolationError,
    export_from_tables,
    filter_and_validate_rows,
    scan_price_boundary,
    validate_schema_price_free,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
WIB = timezone(timedelta(hours=7))

EXPECTED_ALLOWLIST = (
    "newscrawler/core/price_source.py",
    "newscrawler/core/market_strip.py",
    "newscrawler/core/newsletter_edition.py",
    "newscrawler/core/newsletter_generator.py",
    "newscrawler/core/signal_engine.py",
    "scripts/export_springboard_features.py",
    "scripts/experiments/",
)


class TestOps88AC1AntiLookaheadAndSchemaContract:
    """AC1 [unit]: anti-lookahead filtering, strict LookaheadViolationError,
    graceful skipping of missing contingent/optional tables, zero price/return columns,
    and deterministic parquet/CSV shadow manifest."""

    def test_ac1_filters_as_of_and_published_at_strictly_at_or_before_cutoff(self, tmp_path):
        trade_date = date(2026, 12, 18)
        cutoff_ts = datetime(2026, 12, 18, 17, 0, 0, tzinfo=WIB)

        tables = {
            "entity_effective_ownership": [
                {
                    "as_of": date(2026, 12, 17),
                    "holder_entity_id": 10,
                    "target_entity_id": 20,
                    "direct_pct": 0.51,
                    "effective_pct": 0.51,
                    "hop_count": 1,
                    "top_paths": [[10, 20]],
                    "is_cycle_member": False,
                },
                {
                    "as_of": date(2026, 12, 18),
                    "holder_entity_id": 11,
                    "target_entity_id": 21,
                    "direct_pct": 0.25,
                    "effective_pct": 0.30,
                    "hop_count": 2,
                    "top_paths": [[11, 15, 21]],
                    "is_cycle_member": False,
                },
                {
                    # Future as_of > trade_date: MUST be excluded
                    "as_of": date(2026, 12, 19),
                    "holder_entity_id": 12,
                    "target_entity_id": 22,
                    "direct_pct": 0.60,
                    "effective_pct": 0.60,
                    "hop_count": 1,
                    "top_paths": [[12, 22]],
                    "is_cycle_member": False,
                },
            ],
            "early_warning_signals": [
                {
                    "signal_id": 1,
                    "watch_id": 0,
                    "story_key": "k_before",
                    "entity_id": 20,
                    "novelty_z": 2.4,
                    "blast_score": 0.7,
                    "velocity_groups": 3,
                    "ews_score": 0.81,
                    "tier": "ELEVATED",
                    "first_seen_at": datetime(2026, 12, 18, 16, 30, 0, tzinfo=WIB),
                    "emitted_at": datetime(2026, 12, 18, 16, 35, 0, tzinfo=WIB),
                },
                {
                    "signal_id": 2,
                    "watch_id": 0,
                    "story_key": "k_exact",
                    "entity_id": 21,
                    "novelty_z": 3.1,
                    "blast_score": 0.9,
                    "velocity_groups": 4,
                    "ews_score": 0.92,
                    "tier": "CRITICAL",
                    "first_seen_at": datetime(2026, 12, 18, 17, 0, 0, tzinfo=WIB),
                    "emitted_at": datetime(2026, 12, 18, 17, 0, 0, tzinfo=WIB),
                },
                {
                    # Future published_at / first_seen_at > cutoff_ts: MUST be excluded
                    "signal_id": 3,
                    "watch_id": 0,
                    "story_key": "k_future",
                    "entity_id": 22,
                    "novelty_z": 4.0,
                    "blast_score": 0.95,
                    "velocity_groups": 5,
                    "ews_score": 0.99,
                    "tier": "CRITICAL",
                    "first_seen_at": datetime(2026, 12, 18, 17, 0, 1, tzinfo=WIB),
                    "emitted_at": datetime(2026, 12, 18, 17, 5, 0, tzinfo=WIB),
                },
            ],
            "disclosure_media_links": None,
            "company_board_members": None,
            "event_framing_scores": None,
            "ksei_ownership_deltas": None,
        }

        manifest = export_from_tables(
            tables,
            trade_date=trade_date,
            cutoff_ts=cutoff_ts,
            out_dir=tmp_path,
            strict=False,
        )

        assert manifest["as_of"] == "2026-12-18"
        assert manifest["price_columns_present"] is False
        assert manifest["tables"]["entity_effective_ownership"]["row_count"] == 2
        assert manifest["tables"]["early_warning_signals"]["row_count"] == 2

        # Verify parquet content strictly has as_of <= trade_date
        eff_table = pq.read_table(tmp_path / "entity_effective_ownership.parquet")
        assert eff_table.num_rows == 2
        assert eff_table.column("as_of").to_pylist() == ["2026-12-17", "2026-12-18"]

        # Verify CSV content matches
        with (tmp_path / "early_warning_signals.csv").open(encoding="utf-8") as fh:
            ews_rows = list(csv.DictReader(fh))
        assert [r["story_key"] for r in ews_rows] == ["k_before", "k_exact"]

        # Missing contingent/optional tables skipped cleanly
        for missing in (
            "company_board_members",
            "disclosure_media_links",
            "event_framing_scores",
            "ksei_ownership_deltas",
        ):
            assert missing in manifest["skipped_tables"]
            assert missing not in manifest["tables"]

    def test_ac1_strict_mode_raises_lookahead_violation_on_future_as_of(self):
        trade_date = date(2026, 12, 18)
        rows = [
            {"as_of": date(2026, 12, 18), "entity_id": 1, "weight": 0.5},
            {"as_of": date(2026, 12, 19), "entity_id": 2, "weight": 0.8},
        ]
        with pytest.raises(LookaheadViolationError):
            filter_and_validate_rows(
                rows,
                trade_date=trade_date,
                strict=True,
                as_of_field="as_of",
                published_at_field=None,
                table_name="entity_structural_gaps",
            )

    def test_ac1_strict_mode_raises_lookahead_violation_on_future_published_at(self):
        trade_date = date(2026, 12, 18)
        cutoff_ts = datetime(2026, 12, 18, 17, 0, 0, tzinfo=WIB)
        rows = [
            {
                "as_of": date(2026, 12, 18),
                "published_at": datetime(2026, 12, 18, 17, 1, 0, tzinfo=WIB),
                "entity_id": 1,
                "framing_score": 0.4,
            }
        ]
        with pytest.raises(LookaheadViolationError):
            filter_and_validate_rows(
                rows,
                trade_date=trade_date,
                cutoff_ts=cutoff_ts,
                strict=True,
                as_of_field="as_of",
                published_at_field="published_at",
                table_name="event_framing_scores",
            )

    @pytest.mark.parametrize(
        "bad_col",
        ["close_price", "open", "high", "low", "close", "adj_close", "ohlcv", "ret_1d", "fwd_return", "log_return", "vwap"],
    )
    def test_ac1_export_schemas_reject_price_or_return_columns(self, bad_col):
        with pytest.raises(ForbiddenColumnError):
            validate_schema_price_free(["as_of", "entity_id", bad_col], table_name="synthetic_test")

    def test_ac1_deterministic_output_across_repeated_exports(self, tmp_path):
        trade_date = date(2026, 12, 18)
        rows = [
            {"as_of": date(2026, 12, 18), "entity_a": 2, "entity_b": 3, "gap_kind": "ksei_blind_spot", "weight": 0.4, "evidence_count": 5},
            {"as_of": date(2026, 12, 17), "entity_a": 1, "entity_b": 2, "gap_kind": "emergent_clique", "weight": 0.9, "evidence_count": 8},
        ]
        out_a = tmp_path / "run_a"
        out_b = tmp_path / "run_b"

        export_from_tables({"entity_structural_gaps": rows}, trade_date=trade_date, out_dir=out_a)
        export_from_tables({"entity_structural_gaps": list(reversed(rows))}, trade_date=trade_date, out_dir=out_b)

        assert (out_a / "manifest.json").read_bytes() == (out_b / "manifest.json").read_bytes()
        assert (out_a / "entity_structural_gaps.csv").read_bytes() == (out_b / "entity_structural_gaps.csv").read_bytes()
        assert (out_a / "entity_structural_gaps.parquet").read_bytes() == (out_b / "entity_structural_gaps.parquet").read_bytes()
        parsed = json.loads((out_a / "manifest.json").read_text(encoding="utf-8"))
        assert parsed["tables"]["entity_structural_gaps"]["row_count"] == 2


class TestOps88AC2PriceFreeBoundaryGuard:
    """AC2 [unit]: broadened static/CI boundary scan over newscrawler/ and scripts/."""

    def test_ac2_allowlist_is_exact_seven_entries(self):
        assert len(PRICE_BOUNDARY_ALLOWLIST) == 7
        assert set(PRICE_BOUNDARY_ALLOWLIST) == set(EXPECTED_ALLOWLIST)
        assert set(FORBIDDEN_BOUNDARY_TERMS) == {
            "PriceSource",
            "price_source",
            "parquet",
            "ohlcv",
            "yfinance",
            "yahoo",
        }

    def test_ac2_repo_passes_price_boundary_scan(self):
        violations = scan_price_boundary(REPO_ROOT)
        assert violations == [], f"Unexpected unallowlisted price boundary violations: {violations}"

    def test_ac2_negative_fixture_catches_unallowlisted_price_source_import(self, tmp_path):
        leaked = tmp_path / "newscrawler" / "web" / "leaked_prices.py"
        leaked.parent.mkdir(parents=True, exist_ok=True)
        leaked.write_text("from newscrawler.core.price_source import PriceSource\n", encoding="utf-8")

        violations = scan_price_boundary(tmp_path)
        assert len(violations) == 1
        rel_path, hits = violations[0]
        assert rel_path == "newscrawler/web/leaked_prices.py"
        assert "PriceSource" in hits or "price_source" in hits

    @pytest.mark.parametrize(
        "term",
        ["PriceSource", "price_source", "parquet", "ohlcv", "yfinance", "yahoo"],
    )
    def test_ac2_negative_fixture_catches_every_forbidden_term(self, tmp_path, term):
        bad_script = tmp_path / "scripts" / f"bad_{term.lower()}.py"
        bad_script.parent.mkdir(parents=True, exist_ok=True)
        bad_script.write_text(f"# forbidden reference: {term}\n", encoding="utf-8")

        violations = scan_price_boundary(tmp_path)
        assert len(violations) == 1
        assert violations[0][0] == f"scripts/bad_{term.lower()}.py"

    def test_ac2_allowlisted_files_are_permitted_in_fixture(self, tmp_path):
        for entry in EXPECTED_ALLOWLIST:
            target = (
                tmp_path / entry / "probe_ok.py"
                if entry.endswith("/")
                else tmp_path / entry
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("from newscrawler.core.price_source import PriceSource  # parquet\n", encoding="utf-8")

        assert scan_price_boundary(tmp_path) == []
