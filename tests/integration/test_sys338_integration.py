"""SYS-338 (#702, ADR-051) frozen integration acceptance tests (AC2 + AC3 read-only dry-run)."""
from __future__ import annotations

import os
from datetime import date, datetime, timezone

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


class TestAC2KseiOwnershipDeltasIntegration:
    """AC2: migration + idempotent 2-snapshot diff builder on newsaggregator_test at $0/day LLM cost."""

    def test_builder_idempotent_two_snapshots_with_mentions_and_zero_llm(self, monkeypatch, capsys):
        import scripts.build_ksei_ownership_deltas as mod

        def _forbid_network(*args, **kwargs):
            raise AssertionError("KSEI ownership delta builder must make 0 LLM/network calls")

        monkeypatch.setattr("urllib.request.urlopen", _forbid_network)

        prev_d = date(2026, 10, 30)
        curr_d = date(2026, 11, 30)

        conn = _connect_test_db()
        try:
            with conn.cursor() as cur:
                # Clean any prior test rows in the relevant tables
                cur.execute("DELETE FROM ksei_ownership_deltas")
                cur.execute("DELETE FROM entity_relations WHERE source = 'ksei'")

                # Seed issuers + holders (covering all 7 delta classes + 1 alias-renamed pair)
                cur.execute(
                    """
                    INSERT INTO entities (name, normalized_name, entity_type, ticker)
                    VALUES
                        ('PT Issuer Satu Tbk', 'pt issuer satu tbk', 'ORGANIZATION', 'ISAT'),
                        ('PT Issuer Dua Tbk', 'pt issuer dua tbk', 'ORGANIZATION', 'IDUA'),
                        ('PT Issuer Tiga Tbk', 'pt issuer tiga tbk', 'ORGANIZATION', 'ITIG'),
                        ('PT Issuer Empat Tbk', 'pt issuer empat tbk', 'ORGANIZATION', 'IEMP'),
                        ('PT Issuer Lima Tbk', 'pt issuer lima tbk', 'ORGANIZATION', 'ILIM'),
                        ('PT Issuer Enam Tbk', 'pt issuer enam tbk', 'ORGANIZATION', 'IENA'),
                        ('PT Issuer Tujuh Tbk', 'pt issuer tujuh tbk', 'ORGANIZATION', 'ITUJ'),
                        ('PT Baru Investama', 'pt baru investama', 'ORGANIZATION', NULL),
                        ('PT Lama Capital', 'pt lama capital', 'ORGANIZATION', NULL),
                        ('PT Maju Holdings', 'pt maju holdings', 'ORGANIZATION', NULL),
                        ('PT Mundur Holdings', 'pt mundur holdings', 'ORGANIZATION', NULL),
                        ('DBS Bank Ltd S/A Client', 'dbs bank ltd s a client', 'ORGANIZATION', NULL),
                        ('Citibank N.A. Nominees', 'citibank n a nominees', 'ORGANIZATION', NULL),
                        ('PT Induk Lama Tbk', 'pt induk lama tbk', 'ORGANIZATION', NULL),
                        ('PT Induk Baru Nusantara', 'pt induk baru nusantara', 'ORGANIZATION', NULL),
                        ('PT Tersangka Utama', 'pt tersangka utama', 'ORGANIZATION', NULL),
                        ('Jaksa Agung Muda Bidang Tindak Pidana Khusus', 'jaksa agung muda bidang tindak pidana khusus', 'ORGANIZATION', NULL),
                        ('PT Sinar Makmur Tbk', 'pt sinar makmur tbk', 'ORGANIZATION', NULL),
                        ('PT Sinar Makmur (Persero) Tbk', 'pt sinar makmur persero tbk', 'ORGANIZATION', NULL)
                    RETURNING entity_id, name
                    """
                )
                e = {name: int(eid) for eid, name in cur.fetchall()}

                # Seed 2 consecutive KSEI snapshots in entity_relations
                ksei_rows = [
                    # prev_as_of = 2026-10-30
                    (e["PT Lama Capital"], e["PT Issuer Dua Tbk"], 4.50, prev_d, "holder"),
                    (e["PT Maju Holdings"], e["PT Issuer Tiga Tbk"], 10.00, prev_d, "holder"),
                    (e["PT Mundur Holdings"], e["PT Issuer Tiga Tbk"], 15.00, prev_d, "holder"),
                    (e["DBS Bank Ltd S/A Client"], e["PT Issuer Empat Tbk"], 7.25, prev_d, "custodian"),
                    (e["PT Induk Lama Tbk"], e["PT Issuer Lima Tbk"], 51.00, prev_d, "controller"),
                    (e["PT Tersangka Utama"], e["PT Issuer Enam Tbk"], 18.00, prev_d, "holder"),
                    (e["PT Sinar Makmur Tbk"], e["PT Issuer Tujuh Tbk"], 22.500, prev_d, "controller"),
                    # curr_as_of = 2026-11-30
                    (e["PT Baru Investama"], e["PT Issuer Satu Tbk"], 5.25, curr_d, "holder"),
                    (e["PT Maju Holdings"], e["PT Issuer Tiga Tbk"], 12.40, curr_d, "holder"),
                    (e["PT Mundur Holdings"], e["PT Issuer Tiga Tbk"], 11.75, curr_d, "holder"),
                    (e["Citibank N.A. Nominees"], e["PT Issuer Empat Tbk"], 7.25, curr_d, "custodian"),
                    (e["PT Induk Baru Nusantara"], e["PT Issuer Lima Tbk"], 51.00, curr_d, "controller"),
                    (e["Jaksa Agung Muda Bidang Tindak Pidana Khusus"], e["PT Issuer Enam Tbk"], 18.00, curr_d, "custodian"),
                    (e["PT Sinar Makmur (Persero) Tbk"], e["PT Issuer Tujuh Tbk"], 22.505, curr_d, "controller"),
                ]
                for subj, obj, pct, as_of, hkind in ksei_rows:
                    cur.execute(
                        """
                        INSERT INTO entity_relations
                            (subject_id, object_id, relation_type, source, stake_pct, as_of, holder_kind)
                        VALUES (%s, %s, 'shareholder_of', 'ksei', %s, %s, %s)
                        """,
                        (subj, obj, pct, as_of, hkind),
                    )

                # Seed 30-day entity_mentions:
                # - 2 articles in trailing 30d co-mentioning (PT Induk Baru Nusantara, PT Issuer Lima Tbk)
                # - 1 article OLDER than 30d co-mentioning (PT Baru Investama, PT Issuer Satu Tbk) -> must NOT count
                cur.execute(
                    """
                    INSERT INTO sitemaps (sources, link, headline, posted_at, published_at, crawl_status)
                    VALUES
                        ('KONTAN', 'https://example.test/sys338/a1', 'Akuisisi Issuer Lima', 20261115, %s, 'saved'),
                        ('CNBC',   'https://example.test/sys338/a2', 'Induk Baru Kuasai Issuer Lima', 20261120, %s, 'saved'),
                        ('DETIK',  'https://example.test/sys338/a3', 'Berita Lama Issuer Satu', 20260901, %s, 'saved')
                    RETURNING sitemap_id, link
                    """,
                    (
                        datetime(2026, 11, 15, 9, 0, tzinfo=timezone.utc),
                        datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc),
                        datetime(2026, 9, 1, 8, 0, tzinfo=timezone.utc),
                    ),
                )
                sids = {link: int(sid) for sid, link in cur.fetchall()}
                s1 = sids["https://example.test/sys338/a1"]
                s2 = sids["https://example.test/sys338/a2"]
                s3 = sids["https://example.test/sys338/a3"]

                cur.execute(
                    """
                    INSERT INTO articles (sitemap_id, extracted_text)
                    VALUES (%s, 'Berita satu'), (%s, 'Berita dua'), (%s, 'Berita lama')
                    RETURNING articles_id, sitemap_id
                    """,
                    (s1, s2, s3),
                )
                aids = {int(sid): int(aid) for aid, sid in cur.fetchall()}

                mentions = [
                    # Within 30d of 2026-11-30: 2 co-mentions for (PT Induk Baru Nusantara, PT Issuer Lima Tbk)
                    (aids[s1], s1, e["PT Induk Baru Nusantara"], "KONTAN", date(2026, 11, 15)),
                    (aids[s1], s1, e["PT Issuer Lima Tbk"], "KONTAN", date(2026, 11, 15)),
                    (aids[s2], s2, e["PT Induk Baru Nusantara"], "CNBC", date(2026, 11, 20)),
                    (aids[s2], s2, e["PT Issuer Lima Tbk"], "CNBC", date(2026, 11, 20)),
                    # Outside 30d window (2026-09-01): must NOT count for (PT Baru Investama, PT Issuer Satu Tbk)
                    (aids[s3], s3, e["PT Baru Investama"], "DETIK", date(2026, 9, 1)),
                    (aids[s3], s3, e["PT Issuer Satu Tbk"], "DETIK", date(2026, 9, 1)),
                ]
                for aid, sid, eid, src, pdate in mentions:
                    cur.execute(
                        """
                        INSERT INTO entity_mentions (article_id, sitemap_id, entity_id, source, posted_at)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (aid, sid, eid, src, pdate),
                    )
            conn.commit()

            # Dry-run on 2 snapshots first: must exit 0 and write 0 rows
            rc_dry = mod.main(["--dry-run", "--require-min-snapshots", "2"])
            out_dry = capsys.readouterr().out
            assert rc_dry == 0
            assert "snapshots=2" in out_dry
            assert "conservation_violations=0" in out_dry
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM ksei_ownership_deltas")
                assert cur.fetchone()[0] == 0

            # Run builder TWICE to verify idempotency
            rc1 = mod.main(["--require-min-snapshots", "2"])
            assert rc1 == 0
            rc2 = mod.main(["--require-min-snapshots", "2"])
            assert rc2 == 0

            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT prev_as_of, curr_as_of, holder_entity_id, target_entity_id,
                           prev_pct, curr_pct, delta_pct, delta_kind, news_30d_count, is_unreported
                    FROM ksei_ownership_deltas
                    """
                )
                rows = cur.fetchall()

            # Exactly 7 rows (all 7 classes, 0 false new_entry/exit for alias-renamed pair)
            assert len(rows) == 7
            by_pair = {(int(r[2]), int(r[3])): r for r in rows}

            assert (e["PT Sinar Makmur Tbk"], e["PT Issuer Tujuh Tbk"]) not in by_pair
            assert (e["PT Sinar Makmur (Persero) Tbk"], e["PT Issuer Tujuh Tbk"]) not in by_pair

            # Check exact fields for reported group_rewire (2 mentions in 30d)
            r_grp = by_pair[(e["PT Induk Baru Nusantara"], e["PT Issuer Lima Tbk"])]
            assert r_grp[0] == prev_d
            assert r_grp[1] == curr_d
            assert r_grp[6] == pytest.approx(51.00)
            assert r_grp[7] == "group_rewire"
            assert r_grp[8] == 2
            assert r_grp[9] is False

            # Check exact fields for unreported new_entry (old mention > 30d excluded)
            r_new = by_pair[(e["PT Baru Investama"], e["PT Issuer Satu Tbk"])]
            assert r_new[0] == prev_d
            assert r_new[1] == curr_d
            assert r_new[6] == pytest.approx(5.25)
            assert r_new[7] == "new_entry"
            assert r_new[8] == 0
            assert r_new[9] is True

            # Verify all 7 kinds present
            assert {r[7] for r in rows} == {
                "new_entry",
                "exit",
                "accumulation",
                "reduction",
                "custodian_shift",
                "group_rewire",
                "seized_stake",
            }
        finally:
            conn.close()
