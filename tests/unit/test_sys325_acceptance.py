"""Acceptance tests for SYS-325 (#686, ADR-042): structural-vs-media gap detector & 14-day drift engine."""
from datetime import date, timedelta

import pytest

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES, GraphNode
from newscrawler.core.structural_drift import (
    KseiOwnershipLink,
    MediaComentionPair,
    MentionArticle,
    compute_drift_bridges,
    compute_structural_gaps,
    run_structural_drift,
)


class TestStructuralGapsUnitAC1:
    def test_ksei_blind_spots_and_emergent_cliques(self):
        # Entities:
        # 1: Holding (non-custodian)
        # 2: SWID (IDX, 0 media co-mentions with SAMF)
        # 3: SAMF (IDX)
        # 4: INDIRECT_PARENT -> 5: INDIRECT_SUB (W_eff = 6.5% >= 5%, direct = 0%)
        # 6: WEAK_HOLDER -> 7: WEAK_TARGET (direct = 10% < 20%, W_eff = 3% < 5%)
        # 8: CUSTODIAN -> 9: CUST_TARGET (custodian, must be ignored)
        # 10: LUCY (IDX), 11: POLL (IDX) -> emergent_clique (4 art, 2 outlets, NPMI 0.35, not in KSEI)
        # 12: LOW_NPMI_A, 13: LOW_NPMI_B -> NPMI 0.15 < 0.2 (excluded)
        # 14: Jakarta (LOCATION) -> noise (excluded)
        # 15: Reuters (credited source) -> noise (excluded)
        # 16: Meta (collision ticker META, unverified) -> noise (excluded)
        nodes = {
            1: GraphNode(1, "PT Saraswanti Utama", "ORGANIZATION", None, None),
            2: GraphNode(2, "PT Saraswanti Indoland Development Tbk", "ORGANIZATION", "SWID", "emiten"),
            3: GraphNode(3, "PT Saraswanti Anugerah Makmur Tbk", "ORGANIZATION", "SAMF", "emiten"),
            4: GraphNode(4, "PT Danantara AM", "ORGANIZATION", None, None),
            5: GraphNode(5, "PT Bank Syariah Indonesia Tbk", "ORGANIZATION", "BRIS", "emiten"),
            6: GraphNode(6, "PT Minor Holder", "ORGANIZATION", None, None),
            7: GraphNode(7, "PT Minor Target Tbk", "ORGANIZATION", "MNRX", "emiten"),
            8: GraphNode(8, "Citibank N.A.", "ORGANIZATION", None, None),
            9: GraphNode(9, "PT Custody Target Tbk", "ORGANIZATION", "CSTD", "emiten"),
            10: GraphNode(10, "PT Lima Dua Lima Tiga Tbk", "ORGANIZATION", "LUCY", "emiten"),
            11: GraphNode(11, "PT Pollux Properties Indonesia Tbk", "ORGANIZATION", "POLL", "emiten"),
            12: GraphNode(12, "PT Alpha Tbk", "ORGANIZATION", "ALPH", "emiten"),
            13: GraphNode(13, "PT Beta Tbk", "ORGANIZATION", "BETA", "emiten"),
            14: GraphNode(14, "Jakarta", "LOCATION", None, "city"),
            15: GraphNode(15, "Reuters", "ORGANIZATION", None, None),
            16: GraphNode(16, "Meta", "ORGANIZATION", "META", None),
        }

        ksei_links = [
            KseiOwnershipLink(1, 2, direct_pct=55.0, effective_pct=55.0, holder_kind="controller"),
            KseiOwnershipLink(1, 3, direct_pct=60.0, effective_pct=60.0, holder_kind="controller"),
            KseiOwnershipLink(4, 5, direct_pct=0.0, effective_pct=6.5, holder_kind="controller"),
            KseiOwnershipLink(6, 7, direct_pct=10.0, effective_pct=3.0, holder_kind="holder"),
            KseiOwnershipLink(8, 9, direct_pct=45.0, effective_pct=45.0, holder_kind="custodian"),
        ]

        comentions = [
            # Holding 1 <-> SAMF 3 DOES appear in media -> not a blind spot, not emergent_clique
            MediaComentionPair(1, 3, n_articles=5, n_outlets=3, npmi=0.45),
            # LUCY 10 <-> POLL 11 absent from KSEI, meets floors -> emergent_clique
            MediaComentionPair(10, 11, n_articles=4, n_outlets=2, npmi=0.35),
            # Below NPMI floor -> excluded
            MediaComentionPair(12, 13, n_articles=5, n_outlets=3, npmi=0.15),
            # Below outlet floor -> excluded
            MediaComentionPair(10, 12, n_articles=4, n_outlets=1, npmi=0.40),
            # Below article floor -> excluded
            MediaComentionPair(11, 13, n_articles=2, n_outlets=2, npmi=0.40),
            # Noise nodes -> excluded
            MediaComentionPair(10, 14, n_articles=10, n_outlets=5, npmi=0.60),
            MediaComentionPair(10, 15, n_articles=10, n_outlets=5, npmi=0.60),
            MediaComentionPair(10, 16, n_articles=10, n_outlets=5, npmi=0.60),
        ]

        gaps = compute_structural_gaps(ksei_links, comentions, nodes=nodes)
        by_key = {(g.gap_kind, g.entity_a, g.entity_b): g for g in gaps}

        # KSEI siblings SWID (2) <-> SAMF (3) via shared >=20% holder 1 have 0 media co-mentions -> blind spot
        assert ("ksei_blind_spot", 2, 3) in by_key
        assert by_key[("ksei_blind_spot", 2, 3)].evidence_count == 0
        assert by_key[("ksei_blind_spot", 2, 3)].weight == pytest.approx(0.55, rel=1e-6)

        # Direct >=20% parent->child (1, 2) with 0 media co-mentions -> blind spot
        assert ("ksei_blind_spot", 1, 2) in by_key

        # Indirect W_eff >= 5% (4, 5) with 0 media co-mentions -> blind spot
        assert ("ksei_blind_spot", 4, 5) in by_key
        assert by_key[("ksei_blind_spot", 4, 5)].weight == pytest.approx(0.065, rel=1e-6)

        # (1, 3) has media co-mentions -> NOT blind spot and NOT emergent_clique
        assert ("ksei_blind_spot", 1, 3) not in by_key
        assert ("emergent_clique", 1, 3) not in by_key

        # Sub-threshold (6, 7) and custodian (8, 9) -> NOT blind spots
        assert ("ksei_blind_spot", 6, 7) not in by_key
        assert ("ksei_blind_spot", 8, 9) not in by_key

        # LUCY (10) <-> POLL (11) -> emergent_clique
        assert ("emergent_clique", 10, 11) in by_key
        assert by_key[("emergent_clique", 10, 11)].weight == pytest.approx(0.35, rel=1e-6)
        assert by_key[("emergent_clique", 10, 11)].evidence_count == 4

        # Filtered-out media pairs must not appear
        emergent_pairs = {(g.entity_a, g.entity_b) for g in gaps if g.gap_kind == "emergent_clique"}
        assert emergent_pairs == {(10, 11)}


