"""Acceptance tests for SYS-323 (#684): WATCH spec validation and deterministic entity-universe expander."""
import random
import time
from typing import Dict, List

import pytest

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES, GraphNode
from newscrawler.core.watch_expander import (
    GLOBAL_SENTINEL_WATCH_ID,
    PROVENANCE_KINDS,
    VALID_EXPANSION_RULES,
    ComentionEdge,
    ExpandedEntity,
    KseiEdge,
    WatchExpansionResult,
    WatchSpec,
    WeffEdge,
    expand_watch,
    validate_expansion_rule,
)


def _base_fixtures():
    entities: Dict[int, GraphNode] = {
        1: GraphNode(1, "PT Bank Central Asia Tbk", "ORGANIZATION", ticker="BBCA"),
        2: GraphNode(2, "PT Dwimuria Investama Andalan", "ORGANIZATION"),
        3: GraphNode(3, "Robert Budi Hartono", "PERSON"),
        4: GraphNode(4, "PT Sarana Menara Nusantara Tbk", "ORGANIZATION", ticker="TOWR"),
        5: GraphNode(5, "PT Global Digital Niaga Tbk", "ORGANIZATION", ticker="BELI"),
        6: GraphNode(6, "PT Supra Boga Lestari Tbk", "ORGANIZATION", ticker="RANC"),
        7: GraphNode(7, "Citibank N.A. S/A Nominee Client", "ORGANIZATION"),
        8: GraphNode(8, "HSBC-FUND SERVICES", "ORGANIZATION"),
        9: GraphNode(9, "Jakarta", "LOCATION"),
        10: GraphNode(10, "Reuters", "ORGANIZATION"),
        11: GraphNode(11, "MF", "PERSON"),
        12: GraphNode(12, "PT Bank Mandiri (Persero) Tbk", "ORGANIZATION", ticker="BMRI"),
        13: GraphNode(13, "PT Bank Rakyat Indonesia (Persero) Tbk", "ORGANIZATION", ticker="BBRI"),
        14: GraphNode(14, "Michael Bambang Hartono", "PERSON"),
        15: GraphNode(15, "UBS AG Singapore Branch", "ORGANIZATION"),
    }
    ksei_edges: List[KseiEdge] = [
        KseiEdge(holder_id=2, target_id=1, stake_pct=54.94, holder_kind="controller"),
        KseiEdge(holder_id=3, target_id=2, stake_pct=51.0, holder_kind="controller"),
        KseiEdge(holder_id=14, target_id=2, stake_pct=49.0, holder_kind="controller"),
        KseiEdge(holder_id=1, target_id=4, stake_pct=25.0, holder_kind="holder"),
        KseiEdge(holder_id=1, target_id=5, stake_pct=12.0, holder_kind="holder"),
        KseiEdge(holder_id=7, target_id=1, stake_pct=35.0, holder_kind="custodian"),
        KseiEdge(holder_id=8, target_id=1, stake_pct=28.0, holder_kind="controller"),
        KseiEdge(holder_id=15, target_id=1, stake_pct=22.0, holder_kind="holder"),
    ]
    w_eff_edges: List[WeffEdge] = [
        WeffEdge(holder_id=2, target_id=1, effective_pct=0.5494, hop_count=1),
        WeffEdge(holder_id=1, target_id=6, effective_pct=0.082, hop_count=2),
        WeffEdge(holder_id=1, target_id=5, effective_pct=0.031, hop_count=2),
        WeffEdge(holder_id=8, target_id=1, effective_pct=0.28, hop_count=1),
    ]
    comention_edges: List[ComentionEdge] = [
        ComentionEdge(entity_a=1, entity_b=9, weight=50.0),
        ComentionEdge(entity_a=1, entity_b=10, weight=45.0),
        ComentionEdge(entity_a=1, entity_b=11, weight=40.0),
        ComentionEdge(entity_a=1, entity_b=12, weight=30.0),
        ComentionEdge(entity_a=1, entity_b=13, weight=20.0),
        ComentionEdge(entity_a=1, entity_b=4, weight=10.0),
    ]
    return entities, ksei_edges, w_eff_edges, comention_edges


