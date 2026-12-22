"""SYS-345 (#718, ADR-055) frozen unit acceptance tests: shields (AC1), streaming builder vs naive reference (AC2),
hidden-path engine (AC3) and import / read-only-session hygiene (AC5). No DB, no network. AC4 is the live run."""
from __future__ import annotations

import ast
import importlib.util
import random
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Set

import numpy as np
import pytest

from newscrawler.core import general_network as gn

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILDER_PATH = REPO_ROOT / "scripts" / "build_general_network.py"
CORE_PATH = REPO_ROOT / "newscrawler" / "core" / "general_network.py"


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_general_network", BUILDER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------------------------- AC1
class TestAC1Shields:
    LOC5 = ["LOCATION"] * 5

    @pytest.mark.parametrize("headline,types", [
        ("Prakiraan Cuaca Jakarta Hari Ini", []),
        ("Traffic Update Tol Jagorawi Pagi Ini", []),
        ("Kondisi Perairan Lampung Hari Ini, Cek Tinggi Gelombang", []),
        ("Kaleidoskop KPK 2026", []),
        ("24 Daerah Darurat Kekeringan", LOC5),
    ])
    def test_noise_headlines_are_shielded(self, headline, types):
        assert gn.classify_article(headline, types) is not None

    @pytest.mark.parametrize("headline,types", [
        ("Raih Penghargaan Top 10 CEO BPR", ["PERSON", "ORGANIZATION"]),
        ("Perahu Terbalik Dihantam Gelombang Tinggi", ["LOCATION"]),
    ])
    def test_news_headlines_are_kept(self, headline, types):
        assert gn.classify_article(headline, types) is None

    def test_reasons_are_named(self):
        assert gn.classify_article("Prakiraan Cuaca Besok", []) == "weather"
        assert gn.classify_article("Traffic Update Pagi", []) == "traffic"
        assert gn.classify_article("Kaleidoskop 2026", []) == "recap"
        assert gn.classify_article("24 Daerah Darurat Kekeringan", self.LOC5) == "roll_call"

    def test_shield_b_thresholds(self):
        assert gn.classify_article("Rapat Besar", ["PERSON"] * 20) == "mega_list"
        assert gn.classify_article("Rapat Besar", ["PERSON"] * 19) is None
        assert gn.classify_article("Rapat Besar", ["LOCATION"] * 8 + ["PERSON"] * 8) == "loc_list"
        assert gn.classify_article("Rapat Besar", ["LOCATION"] * 7) is None
        # numeric roll-call needs the 5 LOCATIONs
        assert gn.classify_article("24 Daerah Darurat Kekeringan", ["LOCATION"] * 4) is None

    def test_v1_rules_stay(self):
        assert gn.classify_article("IHSG Menguat", ["ORGANIZATION"], event_type="market_movement") == "event_type"
        assert gn.classify_article("Daftar Emiten", ["ORGANIZATION"] * 6) == "org_list"


# --------------------------------------------------------------------------------------------- AC2
ANCHOR = date(2026, 12, 1)
OUTLETS = ["detik", "kompas", "tempo", "kontan"]
ENT_TYPES: Dict[int, str] = {}
CLUSTERS = [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16], [17, 18, 19, 20]]
for _c in CLUSTERS:
    for _i, _e in enumerate(_c):
        ENT_TYPES[_e] = ["PERSON", "ORGANIZATION", "LOCATION", "PERSON"][_i]
ENT_TYPES[100] = "LOCATION"   # Jakarta-like hub, in ~30% of articles
ENT_TYPES[101] = "PERSON"     # frequent person (mega-hub, kept as an endpoint)
for _e in range(30, 60):
    ENT_TYPES[_e] = "PERSON"


