"""SYS-320 (#680, ADR-041): shared clean-graph filter, 9-ticker collision guard, and KSEI person-homonym guard."""
import csv
import json
from pathlib import Path

from newscrawler.core.clean_graph import (
    CLEAN_ENTITY_TYPES,
    COLLISION_TICKERS,
    KSEI_PERSON_HOMONYMS,
    GraphNode,
    can_join_ksei_person,
    evaluate_ksei_person_join,
    filter_idx_nodes,
    filter_nodes,
    is_idx_graph_node,
    is_ksei_person_guarded,
    is_verified_listed_entity,
)
from newscrawler.core.ticker_reference import COLLISIONS_TXT, COMPANIES_CSV

ROOT = Path(__file__).resolve().parents[2]
CREDITED_SOURCES_PATH = ROOT / "data" / "rail_eval" / "credited_sources.json"


def _load_listed_companies():
    with open(COMPANIES_CSV, encoding="utf-8", newline="") as f:
        return [
            (r["ticker"].strip().upper(), r["legal_name"].strip())
            for r in csv.DictReader(line for line in f if not line.lstrip().startswith("#"))
            if r.get("ticker") and not (r.get("delisting_date") or "").strip()
        ]


def _load_credited_sources():
    with open(CREDITED_SOURCES_PATH, encoding="utf-8") as f:
        return json.load(f)["sources"]


class TestAC1CleanGraphFilter:
    def test_clean_entity_types_uses_organization_never_org(self):
        assert CLEAN_ENTITY_TYPES == ("PERSON", "ORGANIZATION")
        assert "ORG" not in CLEAN_ENTITY_TYPES
        assert "LOCATION" not in CLEAN_ENTITY_TYPES

    def test_filter_nodes_drops_noise_and_keeps_all_valid_listed_orgs(self):
        listed = _load_listed_companies()
        assert len(listed) > 0
        non_collided = [(t, name) for t, name in listed if t not in COLLISION_TICKERS]
        assert len(non_collided) > 0

        noise_locations = [
            GraphNode(10001, "Jakarta", "LOCATION"),
            GraphNode(10002, "Indonesia", "LOCATION"),
            GraphNode(10003, "Surabaya", "LOCATION"),
        ]
        credited_entries = _load_credited_sources()
        noise_wires = [
            GraphNode(20000 + i, entry["name"], "ORGANIZATION")
            for i, entry in enumerate(credited_entries)
        ] + [
            GraphNode(29991, "Irna", "ORGANIZATION"),
            GraphNode(29992, "bloomberg", "ORGANIZATION"),
        ]
        noise_initials = [
            GraphNode(30001, "S", "PERSON"),
            GraphNode(30002, "MF", "PERSON"),
            GraphNode(30003, "A.B.", "PERSON"),
        ]
        noise_wrong_type = [
            GraphNode(40001, "PT Bank Central Asia Tbk", "ORG", ticker="BBCA"),
        ]
        valid_orgs = [
            GraphNode(50000 + i, f"PT {legal_name}", "ORGANIZATION", ticker=ticker)
            for i, (ticker, legal_name) in enumerate(non_collided)
        ]
        valid_persons = [
            GraphNode(60001, "Prajogo Pangestu", "PERSON"),
            GraphNode(60002, "Low Tuck Kwong", "PERSON"),
        ]

        all_nodes = (
            noise_locations
            + noise_wires
            + noise_initials
            + noise_wrong_type
            + valid_orgs
            + valid_persons
        )
        kept = filter_nodes(all_nodes)
        kept_ids = {n.entity_id for n in kept}

        noise_ids = {n.entity_id for n in noise_locations + noise_wires + noise_initials + noise_wrong_type}
        assert kept_ids.isdisjoint(noise_ids)

        kept_orgs = [n for n in kept if n.entity_type == "ORGANIZATION"]
        assert len(kept_orgs) == len(valid_orgs)
        assert len(kept_orgs) > 0
        assert {n.ticker for n in kept_orgs} == {t for t, _ in non_collided}
        assert {n.entity_id for n in valid_persons}.issubset(kept_ids)

    def test_filter_nodes_accepts_dict_rows(self):
        rows = [
            {"entity_id": 1, "name": "Jakarta", "entity_type": "LOCATION"},
            {"entity_id": 2, "name": "Reuters", "entity_type": "ORGANIZATION"},
            {"entity_id": 3, "name": "A.B.", "entity_type": "PERSON"},
            {"entity_id": 4, "name": "PT Bank Mandiri Tbk", "entity_type": "ORGANIZATION", "ticker": "BMRI"},
        ]
        kept = filter_nodes(rows)
        assert [r["entity_id"] for r in kept] == [4]


