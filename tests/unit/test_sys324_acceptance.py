"""Acceptance tests for SYS-324 (#685, ADR-042): Leontief W_eff, 4-cycle detector, and separated PPR."""
import math
from datetime import date

import pytest

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES, GraphNode
from newscrawler.core.conglomerate_graph import (
    ComentionEdge,
    KseiEdge,
    compute_separated_ppr,
    run_solver,
    solve_leontief_ownership,
)


class TestLeontiefAndCycles:
    def test_multipath_indirect_ownership_danantara_bris(self):
        edges = [
            KseiEdge(1, 2, 52.0, "controller"),
            KseiEdge(1, 3, 60.0, "controller"),
            KseiEdge(1, 4, 53.19, "controller"),
            KseiEdge(2, 5, 51.25, "controller"),
            KseiEdge(3, 5, 23.07, "controller"),
            KseiEdge(4, 5, 15.1344, "controller"),
            KseiEdge(99, 5, 12.0, "custodian"),
        ]
        res = solve_leontief_ownership(edges)

        assert res.spectral_radius == 0.0
        assert res.residual < 1e-12

        by_pair = {(r.holder_entity_id, r.target_entity_id): r for r in res.rows}
        assert (99, 5) not in by_pair

        expected = (0.52 * 0.5125 + 0.60 * 0.2307 + 0.5319 * 0.151344) * 100.0
        row = by_pair[(1, 5)]
        assert row.direct_pct == pytest.approx(0.0, abs=1e-9)
        assert row.effective_pct == pytest.approx(expected, rel=1e-9, abs=1e-9)
        assert row.hop_count == 2
        assert row.is_cycle_member is False
        assert len(row.top_paths) == 3

    def test_cross_holding_cycles_up_to_length_4_flagged_and_exact(self):
        w1, w2, w3 = 0.40, 0.35, 0.30
        edges = [
            # 3-cycle: {KPIG=10, BCAP=11, BMTR=12}
            KseiEdge(10, 11, w1 * 100, "controller"),
            KseiEdge(11, 12, w2 * 100, "controller"),
            KseiEdge(12, 10, w3 * 100, "controller"),
            # 4-cycle: {20, 21, 22, 23}
            KseiEdge(20, 21, 20.0, "holder"),
            KseiEdge(21, 22, 20.0, "holder"),
            KseiEdge(22, 23, 20.0, "holder"),
            KseiEdge(23, 20, 20.0, "holder"),
            # 5-cycle: {30, 31, 32, 33, 34} (length > 4, must NOT be flagged)
            KseiEdge(30, 31, 20.0, "holder"),
            KseiEdge(31, 32, 20.0, "holder"),
            KseiEdge(32, 33, 20.0, "holder"),
            KseiEdge(33, 34, 20.0, "holder"),
            KseiEdge(34, 30, 20.0, "holder"),
            # Non-cycle tail from cycle member
            KseiEdge(12, 40, 50.0, "holder"),
        ]
        res = solve_leontief_ownership(edges)

        expected_rho = (w1 * w2 * w3) ** (1.0 / 3.0)
        assert res.spectral_radius == pytest.approx(expected_rho, rel=1e-6)
        assert res.spectral_radius < 1.0
        assert res.residual < 1e-12

        assert {10, 11, 12}.issubset(res.cycle_nodes)
        assert {20, 21, 22, 23}.issubset(res.cycle_nodes)
        assert not ({30, 31, 32, 33, 34} & res.cycle_nodes)

        by_pair = {(r.holder_entity_id, r.target_entity_id): r for r in res.rows}
        denom = 1.0 - (w1 * w2 * w3)
        assert by_pair[(10, 11)].effective_pct == pytest.approx(w1 / denom * 100.0, abs=1e-9)
        assert by_pair[(10, 12)].effective_pct == pytest.approx((w1 * w2) / denom * 100.0, abs=1e-9)
        assert by_pair[(10, 11)].is_cycle_member is True
        assert by_pair[(10, 12)].is_cycle_member is True
        assert by_pair[(20, 21)].is_cycle_member is True
        assert by_pair[(30, 31)].is_cycle_member is False
        assert by_pair[(12, 40)].is_cycle_member is False

    def test_spectral_radius_ge_1_raises(self):
        edges = [
            KseiEdge(1, 2, 100.0, "controller"),
            KseiEdge(2, 1, 100.0, "controller"),
        ]
        with pytest.raises(ValueError, match="spectral radius"):
            solve_leontief_ownership(edges)


