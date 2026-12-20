"""Integration test for OPS-88 (#704, ADR-051) AC3 on newsaggregator_test."""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow.parquet as pq
import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

from scripts.export_springboard_features import export_from_connection  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts" / "export_springboard_features.py"
WIB = timezone(timedelta(hours=7))


def _connect_test_db():
    conn = psycopg2.connect(
        host=os.environ["POSTGRES_DB_HOST"],
        port=int(os.environ["POSTGRES_DB_PORT"]),
        user=os.environ["POSTGRES_DB_USER"],
        password=os.environ["POSTGRES_DB_PASS"],
        dbname=os.environ["POSTGRES_DB_NAME"],
    )
    with conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        if cur.fetchone()[0] != "newsaggregator_test":
            conn.close()
            raise RuntimeError("refusing to run integration test outside newsaggregator_test")
    return conn


class TestOps88IntegrationAC3:
    def test_ac3_cli_export_readonly_deterministic_shadow_manifest(self, tmp_path):
        """AC3: Seed core tables in newsaggregator_test, run CLI with --as-of 2026-12-18 --out <tmp>
        under transaction_read_only = on, assert deterministic parquet/CSV shadow manifest,
        0 DB writes, future rows excluded, missing optional tables skipped, and exit 0."""
        conn = _connect_test_db()
        created_entity_ids: list[int] = []
        as_of_past = date(2026, 12, 17)
        as_of_target = date(2026, 12, 18)
        as_of_future = date(2026, 12, 19)
        story_key_ok = "ops88_test_ews_ok_20261218"
        story_key_future = "ops88_test_ews_future_20261219"

        try:
            with conn.cursor() as cur:
                for idx, (name, ticker) in enumerate(
                    [("OPS88 Holder Corp", "O88H"), ("OPS88 Target Tbk", "O88T")], start=1
                ):
                    cur.execute(
                        "INSERT INTO entities (name, normalized_name, entity_type, ticker) "
                        "VALUES (%s, %s, %s, %s) RETURNING entity_id",
                        (name, name.lower(), "ORGANIZATION", ticker),
                    )
                    created_entity_ids.append(int(cur.fetchone()[0]))
                holder_id, target_id = created_entity_ids

                # Seed entity_effective_ownership (on target date + future date)
                for d, pct in [(as_of_target, 0.42), (as_of_future, 0.99)]:
                    cur.execute(
                        "INSERT INTO entity_effective_ownership "
                        "(as_of, holder_entity_id, target_entity_id, direct_pct, effective_pct, hop_count, top_paths, is_cycle_member) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)",
                        (d, holder_id, target_id, pct, pct, 1, json.dumps([[holder_id, target_id]]), False),
                    )

                # Seed entity_structural_gaps
                for d, w in [(as_of_past, 0.65), (as_of_future, 0.95)]:
                    cur.execute(
                        "INSERT INTO entity_structural_gaps "
                        "(as_of, entity_a, entity_b, gap_kind, weight, evidence_count) "
                        "VALUES (%s, %s, %s, %s, %s, %s)",
                        (d, holder_id, target_id, "ksei_blind_spot", w, 4),
                    )

                # Seed entity_drift_bridges
                for d, cnt in [(as_of_target, 6), (as_of_future, 9)]:
                    cur.execute(
                        "INSERT INTO entity_drift_bridges "
                        "(as_of, entity_a, entity_b, pair_class, articles_14d, outlets_14d, sample_sitemap_ids) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (d, holder_id, target_id, "idx_idx", cnt, 3, [101, 102]),
                    )

                # Seed early_warning_signals (on target date + future date)
                cur.execute(
                    "INSERT INTO early_warning_signals "
                    "(watch_id, story_key, entity_id, novelty_z, blast_score, velocity_groups, ews_score, tier, first_seen_at, emitted_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        0,
                        story_key_ok,
                        target_id,
                        2.5,
                        0.75,
                        3,
                        0.82,
                        "ELEVATED",
                        datetime(2026, 12, 18, 15, 0, 0, tzinfo=WIB),
                        datetime(2026, 12, 18, 15, 5, 0, tzinfo=WIB),
                    ),
                )
                cur.execute(
                    "INSERT INTO early_warning_signals "
                    "(watch_id, story_key, entity_id, novelty_z, blast_score, velocity_groups, ews_score, tier, first_seen_at, emitted_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        0,
                        story_key_future,
                        target_id,
                        3.5,
                        0.95,
                        5,
                        0.95,
                        "CRITICAL",
                        datetime(2026, 12, 19, 9, 0, 0, tzinfo=WIB),
                        datetime(2026, 12, 19, 9, 5, 0, tzinfo=WIB),
                    ),
                )
            conn.commit()

            # Snapshot row counts before export to verify 0 DB writes
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM entity_effective_ownership")
                n_eff_before = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM entity_structural_gaps")
                n_gap_before = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM entity_drift_bridges")
                n_drift_before = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM early_warning_signals")
                n_ews_before = cur.fetchone()[0]

            out_1 = tmp_path / "export_1"
            out_2 = tmp_path / "export_2"
            env = os.environ.copy()

            for out_dir in (out_1, out_2):
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPT_PATH),
                        "--as-of",
                        "2026-12-18",
                        "--out",
                        str(out_dir),
                    ],
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                assert proc.returncode == 0, f"CLI failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

            # Deterministic byte-identical manifest and files across two runs
            m1_bytes = (out_1 / "manifest.json").read_bytes()
            m2_bytes = (out_2 / "manifest.json").read_bytes()
            assert m1_bytes == m2_bytes

            manifest = json.loads(m1_bytes.decode("utf-8"))
            assert manifest["as_of"] == "2026-12-18"
            assert manifest["read_only_verified"] is True
            assert manifest["db_writes"] == 0
            assert manifest["price_columns_present"] is False

            # Core tables present on dev exported cleanly with future rows excluded
            for tbl in (
                "entity_effective_ownership",
                "entity_structural_gaps",
                "entity_drift_bridges",
                "early_warning_signals",
            ):
                assert tbl in manifest["tables"]
                assert manifest["tables"][tbl]["row_count"] >= 1
                assert (out_1 / f"{tbl}.parquet").read_bytes() == (out_2 / f"{tbl}.parquet").read_bytes()
                assert (out_1 / f"{tbl}.csv").read_bytes() == (out_2 / f"{tbl}.csv").read_bytes()

            # Check anti-lookahead on exported parquet/CSV
            eff_pq = pq.read_table(out_1 / "entity_effective_ownership.parquet")
            assert all(d <= "2026-12-18" for d in eff_pq.column("as_of").to_pylist())

            with (out_1 / "early_warning_signals.csv").open(encoding="utf-8") as fh:
                ews_keys = {r["story_key"] for r in csv.DictReader(fh)}
            assert story_key_ok in ews_keys
            assert story_key_future not in ews_keys

            # Missing contingent/unbuilt tables skipped cleanly
            assert "disclosure_media_links" in manifest["skipped_tables"]
            assert "company_board_members" in manifest["skipped_tables"]
            assert "event_framing_scores" in manifest["skipped_tables"]

            # Verify 0 DB writes
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM entity_effective_ownership")
                assert cur.fetchone()[0] == n_eff_before
                cur.execute("SELECT COUNT(*) FROM entity_structural_gaps")
                assert cur.fetchone()[0] == n_gap_before
                cur.execute("SELECT COUNT(*) FROM entity_drift_bridges")
                assert cur.fetchone()[0] == n_drift_before
                cur.execute("SELECT COUNT(*) FROM early_warning_signals")
                assert cur.fetchone()[0] == n_ews_before
        finally:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM early_warning_signals WHERE story_key IN (%s, %s)",
                    (story_key_ok, story_key_future),
                )
                if created_entity_ids:
                    cur.execute(
                        "DELETE FROM entity_effective_ownership WHERE holder_entity_id = ANY(%s)",
                        (created_entity_ids,),
                    )
                    cur.execute(
                        "DELETE FROM entity_structural_gaps WHERE entity_a = ANY(%s)",
                        (created_entity_ids,),
                    )
                    cur.execute(
                        "DELETE FROM entity_drift_bridges WHERE entity_a = ANY(%s)",
                        (created_entity_ids,),
                    )
                    cur.execute(
                        "DELETE FROM entities WHERE entity_id = ANY(%s)",
                        (created_entity_ids,),
                    )
            conn.commit()
            conn.close()

    def test_ac3_in_process_temp_tables_and_readonly_enforcement(self, tmp_path):
        """AC3: Session-local TEMP tables for optional/unbuilt tables (event_framing_scores,
        and ksei_ownership_deltas when absent) export cleanly under transaction_read_only = on
        without committing any permanent non-ORM DDL into newsaggregator_test."""
        conn = _connect_test_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "CREATE TEMP TABLE event_framing_scores ("
                    "  as_of DATE NOT NULL,"
                    "  entity_id BIGINT NOT NULL,"
                    "  framing_score DOUBLE PRECISION NOT NULL,"
                    "  published_at TIMESTAMPTZ NOT NULL"
                    ") ON COMMIT PRESERVE ROWS"
                )
                cur.execute(
                    "INSERT INTO event_framing_scores (as_of, entity_id, framing_score, published_at) VALUES "
                    "(%s, %s, %s, %s), (%s, %s, %s, %s)",
                    (
                        date(2026, 12, 18), 1001, 0.72, datetime(2026, 12, 18, 12, 0, 0, tzinfo=WIB),
                        date(2026, 12, 19), 1002, 0.99, datetime(2026, 12, 19, 12, 0, 0, tzinfo=WIB),
                    ),
                )

                cur.execute("SELECT to_regclass('public.ksei_ownership_deltas')")
                has_public_ksei = cur.fetchone()[0] is not None
                if not has_public_ksei:
                    cur.execute(
                        "CREATE TEMP TABLE ksei_ownership_deltas ("
                        "  delta_id BIGSERIAL PRIMARY KEY,"
                        "  prev_as_of DATE NOT NULL,"
                        "  curr_as_of DATE NOT NULL,"
                        "  holder_entity_id BIGINT NOT NULL,"
                        "  target_entity_id BIGINT NOT NULL,"
                        "  prev_pct DOUBLE PRECISION NOT NULL,"
                        "  curr_pct DOUBLE PRECISION NOT NULL,"
                        "  delta_pct DOUBLE PRECISION NOT NULL,"
                        "  delta_kind TEXT NOT NULL,"
                        "  news_30d_count INT NOT NULL,"
                        "  is_unreported BOOLEAN NOT NULL,"
                        "  detected_at TIMESTAMPTZ NOT NULL"
                        ") ON COMMIT PRESERVE ROWS"
                    )
                    cur.execute(
                        "INSERT INTO ksei_ownership_deltas "
                        "(prev_as_of, curr_as_of, holder_entity_id, target_entity_id, prev_pct, curr_pct, delta_pct, delta_kind, news_30d_count, is_unreported, detected_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s), "
                        "       (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        (
                            date(2026, 11, 30), date(2026, 12, 18), 10, 20, 5.0, 7.5, 2.5, "accumulation", 0, True, datetime(2026, 12, 18, 18, 0, 0, tzinfo=WIB),
                            date(2026, 12, 18), date(2026, 12, 19), 10, 20, 7.5, 9.0, 1.5, "accumulation", 0, True, datetime(2026, 12, 19, 18, 0, 0, tzinfo=WIB),
                        ),
                    )
            conn.commit()

            # Switch session to strictly read-only before calling exporter
            conn.set_session(readonly=True)
            manifest = export_from_connection(
                conn,
                trade_date=date(2026, 12, 18),
                out_dir=tmp_path,
                strict=False,
            )

            assert manifest["read_only_verified"] is True
            assert manifest["db_writes"] == 0
            assert manifest["tables"]["event_framing_scores"]["row_count"] == 1
            if not has_public_ksei:
                assert manifest["tables"]["ksei_ownership_deltas"]["row_count"] == 1
            assert "disclosure_media_links" in manifest["skipped_tables"]
            assert "company_board_members" in manifest["skipped_tables"]

            # Prove the connection is genuinely read-only
            with pytest.raises(psycopg2.errors.ReadOnlySqlTransaction):
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM entities WHERE entity_id = -1")
            conn.rollback()
        finally:
            conn.close()