def _synthetic_articles() -> List[gn.Article]:
    rng = random.Random(7)
    out = []
    for sid in range(1, 901):
        age = rng.randrange(0, 89)
        posted = ANCHOR - timedelta(days=age)
        cluster = CLUSTERS[rng.randrange(len(CLUSTERS))]
        ents = set(rng.sample(cluster, rng.randrange(2, 5)))
        if rng.random() < 0.30:
            ents.add(100)
        if rng.random() < 0.20:
            ents.add(101)
        if rng.random() < 0.5:
            ents.add(rng.randrange(30, 60))
        headline = rng.choice(["Berita %d" % sid, "Kebijakan Baru %d" % sid, "Pembangunan %d" % sid])
        event_type = None
        if sid % 41 == 0:
            headline = "Prakiraan Cuaca Hari Ini %d" % sid
        elif sid % 53 == 0:
            event_type = "market_movement"
        out.append(gn.Article(sid, rng.choice(OUTLETS), tuple(sorted(ents)), event_type, headline, posted))
    return out


PARAMS = gn.GraphParams(mega_share=0.12)


def _naive_reference(articles, window_days, params):
    """Counts everything in dicts, one window at a time, from scratch."""
    kept = [a for a in articles
            if (ANCHOR - a.posted_at).days < window_days
            and gn.classify_article(a.headline, [ENT_TYPES.get(e, "PERSON") for e in a.entity_ids],
                                    a.event_type) is None]
    n = len(kept)
    df = Counter()
    for a in kept:
        df.update(set(a.entity_ids))
    hubs = {e for e, c in df.items() if ENT_TYPES.get(e) == "LOCATION" and c >= params.hub_share * n}
    pair_n, pair_out = Counter(), defaultdict(set)
    for a in kept:
        ids = sorted(e for e in set(a.entity_ids) if e not in hubs)
        for i, x in enumerate(ids):
            for y in ids[i + 1:]:
                pair_n[(x, y)] += 1
                pair_out[(x, y)].add(a.source)
    edges = {}
    for (x, y), c in pair_n.items():
        if c < params.min_articles or len(pair_out[(x, y)]) < params.min_outlets:
            continue
        v = float(gn.npmi_values(np.array([c]), np.array([df[x]]), np.array([df[y]]), n)[0])
        if v >= params.npmi_min:
            edges[(x, y)] = (c, float(np.float16(v)), len(pair_out[(x, y)]))
    deg = Counter()
    for (x, y) in edges:
        deg[x] += 1
        deg[y] += 1
    mega = {e for e in deg if df[e] >= params.mega_share * n}
    return n, edges, mega


def _check_window(net, ref, params):
    n, edges, mega = ref
    got = net.edge_list()
    assert set(got) == set(edges)
    for k, (c, v, o) in edges.items():
        gc, gv, go = got[k]
        assert gc == c and go == o
        assert float(gv) == v
    got_mega = {int(e) for e, m in zip(net.entity_id, net.mega) if m}
    assert got_mega == mega
    # Louvain labels: same function on the same non-mega subgraph, canonical order
    nodes = sorted(set(e for k in edges for e in k) - mega)
    sub = [(a, b, edges[(a, b)][1]) for (a, b) in sorted(edges) if a not in mega and b not in mega]
    labels = gn.louvain_labels(nodes, sub, seed=params.seed)
    for e, lab in zip(net.entity_id.tolist(), net.cluster.tolist()):
        if e in mega:
            assert lab == -1
        else:
            assert lab == labels[e]


