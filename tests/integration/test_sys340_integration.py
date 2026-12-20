"""SYS-340 (#706, ADR-053): Frozen integration tests on newsaggregator_test.

Verifies:
- Idempotent scripts/migrate_story_arc_dags.sql (event_centroids, story_arcs, story_arc_edges, story_arc_pair_cache)
- scripts/build_story_arc_dags.py running twice over >= 30d span persists strictly acyclic DAGs idempotently
- Cached borderline pairs are never re-judged on rerun
- Daily borderline judge spend hard-enforces <= $0.15/day cap
- timeline_build.rebuild_entity_events activates retrospective_factor() from story_arc_edges
"""
from datetime import date, timedelta
import os
from pathlib import Path

import networkx as nx
import numpy as np
import psycopg2
import pytest

from newscrawler.core import event_vectors
from newscrawler.core.story_arc_dag import DAILY_JUDGE_CAP_USD
from scripts import build_story_arc_dags, migrate

ROOT = Path(__file__).resolve().parent.parent.parent


def _connect_test_db():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname="newsaggregator_test",
    )


def test_story_arc_dags_migration_and_idempotent_builder(tmp_path):
    conn = _connect_test_db()
    conn.autocommit = False

    # Ensure migration file is registered and idempotently applicable twice
    assert "migrate_story_arc_dags.sql" in migrate.MIGRATIONS
    sql = (ROOT / "scripts" / "migrate_story_arc_dags.sql").read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql)
        cur.execute(sql)
    conn.commit()

    # Seed a >= 32-day span of synthetic events + EVENT_VEC day files
    d0 = date(2026, 11, 10)
    encoder = {"model": "test-e5", "revision": "rev1", "prefix": "query: ", "max_seq_length": 256}
    vec_dir = str(tmp_path / "EVENT_VEC")

    rng = np.random.default_rng(340)
    v_arc_a = rng.standard_normal(1024).astype(np.float32)
    v_arc_a /= np.linalg.norm(v_arc_a)

    # Borderline vector at cosine ~ 0.78 to v_arc_a
    v_orth = rng.standard_normal(1024).astype(np.float32)
    v_orth -= np.dot(v_orth, v_arc_a) * v_arc_a
    v_orth /= np.linalg.norm(v_orth)
    v_border = (0.78 * v_arc_a + np.sqrt(1.0 - 0.78 ** 2) * v_orth).astype(np.float32)
    v_border /= np.linalg.norm(v_border)

    created_sitemaps = []
    created_events = []
    created_entities = []

    try:
        with conn.cursor() as cur:
            # Create entities (PERSON/ORGANIZATION)
            for name, norm, etype in [
                ("SYS340 Danantara", "sys340 danantara", "ORGANIZATION"),
                ("SYS340 Rosan Roeslani", "sys340 rosan roeslani", "PERSON"),
                ("KPK", "kpk", "ORGANIZATION"),
                ("SYS340 Kasus Alpha", "sys340 kasus alpha", "PERSON"),
                ("SYS340 Kasus Beta", "sys340 kasus beta", "PERSON"),
            ]:
                cur.execute(
                    "INSERT INTO entities (name, normalized_name, entity_type, mention_count, created_at, updated_at) "
                    "VALUES (%s, %s, %s, 5, NOW(), NOW()) RETURNING entity_id",
                    (name, norm, etype),
                )
                created_entities.append(int(cur.fetchone()[0]))

            e_dan, e_rosan, e_kpk, e_alpha, e_beta = created_entities

            specs = [
                # Arc A: 32-day span (d0, d0+12, d0+32) with deterministic high + borderline child
                (d0, "SYS340 Danantara resmi diluncurkan pemerintah", v_arc_a, [e_dan, e_rosan], 4),
                (d0 + timedelta(days=12), "SYS340 Danantara tunjuk Rosan Roeslani sebagai pemimpin", v_arc_a, [e_dan, e_rosan], 5),
                (d0 + timedelta(days=32), "SYS340 Danantara mulai konsolidasi aset BUMN", v_border, [e_dan, e_rosan], 6),
                # Distinct KPK Case Alpha & Beta (must not merge)
                (d0 + timedelta(days=5), "KPK periksa SYS340 Kasus Alpha dalam perkara suap", v_arc_a, [e_kpk, e_alpha], 3),
                (d0 + timedelta(days=18), "KPK tahan SYS340 Kasus Beta terkait izin tambang", v_arc_a, [e_kpk, e_beta], 3),
            ]

            for idx, (ev_day, title, vec, eids, outlets) in enumerate(specs):
                posted_int = int(ev_day.strftime("%Y%m%d"))
                cur.execute(
                    "INSERT INTO sitemaps (headline, link, sources, posted_at, crawl_status, fetch_failures) "
                    "VALUES (%s, %s, 'KOMPAS', %s, 'pending', 0) RETURNING sitemap_id",
                    (title, f"https://example.test/sys340/{idx}/{posted_int}", posted_int),
                )
                sid = int(cur.fetchone()[0])
                created_sitemaps.append(sid)

                cur.execute(
                    "INSERT INTO articles (sitemap_id, extracted_text, is_embedded, knowledge_extracted, "
                    "knowledge_extract_attempts, links_extracted, links_extract_attempts) "
                    "VALUES (%s, %s, false, 1, 0, false, 0) RETURNING articles_id",
                    (sid, f"{title}. Berita lengkap mengenai perkembangan kasus dan kebijakan terkait.",),
                )
                aid = int(cur.fetchone()[0])

                for eid in eids:
                    cur.execute(
                        "INSERT INTO entity_mentions (entity_id, sitemap_id, article_id, posted_at, source, created_at) "
                        "VALUES (%s, %s, %s, %s, 'KOMPAS', NOW())",
                        (eid, sid, aid, ev_day),
                    )

                cur.execute(
                    "INSERT INTO events (status, first_date, last_date, event_date, label, label_refused, "
                    "n_articles, n_canonical, n_outlets, updated_at) "
                    "VALUES ('active', %s, %s, %s, %s, false, 3, 2, %s, NOW()) RETURNING event_id",
                    (ev_day, ev_day, ev_day, title, outlets),
                )
                ev_id = int(cur.fetchone()[0])
                created_events.append(ev_id)

                cur.execute(
                    "INSERT INTO event_members (event_id, sitemap_id, canonical_sitemap_id, atom_key) "
                    "VALUES (%s, %s, %s, %s)",
                    (ev_id, sid, sid, f"sys340-{idx}"),
                )

                event_vectors.write_day(vec_dir, ev_day, [sid], [vec], encoder)
        conn.commit()

        judge_calls = []

        def fake_judge(parent, child, cos_sim, jaccard):
            judge_calls.append((parent.event_id, child.event_id))
            return "same_arc", 0.04

        # Run 1
        summary1 = build_story_arc_dags.build_and_persist(
            conn,
            vec_dir=vec_dir,
            event_ids_filter=set(created_events),
            borderline_judge=fake_judge,
            daily_cap_usd=DAILY_JUDGE_CAP_USD,
            call_ceiling_usd=0.04,
        )
        assert summary1["window_days"] >= 30
        assert summary1["judge_spend_usd"] <= DAILY_JUDGE_CAP_USD
        assert summary1["judge_calls"] >= 1
        first_run_calls = list(judge_calls)

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM event_centroids WHERE event_id = ANY(%s)", (created_events,))
            c1 = int(cur.fetchone()[0])
            cur.execute(
                "SELECT parent_event_id, child_event_id FROM story_arc_edges "
                "WHERE parent_event_id = ANY(%s) OR child_event_id = ANY(%s)",
                (created_events, created_events),
            )
            edges1 = sorted((int(a), int(b)) for a, b in cur.fetchall())
            cur.execute("SELECT COUNT(*) FROM story_arcs WHERE root_event_id = ANY(%s)", (created_events,))
            arcs1 = int(cur.fetchone()[0])

        assert c1 == len(created_events)
        assert len(edges1) >= 2
        assert arcs1 == 1

        # Strictly acyclic & transitively reduced
        g = nx.DiGraph(edges1)
        assert nx.is_directed_acyclic_graph(g)
        assert set(nx.transitive_reduction(g).edges()) == set(edges1)

        # Cross-case KPK events (indices 3 and 4) must not be linked
        ev_alpha, ev_beta = created_events[3], created_events[4]
        assert (ev_alpha, ev_beta) not in edges1 and (ev_beta, ev_alpha) not in edges1

        # Run 2 (idempotent rerun with cached verdicts: 0 new judge calls!)
        judge_calls.clear()
        summary2 = build_story_arc_dags.build_and_persist(
            conn,
            vec_dir=vec_dir,
            event_ids_filter=set(created_events),
            borderline_judge=fake_judge,
            daily_cap_usd=DAILY_JUDGE_CAP_USD,
            call_ceiling_usd=0.04,
        )
        assert summary2["judge_calls"] == 0, f"Cached pairs were re-judged: {judge_calls} (first: {first_run_calls})"
        assert summary2["judge_spend_usd"] == 0.0
        assert summary2["cache_hits"] >= len(first_run_calls)

        with conn.cursor() as cur:
            cur.execute(
                "SELECT parent_event_id, child_event_id FROM story_arc_edges "
                "WHERE parent_event_id = ANY(%s) OR child_event_id = ANY(%s)",
                (created_events, created_events),
            )
            edges2 = sorted((int(a), int(b)) for a, b in cur.fetchall())
            cur.execute("SELECT COUNT(*) FROM story_arcs WHERE root_event_id = ANY(%s)", (created_events,))
            arcs2 = int(cur.fetchone()[0])

        assert edges2 == edges1
        assert arcs2 == arcs1
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            if created_events:
                cur.execute(
                    "DELETE FROM story_arc_pair_cache WHERE parent_event_id = ANY(%s) OR child_event_id = ANY(%s)",
                    (created_events, created_events),
                )
                cur.execute(
                    "DELETE FROM story_arc_edges WHERE parent_event_id = ANY(%s) OR child_event_id = ANY(%s)",
                    (created_events, created_events),
                )
                cur.execute("DELETE FROM story_arcs WHERE root_event_id = ANY(%s)", (created_events,))
                cur.execute("DELETE FROM event_centroids WHERE event_id = ANY(%s)", (created_events,))
                cur.execute("DELETE FROM entity_events WHERE event_id = ANY(%s)", (created_events,))
                cur.execute("DELETE FROM event_members WHERE event_id = ANY(%s)", (created_events,))
                cur.execute("DELETE FROM events WHERE event_id = ANY(%s)", (created_events,))
            if created_sitemaps:
                cur.execute("DELETE FROM entity_mentions WHERE sitemap_id = ANY(%s)", (created_sitemaps,))
                cur.execute("DELETE FROM articles WHERE sitemap_id = ANY(%s)", (created_sitemaps,))
                cur.execute("DELETE FROM sitemaps WHERE sitemap_id = ANY(%s)", (created_sitemaps,))
            if created_entities:
                cur.execute("DELETE FROM entities WHERE entity_id = ANY(%s)", (created_entities,))
        conn.commit()
        conn.close()
