"""SYS-339 (#705, ADR-052) frozen integration acceptance tests (AC2)."""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path

import psutil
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
    conn.rollback()
    return conn


class TestAC2HippoGraphAndMultihopEvalIntegration:
    """AC2 [integration]: build_hippo_graph.py + build_multihop_eval.py on newsaggregator_test."""

    def test_build_hippo_graph_and_multihop_eval_on_test_db(self, tmp_path: Path, monkeypatch):
        import scripts.build_hippo_graph as graph_builder
        import scripts.build_multihop_eval as eval_builder
        from newscrawler.core.hippo_graph import HippoGraph

        def _forbid_network(*args, **kwargs):
            raise AssertionError("SYS-339 builders must make 0 LLM/network calls")

        monkeypatch.setattr("urllib.request.urlopen", _forbid_network)

        as_of = date(2026, 12, 15)
        created_entity_ids = []
        created_sitemap_ids = []
        created_event_ids = []

        conn = _connect_test_db()
        try:
            with conn.cursor() as cur:
                # Seed clean PERSON/ORGANIZATION entities + 1 LOCATION noise entity + 1 custodian
                cur.execute(
                    """
                    INSERT INTO entities (name, normalized_name, entity_type, ticker)
                    VALUES
                        ('SYS339 Danantara Holding', 'sys339 danantara holding', 'ORGANIZATION', NULL),
                        ('SYS339 Bank Bridge Tbk', 'sys339 bank bridge tbk', 'ORGANIZATION', 'SBRG'),
                        ('SYS339 Syariah Target Tbk', 'sys339 syariah target tbk', 'ORGANIZATION', 'SSYR'),
                        ('SYS339 Holding Dua', 'sys339 holding dua', 'ORGANIZATION', NULL),
                        ('SYS339 Anak Bridge Dua Tbk', 'sys339 anak bridge dua tbk', 'ORGANIZATION', 'SAB2'),
                        ('SYS339 Target Dua Tbk', 'sys339 target dua tbk', 'ORGANIZATION', 'STG2'),
                        ('SYS339 Tokoh Utama', 'sys339 tokoh utama', 'PERSON', NULL),
                        ('SYS339 Kota Noise', 'sys339 kota noise', 'LOCATION', NULL),
                        ('SYS339 Custodian Nominees', 'sys339 custodian nominees', 'ORGANIZATION', NULL)
                    RETURNING entity_id, name
                    """
                )
                e = {name: int(eid) for eid, name in cur.fetchall()}
                created_entity_ids.extend(e.values())

                # Seed non-custodian KSEI edges + 1 custodian edge (must be dropped)
                ksei_rows = [
                    (e["SYS339 Danantara Holding"], e["SYS339 Bank Bridge Tbk"], 60.0, as_of, "controller"),
                    (e["SYS339 Bank Bridge Tbk"], e["SYS339 Syariah Target Tbk"], 50.0, as_of, "controller"),
                    (e["SYS339 Holding Dua"], e["SYS339 Anak Bridge Dua Tbk"], 55.0, as_of, "controller"),
                    (e["SYS339 Anak Bridge Dua Tbk"], e["SYS339 Target Dua Tbk"], 40.0, as_of, "controller"),
                    (e["SYS339 Custodian Nominees"], e["SYS339 Syariah Target Tbk"], 12.0, as_of, "custodian"),
                ]
                for subj, obj, pct, d, hkind in ksei_rows:
                    cur.execute(
                        """
                        INSERT INTO entity_relations
                            (subject_id, object_id, relation_type, source, stake_pct, as_of, holder_kind)
                        VALUES (%s, %s, 'shareholder_of', 'ksei', %s, %s, %s)
                        """,
                        (subj, obj, pct, d, hkind),
                    )

                # Seed 2-hop entity_effective_ownership rows
                weff_rows = [
                    (
                        as_of,
                        e["SYS339 Danantara Holding"],
                        e["SYS339 Syariah Target Tbk"],
                        0.0,
                        30.0,
                        2,
                        json.dumps([{"pct": 30.0, "path": [e["SYS339 Danantara Holding"], e["SYS339 Bank Bridge Tbk"], e["SYS339 Syariah Target Tbk"]]}]),
                        False,
                    ),
                    (
                        as_of,
                        e["SYS339 Holding Dua"],
                        e["SYS339 Target Dua Tbk"],
                        0.0,
                        22.0,
                        2,
                        json.dumps([{"pct": 22.0, "path": [e["SYS339 Holding Dua"], e["SYS339 Anak Bridge Dua Tbk"], e["SYS339 Target Dua Tbk"]]}]),
                        False,
                    ),
                ]
                for row in weff_rows:
                    cur.execute(
                        """
                        INSERT INTO entity_effective_ownership
                            (as_of, holder_entity_id, target_entity_id, direct_pct, effective_pct, hop_count, top_paths, is_cycle_member)
                        VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                        ON CONFLICT (as_of, holder_entity_id, target_entity_id) DO NOTHING
                        """,
                        row,
                    )

                # Seed co-mentions: 1 clean (npmi>=0.2, n_articles>=3), 1 noise (LOCATION), 1 low-npmi
                a1, b1 = sorted([e["SYS339 Tokoh Utama"], e["SYS339 Bank Bridge Tbk"]])
                a2, b2 = sorted([e["SYS339 Kota Noise"], e["SYS339 Bank Bridge Tbk"]])
                a3, b3 = sorted([e["SYS339 Tokoh Utama"], e["SYS339 Holding Dua"]])
                cur.execute(
                    """
                    INSERT INTO entity_comentions (entity_a, entity_b, n_articles, n_outlets, npmi)
                    VALUES
                        (%s, %s, 5, 3, 0.42),
                        (%s, %s, 6, 3, 0.55),
                        (%s, %s, 5, 2, 0.10)
                    ON CONFLICT DO NOTHING
                    """,
                    (a1, b1, a2, b2, a3, b3),
                )

                # Seed sitemaps + articles + L2 chunks + entity_mentions + entity_events + event_members
                cur.execute(
                    """
                    INSERT INTO sitemaps (sources, link, headline, posted_at, published_at, crawl_status)
                    VALUES
                        ('KONTAN', 'https://example.test/sys339/s1', 'Ekspansi Pembiayaan SYS339 Syariah Target Tbk Kuartal IV', 20261210, %s, 'saved'),
                        ('CNBC',   'https://example.test/sys339/s2', 'Kinerja Operasional SYS339 Target Dua Tbk Meningkat', 20261211, %s, 'saved'),
                        ('DETIK',  'https://example.test/sys339/s3', 'Rapat Tahunan SYS339 Bank Bridge Tbk', 20261212, %s, 'saved')
                    RETURNING sitemap_id, link
                    """,
                    (
                        datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc),
                        datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc),
                        datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc),
                    ),
                )
                smap = {link: int(sid) for sid, link in cur.fetchall()}
                created_sitemap_ids.extend(smap.values())

                art_by_sid = {}
                for link, sid in smap.items():
                    body = f"Artikel lengkap mengenai kinerja operasional dan rencana ekspansi bisnis strategis tahunan untuk {link} dengan dukungan pembiayaan berkelanjutan."
                    cur.execute(
                        """
                        INSERT INTO articles (sitemap_id, extracted_text, topic, is_embedded)
                        VALUES (%s, %s, 'ekonomi', true)
                        RETURNING articles_id
                        """,
                        (sid, body),
                    )
                    art_id = int(cur.fetchone()[0])
                    art_by_sid[sid] = art_id
                    cur.execute(
                        """
                        INSERT INTO chunks (sitemap_id, article_id, chunk_level, chunk_index, chunk_total, is_first_chunk, is_last_chunk, text_content, token_count, chunk_status)
                        VALUES (%s, %s, 2, 0, 1, true, true, %s, 25, 'embedded')
                        """,
                        (sid, art_id, body),
                    )

                # Link target entities to events (events + entity_events + event_members) without mentioning the root holder
                for idx, (ent_name, link) in enumerate(
                    [
                        ("SYS339 Syariah Target Tbk", "https://example.test/sys339/s1"),
                        ("SYS339 Target Dua Tbk", "https://example.test/sys339/s2"),
                        ("SYS339 Bank Bridge Tbk", "https://example.test/sys339/s3"),
                    ]
                ):
                    sid = smap[link]
                    cur.execute(
                        """
                        INSERT INTO events (status, first_date, last_date, event_date, label, n_articles, n_canonical, n_outlets)
                        VALUES ('active', %s, %s, %s, %s, 1, 1, 1)
                        RETURNING event_id
                        """,
                        (date(2026, 12, 10), date(2026, 12, 10), date(2026, 12, 10), f"SYS339 Event {idx}"),
                    )
                    ev_id = int(cur.fetchone()[0])
                    created_event_ids.append(ev_id)
                    cur.execute(
                        """
                        INSERT INTO entity_events (entity_id, event_id, central_count, salience, shown)
                        VALUES (%s, %s, 3, 0.85, true)
                        ON CONFLICT DO NOTHING
                        """,
                        (e[ent_name], ev_id),
                    )
                    cur.execute(
                        """
                        INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT DO NOTHING
                        """,
                        (ev_id, sid, sid, f"sys339_{idx}"),
                    )
                    cur.execute(
                        """
                        INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source)
                        VALUES (%s, %s, %s, %s, 'KONTAN')
                        """,
                        (e[ent_name], sid, art_by_sid[sid], date(2026, 12, 10)),
                    )

            conn.commit()

            # 1. Build hippo_graph.npz from newsaggregator_test (read-only connection)
            npz_path = tmp_path / "hippo_graph.npz"
            ro_conn = _connect_test_db()
            ro_conn.set_session(readonly=True, autocommit=True)
            try:
                stats = graph_builder.build_hippo_graph_from_db(ro_conn, npz_path)
            finally:
                ro_conn.close()

            assert npz_path.exists()
            size_mb = npz_path.stat().st_size / (1024 * 1024)
            assert size_mb < 45.0, f"hippo_graph.npz too large: {size_mb:.2f} MB"
            assert stats["n_nodes"] >= 5

            # Verify lazy-load RSS delta <= +60 MB and clean-graph filtering
            proc = psutil.Process(os.getpid())
            rss_before = proc.memory_info().rss
            loaded = HippoGraph.load(npz_path)
            rss_after = proc.memory_info().rss
            rss_delta_mb = max(0.0, (rss_after - rss_before) / (1024 * 1024))
            assert loaded is not None
            assert rss_delta_mb <= 60.0, f"Lazy-load RSS delta too high: {rss_delta_mb:.2f} MB"

            # LOCATION and custodian-only nodes must be absent
            assert e["SYS339 Kota Noise"] not in loaded.id_to_idx
            assert e["SYS339 Custodian Nominees"] not in loaded.id_to_idx
            # Clean KSEI chain nodes must be present and reachable via 10-step PPR
            assert e["SYS339 Danantara Holding"] in loaded.id_to_idx
            assert e["SYS339 Syariah Target Tbk"] in loaded.id_to_idx
            ppr_ids = [eid for eid, _ in loaded.ppr([e["SYS339 Danantara Holding"]], steps=10, top_k=10)]
            assert e["SYS339 Bank Bridge Tbk"] in ppr_ids
            assert e["SYS339 Syariah Target Tbk"] in ppr_ids

            # 2. Build deterministic multihop eval JSON twice -> byte-identical
            eval_path_1 = tmp_path / "multihop_1.json"
            eval_path_2 = tmp_path / "multihop_2.json"
            ro_conn = _connect_test_db()
            ro_conn.set_session(readonly=True, autocommit=True)
            try:
                eval_builder.build_multihop_eval_from_db(ro_conn, eval_path_1, count=2, single_hop_count=1, seed=20261220)
                eval_builder.build_multihop_eval_from_db(ro_conn, eval_path_2, count=2, single_hop_count=1, seed=20261220)
            finally:
                ro_conn.close()

            raw1 = eval_path_1.read_text(encoding="utf-8")
            raw2 = eval_path_2.read_text(encoding="utf-8")
            assert raw1 == raw2, "build_multihop_eval.py must be deterministic for a fixed seed"
            payload = json.loads(raw1)
            assert len(payload["multihop"]) >= 2
            first = payload["multihop"][0]
            for key in ("question", "seed_entity_ids", "bridge_entity_ids", "target_entity_id", "gold_sitemap_ids", "expected_path"):
                assert key in first
            assert len(first["gold_sitemap_ids"]) >= 1
        finally:
            conn.rollback()
            # Clean up ONLY our synthetic SYS-339 rows; never drop sibling tables
            with conn.cursor() as cur:
                if created_event_ids:
                    cur.execute("DELETE FROM event_members WHERE event_id = ANY(%s)", (created_event_ids,))
                    cur.execute("DELETE FROM entity_events WHERE event_id = ANY(%s)", (created_event_ids,))
                    cur.execute("DELETE FROM events WHERE event_id = ANY(%s)", (created_event_ids,))
                if created_entity_ids:
                    cur.execute("DELETE FROM entity_effective_ownership WHERE holder_entity_id = ANY(%s) OR target_entity_id = ANY(%s)", (created_entity_ids, created_entity_ids))
                    cur.execute("DELETE FROM entity_relations WHERE subject_id = ANY(%s) OR object_id = ANY(%s)", (created_entity_ids, created_entity_ids))
                    cur.execute("DELETE FROM entity_comentions WHERE entity_a = ANY(%s) OR entity_b = ANY(%s)", (created_entity_ids, created_entity_ids))
                    cur.execute("DELETE FROM entity_mentions WHERE entity_id = ANY(%s)", (created_entity_ids,))
                if created_sitemap_ids:
                    cur.execute("DELETE FROM chunks WHERE sitemap_id = ANY(%s)", (created_sitemap_ids,))
                    cur.execute("DELETE FROM articles WHERE sitemap_id = ANY(%s)", (created_sitemap_ids,))
                    cur.execute("DELETE FROM sitemaps WHERE sitemap_id = ANY(%s)", (created_sitemap_ids,))
                if created_entity_ids:
                    cur.execute("DELETE FROM entities WHERE entity_id = ANY(%s)", (created_entity_ids,))
            conn.commit()
            conn.close()
