"""Integration test for SYS-330 (#692, ADR-045) AC1 on newsaggregator_test."""
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

from newscrawler.core.ews_engine import (  # noqa: E402
    GLOBAL_WATCH_ID,
    MAX_MEDOIDS,
    EarlyWarningSignalRecord,
    build_entity_medoids,
    decode_fp16,
    persist_entity_baselines,
    upsert_early_warning_signal,
)

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = ROOT / "scripts" / "migrate_early_warning_signals.sql"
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


class TestSys330IntegrationAC1:
    def test_ac1_migration_idempotent_medoids_and_pg12_null_safe_global_upsert(self):
        """AC1: Idempotent migration, <= 8 unit-normalized medoids (< 200 MB RSS, $0 LLM),
        and ON CONFLICT (watch_id, story_key) with watch_id = 0 produces 0 duplicate global rows on PG 12.2.
        """
        assert MIGRATION_PATH.exists(), f"missing migration: {MIGRATION_PATH}"
        sql = MIGRATION_PATH.read_text(encoding="utf-8")

        conn = _connect_test_db()
        created_entity_ids = []
        story_key_global = "sys330_test_global_story_key_v1"
        story_key_watch = "sys330_test_watched_story_key_v1"
        as_of = date(2026, 12, 19)

        try:
            # 1. Verify migration SQL is idempotent (can execute twice cleanly)
            with conn.cursor() as cur:
                cur.execute(sql)
                cur.execute(sql)
            conn.commit()

            # 2. Insert fixture entity
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO entities (name, normalized_name, entity_type, ticker) "
                    "VALUES (%s, %s, %s, %s) RETURNING entity_id",
                    ("SYS330 Test Bank Tbk", "sys330 test bank tbk", "ORGANIZATION", "S330"),
                )
                entity_id = int(cur.fetchone()[0])
                created_entity_ids.append(entity_id)
            conn.commit()

            # 3. Build <= 8 unit-normalized medoids from 384-d news_l1 vector fixtures (< 200 MB RSS)
            rng = np.random.default_rng(20261219)
            fixtures = rng.normal(size=(32, 384)).astype(np.float32)
            fixtures /= np.linalg.norm(fixtures, axis=1, keepdims=True)

            medoids = build_entity_medoids(fixtures, max_medoids=MAX_MEDOIDS, random_state=42)
            # Measure isolated process RSS (< 200 MB) so prior integration tests that load PyTorch/FAISS
            # into the shared pytest process do not pollute the medoid builder's memory measurement.
            rss_out = subprocess.check_output(
                [
                    sys.executable,
                    "-c",
                    "import numpy as np, psutil; "
                    "from newscrawler.core.ews_engine import build_entity_medoids, MAX_MEDOIDS; "
                    "rng = np.random.default_rng(20261219); "
                    "f = rng.normal(size=(32, 384)).astype(np.float32); "
                    "f /= np.linalg.norm(f, axis=1, keepdims=True); "
                    "build_entity_medoids(f, max_medoids=MAX_MEDOIDS, random_state=42); "
                    "print(psutil.Process().memory_info().rss / (1024.0 * 1024.0))",
                ],
                cwd=str(ROOT),
                text=True,
            ).strip()
            rss_mb = float(rss_out.splitlines()[-1])
            assert rss_mb < 200.0, f"RSS {rss_mb:.1f} MB exceeded 200 MB budget"

            inserted = persist_entity_baselines(
                conn,
                entity_id=entity_id,
                as_of=as_of,
                medoids=medoids,
                sample_count=len(fixtures),
            )
            conn.commit()
            assert 1 <= inserted <= MAX_MEDOIDS

            with conn.cursor() as cur:
                cur.execute(
                    "SELECT medoid_idx, vector_fp16, sample_count "
                    "FROM entity_semantic_baselines "
                    "WHERE entity_id = %s AND as_of = %s "
                    "ORDER BY medoid_idx",
                    (entity_id, as_of),
                )
                rows = cur.fetchall()
            assert len(rows) == inserted
            assert len(rows) <= MAX_MEDOIDS
            for idx, (m_idx, raw_vec, sc) in enumerate(rows):
                assert int(m_idx) == idx
                assert int(sc) == len(fixtures)
                vec = decode_fp16(bytes(raw_vec))
                assert vec.shape == (384,)
                assert float(np.linalg.norm(vec)) == pytest.approx(1.0, abs=1e-3)

            # 4. Insert global (watch_id = 0) and watched (watch_id = 42) signals twice -> 0 duplicates on PG 12.2
            now_wib = datetime(2026, 12, 19, 9, 30, tzinfo=WIB)
            global_sig = EarlyWarningSignalRecord(
                watch_id=GLOBAL_WATCH_ID,
                story_key=story_key_global,
                entity_id=entity_id,
                novelty_z=1.8,
                blast_score=1.2,
                velocity_groups=3,
                ews_score=84.5,
                tier="CRITICAL",
                first_seen_at=now_wib,
                emitted_at=now_wib,
            )
            watched_sig = EarlyWarningSignalRecord(
                watch_id=42,
                story_key=story_key_watch,
                entity_id=entity_id,
                novelty_z=1.1,
                blast_score=0.9,
                velocity_groups=2,
                ews_score=68.0,
                tier="ELEVATED",
                first_seen_at=now_wib,
                emitted_at=None,
            )

            id_g1 = upsert_early_warning_signal(conn, global_sig)
            id_g2 = upsert_early_warning_signal(conn, global_sig)
            id_w1 = upsert_early_warning_signal(conn, watched_sig)
            id_w2 = upsert_early_warning_signal(conn, watched_sig)
            conn.commit()

            assert id_g1 is not None
            assert id_g2 is None
            assert id_w1 is not None
            assert id_w2 is None

            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM early_warning_signals "
                    "WHERE watch_id = 0 AND story_key = %s",
                    (story_key_global,),
                )
                assert cur.fetchone()[0] == 1

                cur.execute(
                    "SELECT COUNT(*) FROM early_warning_signals "
                    "WHERE watch_id = 42 AND story_key = %s",
                    (story_key_watch,),
                )
                assert cur.fetchone()[0] == 1

                # Invalid tier must be rejected by CHECK constraint
                with pytest.raises(psycopg2.errors.CheckViolation):
                    cur.execute(
                        "INSERT INTO early_warning_signals "
                        "(watch_id, story_key, entity_id, ews_score, tier, first_seen_at) "
                        "VALUES (0, 'sys330_bad_tier', %s, 50.0, 'INVALID', %s)",
                        (entity_id, now_wib),
                    )
                conn.rollback()
        finally:
            try:
                conn.rollback()
                with conn.cursor() as cur:
                    cur.execute(
                        "DELETE FROM early_warning_signals WHERE story_key IN (%s, %s)",
                        (story_key_global, story_key_watch),
                    )
                    if created_entity_ids:
                        cur.execute(
                            "DELETE FROM entity_semantic_baselines WHERE entity_id = ANY(%s)",
                            (created_entity_ids,),
                        )
                        cur.execute(
                            "DELETE FROM entities WHERE entity_id = ANY(%s)",
                            (created_entity_ids,),
                        )
                conn.commit()
            finally:
                conn.close()