class TestAC2StreamingBuilder:
    def test_streaming_matches_naive_and_checkpoint_replay_is_byte_identical(self, tmp_path):
        b = _load_builder()
        articles = _synthetic_articles()
        out1 = tmp_path / "run1"
        ckpt = tmp_path / "ckpt"
        manifest = b.build_network(b.InMemorySource(articles, ANCHOR), out1, ENT_TYPES, params=PARAMS,
                                   checkpoint_dir=ckpt, checkpoint_days=(60,))
        assert len(gn.WINDOWS) == 28
        for name, days in gn.WINDOWS:
            assert (out1 / ("%s.npz" % name)).exists(), name
            net = gn.load_window(out1, name)
            ref = _naive_reference(articles, days if days else 10 ** 9, PARAMS)
            assert manifest["windows"][name]["n_articles"] == ref[0]
            _check_window(net, ref, PARAMS)
        assert (out1 / "shielded.npz").exists() and (out1 / "manifest.json").exists()
        nonempty = [name for name, _ in gn.WINDOWS if gn.load_window(out1, name).edge_list()]
        assert len(nonempty) >= 3

        first = {p.name: p.read_bytes() for p in out1.glob("*.npz")}
        # a fresh run is byte-identical, and so is a re-run resumed from the day-60 checkpoint
        out2 = tmp_path / "run2"
        b.build_network(b.InMemorySource(articles, ANCHOR), out2, ENT_TYPES, params=PARAMS)
        assert {p.name: p.read_bytes() for p in out2.glob("*.npz")} == first
        for name in ("3m", "6m", "12m", "2y", "all"):
            (out1 / ("%s.npz" % name)).unlink()
        b.build_network(b.InMemorySource(articles, ANCHOR), out1, ENT_TYPES, params=PARAMS,
                        checkpoint_dir=ckpt, checkpoint_days=(60,), resume=True)
        assert {p.name: p.read_bytes() for p in out1.glob("*.npz")} == first

    def test_merge_pairs_is_a_sorted_in_place_union(self):
        b = _load_builder()
        st = b.PairState()
        k1 = np.array([5, 9, 20], dtype=np.int64)
        st.merge(k1, np.array([1, 2, 3], dtype=np.int32), np.array([1, 2, 4], dtype=np.uint64))
        st.merge(np.array([1, 9, 30], dtype=np.int64), np.array([4, 1, 1], dtype=np.int32),
                 np.array([8, 2, 1], dtype=np.uint64))
        assert st.keys.tolist() == [1, 5, 9, 20, 30]
        assert st.counts.tolist() == [4, 1, 3, 3, 1]
        assert st.masks.tolist() == [8, 1, 2, 4, 1]
        assert st.keys.dtype == np.int64 and st.counts.dtype == np.int32 and st.masks.dtype == np.uint64


# --------------------------------------------------------------------------------------------- AC3
def _net(edges, mega=(), types=None):
    ids = sorted({e for a, b, *_ in edges for e in (a, b)})
    return gn.GeneralNetwork.from_edges(ids, {i: "PERSON" for i in ids}, edges, mega=set(mega))


def _proofs(table):
    def fetch(nodes):
        return [set(table.get((min(a, b), max(a, b)), set())) for a, b in zip(nodes, nodes[1:])]
    return fetch


GOOD = {(1, 4): {10, 11}, (2, 4): {20, 21}, (1, 5): {30, 31}, (2, 5): {40, 41}}


