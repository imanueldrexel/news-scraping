"""SYS-329 (#690, ADR-044) AC2 integration test: migrate_journalist_graph.sql and nightly builder on newsaggregator_test."""
import importlib.util
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")
from sqlalchemy import text  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_SQL = ROOT / "scripts" / "migrate_journalist_graph.sql"
BUILDER_SCRIPT = ROOT / "scripts" / "build_journalist_graph.py"
WIB = timezone(timedelta(hours=7))


def _load_builder():
    assert BUILDER_SCRIPT.exists(), f"Missing builder script: {BUILDER_SCRIPT}"
    spec = importlib.util.spec_from_file_location("build_journalist_graph_sys329", BUILDER_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def _isolate_sys329_test_db():
    """Start and end SYS-329 integration test with clean tables on newsaggregator_test.

    Earlier integration modules (e.g. test_sys327_integration.py) commit :00:00
    hour-rounded KONTAN rows into shared newsaggregator_test without rolling back,
    which would otherwise skew KONTAN timestamp_excluded and coverage checks.
    """
    def _clean():
        conn = psycopg2.connect(
            host=os.environ.get("POSTGRES_DB_HOST", "localhost"),
            port=int(os.environ.get("POSTGRES_DB_PORT", 5431)),
            user=os.environ.get("POSTGRES_DB_USER", "postgres"),
            password=os.environ.get("POSTGRES_DB_PASS", "postgres"),
            dbname=os.environ.get("POSTGRES_DB_NAME", "newsaggregator_test"),
        )
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database()")
                db_name = cur.fetchone()[0]
                if db_name != "newsaggregator_test":
                    raise RuntimeError(
                        f"refusing to clean {db_name!r} outside newsaggregator_test"
                    )
                cur.execute(
                    "TRUNCATE chunks, entity_mentions, entity_aliases, entities, "
                    "articles, api_usage_log, crawl_log, sitemaps "
                    "RESTART IDENTITY CASCADE"
                )
                for tbl in ("journalist_beat_stats", "journalist_profiles", "event_members", "events"):
                    cur.execute("SELECT to_regclass(%s)", (f"public.{tbl}",))
                    if cur.fetchone()[0] is not None:
                        cur.execute(f"DELETE FROM {tbl}")
            conn.commit()
        finally:
            conn.close()

    _clean()
    yield
    _clean()


def _insert_article(session, link: str, source: str, headline: str, body: str, posted_dt: datetime, published_at, writer):
    posted_at = int(posted_dt.strftime("%Y%m%d"))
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
    aid = session.execute(
        text(
            "INSERT INTO articles (sitemap_id, extracted_text, writer) "
            "VALUES (:sid, :body, CAST(:writer AS jsonb)) "
            "RETURNING articles_id"
        ),
        {"sid": sid, "body": body, "writer": json.dumps(writer)},
    ).scalar()
    return int(sid), int(aid)


def _insert_entity(session, name: str, entity_type: str) -> int:
    eid = session.execute(
        text(
            "INSERT INTO entities (name, normalized_name, entity_type, mention_count) "
            "VALUES (:name, :norm, :etype, 1) RETURNING entity_id"
        ),
        {"name": name, "norm": name.lower(), "etype": entity_type},
    ).scalar()
    return int(eid)


def _insert_mention(session, entity_id: int, sitemap_id: int, article_id: int, event_type: str, posted_date: date, source: str):
    session.execute(
        text(
            "INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, event_type, posted_at, source) "
            "VALUES (:eid, :sid, :aid, :etype, :pdate, :source)"
        ),
        {
            "eid": entity_id,
            "sid": sitemap_id,
            "aid": article_id,
            "etype": event_type,
            "pdate": posted_date,
            "source": source,
        },
    )


def _insert_event(session, sids):
    eid = session.execute(
        text(
            "INSERT INTO events (status, n_articles, n_canonical, n_outlets) "
            "VALUES ('active', :n, :n, :n) RETURNING event_id"
        ),
        {"n": len(sids)},
    ).scalar()
    for sid in sids:
        session.execute(
            text(
                "INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key) "
                "VALUES (:eid, :sid, :sid, 'sys329_test')"
            ),
            {"eid": eid, "sid": sid},
        )
    return int(eid)


def test_ac2_migration_idempotent_and_nightly_builder_persists_profiles_beats_clean_entities_speed_and_coverage():
    """AC2: migration is idempotent; nightly builder stores beat counts, SYS-320-clean entities, timestamp-eligible first-mover rate, and outlet coverage including 0% portals."""
    assert MIGRATION_SQL.exists(), f"{MIGRATION_SQL} does not exist"
    builder = _load_builder()
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    client = SQLAlchemyClient()
    sql_text = MIGRATION_SQL.read_text(encoding="utf-8")

    # Idempotency: executing migration twice succeeds without error
    with client.get_session() as session:
        session.execute(text(sql_text))
        session.execute(text(sql_text))

    as_of = date(2026, 12, 19)
    t0 = datetime(2026, 12, 19, 10, 5, 12, tzinfo=WIB)

    with client.get_session() as session:
        # Clean & dirty entities for SYS-320 filtering
        ent_bca = _insert_entity(session, "PT Bank Central Asia Tbk", "ORGANIZATION")
        ent_ceo = _insert_entity(session, "Jahja Setiaatmadja", "PERSON")
        ent_loc = _insert_entity(session, "Jakarta", "LOCATION")
        ent_wire = _insert_entity(session, "Reuters", "ORGANIZATION")
        ent_init = _insert_entity(session, "AB", "PERSON")

        # KONTAN (timestamp-eligible: 3/3 non-null, non-:00:00 published_at; byline coverage: 2/3 = 66.67%)
        sid_k1, aid_k1 = _insert_article(
            session,
            "https://sys329.test/kontan/1",
            "KONTAN",
            "BCA Akuisisi Bank Digital",
            "Kontan melaporkan rencana akuisisi bank digital oleh PT Bank Central Asia Tbk.",
            t0,
            t0,
            ["Penulis: Budi Santoso \n\n Editor: Tim Kontan"],
        )
        sid_k2, aid_k2 = _insert_article(
            session,
            "https://sys329.test/kontan/2",
            "KONTAN",
            "Kilas Korporasi",
            "Rangkuman aksi korporasi emiten bursa hari ini.",
            t0 + timedelta(minutes=25),
            t0 + timedelta(minutes=25),
            ["Tim Redaksi"],
        )
        sid_k3, aid_k3 = _insert_article(
            session,
            "https://sys329.test/kontan/3",
            "KONTAN",
            "Berita Tanpa Penulis",
            "Artikel singkat tanpa nama penulis.",
            t0 + timedelta(minutes=35),
            t0 + timedelta(minutes=35),
            [],
        )

        for ent_id in (ent_bca, ent_ceo, ent_loc, ent_wire, ent_init):
            _insert_mention(session, ent_id, sid_k1, aid_k1, "corporate_action", as_of, "KONTAN")
        _insert_mention(session, ent_bca, sid_k2, aid_k2, "corporate_action", as_of, "KONTAN")
        _insert_mention(session, ent_bca, sid_k3, aid_k3, "corporate_action", as_of, "KONTAN")

        # DETIK (timestamp-eligible: 2/2 non-null, non-:00:00 published_at; byline coverage: 2/2 = 100%)
        sid_d1, aid_d1 = _insert_article(
            session,
            "https://sys329.test/detik/1",
            "DETIK",
            "BCA Akuisisi Bank Digital (Follow-up)",
            "Detik menindaklanjuti berita akuisisi BCA.",
            t0 + timedelta(minutes=15),
            t0 + timedelta(minutes=15),
            ["Reporter: Andi Wijaya | Editor: Sari"],
        )
        sid_d2, aid_d2 = _insert_article(
            session,
            "https://sys329.test/detik/2",
            "DETIK",
            "Laba BCA Naik 12 Persen",
            "Detik melaporkan kenaikan laba bersih BCA kuartal ini.",
            t0 + timedelta(minutes=40),
            t0 + timedelta(minutes=40),
            ["Andi Wijaya"],
        )
        _insert_mention(session, ent_bca, sid_d1, aid_d1, "corporate_action", as_of, "DETIK")
        _insert_mention(session, ent_bca, sid_d2, aid_d2, "earnings_report", as_of, "DETIK")

        # INVESTORID (timestamp-excluded: published_at is NULL -> 0% < 50%; byline coverage: 1/1 = 100%)
        sid_i1, aid_i1 = _insert_article(
            session,
            "https://sys329.test/investorid/1",
            "INVESTORID",
            "BCA Akuisisi Bank Digital (InvestorID)",
            "InvestorID mengulas rencana akuisisi BCA.",
            t0,
            None,
            ["Indah Handayani"],
        )
        _insert_mention(session, ent_bca, sid_i1, aid_i1, "corporate_action", as_of, "INVESTORID")

        # ANTARANEWS (zero-byline portal: writer = [] -> 0% coverage; timestamp-eligible)
        sid_a1, aid_a1 = _insert_article(
            session,
            "https://sys329.test/antara/1",
            "ANTARANEWS",
            "Laba BCA Naik 12 Persen (Antara)",
            "Antara melaporkan kinerja laba bersih BCA.",
            t0 + timedelta(minutes=30),
            t0 + timedelta(minutes=30),
            [],
        )
        _insert_mention(session, ent_bca, sid_a1, aid_a1, "earnings_report", as_of, "ANTARANEWS")

        # Event 1: KONTAN (t0) beats DETIK (t0+15m); INVESTORID has NULL published_at (excluded)
        _insert_event(session, [sid_k1, sid_d1, sid_i1])
        # Event 2: ANTARANEWS (t0+30m) beats DETIK (t0+40m)
        _insert_event(session, [sid_a1, sid_d2])
        session.commit()

    # Run nightly builder
    raw_conn = psycopg2.connect(
        host="localhost",
        port=5431,
        user="postgres",
        password="postgres",
        dbname="newsaggregator_test",
    )
    try:
        summary = builder.build_journalist_graph(raw_conn, as_of=as_of, window_days=90, dry_run=False)
        assert summary["profiles_written"] >= 4
        assert summary["beat_stats_written"] >= 4
    finally:
        raw_conn.close()

    with client.get_session() as session:
        profiles = {
            (r[0], r[1]): {"id": r[2], "is_desk_or_wire": r[3], "articles_90d": r[4], "raw_variants": r[5]}
            for r in session.execute(
                text(
                    "SELECT source, canonical_name, journalist_id, is_desk_or_wire, articles_90d, raw_variants "
                    "FROM journalist_profiles"
                )
            ).fetchall()
        }

        assert ("KONTAN", "Budi Santoso") in profiles
        assert profiles[("KONTAN", "Budi Santoso")]["is_desk_or_wire"] is False
        assert profiles[("KONTAN", "Budi Santoso")]["articles_90d"] == 1

        assert ("DETIK", "Andi Wijaya") in profiles
        assert profiles[("DETIK", "Andi Wijaya")]["is_desk_or_wire"] is False
        assert profiles[("DETIK", "Andi Wijaya")]["articles_90d"] == 2

        assert ("INVESTORID", "Indah Handayani") in profiles
        assert profiles[("INVESTORID", "Indah Handayani")]["is_desk_or_wire"] is False

        # Desk token must be marked is_desk_or_wire=True; editor-only names must NOT exist
        assert ("KONTAN", "Tim Redaksi") in profiles
        assert profiles[("KONTAN", "Tim Redaksi")]["is_desk_or_wire"] is True
        assert ("KONTAN", "Tim Kontan") not in profiles
        assert ("DETIK", "Sari") not in profiles

        beat_rows = {
            (r[0], r[1], r[2]): {
                "articles_90d": r[3],
                "first_mover_wins": r[4],
                "first_mover_eligible": r[5],
                "first_mover_rate": r[6],
                "top_entity_ids": list(r[7] or []),
                "outlet_byline_coverage_pct": r[8],
                "is_desk_or_wire": r[9],
            }
            for r in session.execute(
                text(
                    "SELECT p.source, p.canonical_name, s.beat, s.articles_90d, "
                    "       s.first_mover_wins, s.first_mover_eligible, s.first_mover_rate, "
                    "       s.top_entity_ids, s.outlet_byline_coverage_pct, p.is_desk_or_wire "
                    "FROM journalist_beat_stats s "
                    "JOIN journalist_profiles p ON p.journalist_id = s.journalist_id "
                    "WHERE s.as_of = :as_of"
                ),
                {"as_of": as_of},
            ).fetchall()
        }

        # Every beat_stats row carries exact non-null outlet_byline_coverage_pct in [0.0, 100.0]
        assert len(beat_rows) >= 4
        for row in beat_rows.values():
            assert row["outlet_byline_coverage_pct"] is not None
            assert 0.0 <= row["outlet_byline_coverage_pct"] <= 100.0

        # Budi Santoso (KONTAN, corporate_action): won Event 1, clean entities only, 66.67% coverage
        budi = beat_rows[("KONTAN", "Budi Santoso", "corporate_action")]
        assert budi["articles_90d"] == 1
        assert budi["first_mover_wins"] == 1
        assert budi["first_mover_eligible"] == 1
        assert budi["first_mover_rate"] == pytest.approx(1.0)
        assert budi["outlet_byline_coverage_pct"] == pytest.approx(200.0 / 3.0, abs=0.1)
        assert set(budi["top_entity_ids"]) == {ent_bca, ent_ceo}
        assert ent_loc not in budi["top_entity_ids"]
        assert ent_wire not in budi["top_entity_ids"]
        assert ent_init not in budi["top_entity_ids"]

        # Andi Wijaya (DETIK): lost Event 1 (corporate_action) and Event 2 (earnings_report)
        andi_ca = beat_rows[("DETIK", "Andi Wijaya", "corporate_action")]
        assert andi_ca["first_mover_wins"] == 0
        assert andi_ca["first_mover_eligible"] == 1
        assert andi_ca["first_mover_rate"] == pytest.approx(0.0)
        assert andi_ca["outlet_byline_coverage_pct"] == pytest.approx(100.0)

        andi_er = beat_rows[("DETIK", "Andi Wijaya", "earnings_report")]
        assert andi_er["first_mover_wins"] == 0
        assert andi_er["first_mover_eligible"] == 1
        assert andi_er["first_mover_rate"] == pytest.approx(0.0)

        # INVESTORID (timestamp-excluded): first_mover_rate MUST be NULL and eligible == 0
        indah = beat_rows[("INVESTORID", "Indah Handayani", "corporate_action")]
        assert indah["first_mover_eligible"] == 0
        assert indah["first_mover_wins"] == 0
        assert indah["first_mover_rate"] is None

        # ANTARANEWS (zero-byline portal): explicit 0.0% disclosure row stored, marked is_desk_or_wire=True
        antara_rows = [v for (src, _name, _beat), v in beat_rows.items() if src == "ANTARANEWS"]
        assert len(antara_rows) >= 1
        assert all(r["outlet_byline_coverage_pct"] == pytest.approx(0.0) for r in antara_rows)
        assert all(r["is_desk_or_wire"] is True for r in antara_rows)
