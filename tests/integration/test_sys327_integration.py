"""SYS-327 (#688) AC2 integration test: migrate_events_origin_kind.sql, CHECK constraint, and MinHash PR-blast persistence on newsaggregator_test."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_SQL = ROOT / "scripts" / "migrate_events_origin_kind.sql"
WIB = timezone(timedelta(hours=7))


def _insert_article(session, link: str, source: str, headline: str, body: str, published_at: datetime) -> int:
    posted_at = int(published_at.strftime("%Y%m%d"))
    sid = session.execute(
        text(
            "INSERT INTO sitemaps (link, headline, posted_at, sources, published_at) "
            "VALUES (:link, :headline, :posted_at, :source, :published_at) "
            "RETURNING sitemap_id"
        ),
        {
            "link": link,
            "headline": headline,
            "posted_at": posted_at,
            "source": source,
            "published_at": published_at,
        },
    ).scalar()
    session.execute(
        text(
            "INSERT INTO articles (sitemap_id, extracted_text, news_source, title) "
            "VALUES (:sid, :body, :source, :headline)"
        ),
        {"sid": sid, "body": body, "source": source, "headline": headline},
    )
    return int(sid)


def _insert_event(session, members):
    eid = session.execute(
        text(
            "INSERT INTO events (status, n_articles, n_canonical, n_outlets) "
            "VALUES ('active', :na, :nc, :no) RETURNING event_id"
        ),
        {"na": len(members), "nc": len(members), "no": len({m[1] for m in members})},
    ).scalar()
    for sid, _src in members:
        session.execute(
            text(
                "INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key) "
                "VALUES (:eid, :sid, :sid, 'sys327_test')"
            ),
            {"eid": eid, "sid": sid},
        )
    return int(eid)


def test_ac2_migration_idempotent_check_constraint_and_classifier_persistence():
    """AC2: migration adds events.origin_kind with CHECK constraint; classifier persists pr_blast vs wire vs scoop vs organic."""
    assert MIGRATION_SQL.exists(), f"{MIGRATION_SQL} does not exist"
    from newscrawler.core.media_reach import ORIGIN_KINDS, persist_event_origin_kinds
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    client = SQLAlchemyClient()
    sql_text = MIGRATION_SQL.read_text(encoding="utf-8")

    # Idempotency: executing migration twice succeeds without error
    with client.get_session() as session:
        session.execute(text(sql_text))
        session.execute(text(sql_text))

    t0 = datetime(2026, 12, 19, 10, 0, tzinfo=WIB)
    pr_body = (
        "Jakarta - PT Cahaya Infrastruktur Nusantara Tbk mengumumkan penandatanganan kerja sama strategis "
        "pembangunan jaringan serat optik nasional sepanjang dua ribu kilometer bersama konsorsium perbankan "
        "nasional. Manajemen menegaskan proyek infrastruktur digital ini akan mempercepat konektivitas kawasan "
        "industri serta meningkatkan efisiensi operasional pelaku usaha menengah di berbagai provinsi Indonesia."
    )

    with client.get_session() as session:
        # Event 1: PR blast (>=3 portals, >=2 media groups, within 15 min, Jaccard >= 0.55)
        pr_sids = [
            (_insert_article(session, "https://sys327.test/pr/1", "KONTAN", "Cahaya Infrastruktur Teken Proyek", pr_body, t0), "KONTAN"),
            (_insert_article(session, "https://sys327.test/pr/2", "CNBC", "Cahaya Infrastruktur Teken Proyek", pr_body, t0 + timedelta(minutes=4)), "CNBC"),
            (_insert_article(session, "https://sys327.test/pr/3", "LIPUTAN6", "Cahaya Infrastruktur Teken Proyek", pr_body, t0 + timedelta(minutes=9)), "LIPUTAN6"),
        ]
        ev_pr = _insert_event(session, pr_sids)

        # Event 2: ANTARANEWS wire cascade (same text within 15 min, but led by ANTARANEWS -> must be 'wire')
        wire_sids = [
            (_insert_article(session, "https://sys327.test/wire/1", "ANTARANEWS", "Cahaya Infrastruktur Teken Proyek", pr_body, t0), "ANTARANEWS"),
            (_insert_article(session, "https://sys327.test/wire/2", "METROTVNEWS", "Cahaya Infrastruktur Teken Proyek", pr_body, t0 + timedelta(minutes=3)), "METROTVNEWS"),
            (_insert_article(session, "https://sys327.test/wire/3", "MERDEKA", "Cahaya Infrastruktur Teken Proyek", pr_body, t0 + timedelta(minutes=6)), "MERDEKA"),
        ]
        ev_wire = _insert_event(session, wire_sids)

        # Event 3: Scoop (originating portal leads other groups by >= 30 min)
        scoop_sids = [
            (_insert_article(session, "https://sys327.test/scoop/1", "KONTAN", "Eksklusif Akuisisi Pelabuhan", "Laporan eksklusif Kontan mengungkap rencana akuisisi pelabuhan logistik di Jawa Timur oleh konsorsium swasta.", t0), "KONTAN"),
            (_insert_article(session, "https://sys327.test/scoop/2", "DETIK", "Konfirmasi Akuisisi Pelabuhan", "Manajemen pelabuhan membenarkan pembicaraan tahap awal dengan investor strategis usai kabar beredar.", t0 + timedelta(minutes=45)), "DETIK"),
        ]
        ev_scoop = _insert_event(session, scoop_sids)

        # Event 4: Organic (distinct reporting within 15 min)
        org_sids = [
            (_insert_article(session, "https://sys327.test/org/1", "KONTAN", "BPS Rilis Inflasi Desember", "Badan Pusat Statistik mencatat inflasi tahunan Desember berada pada kisaran target bank sentral.", t0), "KONTAN"),
            (_insert_article(session, "https://sys327.test/org/2", "DETIK", "Harga Pangan Dorong Inflasi", "Kenaikan harga beras dan cabai merah di pasar tradisional menjadi penyumbang utama tekanan harga bulan ini.", t0 + timedelta(minutes=5)), "DETIK"),
            (_insert_article(session, "https://sys327.test/org/3", "LIPUTAN6", "Ekonom Proyeksikan Suku Bunga", "Para ekonom menilai angka inflasi yang terkendali memberi ruang bagi kebijakan moneter akomodatif tahun depan.", t0 + timedelta(minutes=10)), "LIPUTAN6"),
        ]
        ev_org = _insert_event(session, org_sids)

        persisted = persist_event_origin_kinds(session, event_ids=[ev_pr, ev_wire, ev_scoop, ev_org])
        assert persisted[ev_pr] == "pr_blast"
        assert persisted[ev_wire] == "wire"
        assert persisted[ev_scoop] == "scoop"
        assert persisted[ev_org] == "organic"

        rows = dict(
            session.execute(
                text("SELECT event_id, origin_kind FROM events WHERE event_id = ANY(:ids)"),
                {"ids": [ev_pr, ev_wire, ev_scoop, ev_org]},
            ).fetchall()
        )
        assert rows == {
            ev_pr: "pr_blast",
            ev_wire: "wire",
            ev_scoop: "scoop",
            ev_org: "organic",
        }
        assert set(rows.values()) <= set(ORIGIN_KINDS)

    # CHECK constraint must reject invalid origin_kind values
    with pytest.raises(IntegrityError):
        with client.get_session() as session:
            session.execute(
                text("UPDATE events SET origin_kind = 'invalid_kind' WHERE event_id = :eid"),
                {"eid": ev_pr},
            )