class TestAC3HiddenPaths:
    def test_direct_edge(self):
        net = _net([(1, 2, 0.5, 4), (1, 4, 0.5, 4), (4, 2, 0.5, 4)])
        res = gn.find_path(net, 1, 2, _proofs({}))
        assert res.status == "direct" and res.nodes == [1, 2]

    def test_clean_two_hop_path_with_exclusive_proofs(self):
        net = _net([(1, 4, 0.5, 4), (4, 2, 0.5, 4)])
        res = gn.find_path(net, 1, 2, _proofs(GOOD))
        assert res.status == "path" and res.nodes == [1, 4, 2]
        assert len(res.hop_proofs) == 2 and all(len(p) >= 2 for p in res.hop_proofs)

    def test_mega_hub_is_never_a_middle_node_but_may_be_an_endpoint(self):
        edges = [(1, 3, 0.9, 9), (3, 2, 0.9, 9)]
        net = _net(edges, mega=[3])
        proofs = _proofs({(1, 3): {1, 2}, (2, 3): {3, 4}})
        assert gn.find_path(net, 1, 2, proofs).status == "no_clean_path"
        res = gn.find_path(net, 1, 3, proofs)
        assert res.status == "direct" and res.nodes == [1, 3]
        # a cheaper route through the hub loses to a dearer hub-free one
        net2 = _net(edges + [(1, 4, 0.3, 4), (4, 2, 0.3, 4)], mega=[3])
        res2 = gn.find_path(net2, 1, 2, _proofs(GOOD))
        assert res2.status == "path" and 3 not in res2.nodes
        # hub as the far end of a two-hop route
        net3 = _net([(1, 4, 0.5, 4), (4, 3, 0.5, 4)], mega=[3])
        res3 = gn.find_path(net3, 1, 3, _proofs({(1, 4): {1, 2}, (3, 4): {3, 4}}))
        assert res3.status == "path" and res3.nodes == [1, 4, 3]

    def test_hops_must_have_two_proofs_not_shared_with_another_hop(self):
        net = _net([(1, 4, 0.5, 4), (4, 2, 0.5, 4)])
        shared = {(1, 4): {10, 11, 12}, (2, 4): {12, 13}}     # hop 2 owns only {13}
        assert gn.find_path(net, 1, 2, _proofs(shared)).status == "no_clean_path"
        one = {(1, 4): {10}, (2, 4): {20, 21}}
        assert gn.find_path(net, 1, 2, _proofs(one)).status == "no_clean_path"

    def test_falls_back_to_the_next_candidate_path(self):
        edges = [(1, 4, 0.9, 9), (4, 2, 0.9, 9), (1, 5, 0.4, 4), (5, 2, 0.4, 4)]
        net = _net(edges)
        table = dict(GOOD)
        table[(1, 4)] = {10}                                   # best path is not provable
        res = gn.find_path(net, 1, 2, _proofs(table))
        assert res.status == "path" and res.nodes == [1, 5, 2]

    def test_no_route_and_unknown_nodes(self):
        net = _net([(1, 4, 0.5, 4), (6, 7, 0.5, 4)])
        assert gn.find_path(net, 1, 7, _proofs(GOOD)).status == "no_clean_path"
        assert gn.find_path(net, 1, 999, _proofs(GOOD)).status == "no_clean_path"

    def test_proofs_fetched_once_per_candidate_path(self):
        net = _net([(1, 4, 0.5, 4), (4, 2, 0.5, 4)])
        calls = []

        def fetch(nodes):
            calls.append(list(nodes))
            return _proofs(GOOD)(nodes)

        gn.find_path(net, 1, 2, fetch)
        assert calls == [[1, 4, 2]]

    def test_missing_window_loads_as_none_and_cache_is_lru_of_three(self, tmp_path):
        assert gn.load_window(tmp_path, "12m") is None
        cache = gn.WindowCache(tmp_path)
        assert cache.get("12m") is None
        net = _net([(1, 2, 0.5, 4)])
        for name in ("1m", "2m", "3m", "4m"):
            net.save(tmp_path / ("%s.npz" % name))
            assert cache.get(name) is not None
        assert cache.cached() == ["2m", "3m", "4m"]


# --------------------------------------------------------------------------------------------- AC5
FORBIDDEN = {"torch", "onnxruntime", "sentence_transformers", "sklearn", "transformers"}


def _imports(path):
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


class _FakeConn:
    def __init__(self):
        self.executed: List[str] = []
        self.autocommit = False

    def cursor(self, *a, **k):
        conn = self

        class Cur:
            def execute(self, sql, *args):
                conn.executed.append(" ".join(sql.split()))

            def close(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *e):
                return False
        return Cur()


class TestAC5Hygiene:
    def test_no_ml_imports(self):
        for path in (CORE_PATH, BUILDER_PATH):
            assert not (_imports(path) & FORBIDDEN), path

    def test_open_readonly_sets_read_only_and_jit_off_before_anything_else(self):
        conn = _FakeConn()
        out = gn.open_readonly(lambda: conn)
        assert out is conn
        text = " | ".join(conn.executed).lower()
        assert "transaction read only" in text and "jit = off" in text
        assert conn.executed[0].lower().startswith("set session characteristics as transaction read only")

    def test_every_connect_call_goes_through_open_readonly(self):
        for path in (CORE_PATH, BUILDER_PATH):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
                for call in [c for c in ast.walk(fn) if isinstance(c, ast.Call)]:
                    f = call.func
                    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                    if name == "connect":
                        assert fn.name == "open_readonly", "%s:%s calls connect() outside open_readonly" % (path.name, fn.name)
            src = path.read_text(encoding="utf-8")
            assert not re.search(r"\b(INSERT INTO|DELETE FROM|UPDATE \w+ SET|DROP TABLE|CREATE TABLE|ALTER TABLE|TRUNCATE)\b", src), path