class TestAC2RuntimeCollisionAndEmitenGuards:
    def test_collision_tickers_cover_all_nine_live_collisions(self):
        expected = {"META", "NATO", "NASA", "KBRI", "PSSI", "TIFA", "TOBA", "MINA", "GOLD"}
        assert expected.issubset(COLLISION_TICKERS)

    def test_unverified_collision_rows_and_null_ticker_emiten_excluded_from_idx_graph(self):
        contaminated = [
            GraphNode(8182, "Meta", "ORGANIZATION", ticker="META", subtype="emiten"),
            GraphNode(41456, "NATO", "ORGANIZATION", ticker="NATO"),
            GraphNode(90001, "NASA", "ORGANIZATION", ticker="NASA"),
            GraphNode(90002, "KBRI", "ORGANIZATION", ticker="KBRI"),
            GraphNode(90003, "PSSI", "ORGANIZATION", ticker="PSSI"),
            GraphNode(90004, "Dokter Tifa", "PERSON", ticker="TIFA"),
            GraphNode(90005, "Tifa", "ORGANIZATION", ticker="TIFA"),
            GraphNode(90006, "Danau Toba", "ORGANIZATION", ticker="TOBA"),
            GraphNode(90007, "Mina", "ORGANIZATION", ticker="MINA"),
            GraphNode(90008, "Gold", "ORGANIZATION", ticker="GOLD"),
        ]
        null_ticker_emiten = [
            GraphNode(91001, "PT Unanchored Emiten Tbk", "ORGANIZATION", ticker=None, subtype="emiten"),
            GraphNode(91002, "PT Blank Ticker Tbk", "ORGANIZATION", ticker="", subtype="emiten"),
        ]
        verified_listed = [
            GraphNode(92001, "PT Nusantara Infrastructure Tbk", "ORGANIZATION", ticker="META"),
            GraphNode(92002, "PT Olympus Strategic Indonesia Tbk", "ORGANIZATION", ticker="NATO"),
            GraphNode(92003, "PT IMC Pelita Logistik Tbk", "ORGANIZATION", ticker="PSSI"),
            GraphNode(92004, "PT KDB Tifa Finance Tbk", "ORGANIZATION", ticker="TIFA"),
            GraphNode(92005, "PT TBS Energi Utama Tbk", "ORGANIZATION", ticker="TOBA"),
            GraphNode(92006, "PT Bank Central Asia Tbk", "ORGANIZATION", ticker="BBCA"),
        ]

        kept = filter_idx_nodes(contaminated + null_ticker_emiten + verified_listed)
        assert [n.entity_id for n in kept] == [n.entity_id for n in verified_listed]
        assert filter_nodes(contaminated + null_ticker_emiten + verified_listed, idx_only=True) == kept

        for node in contaminated + null_ticker_emiten:
            assert not is_idx_graph_node(node)
        for node in verified_listed:
            assert is_idx_graph_node(node)
            assert is_verified_listed_entity(node.name, node.ticker)

    def test_ticker_collisions_file_exists_and_is_not_modified_for_meta(self):
        lines = {
            ln.strip()
            for ln in COLLISIONS_TXT.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")
        }
        assert "META" not in lines
        assert "TIFA" not in lines


class TestAC3KseiPersonHomonymGuard:
    def test_known_homonyms_and_single_token_names_are_withheld(self):
        assert {"budi santoso", "rudi setiawan", "budi gunawan"}.issubset(KSEI_PERSON_HOMONYMS)
        for name in ("Budi Santoso", "Rudi Setiawan", "Budi Gunawan", "budi santoso"):
            assert is_ksei_person_guarded(name)
            decision = evaluate_ksei_person_join(name)
            assert not decision.allowed
            assert decision.reason == "homonym"
            assert not can_join_ksei_person(name)

        for single in ("Sudirman", "Hartono", "Hendra"):
            assert is_ksei_person_guarded(single)
            decision = evaluate_ksei_person_join(single)
            assert not decision.allowed
            assert decision.reason == "single_token"
            assert not can_join_ksei_person(single)

    def test_verified_principals_join_cleanly(self):
        for principal in ("Low Tuck Kwong", "Prajogo Pangestu", "Andi Syamsuddin Arsyad"):
            assert not is_ksei_person_guarded(principal)
            assert can_join_ksei_person(principal)
            assert evaluate_ksei_person_join(principal).allowed

    def test_guarded_names_lift_only_with_multi_word_legal_name_and_qid_or_controller(self):
        assert can_join_ksei_person("Budi Santoso", wikidata_qid="Q123456")
        assert can_join_ksei_person("Rudi Setiawan", verified_controller_match=True)
        assert can_join_ksei_person("Budi Gunawan", legal_name="Budi Gunawan", wikidata_qid="Q55555")

        assert not can_join_ksei_person("Budi Santoso", legal_name="Budi Santoso")
        assert not can_join_ksei_person("Budi Santoso", wikidata_qid="invalid")
        assert not can_join_ksei_person("Sudirman", wikidata_qid="Q99999")
        assert not can_join_ksei_person("Hartono", verified_controller_match=True)
        assert can_join_ksei_person("Sudirman", legal_name="Sudirman Said", wikidata_qid="Q99999")
        assert can_join_ksei_person("Hartono", legal_name="Robert Budi Hartono", verified_controller_match=True)
