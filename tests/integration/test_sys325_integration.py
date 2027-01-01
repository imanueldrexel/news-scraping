"""Integration test for SYS-325 AC1 on newsaggregator_test."""
import os
from datetime import date, timedelta

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

from newscrawler.core.structural_drift import run_structural_drift  # noqa: E402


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


class TestSys325IntegrationAC1:
    def test_structural_gaps_and_drift_persisted_in_postgres(self):
        as_of = date(2026, 12, 18)
        ksei_as_of = date(2026, 10, 30)
        conn = _connect_test_db()
        created_entity_ids = []
        created_sitemap_ids = []
        created_article_ids = []
        try:
            with conn.cursor() as cur:
                fixtures = [
                    ("SYS325 Saraswanti Utama", "sys325 saraswanti utama", "ORGANIZATION", None, None),
                    ("SYS325 SWID Tbk", "sys325 swid tbk", "ORGANIZATION", "S325A", "emiten"),
                    ("SYS325 SAMF Tbk", "sys325 samf tbk", "ORGANIZATION", "S325B", "emiten"),
                    ("SYS325 Holding Indirect", "sys325 holding indirect", "ORGANIZATION", None, None),
                    ("SYS325 Midco", "sys325 midco", "ORGANIZATION", None, None),
                    ("SYS325 Indirect Target Tbk", "sys325 indirect target tbk", "ORGANIZATION", "S325C", "emiten"),
                    ("SYS325 LUCY Tbk", "sys325 lucy tbk", "ORGANIZATION", "S325D", "emiten"),
                    ("SYS325 POLL Tbk", "sys325 poll tbk", "ORGANIZATION", "S325E", "emiten"),
                    ("SYS325 Jakarta", "sys325 jakarta", "LOCATION", None, "city"),
                ]
                ids = {}
                for name, norm, etype, ticker, subtype in fixtures:
                    cur.execute(
                        "INSERT INTO entities (name, normalized_name, entity_type, ticker, subtype) "
                        "VALUES (%s, %s, %s, %s, %s) RETURNING entity_id",
                        (name, norm, etype, ticker, subtype),
                    )
                    eid = cur.fetchone()[0]
                    ids[name] = eid
                    created_entity_ids.append(eid)

                # KSEI edges:
                # 1) Siblings SWID & SAMF under Saraswanti Utama (>= 20% direct)
                # 2) Indirect W_eff >= 5%: Holding Indirect -> Midco (40%) -> Indirect Target (25%) => W_eff = 10%
                ksei_rows = [
                    (ids["SYS325 Saraswanti Utama"], ids["SYS325 SWID Tbk"], 55.0, "controller"),
                    (ids["SYS325 Saraswanti Utama"], ids["SYS325 SAMF Tbk"], 60.0, "controller"),
                    (ids["SYS325 Holding Indirect"], ids["SYS325 Midco"], 40.0, "controller"),
                    (ids["SYS325 Midco"], ids["SYS325 Indirect Target Tbk"], 25.0, "controller"),
                ]
                for subj, obj, pct, kind in ksei_rows:
                    cur.execute(
                        "INSERT INTO entity_relations "
                        "(subject_id, object_id, relation_type, source, stake_pct, as_of, holder_kind) "
                        "VALUES (%s, %s, 'owns', 'ksei', %s, %s, %s)",
                        (subj, obj, pct, ksei_as_of, kind),
                    )

                # 90d co-mentions:
                # LUCY <-> POLL absent from KSEI, meets floors -> emergent_clique
                # LUCY <-> Jakarta (LOCATION) -> must be filtered out
                a_lp, b_lp = sorted((ids["SYS325 LUCY Tbk"], ids["SYS325 POLL Tbk"]))
                a_lj, b_lj = sorted((ids["SYS325 LUCY Tbk"], ids["SYS325 Jakarta"]))
                cur.execute(
                    "INSERT INTO entity_comentions (entity_a, entity_b, n_articles, n_outlets, npmi) "
                    "VALUES (%s, %s, 4, 2, 0.38), (%s, %s, 6, 3, 0.55) "
                    "ON CONFLICT (entity_a, entity_b) DO UPDATE "
                    "SET n_articles = EXCLUDED.n_articles, n_outlets = EXCLUDED.n_outlets, npmi = EXCLUDED.npmi",
                    (a_lp, b_lp, a_lj, b_lj),
                )

                # Recent 14d mentions for LUCY <-> POLL (3 articles, 2 outlets) + Jakarta noise
                mention_specs = [
                    (as_of - timedelta(days=1), "KONTAN", "https://example.test/sys325/1"),
                    (as_of - timedelta(days=3), "CNBC", "https://example.test/sys325/2"),
                    (as_of - timedelta(days=6), "KONTAN", "https://example.test/sys325/3"),
                ]
                for idx, (mdate, outlet, link) in enumerate(mention_specs, start=1):
                    cur.execute(
                        "INSERT INTO sitemaps (headline, link, sources, posted_at, crawl_status) "
                        "VALUES (%s, %s, %s, %s, 'saved') RETURNING sitemap_id",
                        (f"SYS325 test headline {idx}", link, outlet, int(mdate.strftime("%Y%m%d"))),
                    )
                    sid = cur.fetchone()[0]
                    created_sitemap_ids.append(sid)

                    cur.execute(
                        "INSERT INTO articles (sitemap_id, extracted_text) "
                        "VALUES (%s, %s) RETURNING articles_id",
                        (sid, f"SYS325 body {idx}"),
                    )
                    aid = cur.fetchone()[0]
                    created_article_ids.append(aid)

                    for ename in ("SYS325 LUCY Tbk", "SYS325 POLL Tbk", "SYS325 Jakarta"):
                        cur.execute(
                            "INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source) "
                            "VALUES (%s, %s, %s, %s, %s)",
                            (ids[ename], sid, aid, mdate, outlet),
                        )
            conn.commit()

            summary = run_structural_drift(conn, as_of=as_of, dry_run=False)
            assert summary.dry_run is False
            assert summary.n_blind_spots >= 2
            assert summary.n_emergent_cliques >= 1
            assert summary.n_drift_bridges >= 1
            assert summary.n_location_bridges == 0

            with conn.cursor() as cur:
                # KSEI sibling blind spot: SWID <-> SAMF
                s_a, s_b = sorted((ids["SYS325 SWID Tbk"], ids["SYS325 SAMF Tbk"]))
                cur.execute(
                    "SELECT weight, evidence_count FROM entity_structural_gaps "
                    "WHERE as_of = %s AND entity_a = %s AND entity_b = %s AND gap_kind = 'ksei_blind_spot'",
                    (as_of, s_a, s_b),
                )
                row = cur.fetchone()
                assert row is not None
                assert row[0] == pytest.approx(0.55, rel=1e-6)
                assert row[1] == 0

                # Indirect W_eff >= 5% blind spot: Holding Indirect <-> Indirect Target (10%)
                i_a, i_b = sorted((ids["SYS325 Holding Indirect"], ids["SYS325 Indirect Target Tbk"]))
                cur.execute(
                    "SELECT weight, evidence_count FROM entity_structural_gaps "
                    "WHERE as_of = %s AND entity_a = %s AND entity_b = %s AND gap_kind = 'ksei_blind_spot'",
                    (as_of, i_a, i_b),
                )
                ind_row = cur.fetchone()
                assert ind_row is not None
                assert ind_row[0] == pytest.approx(0.10, rel=1e-5)
                assert ind_row[1] == 0

                # Emergent clique: LUCY <-> POLL
                cur.execute(
                    "SELECT weight, evidence_count FROM entity_structural_gaps "
                    "WHERE as_of = %s AND entity_a = %s AND entity_b = %s AND gap_kind = 'emergent_clique'",
                    (as_of, a_lp, b_lp),
                )
                ec_row = cur.fetchone()
                assert ec_row is not None
                assert ec_row[0] == pytest.approx(0.38, rel=1e-6)
                assert ec_row[1] == 4

                # LOCATION noise excluded from emergent_clique
                cur.execute(
                    "SELECT COUNT(*) FROM entity_structural_gaps "
                    "WHERE as_of = %s AND (entity_a = %s OR entity_b = %s)",
                    (as_of, ids["SYS325 Jakarta"], ids["SYS325 Jakarta"]),
                )
                assert cur.fetchone()[0] == 0

                # Drift bridge persisted for LUCY <-> POLL as idx_idx
                cur.execute(
                    "SELECT pair_class, articles_14d, outlets_14d, sample_sitemap_ids "
                    "FROM entity_drift_bridges "
                    "WHERE as_of = %s AND entity_a = %s AND entity_b = %s",
                    (as_of, a_lp, b_lp),
                )
                br_row = cur.fetchone()
                assert br_row is not None
                assert br_row[0] == "idx_idx"
                assert br_row[1] == 3
                assert br_row[2] == 2
                assert sorted(br_row[3]) == sorted(created_sitemap_ids)

            # Verify read-only --dry-run session succeeds cleanly
            ro_conn = _connect_test_db()
            try:
                ro_conn.rollback()
                ro_conn.set_session(readonly=True, autocommit=True)
                ro_summary = run_structural_drift(ro_conn, as_of=as_of, dry_run=True)
                assert ro_summary.dry_run is True
                assert ro_summary.n_location_bridges == 0
            finally:
                ro_conn.close()
        finally:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM entity_structural_gaps WHERE as_of = %s", (as_of,))
                cur.execute("DELETE FROM entity_drift_bridges WHERE as_of = %s", (as_of,))
                if created_entity_ids:
                    cur.execute(
                        "DELETE FROM entity_comentions WHERE entity_a = ANY(%s) OR entity_b = ANY(%s)",
                        (created_entity_ids, created_entity_ids),
                    )
                    cur.execute(
                        "DELETE FROM entity_mentions WHERE entity_id = ANY(%s)",
                        (created_entity_ids,),
                    )
                    cur.execute(
                        "DELETE FROM entity_relations WHERE subject_id = ANY(%s) OR object_id = ANY(%s)",
                        (created_entity_ids, created_entity_ids),
                    )
                if created_article_ids:
                    cur.execute("DELETE FROM articles WHERE articles_id = ANY(%s)", (created_article_ids,))
                if created_sitemap_ids:
                    cur.execute("DELETE FROM sitemaps WHERE sitemap_id = ANY(%s)", (created_sitemap_ids,))
                if created_entity_ids:
                    cur.execute("DELETE FROM entities WHERE entity_id = ANY(%s)", (created_entity_ids,))
            conn.commit()
            conn.close()
