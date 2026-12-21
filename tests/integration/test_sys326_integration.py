"""Integration tests for SYS-326 (#687, ADR-042) against newsaggregator_test."""
import os
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")

# Import app_mod first (it runs load_dotenv(override=True)), then immediately force newsaggregator_test.
import newscrawler.web.app as app_mod  # noqa: E402
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402
from newscrawler.web import entity_pages  # noqa: E402
from newscrawler.web import group_radar  # noqa: E402
from newscrawler.web.site_stats import SiteStats  # noqa: E402

os.environ["POSTGRES_DB_NAME"] = "newsaggregator_test"
os.environ["POSTGRES_TEST_DB_NAME"] = "newsaggregator_test"
os.environ["POSTGRES_DB_PASS"] = "postgres"
os.environ["POSTGRES_DB_PORT"] = "5431"
os.environ["POSTGRES_DB_HOST"] = "localhost"
os.environ["POSTGRES_DB_USER"] = "postgres"


def _make_test_client() -> SQLAlchemyClient:
    os.environ["POSTGRES_DB_NAME"] = "newsaggregator_test"
    client = SQLAlchemyClient()
    with client.get_session() as session:
        dbname = session.execute(text("SELECT current_database()")).scalar()
        if dbname != "newsaggregator_test":
            raise RuntimeError(f"Refusing to run integration test against {dbname!r}")
    return client