class TestSeparatedPprAC2:
    def test_zero_star_hub_and_comention_leakage_in_ppr_ksei_and_hub_damping(self):
        assert CLEAN_ENTITY_TYPES == ("PERSON", "ORGANIZATION")

        seed_id = 1
        parent_id = 2
        sibling_id = 3
        custodian_id = 4
        unrelated_custodian_target = 5
        peer_org_id = 6
        bei_id = 100
        ojk_id = 101
        atr_bpn_id = 102
        location_id = 200
        credited_source_id = 201
        initials_person_id = 202

        nodes = {
            seed_id: GraphNode(seed_id, "PT Saraswanti Anugerah Makmur Tbk", "ORGANIZATION", "SAMF"),
            parent_id: GraphNode(parent_id, "PT Saraswanti Utama", "ORGANIZATION"),
            sibling_id: GraphNode(sibling_id, "PT Saraswanti Indoland Development Tbk", "ORGANIZATION", "SWID"),
            custodian_id: GraphNode(custodian_id, "Bank Kustodian", "ORGANIZATION"),
            unrelated_custodian_target: GraphNode(unrelated_custodian_target, "PT Unrelated Tbk", "ORGANIZATION", "UNRL"),
            peer_org_id: GraphNode(peer_org_id, "PT Mitra Pupuk Nusantara", "ORGANIZATION"),
            bei_id: GraphNode(bei_id, "BEI", "ORGANIZATION"),
            ojk_id: GraphNode(ojk_id, "OJK", "ORGANIZATION"),
            atr_bpn_id: GraphNode(atr_bpn_id, "ATR/BPN", "ORGANIZATION"),
            location_id: GraphNode(location_id, "Jakarta", "LOCATION"),
            credited_source_id: GraphNode(credited_source_id, "Reuters", "ORGANIZATION"),
            initials_person_id: GraphNode(initials_person_id, "A.B.", "PERSON"),
        }
        spokes = list(range(300, 330))
        for sid in spokes:
            nodes[sid] = GraphNode(sid, f"PT Emiten {sid}", "ORGANIZATION")

        ksei_edges = [
            KseiEdge(parent_id, seed_id, 60.0, "controller"),
            KseiEdge(parent_id, sibling_id, 55.0, "controller"),
            KseiEdge(custodian_id, seed_id, 15.0, "custodian"),
            KseiEdge(custodian_id, unrelated_custodian_target, 15.0, "custodian"),
        ]

        comention_edges = [
            ComentionEdge(seed_id, peer_org_id, 0.5),
            ComentionEdge(seed_id, bei_id, 0.5),
            ComentionEdge(seed_id, ojk_id, 0.5),
            ComentionEdge(seed_id, atr_bpn_id, 0.5),
            ComentionEdge(seed_id, location_id, 0.9),
            ComentionEdge(seed_id, credited_source_id, 0.9),
            ComentionEdge(seed_id, initials_person_id, 0.9),
        ]
        for hub in (bei_id, ojk_id, atr_bpn_id):
            for sid in spokes:
                comention_edges.append(ComentionEdge(hub, sid, 0.5))

        rows = compute_separated_ppr(
            seed_ids=[seed_id],
            ksei_edges=ksei_edges,
            comention_edges=comention_edges,
            nodes=nodes,
            alpha=0.85,
            top_k=20,
        )
        by_neighbor = {r.neighbor_entity_id: r for r in rows if r.seed_entity_id == seed_id}

        assert seed_id not in by_neighbor

        # Structural KSEI hit (zero news mentions) found via ppr_ksei
        assert sibling_id in by_neighbor
        assert by_neighbor[sibling_id].ppr_ksei > 0.0
        assert by_neighbor[sibling_id].rank_ksei is not None
        assert by_neighbor[sibling_id].ppr_comention_damped == 0.0
        assert by_neighbor[sibling_id].rank_comention is None

        # Zero star-hub or co-mention leakage in ppr_ksei
        for forbidden in (bei_id, ojk_id, atr_bpn_id, peer_org_id):
            if forbidden in by_neighbor:
                assert by_neighbor[forbidden].ppr_ksei == 0.0
                assert by_neighbor[forbidden].rank_ksei is None

        # Custodians excluded from ppr_ksei
        assert custodian_id not in by_neighbor
        assert unrelated_custodian_target not in by_neighbor

        # SYS-320 clean-graph filtering excludes LOCATION, credited source, initials-only PERSON
        for dirty in (location_id, credited_source_id, initials_person_id):
            assert dirty not in by_neighbor

        # Hub damping: clean peer outranks high-degree star-hubs in ppr_comention_damped
        assert peer_org_id in by_neighbor
        assert by_neighbor[peer_org_id].ppr_comention_damped > 0.0
        for hub in (bei_id, ojk_id, atr_bpn_id):
            hub_score = by_neighbor[hub].ppr_comention_damped if hub in by_neighbor else 0.0
            assert by_neighbor[peer_org_id].ppr_comention_damped > hub_score


class TestDryRunReadOnlyGuard:
    def test_dry_run_refuses_writable_session(self):
        class _FakeCursor:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params=None):
                self._sql = sql

            def fetchone(self):
                return ("off",)

        class _FakeConn:
            def cursor(self):
                return _FakeCursor()

        with pytest.raises(RuntimeError, match="transaction_read_only"):
            run_solver(_FakeConn(), as_of=date(2026, 10, 30), dry_run=True)