class TestAC1SpecValidation:
    def test_valid_rules_and_sentinel_guard(self):
        assert CLEAN_ENTITY_TYPES == ("PERSON", "ORGANIZATION")
        assert GLOBAL_SENTINEL_WATCH_ID == 0
        assert set(VALID_EXPANSION_RULES) == {
            "none",
            "ksei_20pct",
            "w_eff_5pct",
            "controllers",
            "top_k_comention",
        }
        assert set(PROVENANCE_KINDS) == {
            "seed",
            "ksei_direct",
            "w_eff",
            "controller",
            "comention",
        }
        for rule in VALID_EXPANSION_RULES:
            assert validate_expansion_rule(rule) == rule
            spec = WatchSpec(
                watch_id=1,
                slug=f"watch-{rule}",
                name=f"Watch {rule}",
                mode="conglomerate_radar",
                seed_entity_ids=(1,),
                expansion_rule=rule,
            )
            assert spec.expansion_rule == rule

    @pytest.mark.parametrize("bad_rule", ["", "all", "ksei_10pct", "ppr_blended", "NONE"])
    def test_unsupported_expansion_rule_fails_validation(self, bad_rule):
        with pytest.raises(ValueError, match="expansion_rule"):
            validate_expansion_rule(bad_rule)
        with pytest.raises(ValueError, match="expansion_rule"):
            WatchSpec(
                watch_id=1,
                slug="bad-watch",
                name="Bad",
                mode="conglomerate_radar",
                seed_entity_ids=(1,),
                expansion_rule=bad_rule,
            )

    def test_watch_id_zero_sentinel_rejected(self):
        with pytest.raises(ValueError, match="watch_id"):
            WatchSpec(
                watch_id=0,
                slug="sentinel",
                name="Sentinel",
                mode="conglomerate_radar",
                seed_entity_ids=(1,),
                expansion_rule="none",
            )


class TestAC2FiveRulesCleanGraphAndProvenance:
    def test_rule_none_returns_only_seeds(self):
        entities, ksei, w_eff, comentions = _base_fixtures()
        res = expand_watch(
            seed_entity_ids=[1],
            expansion_rule="none",
            entities=entities,
            ksei_edges=ksei,
            w_eff_edges=w_eff,
            comention_edges=comentions,
        )
        assert isinstance(res, WatchExpansionResult)
        assert [(e.entity_id, e.provenance) for e in res.entities] == [(1, "seed")]

    def test_rule_ksei_20pct_excludes_custodians_and_tags_provenance(self):
        entities, ksei, w_eff, comentions = _base_fixtures()
        res = expand_watch(
            seed_entity_ids=[1],
            expansion_rule="ksei_20pct",
            entities=entities,
            ksei_edges=ksei,
            w_eff_edges=w_eff,
            comention_edges=comentions,
        )
        by_id = {e.entity_id: e for e in res.entities}
        assert set(by_id) == {1, 2, 4}
        assert by_id[1].provenance == "seed"
        assert by_id[2].provenance == "ksei_direct"
        assert by_id[4].provenance == "ksei_direct"
        assert 5 not in by_id
        for custodian_id in (7, 8, 15):
            assert custodian_id not in by_id
        assert res.excluded_custodians >= 3

    def test_rule_w_eff_5pct_excludes_custodians_and_tags_provenance(self):
        entities, ksei, w_eff, comentions = _base_fixtures()
        res = expand_watch(
            seed_entity_ids=[1],
            expansion_rule="w_eff_5pct",
            entities=entities,
            ksei_edges=ksei,
            w_eff_edges=w_eff,
            comention_edges=comentions,
        )
        by_id = {e.entity_id: e for e in res.entities}
        assert set(by_id) == {1, 2, 6}
        assert by_id[1].provenance == "seed"
        assert by_id[2].provenance == "w_eff"
        assert by_id[6].provenance == "w_eff"
        assert 5 not in by_id
        assert 8 not in by_id
        assert res.excluded_custodians >= 1

    def test_rule_controllers_walks_non_custodian_chain(self):
        entities, ksei, w_eff, comentions = _base_fixtures()
        res = expand_watch(
            seed_entity_ids=[1],
            expansion_rule="controllers",
            entities=entities,
            ksei_edges=ksei,
            w_eff_edges=w_eff,
            comention_edges=comentions,
        )
        by_id = {e.entity_id: e for e in res.entities}
        assert set(by_id) == {1, 2, 3, 14}
        assert by_id[1].provenance == "seed"
        assert by_id[2].provenance == "controller"
        assert by_id[3].provenance == "controller"
        assert by_id[14].provenance == "controller"
        assert 8 not in by_id

    def test_rule_top_k_comention_uses_sys320_clean_graph_and_preserves_valid_orgs(self):
        entities, ksei, w_eff, comentions = _base_fixtures()
        res = expand_watch(
            seed_entity_ids=[1],
            expansion_rule="top_k_comention",
            entities=entities,
            ksei_edges=ksei,
            w_eff_edges=w_eff,
            comention_edges=comentions,
            top_k=3,
        )
        by_id = {e.entity_id: e for e in res.entities}
        assert set(by_id) == {1, 4, 12, 13}
        assert by_id[1].provenance == "seed"
        for cid in (4, 12, 13):
            assert by_id[cid].provenance == "comention"
        for unclean_id in (9, 10, 11):
            assert unclean_id not in by_id
        assert res.excluded_unclean >= 3


