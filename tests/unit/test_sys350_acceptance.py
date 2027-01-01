"""SYS-350 (#724, ADR-056) frozen unit acceptance tests: the deterministic alias map (AC1, AC2), the builder over a
fixture canon.npz (AC3) and the /api/jaringan entity search + path over it (AC4). No DB, no network. AC5 is the live run.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import ast
import importlib.util
import random
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List

import numpy as np
import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import entity_canon as ec
from newscrawler.core import general_network as gn
from newscrawler.web import jaringan

REPO = Path(__file__).resolve().parents[2]
BUILDER_PATH = REPO / "scripts" / "build_general_network.py"
CANON_SCRIPT = REPO / "scripts" / "build_entity_canon.py"


def E(i, name, typ="PERSON", m=0, ticker=None):
    return ec.Entity(i, name, typ, m, ticker)


# ------------------------------------------------------------------------------------------ rule fixtures
RULE_ENTITIES = [
    # rule 1: the reviewed seed list
    E(1, "Garibaldi Thohir", m=500), E(2, "Garibaldi (Boy) Thohir", m=300), E(3, "Boy Thohir", m=100),
    E(4, "Andi Syamsuddin Arsyad", m=50), E(5, "Haji Isam", m=80),
    E(6, "R Budi Hartono", m=40), E(7, "Robert Budi Hartono", m=40),
    E(8, "Danantara", "ORGANIZATION", 90), E(9, "Danantara Indonesia", "ORGANIZATION", 120),
    E(10, "Pegadaian", "ORGANIZATION", 30), E(11, "PT Pegadaian (Persero)", "ORGANIZATION", 70),
    E(12, "Djarum", "ORGANIZATION", 60), E(13, "PT Djarum", "ORGANIZATION", 20),
    # rule 2: an entity_aliases row that names another live entity
    E(20, "United States", "LOCATION", 900), E(21, "Amerika Serikat", "LOCATION", 400),
    # rule 3: organisations
    E(30, "Bank Rakyat Indonesia", "ORGANIZATION", 700),
    E(31, "PT Bank Rakyat Indonesia (Persero) Tbk", "ORGANIZATION", 900, "BBRI"),
    E(32, "Badan Usaha Milik Negara (BUMN)", "ORGANIZATION", 50), E(33, "Badan Usaha Milik Negara", "ORGANIZATION", 60),
    E(34, "PT Telkom Indonesia", "ORGANIZATION", 10), E(35, "Telkom Indonesia", "ORGANIZATION", 10),
    # rule 4: persons
    E(40, "Prof. Dr. Sri Mulyani Indrawati", m=100), E(41, "Sri Mulyani Indrawati", m=500),
    E(42, "Basuki Tjahaja (Ahok) Purnama", m=100), E(43, "Basuki Tjahaja Purnama", m=300),
]
RULE_ALIASES = [("Amerika Serikat", 20)]
EXPECTED = {1: 1, 2: 1, 3: 1, 4: 5, 5: 5, 6: 6, 7: 6, 8: 9, 9: 9, 10: 11, 11: 11, 12: 12, 13: 12, 20: 20, 21: 20,
            30: 31, 31: 31, 32: 33, 33: 33, 34: 34, 35: 34, 40: 41, 41: 41, 42: 43, 43: 43}


def _build(entities, aliases=(), ksei=None, **kw):
    return ec.build_canon(list(entities), list(aliases), ksei, **kw)


class TestAC1Determinism:
    def test_each_pair_maps_to_the_most_mentioned_member_ties_lowest_id(self):
        got = _build(RULE_ENTITIES, RULE_ALIASES)
        for alias, canon in EXPECTED.items():
            assert got[alias] == canon, (alias, got.get(alias), canon)

    def test_every_canonical_id_maps_to_itself(self):
        got = _build(RULE_ENTITIES, RULE_ALIASES)
        assert got
        for canon in set(got.values()):
            assert got[canon] == canon

    def test_shuffled_input_gives_the_same_map_and_byte_identical_files(self, tmp_path):
        ents, als = list(RULE_ENTITIES), list(RULE_ALIASES) + [("Haji Isam", 4)]
        first = _build(ents, als)
        ec.write_canon(tmp_path / "a" / "canon.npz", first)
        for seed in (1, 2, 3):
            rng = random.Random(seed)
            shuffled = ents[:]
            rng.shuffle(shuffled)
            again = _build(shuffled, als[::-1])
            assert again == first
            ec.write_canon(tmp_path / ("b%d" % seed) / "canon.npz", again)
            assert (tmp_path / ("b%d" % seed) / "canon.npz").read_bytes() == (tmp_path / "a" / "canon.npz").read_bytes()

    def test_write_then_load_round_trips(self, tmp_path):
        got = _build(RULE_ENTITIES, RULE_ALIASES)
        ec.write_canon(tmp_path / "canon.npz", got)
        canon = ec.load_canon(tmp_path / "canon.npz")
        assert {a: canon.map(a) for a in got} == got
        assert canon.map(999999) == 999999            # an id the map does not know is its own canonical
        assert list(canon.map_array(np.array([2, 999999, 21], dtype=np.int64))) == [1, 999999, 20]


# ------------------------------------------------------------------------------------------- refused merges
def _distinct(got, *ids):
    canon = [got.get(i, i) for i in ids]
    assert len(set(canon)) == len(canon), dict(zip(ids, canon))


class TestAC2Refusals:
    def test_listed_non_pairs_stay_apart(self):
        ents = RULE_ENTITIES + [
            E(50, "Erick Thohir", m=400),
            E(51, "Robert Budi", m=5), E(52, "Michael Budi Hartono", m=5), E(53, "Agustinus Budi", m=5),
            E(54, "Budi Hartono", m=9),
            E(55, "Muhammad Rizky (Rizky Billar)", m=5), E(56, "Muhammad Rizky", m=9),
            E(57, "Danantara Asset Management", "ORGANIZATION", 5),
            E(58, "Danantara Investment Management", "ORGANIZATION", 5),
            E(59, "PB Djarum", "ORGANIZATION", 5),
            E(60, "PT DSI", "ORGANIZATION", 5), E(61, "DSI", "ORGANIZATION", 5),
        ]
        got = _build(ents, RULE_ALIASES)
        _distinct(got, 1, 50)
        _distinct(got, 6, 51, 52, 53, 54)
        _distinct(got, 55, 56)
        _distinct(got, 9, 57, 58)
        _distinct(got, 12, 59)
        _distinct(got, 60, 61)

    def test_two_tickers_are_never_merged(self):
        got = _build([E(62, "PT Alfa Beta Gamma Tbk", "ORGANIZATION", 5, "ABGA"),
                      E(63, "Alfa Beta Gamma", "ORGANIZATION", 9, "ABGB")])
        _distinct(got, 62, 63)

    def test_one_ticker_does_not_block_a_merge(self):
        got = _build([E(62, "PT Alfa Beta Gamma Tbk", "ORGANIZATION", 5, "ABGA"),
                      E(63, "Alfa Beta Gamma", "ORGANIZATION", 9)])
        assert got[62] == got[63] == 63

    def test_two_types_are_never_merged(self):
        got = _build([E(64, "Sinar Mas Indonesia", "ORGANIZATION", 5), E(65, "Sinar Mas Indonesia", "LOCATION", 9)])
        _distinct(got, 64, 65)

    def test_both_sides_holding_ksei_rows_of_one_issuer_are_never_merged(self):
        ents = [E(66, "PT Mega Holding Utama", "ORGANIZATION", 5), E(67, "Mega Holding Utama (MHU)", "ORGANIZATION", 9),
                E(68, "PT Cahaya Terang Abadi", "ORGANIZATION", 5), E(69, "Cahaya Terang Abadi", "ORGANIZATION", 9)]
        got = _build(ents, ksei={66: {900}, 67: {900}, 68: {900}, 69: {901}})
        _distinct(got, 66, 67)
        assert got[68] == got[69] == 69                  # KSEI rows of two different issuers do not block

    def test_ksei_person_homonyms_are_never_merged(self):
        ents = [E(70, "Ahmad Budi Santoso", m=5), E(71, "Pak Ahmad Budi Santoso", m=9)]
        assert _build(ents)[70] == _build(ents)[71] == 71
        got = _build(ents, homonyms=frozenset({"ahmad budi santoso"}))
        _distinct(got, 70, 71)
        assert ec.KSEI_PERSON_HOMONYMS                         # the production default is the SYS-338 list

    @pytest.mark.parametrize("a,b", [
        ("Joko Widodo", "Bapak Joko Widodo"),                  # two-word person
        ("Pak Ahmad Fauzi 007", "Ahmad Fauzi 007"),            # digits
        ("Kapolri Listyo Sigit Prabowo", "Pak Kapolri Listyo Sigit Prabowo"),   # office first word
    ])
    def test_person_guards(self, a, b):
        _distinct(_build([E(80, a, m=5), E(81, b, m=9)]), 80, 81)

    @pytest.mark.parametrize("a,b", [("Gojek", "PT Gojek"), ("PT Telkom", "Telkom")])
    def test_one_word_organisations_outside_the_seed_list_stay_apart(self, a, b):
        _distinct(_build([E(82, a, "ORGANIZATION", 5), E(83, b, "ORGANIZATION", 9)]), 82, 83)

    def test_building_the_map_writes_nothing(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _build(RULE_ENTITIES, RULE_ALIASES)
        assert list(tmp_path.iterdir()) == []
        src = (REPO / "newscrawler" / "core" / "entity_canon.py").read_text(encoding="utf-8")
        assert not re.search(r"\b(INSERT INTO|DELETE FROM|UPDATE \w+ SET|DROP TABLE|CREATE TABLE|ALTER TABLE|TRUNCATE|psycopg2)\b", src)

    def test_the_standalone_script_is_read_only_and_apart_from_the_network_builder(self):
        src = CANON_SCRIPT.read_text(encoding="utf-8")
        assert not re.search(r"\b(INSERT INTO|DELETE FROM|UPDATE \w+ SET|DROP TABLE|CREATE TABLE|ALTER TABLE|TRUNCATE)\b", src)
        tree = ast.parse(src)
        for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
            for call in [c for c in ast.walk(fn) if isinstance(c, ast.Call)]:
                f = call.func
                name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                if name == "connect":
                    pytest.fail("%s calls connect() directly; use general_network.open_readonly" % fn.name)
        assert "open_readonly" in src


# ------------------------------------------------------------------------------------------------- AC3
ANCHOR = date(2026, 12, 1)
OUTLETS = ["detik", "kompas", "tempo"]
PARAMS = gn.GraphParams(mega_share=0.12)
TYPES: Dict[int, str] = {10: "PERSON", 11: "PERSON", 12: "ORGANIZATION", 13: "PERSON", 20: "PERSON", 21: "PERSON",
                         30: "PERSON"}
CANON_MAP = {10: 10, 11: 10}


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_general_network", BUILDER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _articles() -> List[gn.Article]:
    out = []
    for sid in range(1, 101):
        if sid <= 6:
            ents = (10, 11, 12)          # one article naming two aliases of one entity (10, 11) and entity 12
        elif sid <= 9:
            ents = (12, 13)
        elif sid <= 12:
            ents = (20, 21)
        else:
            ents = (30,)
        out.append(gn.Article(sid, OUTLETS[sid % 3], ents, None, "Berita %d" % sid, ANCHOR - timedelta(days=sid)))
    return out


def _build_net(tmp_path, name, with_canon):
    b = _load_builder()
    out = tmp_path / name
    out.mkdir()
    if with_canon:
        ec.write_canon(out / "canon.npz", CANON_MAP)
    manifest = b.build_network(b.InMemorySource(_articles(), ANCHOR), out, TYPES, params=PARAMS)
    return out, manifest


class TestAC3Builder:
    def test_baseline_without_canon_has_the_self_edge(self, tmp_path):
        out, manifest = _build_net(tmp_path, "plain", False)
        edges = gn.load_window(out, "12m").edge_list()
        assert (10, 11) in edges and (11, 12) in edges
        assert "self_edges_before" not in manifest["windows"]["12m"]

    def test_an_article_naming_two_aliases_counts_once_and_no_edge_joins_an_entity_to_itself(self, tmp_path):
        out, manifest = _build_net(tmp_path, "canon", True)
        net = gn.load_window(out, "12m")
        edges = net.edge_list()
        assert 11 not in {int(e) for e in net.entity_id}
        assert all(a != b for a, b in edges)
        assert edges[(10, 12)][0] == 6                       # six articles, not twelve
        assert (10, 11) not in edges and (11, 12) not in edges
        win = manifest["windows"]["12m"]
        assert win["self_edges_before"] >= 1 and win["self_edges_after"] == 0
        assert win["nodes_folded"] == 1                      # node 11 stood in the unmapped network

    def test_the_canon_build_is_deterministic_and_resumes_byte_identical(self, tmp_path):
        b = _load_builder()
        first, _ = _build_net(tmp_path, "one", True)
        ref = {p.name: p.read_bytes() for p in first.glob("*.npz")}
        assert "canon.npz" in ref
        second, _ = _build_net(tmp_path, "two", True)
        assert {p.name: p.read_bytes() for p in second.glob("*.npz")} == ref
        ckpt = tmp_path / "ckpt"
        third = tmp_path / "three"
        third.mkdir()
        ec.write_canon(third / "canon.npz", CANON_MAP)
        b.build_network(b.InMemorySource(_articles(), ANCHOR), third, TYPES, params=PARAMS, checkpoint_dir=ckpt,
                        checkpoint_days=(60,))
        for nm in ("3m", "6m", "12m", "all"):
            (third / ("%s.npz" % nm)).unlink()
        b.build_network(b.InMemorySource(_articles(), ANCHOR), third, TYPES, params=PARAMS, checkpoint_dir=ckpt,
                        checkpoint_days=(60,), resume=True)
        assert {p.name: p.read_bytes() for p in third.glob("*.npz")} == ref

    def test_the_report_carries_the_self_edge_and_folded_counts(self):
        src = BUILDER_PATH.read_text(encoding="utf-8")
        for key in ("self_edges_before", "self_edges_after", "nodes_folded"):
            assert key in src


# ------------------------------------------------------------------------------------------------- AC4
WNAMES = {5000: "Andi Syamsuddin Arsyad", 5001: "Haji Isam", 5002: "Andi Syamsuddin", 6000: "Bank Alpha",
          6001: "Bank Beta", 7000: "Yayasan Gamma"}
WTYPES = {5000: "PERSON", 5001: "PERSON", 5002: "PERSON", 6000: "ORGANIZATION", 6001: "ORGANIZATION",
          7000: "ORGANIZATION"}
OTHERS = [(7100 + i, "Haji Isam Rekan %02d" % i, "PERSON") for i in range(14)]
FOLLOW = [(5001, "Haji Isam", "PERSON"), (5000, "Andi Syamsuddin Arsyad", "PERSON"), (5002, "Haji Isam Andi", "PERSON"),
          (5001, "Haji Isam", "PERSON")] + OTHERS
PROOFS = {(5000, 6000): {1, 2, 3}, (6000, 6001): {4, 5}, (6001, 7000): {6, 7}}


class SearchDB:
    def __init__(self, rows):
        self.rows, self.limits = rows, []

    def names(self, ids):
        return {int(i): WNAMES.get(int(i), "Entitas %d" % int(i)) for i in ids}

    def proofs(self, nodes, shielded):
        return [set(PROOFS.get((min(u, v), max(u, v)), set())) for u, v in zip(nodes[:-1], nodes[1:])]

    def headlines(self, sitemap_ids):
        return {int(s): ("Judul %d" % int(s), "KONTAN", "https://berita.example/%d" % int(s)) for s in sitemap_ids}

    def search(self, prefix, limit):
        self.limits.append(limit)
        return list(self.rows[:limit])


def _write_net(directory):
    ids = [5000, 6000, 6001, 7000]
    edges = [(5000, 6000, 0.7, 5, 3), (6000, 6001, 0.6, 5, 3), (6001, 7000, 0.6, 5, 3)]
    gn.GeneralNetwork.from_edges(ids, WTYPES, edges, cluster={i: 0 for i in ids}).save(directory / "12m.npz")
    np.savez(directory / "shielded.npz", sitemap_id=np.array([], dtype=np.int64))
    ec.write_canon(directory / "canon.npz", {5000: 5000, 5001: 5000, 5002: 5000})


def _client(monkeypatch, directory, db):
    svc = jaringan.JaringanService(directory, db)
    monkeypatch.setattr(app_mod, "_get_jaringan_service", lambda: svc)
    monkeypatch.setattr(app_mod, "_shell_context", lambda stats=None: {
        "latest_edition_date": None, "active_portals": 5, "total_portals": 6})
    return TestClient(app_mod.app)


class TestAC4Web:
    def test_search_shows_the_canonical_once_with_the_matched_alias_and_still_fills_12(self, monkeypatch, tmp_path):
        _write_net(tmp_path)
        db = SearchDB(FOLLOW)
        r = _client(monkeypatch, tmp_path, db).get("/api/jaringan/entities?q=haji isam&lang=id")
        assert r.status_code == 200
        rows = r.json()
        ids = [int(x["id"]) for x in rows]
        assert len(rows) == 12 and len(set(ids)) == 12
        assert ids.count(5000) == 1 and not ({5001, 5002} & set(ids))
        hit = rows[ids.index(5000)]
        assert hit["name"] == "Andi Syamsuddin Arsyad" and hit["matched"] == "Haji Isam"
        assert hit["type"] == "PERSON" and hit["lang"] == "id"
        assert max(db.limits) > 12                           # it over-fetches so repeats do not eat the 12 slots

    def test_search_names_the_canonical_when_only_an_alias_matched(self, monkeypatch, tmp_path):
        _write_net(tmp_path)
        db = SearchDB([(5001, "Haji Isam", "PERSON")] + OTHERS)
        rows = _client(monkeypatch, tmp_path, db).get("/api/jaringan/entities?q=haji isam&lang=id").json()
        first = rows[0]
        assert int(first["id"]) == 5000 and first["name"] == "Andi Syamsuddin Arsyad" and first["matched"] == "Haji Isam"
        assert len(rows) == 12

    def test_two_aliases_of_one_entity_are_no_clean_path_with_http_200(self, monkeypatch, tmp_path):
        _write_net(tmp_path)
        c = _client(monkeypatch, tmp_path, SearchDB([]))
        for a, z in ((5001, 5002), (5001, 5000), (5000, 5002)):
            r = c.get("/api/jaringan/path?a=%d&z=%d&w=12m&lang=id" % (a, z))
            assert r.status_code == 200
            body = r.json()
            assert body["status"] == "no_clean_path" and body["hops"] == [] and body["nodes"] == []

    def test_an_alias_endpoint_resolves_to_its_canonical_node(self, monkeypatch, tmp_path):
        _write_net(tmp_path)
        c = _client(monkeypatch, tmp_path, SearchDB([]))
        body = c.get("/api/jaringan/path?a=5001&z=7000&w=12m&lang=id").json()
        assert body["status"] == "hidden_path"
        assert [int(n["id"]) for n in body["nodes"]] == [5000, 6000, 6001, 7000]

    def test_without_canon_the_search_row_shape_is_unchanged(self, monkeypatch, tmp_path):
        _write_net(tmp_path)
        (tmp_path / "canon.npz").unlink()
        db = SearchDB(FOLLOW)
        rows = _client(monkeypatch, tmp_path, db).get("/api/jaringan/entities?q=haji isam&lang=id").json()
        assert len(rows) == 12 and set(rows[0]) == {"id", "name", "type", "lang"}