class TestSys326Integration:
    def test_grup_and_entitas_real_postgres_precomputed_tables_and_jit_off(self, monkeypatch):
        db_client = _make_test_client()
        as_of = date(2026, 12, 18)
        created_entity_ids = []
        created_tickers = []

        # Record every SQL statement sent over the real engine
        executed_sql = []
        engine = db_client.Session.kw["bind"]

        def _before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
            executed_sql.append(statement)

        try:
            with db_client.get_session() as session:
                tickers = [
                    ("ZXCA", "PT SYS326 Bank Mandiri Tbk", "G"),
                    ("ZXCB", "PT SYS326 BNI Tbk", "G"),
                    ("ZXCC", "PT SYS326 BRIS Tbk", "G"),
                    ("ZXCD", "PT SYS326 SWID Tbk", "H"),
                ]
                for ticker, legal_name, sector in tickers:
                    session.execute(
                        text(
                            "INSERT INTO listed_companies (ticker, legal_name, sector) "
                            "VALUES (:t, :n, :s) ON CONFLICT (ticker) DO NOTHING"
                        ),
                        {"t": ticker, "n": legal_name, "s": sector},
                    )
                    created_tickers.append(ticker)

                entity_specs = [
                    ("SYS326 Danantara AM", "sys326 danantara am", "ORGANIZATION", None),
                    ("SYS326 Bank Mandiri", "sys326 bank mandiri", "ORGANIZATION", "ZXCA"),
                    ("SYS326 Bank Negara Indonesia", "sys326 bank negara indonesia", "ORGANIZATION", "ZXCB"),
                    ("SYS326 Bank Syariah Indonesia", "sys326 bank syariah indonesia", "ORGANIZATION", "ZXCC"),
                    ("SYS326 Saraswanti Indoland", "sys326 saraswanti indoland", "ORGANIZATION", "ZXCD"),
                    ("SYS326 KPK Regulator", "sys326 kpk regulator", "ORGANIZATION", None),
                ]
                ids = {}
                for name, norm, etype, ticker in entity_specs:
                    eid = session.execute(
                        text(
                            "INSERT INTO entities (name, normalized_name, entity_type, ticker, mention_count) "
                            "VALUES (:name, :norm, :etype, :ticker, 42) RETURNING entity_id"
                        ),
                        {"name": name, "norm": norm, "etype": etype, "ticker": ticker},
                    ).scalar()
                    ids[name] = int(eid)
                    created_entity_ids.append(int(eid))

                holder = ids["SYS326 Danantara AM"]
                bmri = ids["SYS326 Bank Mandiri"]
                bbni = ids["SYS326 Bank Negara Indonesia"]
                bris = ids["SYS326 Bank Syariah Indonesia"]
                swid = ids["SYS326 Saraswanti Indoland"]
                kpk = ids["SYS326 KPK Regulator"]

                session.execute(
                    text(
                        "INSERT INTO entity_effective_ownership "
                        "(as_of, holder_entity_id, target_entity_id, direct_pct, effective_pct, hop_count, top_paths, is_cycle_member) "
                        "VALUES "
                        "(:as_of, :h, :bmri, 52.0, 52.0, 1, '[]'::jsonb, false), "
                        "(:as_of, :h, :bbni, 60.0, 60.0, 1, '[]'::jsonb, false), "
                        "(:as_of, :h, :bris, 0.0, 48.54, 2, '[]'::jsonb, true)"
                    ),
                    {"as_of": as_of, "h": holder, "bmri": bmri, "bbni": bbni, "bris": bris},
                )

                session.execute(
                    text(
                        "INSERT INTO entity_blast_ppr "
                        "(as_of, seed_entity_id, neighbor_entity_id, ppr_ksei, ppr_comention_damped, rank_ksei, rank_comention) "
                        "VALUES "
                        "(:as_of, :bris, :bmri, 0.24, 0.0, 1, NULL), "
                        "(:as_of, :bris, :bbni, 0.0, 0.18, NULL, 1)"
                    ),
                    {"as_of": as_of, "bris": bris, "bmri": bmri, "bbni": bbni},
                )

                a_gap, b_gap = sorted((bris, swid))
                session.execute(
                    text(
                        "INSERT INTO entity_structural_gaps "
                        "(as_of, entity_a, entity_b, gap_kind, weight, evidence_count) "
                        "VALUES (:as_of, :a, :b, 'ksei_blind_spot', 0.55, 0)"
                    ),
                    {"as_of": as_of, "a": a_gap, "b": b_gap},
                )

                a_dr, b_dr = sorted((bris, kpk))
                session.execute(
                    text(
                        "INSERT INTO entity_drift_bridges "
                        "(as_of, entity_a, entity_b, pair_class, articles_14d, outlets_14d, sample_sitemap_ids) "
                        "VALUES (:as_of, :a, :b, 'idx_regulator', 5, 3, '{}'::bigint[])"
                    ),
                    {"as_of": as_of, "a": a_dr, "b": b_dr},
                )
                session.commit()

            radar_store = group_radar.GroupRadarStore(db_client)
            ent_store = entity_pages.EntityStore(db_client)
            stats = SiteStats(1000, 12, datetime(2026, 12, 18, 20, 0), (("KONTAN", "Kontan"),))
            monkeypatch.setattr(app_mod, "_get_group_radar_store", lambda: radar_store)
            monkeypatch.setattr(app_mod, "_get_entity_store", lambda: ent_store)
            monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
            monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: SimpleNamespace(latest_edition_date=lambda: None))
            monkeypatch.setattr(app_mod, "_processor", None)
            monkeypatch.setattr(app_mod, "_dense_repo", None)

            event.listen(engine, "before_cursor_execute", _before_cursor_execute)
            try:
                client = TestClient(app_mod.app, cookies={"ns2_lang": "id"})

                r_idx = client.get("/grup")
                assert r_idx.status_code == 200
                assert "SYS326 Danantara AM" in r_idx.text
                assert "48,54%" in r_idx.text
                assert "ZXCD" in r_idx.text
                assert "SYS326 KPK Regulator" in r_idx.text

                r_det = client.get(f"/grup/{holder}")
                assert r_det.status_code == 200
                assert "SYS326 Danantara AM" in r_det.text
                assert "48,54%" in r_det.text

                r_ent = client.get(f"/entitas/{bris}")
                assert r_ent.status_code == 200
                assert "SYS326 Danantara AM" in r_ent.text
                assert "48,54%" in r_ent.text
                assert "SYS326 Saraswanti Indoland" in r_ent.text
                assert "SYS326 KPK Regulator" in r_ent.text

                jit_calls = [s for s in executed_sql if "set local jit = off" in " ".join(s.lower().split())]
                assert len(jit_calls) >= 3, f"Expected SET LOCAL jit = off on /grup, /grup/{{key}}, /entitas/{{id}}; saw {jit_calls}"
                assert app_mod._processor is None
            finally:
                event.remove(engine, "before_cursor_execute", _before_cursor_execute)
        finally:
            with db_client.get_session() as session:
                if created_entity_ids:
                    session.execute(
                        text("DELETE FROM entities WHERE entity_id = ANY(:ids)"),
                        {"ids": created_entity_ids},
                    )
                if created_tickers:
                    session.execute(
                        text("DELETE FROM listed_companies WHERE ticker = ANY(:tickers)"),
                        {"tickers": created_tickers},
                    )
                session.commit()
            engine.dispose()
