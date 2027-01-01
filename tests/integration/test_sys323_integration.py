"""Integration acceptance tests for SYS-323 (#684) AC1 on newsaggregator_test."""
import json
import os
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2", reason="psycopg2 not installed")


@pytest.fixture(scope="module")
def conn():
    c = psycopg2.connect(
        host=os.environ["POSTGRES_DB_HOST"],
        port=int(os.environ["POSTGRES_DB_PORT"]),
        user=os.environ["POSTGRES_DB_USER"],
        password=os.environ["POSTGRES_DB_PASS"],
        dbname=os.environ["POSTGRES_DB_NAME"],
    )
    c.autocommit = False
    with c.cursor() as cur:
        cur.execute("SELECT current_database()")
        assert cur.fetchone()[0] == "newsaggregator_test"
    yield c
    c.close()


@pytest.fixture(autouse=True)
def rollback_after_each(conn):
    yield
    conn.rollback()


class TestAC1WatchSpecsTable:
    def test_insert_and_load_watch_spec_round_trip(self, conn):
        slug = f"sys323-test-{uuid.uuid4().hex[:8]}"
        facets = {"top_k": 15, "min_outlets": 2}
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO watch_specs (
                    slug, name, mode, seed_entity_ids, expansion_rule, facets, delivery_channel
                ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)
                RETURNING watch_id, slug, name, mode, seed_entity_ids, expansion_rule, facets, delivery_channel, updated_at
                """,
                (
                    slug,
                    "Djarum Group Radar",
                    "conglomerate_radar",
                    [101, 202, 303],
                    "ksei_20pct",
                    json.dumps(facets),
                    "telegram",
                ),
            )
            row = cur.fetchone()
            assert row is not None
            watch_id, r_slug, r_name, r_mode, r_seeds, r_rule, r_facets, r_channel, r_updated = row
            assert isinstance(watch_id, int) and watch_id >= 1
            assert r_slug == slug
            assert r_name == "Djarum Group Radar"
            assert r_mode == "conglomerate_radar"
            assert r_seeds == [101, 202, 303]
            assert r_rule == "ksei_20pct"
            assert r_facets == facets
            assert r_channel == "telegram"
            assert r_updated is not None

            cur.execute(
                """
                SELECT watch_id, slug, name, mode, seed_entity_ids, expansion_rule, facets, delivery_channel
                FROM watch_specs WHERE watch_id = %s
                """,
                (watch_id,),
            )
            loaded = cur.fetchone()
            assert loaded == (
                watch_id,
                slug,
                "Djarum Group Radar",
                "conglomerate_radar",
                [101, 202, 303],
                "ksei_20pct",
                facets,
                "telegram",
            )

    @pytest.mark.parametrize(
        "rule",
        ["none", "ksei_20pct", "w_eff_5pct", "controllers", "top_k_comention"],
    )
    def test_all_five_valid_expansion_rules_accepted(self, conn, rule):
        slug = f"sys323-rule-{rule}-{uuid.uuid4().hex[:6]}"
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO watch_specs (slug, name, mode, seed_entity_ids, expansion_rule)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING watch_id, facets, delivery_channel
                """,
                (slug, f"Watch {rule}", "conglomerate_radar", [1], rule),
            )
            watch_id, facets, channel = cur.fetchone()
            assert watch_id >= 1
            assert facets == {}
            assert channel == "web"

    def test_unsupported_expansion_rule_rejected_by_check_constraint(self, conn):
        slug = f"sys323-bad-rule-{uuid.uuid4().hex[:8]}"
        with conn.cursor() as cur:
            with pytest.raises(psycopg2.errors.CheckViolation):
                cur.execute(
                    """
                    INSERT INTO watch_specs (slug, name, mode, seed_entity_ids, expansion_rule)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (slug, "Invalid Watch", "conglomerate_radar", [1], "unsupported_rule"),
                )

    def test_watch_id_zero_sentinel_rejected(self, conn):
        slug = f"sys323-zero-{uuid.uuid4().hex[:8]}"
        with conn.cursor() as cur:
            with pytest.raises(psycopg2.errors.CheckViolation):
                cur.execute(
                    """
                    INSERT INTO watch_specs (watch_id, slug, name, mode, seed_entity_ids, expansion_rule)
                    VALUES (0, %s, %s, %s, %s, %s)
                    """,
                    (slug, "Global Sentinel", "global", [1], "none"),
                )