class TestDriftEngineAC2:
    def test_14d_vs_76d_clean_bridges_and_pair_classes(self):
        assert CLEAN_ENTITY_TYPES == ("PERSON", "ORGANIZATION")
        as_of = date(2026, 12, 18)
        recent_d1 = as_of - timedelta(days=1)
        recent_d2 = as_of - timedelta(days=5)
        recent_d3 = as_of - timedelta(days=10)
        prior_d1 = as_of - timedelta(days=20)  # inside prior 76d

        nodes = {
            101: GraphNode(101, "PT Lima Dua Lima Tiga Tbk", "ORGANIZATION", "LUCY", "emiten"),
            102: GraphNode(102, "PT Pollux Properties Indonesia Tbk", "ORGANIZATION", "POLL", "emiten"),
            103: GraphNode(103, "PT Bakrie Sumatera Plantations Tbk", "ORGANIZATION", "UNSP", "emiten"),
            104: GraphNode(104, "Komisi Pemberantasan Korupsi (KPK)", "ORGANIZATION", None, None),
            105: GraphNode(105, "Budi Pratama", "PERSON", None, None),
            106: GraphNode(106, "PT Indofood Sukses Makmur Tbk", "ORGANIZATION", "INDF", "emiten"),
            107: GraphNode(107, "PT Bank Central Asia Tbk", "ORGANIZATION", "BBCA", "emiten"),
            108: GraphNode(108, "PT Bank Mandiri Tbk", "ORGANIZATION", "BMRI", "emiten"),
            # Noise nodes that MUST be excluded
            201: GraphNode(201, "Jakarta", "LOCATION", None, "city"),
            202: GraphNode(202, "Reuters", "ORGANIZATION", None, None),
            203: GraphNode(203, "A.B.", "PERSON", None, None),
            204: GraphNode(204, "Meta", "ORGANIZATION", "META", None),
            205: GraphNode(205, "NATO", "ORGANIZATION", "NATO", None),
            206: GraphNode(206, "Tifa", "PERSON", None, None),
            # Verified collision-ticker legal name MUST be retained
            207: GraphNode(207, "PT TBS Energi Utama Tbk", "ORGANIZATION", "TOBA", "emiten"),
        }

        articles = [
            # 1) New IDX <-> IDX bridge: LUCY (101) <-> POLL (102), 3 art, 2 outlets in 14d, 0 in 76d
            MentionArticle(1001, recent_d1, "KONTAN", [101, 102]),
            MentionArticle(1002, recent_d2, "CNBC", [101, 102]),
            MentionArticle(1003, recent_d3, "KONTAN", [101, 102]),
            # 2) New IDX <-> Regulator bridge: UNSP (103) <-> KPK (104), 3 art, 2 outlets in 14d, 0 in 76d
            MentionArticle(1004, recent_d1, "DETIK", [103, 104]),
            MentionArticle(1005, recent_d2, "KOMPAS", [103, 104]),
            MentionArticle(1006, recent_d3, "DETIK", [103, 104]),
            # 3) New PERSON <-> ORG bridge: Budi Pratama (105) <-> INDF (106), 3 art, 3 outlets in 14d, 0 in 76d
            MentionArticle(1007, recent_d1, "BISNIS", [105, 106]),
            MentionArticle(1008, recent_d2, "KONTAN", [105, 106]),
            MentionArticle(1009, recent_d3, "CNBC", [105, 106]),
            # 4) Old bridge: BBCA (107) <-> BMRI (108) had 1 article in prior 76d -> MUST be excluded
            MentionArticle(1010, prior_d1, "KONTAN", [107, 108]),
            MentionArticle(1011, recent_d1, "KONTAN", [107, 108]),
            MentionArticle(1012, recent_d2, "CNBC", [107, 108]),
            MentionArticle(1013, recent_d3, "DETIK", [107, 108]),
            # 5) Single-outlet recent pair: LUCY (101) <-> INDF (106) -> 3 art, 1 outlet -> excluded
            MentionArticle(1014, recent_d1, "KONTAN", [101, 106]),
            MentionArticle(1015, recent_d2, "KONTAN", [101, 106]),
            MentionArticle(1016, recent_d3, "KONTAN", [101, 106]),
            # 6) Noise bridges with 3 art, 2 outlets in 14d -> ALL must be excluded
            MentionArticle(1017, recent_d1, "KONTAN", [101, 201, 202, 203, 204, 205, 206]),
            MentionArticle(1018, recent_d2, "CNBC", [101, 201, 202, 203, 204, 205, 206]),
            MentionArticle(1019, recent_d3, "DETIK", [101, 201, 202, 203, 204, 205, 206]),
            # 7) Verified collision-ticker TOBA (207) <-> KPK (104) -> MUST be retained as idx_regulator
            MentionArticle(1020, recent_d1, "KONTAN", [207, 104]),
            MentionArticle(1021, recent_d2, "CNBC", [207, 104]),
            MentionArticle(1022, recent_d3, "DETIK", [207, 104]),
        ]

        bridges = compute_drift_bridges(articles, nodes, as_of=as_of)
        by_pair = {(b.entity_a, b.entity_b): b for b in bridges}

        assert (101, 102) in by_pair
        assert by_pair[(101, 102)].pair_class == "idx_idx"
        assert by_pair[(101, 102)].articles_14d == 3
        assert by_pair[(101, 102)].outlets_14d == 2
        assert list(by_pair[(101, 102)].sample_sitemap_ids) == [1001, 1002, 1003]

        assert (103, 104) in by_pair
        assert by_pair[(103, 104)].pair_class == "idx_regulator"

        assert (105, 106) in by_pair
        assert by_pair[(105, 106)].pair_class == "person_org"

        assert (104, 207) in by_pair
        assert by_pair[(104, 207)].pair_class == "idx_regulator"

        # Old bridge and single-outlet bridge excluded
        assert (107, 108) not in by_pair
        assert (101, 106) not in by_pair

        # Zero noise nodes in any emitted bridge
        noise_ids = {201, 202, 203, 204, 205, 206}
        for b in bridges:
            assert b.entity_a not in noise_ids
            assert b.entity_b not in noise_ids


