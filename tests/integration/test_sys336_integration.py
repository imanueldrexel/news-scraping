"""SYS-336 (#700, ADR-049) frozen integration acceptance tests (AC2): 50 deterministic crisis fixtures."""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta, timezone

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")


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
        assert cur.fetchone()[0] == "newsaggregator_test"
    return conn


def _qhash(tag: str) -> str:
    return hashlib.sha256(tag.encode("utf-8")).hexdigest()[:24]


class TestAC2EventVoiceBalanceIntegration:
    """AC2: 50 deterministic Indonesian crisis fixtures on newsaggregator_test, idempotent double-run, $0 LLM, 0 Corsec false alerts."""

    def test_50_crisis_fixtures_idempotent_zero_llm_and_zero_corsec_false_alerts(self, monkeypatch):
        from scripts.detect_silence_gaps import run_detect_silence_gaps

        def _forbid_network(*args, **kwargs):
            raise AssertionError("detect_silence_gaps must make 0 LLM/network calls")

        monkeypatch.setattr("urllib.request.urlopen", _forbid_network)

        as_of = datetime(2026, 12, 20, 14, 0, tzinfo=timezone.utc)
        base_t = as_of - timedelta(hours=5)  # 5.0 h before as_of (>= 4h threshold)
        short_t = as_of - timedelta(hours=2.5)  # 2.5 h before as_of (< 4h threshold)

        conn = _connect_test_db()
        try:
            with conn.cursor() as cur:
                # Seed regulator orgs & regulator spokespeople
                cur.execute(
                    """
                    INSERT INTO entities (name, normalized_name, entity_type)
                    VALUES
                        ('Otoritas Jasa Keuangan', 'otoritas jasa keuangan', 'ORGANIZATION'),
                        ('Bursa Efek Indonesia', 'bursa efek indonesia', 'ORGANIZATION'),
                        ('Komisi Pemberantasan Korupsi', 'komisi pemberantasan korupsi', 'ORGANIZATION'),
                        ('Inarno Djajadi', 'inarno djajadi', 'PERSON'),
                        ('Iman Rachman', 'iman rachman', 'PERSON'),
                        ('Tessa Mahardhika', 'tessa mahardhika', 'PERSON')
                    RETURNING entity_id, name
                    """
                )
                reg_ids = {name: eid for eid, name in cur.fetchall()}

                # Seed affiliations for the 3 regulator spokespeople
                cur.execute(
                    """
                    INSERT INTO person_org_affiliations (
                        person_entity_id, org_entity_id, role_label, is_former,
                        is_corsec_or_spokesperson, evidence_count, confidence, first_seen, last_seen
                    )
                    VALUES
                        (%s, %s, 'Kepala Eksekutif Pengawas Pasar Modal OJK', false, true, 5, 0.95, '2026-12-19', '2026-12-20'),
                        (%s, %s, 'Direktur Utama BEI', false, true, 5, 0.95, '2026-12-19', '2026-12-20'),
                        (%s, %s, 'Juru Bicara KPK', false, true, 5, 0.95, '2026-12-19', '2026-12-20')
                    """,
                    (
                        reg_ids["Inarno Djajadi"], reg_ids["Otoritas Jasa Keuangan"],
                        reg_ids["Iman Rachman"], reg_ids["Bursa Efek Indonesia"],
                        reg_ids["Tessa Mahardhika"], reg_ids["Komisi Pemberantasan Korupsi"],
                    ),
                )

                # Define 50 deterministic crisis scenarios across 8 categories:
                # 10 true_silence_gap + 10 corsec_suppressed + 5 written_stmt_suppressed +
                # 5 former_officer_not_suppressing + 5 same_conglomerate + 5 under_4h +
                # 5 browse_only + 5 non_response_corsec_mention = 50 fixtures
                scenarios = (
                    [("true_silence_gap", True)] * 10
                    + [("corsec_suppressed", False)] * 10
                    + [("written_stmt_suppressed", False)] * 5
                    + [("former_officer_not_suppressing", True)] * 5
                    + [("same_conglomerate", False)] * 5
                    + [("under_4h", False)] * 5
                    + [("browse_only", False)] * 5
                    + [("non_response_corsec_mention", True)] * 5
                )
                assert len(scenarios) == 50

                watched_issuer_ids = []
                expected_by_key = {}
                corsec_keys = set()

                for idx, (kind, expect_trigger) in enumerate(scenarios, start=1):
                    ticker = f"S{idx:03d}"
                    issuer_name = f"PT Krisis Nusantara {idx:02d} Tbk"
                    corsec_name = f"Rina Corsec {idx:02d}"
                    former_name = f"Bambang Eks {idx:02d}"

                    cur.execute(
                        """
                        INSERT INTO entities (name, normalized_name, entity_type, ticker)
                        VALUES
                            (%s, %s, 'ORGANIZATION', %s),
                            (%s, %s, 'PERSON', NULL),
                            (%s, %s, 'PERSON', NULL)
                        RETURNING entity_id, name
                        """,
                        (
                            issuer_name, issuer_name.lower(), ticker,
                            corsec_name, corsec_name.lower(),
                            former_name, former_name.lower(),
                        ),
                    )
                    local_ids = {name: eid for eid, name in cur.fetchall()}
                    issuer_id = local_ids[issuer_name]
                    corsec_id = local_ids[corsec_name]
                    former_id = local_ids[former_name]
                    watched_issuer_ids.append(issuer_id)

                    # Register active Corsec and former Dirut affiliations
                    cur.execute(
                        """
                        INSERT INTO person_org_affiliations (
                            person_entity_id, org_entity_id, role_label, is_former,
                            is_corsec_or_spokesperson, evidence_count, confidence, first_seen, last_seen
                        )
                        VALUES
                            (%s, %s, %s, false, true, 4, 0.94, '2026-12-19', '2026-12-20'),
                            (%s, %s, %s, true, false, 3, 0.91, '2026-12-19', '2026-12-20')
                        """,
                        (
                            corsec_id, issuer_id, f"Sekretaris Perusahaan {issuer_name}",
                            former_id, issuer_id, f"mantan Direktur Utama {issuer_name}",
                        ),
                    )

                    # Create event
                    is_browse = kind == "browse_only"
                    ev_label = (
                        f"Laporan Keuangan Kuartal III {issuer_name}"
                        if is_browse
                        else f"BEI Suspensi Saham {ticker} Usai Pemeriksaan OJK"
                    )
                    cur.execute(
                        """
                        INSERT INTO events (first_date, last_date, status, label, n_articles, n_outlets)
                        VALUES ('2026-12-20', '2026-12-20', 'active', %s, 3, 3)
                        RETURNING event_id
                        """,
                        (ev_label,),
                    )
                    event_id = cur.fetchone()[0]
                    expected_by_key[(event_id, issuer_id)] = (kind, expect_trigger)
                    if kind in ("corsec_suppressed", "written_stmt_suppressed"):
                        corsec_keys.add((event_id, issuer_id))

                    # Choose portals & timestamps by scenario
                    if kind == "same_conglomerate":
                        portals = ("DETIK", "CNN", "CNBC") if idx % 2 == 0 else ("INEWS", "SINDONEWS", "OKEZONE")
                    else:
                        portals = ("KOMPAS", "DETIK", "TEMPO")

                    t0 = short_t if kind == "under_4h" else base_t
                    ev_type = "earnings_report" if is_browse else "other"

                    # Seed 3 external/regulator articles + quotes (or 2 regulator + 1 former officer)
                    reg_speakers = [
                        (reg_ids["Inarno Djajadi"], reg_ids["Otoritas Jasa Keuangan"], "OJK tengah mendalami dugaan pelanggaran emiten."),
                        (reg_ids["Iman Rachman"], reg_ids["Bursa Efek Indonesia"], "BEI menerapkan suspensi perdagangan demi perlindungan investor."),
                        (reg_ids["Tessa Mahardhika"], reg_ids["Komisi Pemberantasan Korupsi"], "KPK sedang mengumpulkan bukti terkait perkara ini."),
                    ]
                    first_sid = None
                    for j, portal in enumerate(portals):
                        pub_at = t0 + timedelta(minutes=30 * j)
                        link = f"https://example.test/sys336/f{idx}/p{j}"
                        headline = ev_label if j == 0 else f"Update {ev_label} ({portal})"
                        cur.execute(
                            """
                            INSERT INTO sitemaps (sources, link, headline, posted_at, published_at, crawl_status)
                            VALUES (%s, %s, %s, 20261220, %s, 'saved')
                            RETURNING sitemap_id
                            """,
                            (portal, link, headline, pub_at),
                        )
                        sid = cur.fetchone()[0]
                        if first_sid is None:
                            first_sid = sid

                        cur.execute(
                            """
                            INSERT INTO articles (sitemap_id, extracted_text, knowledge_extracted)
                            VALUES (%s, %s, 1)
                            RETURNING articles_id
                            """,
                            (sid, f"Berita mengenai {issuer_name} ({ticker}) terkait pengawasan otoritas."),
                        )
                        aid = cur.fetchone()[0]

                        cur.execute(
                            """
                            INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key)
                            VALUES (%s, %s, %s, %s)
                            """,
                            (event_id, sid, first_sid, f"sys336_atom_{idx}"),
                        )
                        cur.execute(
                            """
                            INSERT INTO entity_mentions (article_id, sitemap_id, entity_id, source, event_type, role_text, posted_at)
                            VALUES (%s, %s, %s, %s, %s, NULL, '2026-12-20')
                            """,
                            (aid, sid, issuer_id, portal, ev_type),
                        )

                        if kind == "former_officer_not_suppressing" and j == 2:
                            sp_id, sp_org, qtxt = (
                                former_id,
                                issuer_id,
                                f"Pengawasan internal di {issuer_name} memang sudah lama lemah sejak tahun lalu.",
                            )
                            is_former_q = True
                        else:
                            sp_id, sp_org, qtxt = reg_speakers[j]
                            is_former_q = False

                        cur.execute(
                            """
                            INSERT INTO article_quotes (
                                sitemap_id, event_id, speaker_entity_id, speaker_org_id,
                                is_former_speaker, quote_text, quote_5gram_hash,
                                is_canonical_quote, quote_verb, published_at
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, true, 'tegas', %s)
                            """,
                            (sid, event_id, sp_id, sp_org, is_former_q, qtxt, _qhash(f"f{idx}_p{j}"), pub_at),
                        )

                    # Add 4th article for Corsec quote, written statement, or non-response mention
                    if kind in ("corsec_suppressed", "written_stmt_suppressed", "non_response_corsec_mention"):
                        pub_at = t0 + timedelta(hours=2)
                        link = f"https://example.test/sys336/f{idx}/resp"
                        if kind == "corsec_suppressed":
                            body = f"\"Perseroan menghormati proses OJK dan operasional tetap berjalan normal,\" ujar {corsec_name}, Sekretaris Perusahaan {issuer_name}."
                        elif kind == "written_stmt_suppressed":
                            body = f"Dalam keterbukaan informasi BEI, manajemen {issuer_name} menyatakan seluruh operasional dan kewajiban perseroan tetap terjaga."
                        else:
                            body = f"Hingga berita ini diturunkan, Corporate Secretary {issuer_name} belum memberikan tanggapan resmi terkait suspensi tersebut."

                        cur.execute(
                            """
                            INSERT INTO sitemaps (sources, link, headline, posted_at, published_at, crawl_status)
                            VALUES ('BISNIS', %s, %s, 20261220, %s, 'saved')
                            RETURNING sitemap_id
                            """,
                            (link, f"Respons {ev_label}", pub_at),
                        )
                        rsid = cur.fetchone()[0]
                        cur.execute(
                            """
                            INSERT INTO articles (sitemap_id, extracted_text, knowledge_extracted)
                            VALUES (%s, %s, 1)
                            RETURNING articles_id
                            """,
                            (rsid, body),
                        )
                        raid = cur.fetchone()[0]
                        cur.execute(
                            """
                            INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key)
                            VALUES (%s, %s, %s, %s)
                            """,
                            (event_id, rsid, first_sid, f"sys336_atom_{idx}"),
                        )
                        cur.execute(
                            """
                            INSERT INTO entity_mentions (article_id, sitemap_id, entity_id, source, event_type, role_text, posted_at)
                            VALUES (%s, %s, %s, 'BISNIS', %s, NULL, '2026-12-20')
                            """,
                            (raid, rsid, issuer_id, ev_type),
                        )
                        if kind == "corsec_suppressed":
                            cur.execute(
                                """
                                INSERT INTO article_quotes (
                                    sitemap_id, event_id, speaker_entity_id, speaker_org_id,
                                    is_former_speaker, quote_text, quote_5gram_hash,
                                    is_canonical_quote, quote_verb, published_at
                                )
                                VALUES (%s, %s, %s, %s, false, %s, %s, true, 'ujar', %s)
                                """,
                                (
                                    rsid,
                                    event_id,
                                    corsec_id,
                                    issuer_id,
                                    "Perseroan menghormati proses OJK dan operasional tetap berjalan normal.",
                                    _qhash(f"f{idx}_corsec"),
                                    pub_at,
                                ),
                            )

                # Register all 50 issuers in watch_specs (idempotent across runs since conftest does not truncate watch_specs)
                cur.execute(
                    """
                    INSERT INTO watch_specs (slug, name, mode, seed_entity_ids, expansion_rule)
                    VALUES ('sys336-test-watch', 'SYS-336 Test Issuers', 'entity', %s, 'none')
                    ON CONFLICT (slug) DO UPDATE SET seed_entity_ids = EXCLUDED.seed_entity_ids
                    """,
                    (watched_issuer_ids,),
                )
            conn.commit()

            # Run detect_silence_gaps TWICE — must be strictly idempotent at $0/day LLM cost
            stats1 = run_detect_silence_gaps(conn, as_of=as_of)
            stats2 = run_detect_silence_gaps(conn, as_of=as_of)
            assert stats1.rows_upserted == 50
            assert stats2.rows_upserted == stats1.rows_upserted
            assert stats1.triggered_count == 20
            assert stats2.triggered_count == stats1.triggered_count

            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT event_id, target_entity_id, self_quote_count, regulator_quote_count,
                           external_quote_count, independent_portal_count, silence_gap_hours,
                           silence_gap_triggered
                    FROM event_voice_balance
                    ORDER BY event_id, target_entity_id
                    """
                )
                rows = cur.fetchall()
                assert len(rows) == 50

                false_corsec_alerts = 0
                for eid, tid, self_c, reg_c, ext_c, portals_c, gap_h, triggered in rows:
                    kind, expect_trigger = expected_by_key[(eid, tid)]
                    assert triggered is expect_trigger, (
                        f"Fixture {kind} (event={eid}, entity={tid}): expected triggered={expect_trigger}, "
                        f"got triggered={triggered} (self={self_c}, reg={reg_c}, ext={ext_c}, portals={portals_c}, gap_h={gap_h})"
                    )
                    if (eid, tid) in corsec_keys and triggered:
                        false_corsec_alerts += 1

                assert false_corsec_alerts == 0
        finally:
            conn.close()
