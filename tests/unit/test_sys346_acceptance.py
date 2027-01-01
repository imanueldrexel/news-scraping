"""SYS-346 (#719): the /jaringan Canvas explorer and its four JSON APIs over the SYS-345 network (ADR-055).

AC1  /api/jaringan/slice and /path over fixture npz windows (1m, 12m, all) match the SYS-345 engine; a mega-hub
     is never a middle node; an unreachable pair is `no_clean_path` with HTTP 200.
AC2  copy parity (id | en) for every new JARINGAN_* key, no Indonesian chrome left in en, entity names and
     headlines carry lang="id", the cache never crosses languages.
AC5  /api/jaringan/entities?q= : < 2 characters is [], a 2-character prefix returns <= 12 clean P/O/L entities
     from the whole DB, not only the loaded window.
AC3 / AC4 are live runs (check_jaringan_p95.py / verify_web.py smoke --lang both); here only their options and
page kind are checked.
No DB, no network: the service is wired to a fake DB; the real one is only exercised through a recording
connection that proves its session is read-only with jit off.
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Set

import numpy as np
import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import general_network as gn
from newscrawler.core import web_copy as copy_id
from newscrawler.core import web_copy_en as copy_en
from newscrawler.web import i18n, jaringan
from tests.unit.test_sys344_acceptance import (
    ALLOWED_IDENTICAL, _ID_CHROME_WORDS, _SQL, _id_chrome_leaks, _public, _string_literals, _strings,
)

REPO = Path(__file__).resolve().parents[2]
WEB = REPO / "newscrawler" / "web"
WINDOW_NAMES = [name for name, _ in gn.WINDOWS]

# ------------------------------------------------------------------------------------------ fixture network
TYPES: Dict[int, str] = {
    1: "PERSON", 2: "ORGANIZATION", 3: "LOCATION", 4: "PERSON", 5: "PERSON", 6: "ORGANIZATION",
    7: "PERSON", 100: "LOCATION", 200: "PERSON", 201: "ORGANIZATION",
}
NAMES: Dict[int, str] = {
    1: "Joko Widodo", 2: "Bank Indonesia", 3: "Jakarta", 4: "Prabowo Subianto", 5: "Sri Mulyani",
    6: "Telkom Indonesia", 7: "Gibran Rakabuming", 100: "Indonesia", 200: "Erick Thohir", 201: "Danantara",
}
SHIELDED = {900, 901}

# edges: (entity_a, entity_b, npmi, shared articles, outlets); each undirected edge once
EDGES_12M = [
    (1, 2, 0.80, 9, 4), (2, 3, 0.70, 8, 4), (3, 4, 0.60, 7, 3),
    (1, 100, 0.90, 30, 5), (4, 100, 0.90, 30, 5),      # a tempting shortcut through the mega-hub
    (5, 100, 0.50, 12, 3), (6, 100, 0.50, 12, 3),      # 5 and 6 meet only through the mega-hub
    (200, 201, 0.50, 4, 2),
]
CLUSTER_12M = {1: 0, 2: 0, 3: 0, 4: 0, 5: 1, 6: 1, 200: 2, 201: 2}
EDGES_1M = [(1, 2, 0.80, 3, 2), (2, 3, 0.70, 3, 2), (1, 100, 0.90, 9, 3)]
CLUSTER_1M = {1: 0, 2: 0, 3: 0}
EDGES_ALL = EDGES_12M + [(3, 5, 0.40, 3, 2), (7, 6, 0.40, 3, 2)]
CLUSTER_ALL = {**CLUSTER_12M, 7: 1}

# per hop (entity_a < entity_b): the articles that mention both; 900 is shielded and must never be a proof
PROOFS: Dict[tuple, Set[int]] = {
    (1, 2): {11, 12, 13, 900}, (2, 3): {21, 22, 23}, (3, 4): {31, 32},
    (3, 5): {41}, (1, 100): {51, 52}, (4, 100): {61, 62},
}


def _write_windows(directory: Path) -> None:
    def make(entities, edges, cluster, mega):
        return gn.GeneralNetwork.from_edges(entities, TYPES, edges, mega=mega, cluster=cluster)

    make([1, 2, 3, 100], EDGES_1M, CLUSTER_1M, [100]).save(directory / "1m.npz")
    make([1, 2, 3, 4, 5, 6, 100, 200, 201], EDGES_12M, CLUSTER_12M, [100]).save(directory / "12m.npz")
    make([1, 2, 3, 4, 5, 6, 7, 100, 200, 201], EDGES_ALL, CLUSTER_ALL, [100]).save(directory / "all.npz")
    np.savez(directory / "shielded.npz", sitemap_id=np.array(sorted(SHIELDED), dtype=np.int64))
    (directory / "manifest.json").write_text(json.dumps({"rule_version": gn.RULE_VERSION, "anchor": "2026-12-01"}))


SEARCH_ROWS = [(500 + i, "Bank Fixture %02d" % i, ["PERSON", "ORGANIZATION", "LOCATION"][i % 3]) for i in range(15)] + [
    (700, "Bank Kartu", "PRODUCT"), (701, "Bank Run 2026", "EVENT"), (999, "Jakarta Pusat", "LOCATION")]


class FakeDB:
    """What the service needs from Postgres. The real one is PostgresJaringanDB."""

    def __init__(self):
        self.names_calls: List[tuple] = []
        self.proof_calls: List[tuple] = []
        self.search_calls: List[tuple] = []
        self.seen_shielded: Set[int] = set()

    def names(self, entity_ids):
        self.names_calls.append(tuple(sorted(entity_ids)))
        return {int(i): NAMES.get(int(i), "Entitas %d" % int(i)) for i in entity_ids}

    def proofs(self, nodes, shielded):
        self.proof_calls.append(tuple(nodes))
        self.seen_shielded = set(shielded)
        out = []
        for u, v in zip(nodes[:-1], nodes[1:]):
            out.append({int(s) for s in PROOFS.get((min(u, v), max(u, v)), set()) if int(s) not in set(shielded)})
        return out

    def headlines(self, sitemap_ids):
        return {int(s): ("Judul berita %d" % int(s), "KONTAN", "https://berita.example/%d" % int(s))
                for s in sitemap_ids}

    def search(self, prefix, limit):
        self.search_calls.append((prefix, limit))
        return list(SEARCH_ROWS)           # ignores the limit and the types on purpose: the service enforces both


@pytest.fixture
def net_dir(tmp_path):
    _write_windows(tmp_path)
    return tmp_path


@pytest.fixture
def db():
    return FakeDB()


def _wire(monkeypatch, directory, db):
    svc = jaringan.JaringanService(directory, db)
    monkeypatch.setattr(app_mod, "_get_jaringan_service", lambda: svc)
    monkeypatch.setattr(app_mod, "_shell_context", lambda stats=None: {
        "latest_edition_date": None, "active_portals": 5, "total_portals": 6})
    return TestClient(app_mod.app)


@pytest.fixture
def client(monkeypatch, net_dir, db):
    return _wire(monkeypatch, net_dir, db)


def _get(client, path, lang="id"):
    sep = "&" if "?" in path else "?"
    return client.get("%s%slang=%s" % (path, sep, lang))


def _ids(items):
    return [int(n["id"]) for n in items]


# --------------------------------------------------------------------------------------------- AC1
class TestAC1SliceAndPath:
    @pytest.mark.parametrize("window", ["1m", "12m", "all"])
    def test_slice_matches_the_engine(self, client, net_dir, window):
        net = gn.load_window(net_dir, window)
        r = _get(client, "/api/jaringan/slice?w=%s&limit=100" % window)
        assert r.status_code == 200
        data = r.json()
        assert data["window"] == window
        nodes = {int(n["id"]): n for n in data["nodes"]}
        assert set(nodes) == {int(e) for e in net.entity_id}
        for i, ent in enumerate(net.entity_id):
            n = nodes[int(ent)]
            assert n["cluster"] == int(net.cluster[i])
            assert n["mega"] is bool(net.mega[i])
            assert n["degree"] == int(net.degree[i])
            assert n["type"] == TYPES[int(ent)]
            assert n["name"] == NAMES[int(ent)]
            assert n["x"] == pytest.approx(float(net.xy[i][0]), abs=1e-3)
            assert n["y"] == pytest.approx(float(net.xy[i][1]), abs=1e-3)
        got_edges = {(min(int(e["a"]), int(e["b"])), max(int(e["a"]), int(e["b"]))): e for e in data["edges"]}
        want_edges = net.edge_list()
        assert set(got_edges) == set(want_edges)
        for key, (shared, npmi, _outlets) in want_edges.items():
            assert got_edges[key]["n"] == shared
            assert got_edges[key]["npmi"] == pytest.approx(float(npmi), abs=1e-3)

    def test_the_three_windows_differ_and_the_mega_hub_is_flagged(self, client):
        sizes = {w: len(_get(client, "/api/jaringan/slice?w=%s" % w).json()["nodes"]) for w in ("1m", "12m", "all")}
        assert sizes == {"1m": 4, "12m": 9, "all": 10}
        nodes = {n["id"]: n for n in _get(client, "/api/jaringan/slice?w=12m").json()["nodes"]}
        assert nodes[100]["mega"] is True and nodes[100]["cluster"] == -1
        assert all(nodes[i]["mega"] is False for i in nodes if i != 100)

    def test_windows_list_has_28_in_engine_order_with_labels(self, client):
        data = _get(client, "/api/jaringan/slice?w=12m").json()
        assert [w["name"] for w in data["windows"]] == WINDOW_NAMES and len(WINDOW_NAMES) == 28
        assert all(w["label"] for w in data["windows"])

    def test_cluster_summaries_cover_the_whole_window(self, client):
        data = _get(client, "/api/jaringan/slice?w=12m&limit=2").json()
        assert {c["id"]: c["size"] for c in data["clusters"]} == {0: 4, 1: 2, 2: 2}      # the mega-hub is in none
        assert all(c["top"] for c in data["clusters"])

    def test_limit_keeps_the_highest_degree_nodes(self, client, net_dir):
        net = gn.load_window(net_dir, "12m")
        data = _get(client, "/api/jaringan/slice?w=12m&limit=3").json()
        assert len(data["nodes"]) == 3
        deg = {int(e): int(net.degree[i]) for i, e in enumerate(net.entity_id)}
        kept = set(_ids(data["nodes"]))
        assert min(deg[i] for i in kept) >= max(deg[i] for i in deg if i not in kept)
        for e in data["edges"]:
            assert int(e["a"]) in kept and int(e["b"]) in kept

    def test_cluster_spotlight_and_type_toggles(self, client):
        spot = _get(client, "/api/jaringan/slice?w=12m&cluster=0").json()
        assert set(_ids(spot["nodes"])) == {1, 2, 3, 4}
        assert {(min(int(e["a"]), int(e["b"])), max(int(e["a"]), int(e["b"]))) for e in spot["edges"]} == {
            (1, 2), (2, 3), (3, 4)}
        no_loc = _get(client, "/api/jaringan/slice?w=12m&types=P,O").json()
        assert not ({3, 100} & set(_ids(no_loc["nodes"])))
        assert all(n["type"] in ("PERSON", "ORGANIZATION") for n in no_loc["nodes"])
        assert all(int(e["a"]) not in (3, 100) and int(e["b"]) not in (3, 100) for e in no_loc["edges"])

    def test_unknown_window_falls_back_to_12m_and_missing_data_is_not_a_500(self, client, monkeypatch, tmp_path, db):
        assert _get(client, "/api/jaringan/slice?w=nope").json()["window"] == "12m"
        empty = _wire(monkeypatch, tmp_path / "absent", db)
        r = _get(empty, "/api/jaringan/slice?w=12m")
        assert r.status_code == 200 and r.json()["nodes"] == [] and r.json()["available"] is False
        assert _get(empty, "/jaringan").status_code == 200

    def test_hidden_path_has_two_proof_headlines_per_hop_and_skips_the_mega_hub(self, client, db):
        r = _get(client, "/api/jaringan/path?a=1&z=4&w=12m")
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "hidden_path"
        assert _ids(data["nodes"]) == [1, 2, 3, 4]                       # never 1 -> 100 -> 4
        assert all(not n["mega"] for n in data["nodes"][1:-1])
        assert len(data["hops"]) == 3
        for hop in data["hops"]:
            assert len(hop["headlines"]) == 2
            assert all(h["headline"].startswith("Judul berita") and h["source"] == "KONTAN"
                       and h["url"] == "https://berita.example/%d" % h["sitemap_id"] for h in hop["headlines"])
        sids = [h["sitemap_id"] for hop in data["hops"] for h in hop["headlines"]]
        assert len(set(sids)) == 6 and not (set(sids) & SHIELDED)        # no article proves two hops, none shielded
        assert db.seen_shielded == SHIELDED                              # shielded.npz reaches the proof query

    def test_direct_edge_and_mega_hub_endpoint(self, client):
        direct = _get(client, "/api/jaringan/path?a=1&z=2&w=12m").json()
        assert direct["status"] == "direct" and _ids(direct["nodes"]) == [1, 2] and len(direct["hops"]) == 1
        to_hub = _get(client, "/api/jaringan/path?a=1&z=100&w=12m").json()      # a mega-hub may be Z
        assert to_hub["status"] == "direct" and _ids(to_hub["nodes"]) == [1, 100]

    def test_pairs_with_no_clean_route_are_200_no_clean_path(self, client):
        for q in ("a=1&z=200",                 # different components
                  "a=5&z=6",                   # only route is through the mega-hub
                  "a=1&z=999",                 # not in the window at all (a HUB_SHARE LOCATION)
                  "a=999&z=1", "a=1&z=1"):
            r = _get(client, "/api/jaringan/path?%s&w=12m" % q)
            assert r.status_code == 200, q
            data = r.json()
            assert data["status"] == "no_clean_path" and data["nodes"] == [] and data["hops"] == [], q
            assert data["message"] == copy_id.JARINGAN_NO_PATH

    def test_a_route_with_a_thin_hop_is_not_clean(self, client):
        # 3 -> 5 exists only in `all`, with a single proof article: Shield C needs 2
        r = _get(client, "/api/jaringan/path?a=2&z=5&w=all")
        assert r.status_code == 200 and r.json()["status"] == "no_clean_path"

    def test_expand_returns_clean_neighbours_never_a_mega_hub(self, client):
        r = _get(client, "/api/jaringan/expand?entity_id=2&w=12m")
        assert r.status_code == 200
        data = r.json()
        assert data["entity_id"] == 2 and set(_ids(data["nodes"])) == {1, 3}
        r2 = _get(client, "/api/jaringan/expand?entity_id=2&w=12m&exclude=1").json()
        assert set(_ids(r2["nodes"])) == {3}
        assert {(min(int(e["a"]), int(e["b"])), max(int(e["a"]), int(e["b"]))) for e in r2["edges"]} == {(2, 3)}
        hub_side = _get(client, "/api/jaringan/expand?entity_id=1&w=12m").json()
        assert 100 not in _ids(hub_side["nodes"]) and set(_ids(hub_side["nodes"])) == {2}

    def test_windows_are_loaded_lazily_with_a_three_window_lru(self, net_dir, db):
        svc = jaringan.JaringanService(net_dir, db)
        assert svc.cache.cached() == []
        for w in ("1m", "12m", "all", "1m"):
            svc.slice(w, lang="id")
        assert len(svc.cache.cached()) <= gn.CACHE_WINDOWS == 3


# --------------------------------------------------------------------------------------------- AC2
NEW_KEYS = sorted(n for n in _public(copy_id) if n.upper().startswith("JARINGAN"))


class TestAC2Copy:
    def test_every_new_key_exists_in_both_tables_with_matching_shape(self):
        assert len(NEW_KEYS) >= 30
        for name in ("JARINGAN_TITLE", "JARINGAN_NO_PATH", "JARINGAN_EXPAND", "JARINGAN_TYPE_P", "JARINGAN_TYPE_O",
                     "JARINGAN_TYPE_L", "JARINGAN_PATH_HIDDEN", "JARINGAN_PATH_DIRECT"):
            assert name in NEW_KEYS, name
        assert set(NEW_KEYS) == {n for n in _public(copy_en) if n.upper().startswith("JARINGAN")}
        for name in NEW_KEYS:
            va, vb = getattr(copy_id, name), getattr(copy_en, name)
            assert callable(va) == callable(vb), name
            if not callable(va):
                sa, sb = dict(_strings(va)), dict(_strings(vb))
                assert set(sa) == set(sb), name
                for path in sa:
                    assert sb[path].strip(), (name, path)
                    assert sorted(re.findall(r"\{[^{}]*\}", sa[path])) == sorted(re.findall(r"\{[^{}]*\}", sb[path]))
                    assert sa[path] != sb[path], "%s%s is identical in id and en" % (name, path)

    def test_the_two_pinned_en_strings_and_window_labels(self):
        assert copy_en.JARINGAN_NO_PATH == "No clean path found"
        assert copy_en.JARINGAN_EXPAND == "Expand next hop"
        en = [copy_en.jaringan_window_label(w) for w in WINDOW_NAMES]
        idn = [copy_id.jaringan_window_label(w) for w in WINDOW_NAMES]
        assert len(set(en)) == len(set(idn)) == 28
        assert all(a != b for a, b in zip(en, idn))
        assert copy_en.jaringan_window_label("all") == "All time" and copy_id.jaringan_window_label("all") == "Semua waktu"

    def test_jaringan_module_holds_no_reader_label(self):
        bad = [(n, t) for n, t in _string_literals(WEB / "jaringan.py")
               if not _SQL.search(t) and _ID_CHROME_WORDS.search(t)]
        assert bad == [], bad

    @pytest.mark.parametrize("path", ["/api/jaringan/slice?w=12m", "/api/jaringan/path?a=1&z=200&w=12m",
                                      "/api/jaringan/path?a=1&z=4&w=12m", "/api/jaringan/expand?entity_id=2&w=12m"])
    def test_api_chrome_follows_the_language_and_news_is_tagged_id(self, client, path):
        r_id, r_en = _get(client, path, "id").json(), _get(client, path, "en").json()
        assert r_id["lang"] == "id" and r_en["lang"] == "en"
        news = []
        for data in (r_id, r_en):
            for n in data.get("nodes", []):
                assert n["lang"] == "id" and n["name"]
                news.append(n)
            for hop in data.get("hops", []):
                for h in hop["headlines"]:
                    assert h["lang"] == "id" and h["headline"].startswith("Judul")
        assert [n["name"] for n in r_id.get("nodes", [])] == [n["name"] for n in r_en.get("nodes", [])]   # never translated
        assert news or "no_clean_path" in json.dumps(r_en)

    def test_the_legend_and_message_are_in_the_asked_language(self, client):
        s_id, s_en = (_get(client, "/api/jaringan/slice?w=12m", l).json() for l in ("id", "en"))
        for data, table in ((s_id, copy_id), (s_en, copy_en)):
            assert data["legend"] == {"P": table.JARINGAN_TYPE_P, "O": table.JARINGAN_TYPE_O, "L": table.JARINGAN_TYPE_L}
            assert [w["label"] for w in data["windows"]] == [table.jaringan_window_label(w) for w in WINDOW_NAMES]
        assert s_id["legend"] != s_en["legend"]
        n_id = _get(client, "/api/jaringan/path?a=1&z=200&w=12m", "id").json()
        n_en = _get(client, "/api/jaringan/path?a=1&z=200&w=12m", "en").json()
        assert n_id["message"] == copy_id.JARINGAN_NO_PATH and n_en["message"] == copy_en.JARINGAN_NO_PATH

    def test_a_cached_response_never_crosses_languages(self, client, db):
        path = "/api/jaringan/slice?w=12m"
        first_id = _get(client, path, "id").json()
        calls = len(db.names_calls)
        first_en = _get(client, path, "en").json()
        assert first_en["legend"] != first_id["legend"] and first_en["lang"] == "en"
        again_id = _get(client, path, "id").json()
        again_en = _get(client, path, "en").json()
        assert again_id == first_id and again_en == first_en
        cached_calls = len(db.names_calls)
        _get(client, path, "id"), _get(client, path, "en")
        assert len(db.names_calls) == cached_calls and cached_calls <= calls + 2     # repeats are served from cache

    def test_the_cookie_language_reaches_the_api(self, client):
        client.cookies.set("ns2_lang", "en")
        assert client.get("/api/jaringan/slice?w=12m").json()["lang"] == "en"
        client.cookies.clear()
        assert client.get("/api/jaringan/slice?w=12m").json()["lang"] == "en"       # en is the default

    def test_page_renders_in_both_languages_with_no_indonesian_chrome_in_en(self, client):
        r_id, r_en = _get(client, "/jaringan", "id"), _get(client, "/jaringan", "en")
        assert r_id.status_code == r_en.status_code == 200
        assert '<html lang="id">' in r_id.text and '<html lang="en">' in r_en.text
        assert r_en.text.count("data-lang-toggle") >= 1
        assert copy_en.JARINGAN_TITLE in r_en.text and copy_id.JARINGAN_TITLE in r_id.text
        assert _id_chrome_leaks(r_en.text) == []
        assert r_id.text != r_en.text

    def test_prefilled_a_and_z_names_are_news_lang_id(self, client):
        r = _get(client, "/jaringan?a=1&z=4&w=12m", "en")
        assert r.status_code == 200
        for name in ("Joko Widodo", "Prabowo Subianto"):
            assert re.search(r'lang="id"[^>]*>\s*%s\s*<' % re.escape(name), r.text), name
        assert re.search(r'<option[^>]*value="12m"[^>]*selected', r.text)

    def test_copy_tables_stay_in_parity_after_the_new_keys(self):
        a, b = _public(copy_id), _public(copy_en)
        assert set(a) == set(b)
        identical = [n for n in NEW_KEYS if not callable(a[n]) and a[n] == b[n] and n not in ALLOWED_IDENTICAL
                     and isinstance(a[n], str) and re.sub(r"\{[^{}]*\}", "", a[n]).strip(" ·-—|")]
        assert identical == []


# --------------------------------------------------------------------------------------------- AC5
class TestAC5Entities:
    def test_under_two_characters_is_empty_and_does_not_touch_the_db(self, client, db):
        for q in ("", " ", "b", " b ", "  "):
            r = _get(client, "/api/jaringan/entities?q=%s" % q)
            assert r.status_code == 200 and r.json() == [], repr(q)
        assert _get(client, "/api/jaringan/entities").json() == []
        assert db.search_calls == []

    def test_two_character_prefix_returns_at_most_12_clean_entities_from_the_whole_db(self, client, db):
        r = _get(client, "/api/jaringan/entities?q=ba")
        assert r.status_code == 200
        rows = r.json()
        assert 0 < len(rows) <= 12
        assert {x["type"] for x in rows} <= {"PERSON", "ORGANIZATION", "LOCATION"}
        assert {x["type"] for x in rows} == {"PERSON", "ORGANIZATION", "LOCATION"}    # every type, not one kind
        assert all(x["lang"] == "id" and x["name"] and isinstance(x["id"], int) for x in rows)
        assert not ({700, 701} & set(_ids(rows)))                                      # PRODUCT / EVENT are not clean
        assert db.search_calls and db.search_calls[0][0].strip().lower() == "ba"
        assert db.search_calls[0][1] >= 12
        assert 12 == len(rows)                                                        # 15 clean rows offered, 12 kept

    def test_entities_outside_every_loaded_window_are_found(self, client, net_dir, db):
        loaded = set()
        for w in WINDOW_NAMES:
            net = gn.load_window(net_dir, w)
            if net is not None:
                loaded |= {int(e) for e in net.entity_id}
        ids = set(_ids(_get(client, "/api/jaringan/entities?q=ja").json()))
        assert ids and not (ids & loaded)                # every hit is a DB entity that no window holds
        assert len(jaringan.JaringanService(net_dir, db).entities("ja", lang="id")) <= 12

    def test_the_real_db_reads_every_type_read_only_with_jit_off(self):
        class Cur:
            def __init__(self, log):
                self.log = log

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                self.log.append(" ".join(str(sql).split()))

            def fetchall(self):
                return []

            def fetchone(self):
                return (0,)

            def close(self):
                pass

        class Conn:
            def __init__(self):
                self.log, self.autocommit = [], False

            def cursor(self, *a, **k):
                return Cur(self.log)

            def rollback(self):
                self.log.append("ROLLBACK")

            def commit(self):
                self.log.append("COMMIT")

            def close(self):
                pass

        conn = Conn()
        real = jaringan.PostgresJaringanDB(lambda: conn)
        real.search("ba", 12)
        real.names([1, 2])
        real.proofs([1, 2, 3], {900})
        real.headlines([11, 12])
        sql = "\n".join(conn.log)
        assert "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY" in sql
        assert "SET jit = off" in sql or "SET LOCAL jit = off" in sql
        assert not re.search(r"\b(INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|TRUNCATE)\b", sql, re.I)
        assert "COMMIT" not in conn.log
        search_sql = next(s for s in conn.log if "FROM entities" in s)
        assert "PERSON" in search_sql or "entity_type" in search_sql         # typed by column, not by the window
        assert "entity_id" in search_sql


# --------------------------------------------------------------------------------------------- hygiene / page contract
class TestPageAndHygiene:
    def test_page_has_the_controls_the_script_and_verifier_drive(self, client):
        html = _get(client, "/jaringan", "en").text
        for needle in ('id="jaringan-canvas"', 'id="jaringan-window"', 'id="jaringan-cluster"', 'id="jaringan-a"',
                       'id="jaringan-z"', 'id="jaringan-drawer"', 'src="/static/jaringan.js"', "<canvas"):
            assert needle in html, needle
        assert len(re.findall(r'<option[^>]*value="(?:\d+m|\d+y|all)"', html)) == 28
        assert {m for m in re.findall(r'data-type="([POL])"', html)} == {"P", "O", "L"}
        assert not re.search(r'(?:src|href)="https?://(?!fonts\.g)', html)

    def test_no_navigation_link_into_jaringan_yet(self):
        for name in ("_header.html", "base.html", "grup_index.html", "entitas.html"):
            assert "/jaringan" not in (WEB / "templates" / name).read_text(encoding="utf-8"), name

    def test_script_is_zero_build_canvas_with_the_guards_the_ticket_names(self):
        js = (WEB / "static" / "jaringan.js").read_text(encoding="utf-8")
        for needle in ("getContext(\"2d\")", "document.fonts", "ResizeObserver", "pointerdown", "pointermove",
                       "pointerup", "pointercancel", "MutationObserver", "matchMedia", "createElement(\"canvas\")",
                       "/api/jaringan/slice", "/api/jaringan/path", "/api/jaringan/expand", "/api/jaringan/entities"):
            assert needle in js, needle
        assert not re.search(r"^\s*(import|export)\s|require\(|https?://|webgl", js, re.M | re.I)
        assert re.search(r"\.lang\s*=|setAttribute\(\s*[\"']lang[\"']", js)       # news tagged lang=id on the client too
        css = (WEB / "static" / "style.css").read_text(encoding="utf-8")
        assert re.search(r"jaringan[^{}]*\{[^}]*touch-action:\s*none", css)

    def test_service_and_module_import_no_ml_and_no_write(self):
        tree = ast.parse((WEB / "jaringan.py").read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        assert not (names & {"torch", "onnxruntime", "sentence_transformers", "sklearn", "transformers", "faiss"})
        code = ("import sys, newscrawler.web.jaringan as j;"
                "bad=[m for m in sys.modules if m.split('.')[0] in "
                "('torch','onnxruntime','sentence_transformers','sklearn','transformers','faiss')];"
                "print(','.join(bad))")
        out = subprocess.run([sys.executable, "-c", code], cwd=str(REPO), capture_output=True, text=True, timeout=120)
        assert out.returncode == 0, out.stderr[-500:]
        assert out.stdout.strip() == ""

    def test_verification_scripts_know_the_page_and_the_options(self):
        p95 = (REPO / "scripts" / "check_jaringan_p95.py").read_text(encoding="utf-8")
        for needle in ('"--runs"', '"--lang"', '"both"', "8000"):
            assert needle in p95, needle
        verify = (REPO / ".claude" / "skills" / "verify-web" / "scripts" / "verify_web.py").read_text(encoding="utf-8")
        assert "/jaringan" in verify
        cdp = (REPO / ".claude" / "skills" / "verify-web" / "scripts" / "cdp_layout.py").read_text(encoding="utf-8")
        assert "jaringan-canvas" in verify + cdp