class TestAC3DeterminismAndLatency50EntityConglomerate:
    @staticmethod
    def _build_50_entity_conglomerate():
        entities: Dict[int, GraphNode] = {}
        for i in range(1, 51):
            if i <= 5:
                entities[i] = GraphNode(i, f"Principal Holder {i}", "PERSON")
            elif i <= 45:
                entities[i] = GraphNode(i, f"PT Conglomerate Unit {i} Tbk", "ORGANIZATION", ticker=f"CG{i:02d}")
            elif i <= 47:
                entities[i] = GraphNode(i, f"Custodian Bank {i} S/A Nominee", "ORGANIZATION")
            elif i == 48:
                entities[i] = GraphNode(i, "Surabaya", "LOCATION")
            elif i == 49:
                entities[i] = GraphNode(i, "Reuters", "ORGANIZATION")
            else:
                entities[i] = GraphNode(i, "A.B.", "PERSON")

        seeds = [10, 11, 12, 13, 14]
        ksei_edges: List[KseiEdge] = []
        w_eff_edges: List[WeffEdge] = []
        comention_edges: List[ComentionEdge] = []

        for s in seeds:
            ksei_edges.append(KseiEdge(holder_id=6, target_id=s, stake_pct=55.0, holder_kind="controller"))
            ksei_edges.append(KseiEdge(holder_id=46, target_id=s, stake_pct=30.0, holder_kind="custodian"))
            ksei_edges.append(KseiEdge(holder_id=47, target_id=s, stake_pct=25.0, holder_kind="controller"))
        for p in range(1, 6):
            ksei_edges.append(KseiEdge(holder_id=p, target_id=6, stake_pct=20.0, holder_kind="controller"))
        for child in range(15, 35):
            parent = seeds[child % len(seeds)]
            ksei_edges.append(KseiEdge(holder_id=parent, target_id=child, stake_pct=25.0 + (child % 15), holder_kind="holder"))
            w_eff_edges.append(WeffEdge(holder_id=parent, target_id=child, effective_pct=0.10 + (child % 10) * 0.02, hop_count=2))
        for indirect in range(35, 46):
            parent = seeds[indirect % len(seeds)]
            w_eff_edges.append(WeffEdge(holder_id=parent, target_id=indirect, effective_pct=0.06 + (indirect % 5) * 0.01, hop_count=3))
        for s in seeds:
            for other in range(15, 51):
                comention_edges.append(ComentionEdge(entity_a=s, entity_b=other, weight=float(100 - other + (s % 3))))
        return seeds, entities, ksei_edges, w_eff_edges, comention_edges

    @pytest.mark.parametrize("rule", VALID_EXPANSION_RULES)
    def test_shuffled_inputs_produce_byte_identical_output_under_50ms(self, rule):
        seeds, entities, ksei, w_eff, comentions = self._build_50_entity_conglomerate()

        rng1 = random.Random(101)
        seeds_1 = list(seeds)
        ksei_1 = list(ksei)
        weff_1 = list(w_eff)
        com_1 = list(comentions)
        ent_items_1 = list(entities.items())
        for seq in (seeds_1, ksei_1, weff_1, com_1, ent_items_1):
            rng1.shuffle(seq)

        rng2 = random.Random(9999)
        seeds_2 = list(seeds)
        ksei_2 = list(ksei)
        weff_2 = list(w_eff)
        com_2 = list(comentions)
        ent_items_2 = list(entities.items())
        for seq in (seeds_2, ksei_2, weff_2, com_2, ent_items_2):
            rng2.shuffle(seq)

        # Warm one-time reference file caches outside the per-expansion latency measurement.
        expand_watch(
            seed_entity_ids=seeds,
            expansion_rule=rule,
            entities=entities,
            ksei_edges=ksei,
            w_eff_edges=w_eff,
            comention_edges=comentions,
        )

        t0 = time.perf_counter()
        res1 = expand_watch(
            seed_entity_ids=seeds_1,
            expansion_rule=rule,
            entities=dict(ent_items_1),
            ksei_edges=ksei_1,
            w_eff_edges=weff_1,
            comention_edges=com_1,
        )
        elapsed_ms_1 = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        res2 = expand_watch(
            seed_entity_ids=seeds_2,
            expansion_rule=rule,
            entities=dict(ent_items_2),
            ksei_edges=ksei_2,
            w_eff_edges=weff_2,
            comention_edges=com_2,
        )
        elapsed_ms_2 = (time.perf_counter() - t1) * 1000.0

        bytes1 = res1.to_canonical_json().encode("utf-8")
        bytes2 = res2.to_canonical_json().encode("utf-8")
        assert bytes1 == bytes2
        assert res1 == res2
        assert elapsed_ms_1 < 50.0, f"{rule} run 1 took {elapsed_ms_1:.2f} ms (>= 50 ms)"
        assert elapsed_ms_2 < 50.0, f"{rule} run 2 took {elapsed_ms_2:.2f} ms (>= 50 ms)"
        for item in res1.entities:
            assert isinstance(item, ExpandedEntity)
            assert item.entity_id not in (46, 47, 48, 49, 50)