class TestDryRunReadOnlyContract:
    def test_dry_run_refuses_writable_session(self):
        class _FakeCursor:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params=None):
                self._sql = sql

            def fetchone(self):
                return ("off",)

        class _FakeConn:
            def cursor(self):
                return _FakeCursor()

        with pytest.raises(RuntimeError, match="transaction_read_only"):
            run_structural_drift(_FakeConn(), dry_run=True)

    def test_dry_run_falls_back_when_effective_ownership_table_absent(self):
        executed_sql = []

        class _FakeCursor:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params=None):
                executed_sql.append(sql)
                self._sql = sql.strip().lower()

            def fetchone(self):
                if "transaction_read_only" in self._sql:
                    return ("on",)
                if "to_regclass" in self._sql:
                    return (None,)
                if "max(posted_at)" in self._sql:
                    return (date(2026, 12, 18),)
                if "max(as_of)" in self._sql:
                    return (date(2026, 10, 30),)
                return None

            def fetchall(self):
                if "from entity_relations" in self._sql:
                    return [
                        (1, 2, 55.0, "controller"),
                        (1, 3, 60.0, "controller"),
                    ]
                if "from entity_comentions" in self._sql:
                    return []
                if "from entity_mentions" in self._sql:
                    return []
                if "from entities" in self._sql:
                    return [
                        (1, "PT Parent", "ORGANIZATION", None, None),
                        (2, "PT Sibling A Tbk", "ORGANIZATION", "SIBA", "emiten"),
                        (3, "PT Sibling B Tbk", "ORGANIZATION", "SIBB", "emiten"),
                    ]
                return []

        class _FakeConn:
            def cursor(self):
                return _FakeCursor()

            def commit(self):
                raise AssertionError("dry_run must never call commit()")

        summary = run_structural_drift(_FakeConn(), dry_run=True)
        assert summary.dry_run is True
        assert summary.used_effective_ownership_table is False
        assert summary.n_blind_spots >= 1
        for sql in executed_sql:
            low = sql.strip().lower()
            assert not low.startswith(("insert", "update", "delete", "create", "drop", "alter"))
