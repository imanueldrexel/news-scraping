"""SYS-335 (#699, ADR-049) frozen integration acceptance tests (AC2)."""
from __future__ import annotations

import os
from datetime import datetime, timezone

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


class TestAC2AffiliationsQuotesIntegration:
    """AC2: migration + idempotent nightly builder on newsaggregator_test with 0 LLM calls and 0 homonym merges."""

    def test_nightly_builder_idempotent_with_zero_llm_calls_and_homonym_guard(self, monkeypatch):
        from scripts.build_affiliations_quotes import run_nightly_build

        # Guard: ensure zero LLM/HTTP calls can happen during nightly build
        def _forbid_network(*args, **kwargs):
            raise AssertionError("Nightly affiliation/quote builder must make 0 LLM/network calls")

        monkeypatch.setattr("urllib.request.urlopen", _forbid_network)

        conn = _connect_test_db()
        try:
            with conn.cursor() as cur:
                # Seed clean PERSON, clean ORGANIZATION, credited source, single-word person, homonym person
                cur.execute(
                    """
                    INSERT INTO entities (name, normalized_name, entity_type)
                    VALUES
                        ('Darmawan Junaidi', 'darmawan junaidi', 'PERSON'),
                        ('Karen Agustiawan', 'karen agustiawan', 'PERSON'),
                        ('Budi', 'budi', 'PERSON'),
                        ('Budi Santoso', 'budi santoso', 'PERSON'),
                        ('PT Bank Mandiri (Persero) Tbk', 'pt bank mandiri persero tbk', 'ORGANIZATION'),
                        ('PT Pertamina (Persero)', 'pt pertamina persero', 'ORGANIZATION'),
                        ('Kompas.com', 'kompas com', 'ORGANIZATION')
                    RETURNING entity_id, name
                    """
                )
                ent_ids = {name: eid for eid, name in cur.fetchall()}

                # Seed 2 sitemaps + articles in same event_id (for 5-gram dedup)
                cur.execute(
                    """
                    INSERT INTO sitemaps (sources, link, headline, posted_at, published_at, crawl_status)
                    VALUES
                        ('KONTAN', 'https://example.test/sys335/a1', 'Bank Mandiri Targetkan Kredit', 20261219, %s, 'saved'),
                        ('CNBC', 'https://example.test/sys335/a2', 'Bank Mandiri Targetkan Kredit', 20261219, %s, 'saved'),
                        ('TEMPO', 'https://example.test/sys335/a3', 'Mantan Dirut Pertamina Angkat Bicara', 20261219, %s, 'saved')
                    RETURNING sitemap_id, link
                    """,
                    (
                        datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc),
                        datetime(2026, 12, 19, 8, 15, tzinfo=timezone.utc),
                        datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc),
                    ),
                )
                sids = {link: sid for sid, link in cur.fetchall()}
                s1 = sids["https://example.test/sys335/a1"]
                s2 = sids["https://example.test/sys335/a2"]
                s3 = sids["https://example.test/sys335/a3"]

                cur.execute(
                    """
                    INSERT INTO articles (sitemap_id, extracted_text)
                    VALUES
                        (%s, '"Kami menargetkan pertumbuhan kredit yang sehat sepanjang tahun ini," ujar Darmawan Junaidi, Direktur Utama PT Bank Mandiri Tbk. "Likuiditas tetap terjaga," ujarnya.'),
                        (%s, '"Kami menargetkan pertumbuhan kredit yang sehat sepanjang tahun ini," kata Darmawan Junaidi di Jakarta.'),
                        (%s, '"Keputusan tersebut diambil sesuai prosedur," tegas Karen Agustiawan, mantan Direktur Utama PT Pertamina.')
                    RETURNING articles_id, sitemap_id
                    """,
                    (s1, s2, s3),
                )
                aids = {sid: aid for aid, sid in cur.fetchall()}
                a1, a2, a3 = aids[s1], aids[s2], aids[s3]

                # Seed an event so s1 & s2 share event_id
                cur.execute(
                    """
                    INSERT INTO events (first_date, last_date, status, n_articles, n_outlets)
                    VALUES ('2026-12-19', '2026-12-19', 'active', 2, 2)
                    RETURNING event_id
                    """
                )
                event_id = cur.fetchone()[0]
                cur.execute(
                    """
                    INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key)
                    VALUES (%s, %s, %s, 'sys335_atom_1'), (%s, %s, %s, 'sys335_atom_1')
                    """,
                    (event_id, s1, s1, event_id, s2, s1),
                )

                # Seed entity_mentions with role_text
                cur.execute(
                    """
                    INSERT INTO entity_mentions (article_id, sitemap_id, entity_id, source, role_text, posted_at)
                    VALUES
                        (%s, %s, %s, 'KONTAN', 'Direktur Utama PT Bank Mandiri Tbk', '2026-12-19'),
                        (%s, %s, %s, 'KONTAN', NULL, '2026-12-19'),
                        (%s, %s, %s, 'KONTAN', 'Direktur Bank Mandiri', '2026-12-19'),
                        (%s, %s, %s, 'KONTAN', 'Direktur Bank Mandiri', '2026-12-19'),
                        (%s, %s, %s, 'KONTAN', NULL, '2026-12-19'),
                        (%s, %s, %s, 'CNBC', 'Direktur Utama PT Bank Mandiri Tbk', '2026-12-19'),
                        (%s, %s, %s, 'CNBC', NULL, '2026-12-19'),
                        (%s, %s, %s, 'TEMPO', 'mantan Direktur Utama PT Pertamina', '2026-12-19'),
                        (%s, %s, %s, 'TEMPO', NULL, '2026-12-19')
                    """,
                    (
                        a1, s1, ent_ids["Darmawan Junaidi"],
                        a1, s1, ent_ids["PT Bank Mandiri (Persero) Tbk"],
                        a1, s1, ent_ids["Budi"],
                        a1, s1, ent_ids["Budi Santoso"],
                        a1, s1, ent_ids["Kompas.com"],
                        a2, s2, ent_ids["Darmawan Junaidi"],
                        a2, s2, ent_ids["PT Bank Mandiri (Persero) Tbk"],
                        a3, s3, ent_ids["Karen Agustiawan"],
                        a3, s3, ent_ids["PT Pertamina (Persero)"],
                    ),
                )
            conn.commit()

            # Run nightly builder TWICE — must be strictly idempotent
            stats1 = run_nightly_build(conn)
            stats2 = run_nightly_build(conn)
            assert stats1.affiliations_upserted >= 2
            assert stats2.affiliations_upserted == stats1.affiliations_upserted
            assert stats1.quotes_upserted >= 3
            assert stats2.quotes_upserted == stats1.quotes_upserted

            with conn.cursor() as cur:
                cur.execute(
                    "SELECT person_entity_id, org_entity_id, is_former, is_corsec_or_spokesperson, evidence_count "
                    "FROM person_org_affiliations ORDER BY person_entity_id, org_entity_id"
                )
                aff_rows = cur.fetchall()
                aff_map = {(p, o): (former, corsec, cnt) for p, o, former, corsec, cnt in aff_rows}

                # Valid ORGANIZATION targets preserved; 0 single-word or homonym merges; 0 credited sources
                assert (ent_ids["Darmawan Junaidi"], ent_ids["PT Bank Mandiri (Persero) Tbk"]) in aff_map
                assert aff_map[(ent_ids["Darmawan Junaidi"], ent_ids["PT Bank Mandiri (Persero) Tbk"])][0] is False
                assert aff_map[(ent_ids["Darmawan Junaidi"], ent_ids["PT Bank Mandiri (Persero) Tbk"])][1] is True

                assert (ent_ids["Karen Agustiawan"], ent_ids["PT Pertamina (Persero)"]) in aff_map
                assert aff_map[(ent_ids["Karen Agustiawan"], ent_ids["PT Pertamina (Persero)"])][0] is True

                assert all(p not in (ent_ids["Budi"], ent_ids["Budi Santoso"]) for p, _ in aff_map)
                assert all(o != ent_ids["Kompas.com"] for _, o in aff_map)

                # Quotes: echoed 5-gram in event_id collapses to 1 canonical; pronoun quote abstains
                cur.execute(
                    "SELECT sitemap_id, event_id, speaker_entity_id, is_former_speaker, is_canonical_quote "
                    "FROM article_quotes ORDER BY sitemap_id, quote_id"
                )
                q_rows = cur.fetchall()
                ev_quotes = [r for r in q_rows if r[1] == event_id and r[2] == ent_ids["Darmawan Junaidi"]]
                assert len(ev_quotes) == 2
                assert sum(1 for r in ev_quotes if r[4] is True) == 1

                pronoun_quotes = [r for r in q_rows if r[0] == s1 and r[2] is None]
                assert len(pronoun_quotes) >= 1

                karen_quotes = [r for r in q_rows if r[2] == ent_ids["Karen Agustiawan"]]
                assert len(karen_quotes) == 1 and karen_quotes[0][3] is True
        finally:
            conn.close()
