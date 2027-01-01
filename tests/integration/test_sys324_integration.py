"""Integration test for SYS-324 AC1 on newsaggregator_test."""
import os
from datetime import date

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

from newscrawler.core.conglomerate_graph import run_solver  # noqa: E402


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


class TestSys324IntegrationAC1:
    def test_leontief_and_4cycle_persisted_in_postgres(self):
        as_of = date(2026, 10, 30)
        conn = _connect_test_db()
        created_ids = []
        try:
            with conn.cursor() as cur:
                fixtures = [
                    ("SYS324 Danantara AM", "sys324 danantara am", "ORGANIZATION", None),
                    ("SYS324 BMRI", "sys324 bmri", "ORGANIZATION", "BMRI"),
                    ("SYS324 BBNI", "sys324 bbni", "ORGANIZATION", "BBNI"),
                    ("SYS324 BBRI", "sys324 bbri", "ORGANIZATION", "BBRI"),
                    ("SYS324 BRIS", "sys324 bris", "ORGANIZATION", "BRIS"),
                    ("SYS324 KPIG", "sys324 kpig", "ORGANIZATION", "KPIG"),
                    ("SYS324 BCAP", "sys324 bcap", "ORGANIZATION", "BCAP"),
                    ("SYS324 BMTR", "sys324 bmtr", "ORGANIZATION", "BMTR"),
                    ("SYS324 Custodian Bank", "sys324 custodian bank", "ORGANIZATION", None),
                ]
                ids = {}
                for name, norm, etype, ticker in fixtures:
                    cur.execute(
                        "INSERT INTO entities (name, normalized_name, entity_type, ticker) "
                        "VALUES (%s, %s, %s, %s) RETURNING entity_id",
                        (name, norm, etype, ticker),
                    )
                    eid = cur.fetchone()[0]
                    ids[name] = eid
                    created_ids.append(eid)

                w1, w2, w3 = 40.0, 35.0, 30.0
                ksei_rows = [
                    (ids["SYS324 Danantara AM"], ids["SYS324 BMRI"], 52.0, "controller"),
                    (ids["SYS324 Danantara AM"], ids["SYS324 BBNI"], 60.0, "controller"),
                    (ids["SYS324 Danantara AM"], ids["SYS324 BBRI"], 53.19, "controller"),
                    (ids["SYS324 BMRI"], ids["SYS324 BRIS"], 51.25, "controller"),
                    (ids["SYS324 BBNI"], ids["SYS324 BRIS"], 23.07, "controller"),
                    (ids["SYS324 BBRI"], ids["SYS324 BRIS"], 15.1344, "controller"),
                    (ids["SYS324 KPIG"], ids["SYS324 BCAP"], w1, "controller"),
                    (ids["SYS324 BCAP"], ids["SYS324 BMTR"], w2, "controller"),
                    (ids["SYS324 BMTR"], ids["SYS324 KPIG"], w3, "controller"),
                    (ids["SYS324 Custodian Bank"], ids["SYS324 BRIS"], 15.0, "custodian"),
                ]
                for subj, obj, pct, kind in ksei_rows:
                    cur.execute(
                        "INSERT INTO entity_relations "
                        "(subject_id, object_id, relation_type, source, stake_pct, as_of, holder_kind) "
                        "VALUES (%s, %s, 'owns', 'ksei', %s, %s, %s)",
                        (subj, obj, pct, as_of, kind),
                    )
            conn.commit()

            summary = run_solver(
                conn,
                as_of=as_of,
                dry_run=False,
                seed_ids=[ids["SYS324 BRIS"], ids["SYS324 KPIG"]],
            )

            assert summary.spectral_radius < 1.0
            assert summary.residual < 1e-12

            with conn.cursor() as cur:
                cur.execute(
                    "SELECT direct_pct, effective_pct, hop_count, top_paths, is_cycle_member "
                    "FROM entity_effective_ownership "
                    "WHERE as_of = %s AND holder_entity_id = %s AND target_entity_id = %s",
                    (as_of, ids["SYS324 Danantara AM"], ids["SYS324 BRIS"]),
                )
                row = cur.fetchone()
                assert row is not None
                direct_pct, effective_pct, hop_count, top_paths, is_cycle = row
                expected = (0.52 * 0.5125 + 0.60 * 0.2307 + 0.5319 * 0.151344) * 100.0
                assert direct_pct == pytest.approx(0.0, abs=1e-9)
                assert effective_pct == pytest.approx(expected, rel=1e-6)
                assert hop_count == 2
                assert is_cycle is False
                assert len(top_paths) == 3

                cur.execute(
                    "SELECT holder_entity_id, target_entity_id, effective_pct, is_cycle_member "
                    "FROM entity_effective_ownership "
                    "WHERE as_of = %s AND holder_entity_id = ANY(%s) AND target_entity_id = ANY(%s)",
                    (as_of, [ids["SYS324 KPIG"], ids["SYS324 BCAP"], ids["SYS324 BMTR"]],
                     [ids["SYS324 KPIG"], ids["SYS324 BCAP"], ids["SYS324 BMTR"]]),
                )
                cycle_rows = cur.fetchall()
                assert len(cycle_rows) == 6
                assert all(is_c is True for _, _, _, is_c in cycle_rows)
                denom = 1.0 - (0.40 * 0.35 * 0.30)
                by_pair = {(h, t): eff for h, t, eff, _ in cycle_rows}
                assert by_pair[(ids["SYS324 KPIG"], ids["SYS324 BMTR"])] == pytest.approx(
                    (0.40 * 0.35) / denom * 100.0, abs=1e-6
                )

                cur.execute(
                    "SELECT COUNT(*) FROM entity_effective_ownership "
                    "WHERE as_of = %s AND holder_entity_id = %s",
                    (as_of, ids["SYS324 Custodian Bank"]),
                )
                assert cur.fetchone()[0] == 0

                cur.execute(
                    "SELECT COUNT(*) FROM entity_blast_ppr "
                    "WHERE as_of = %s AND seed_entity_id = %s AND ppr_ksei > 0",
                    (as_of, ids["SYS324 BRIS"]),
                )
                assert cur.fetchone()[0] > 0
        finally:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM entity_effective_ownership WHERE as_of = %s", (as_of,))
                cur.execute("DELETE FROM entity_blast_ppr WHERE as_of = %s", (as_of,))
                if created_ids:
                    cur.execute(
                        "DELETE FROM entity_relations WHERE subject_id = ANY(%s) OR object_id = ANY(%s)",
                        (created_ids, created_ids),
                    )
                    cur.execute("DELETE FROM entities WHERE entity_id = ANY(%s)", (created_ids,))
            conn.commit()
            conn.close()
