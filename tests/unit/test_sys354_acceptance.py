"""SYS-354 (#728, ADR-057): one /jaringan graph around one entity (`ego`), the proof card of one link (`proof`), the
public-safe headline fix on `/proof` and `/path`, and gzip for the JSON and the static script.

AC1  `ego` is the union of KSEI rows and strict-proven news edges: an issuer that is in no window is a node typed
     `issuer`; every news link has >= 2 naming articles from >= 2 outlets; a pair with both layers is one link with both
     field sets; no custodian row, mega-hub or LOCATION other than `a`.
AC2  determinism (n=150 twice equal, the first 150 ids of n=300 are the n=150 ids), finite x/y, alias seed, `x` adds at
     most 24 nodes per id (8 ids), n is clamped to 2,000, an unknown id is HTTP 200 with 0 nodes and a message, a window
     without evidence arrays gives ownership links only, the default seed lists 3 examples.
AC3  public-safe mode on `/proof` and `/path`: a benchmark-wrap headline becomes the SYS-348 link-card stub, the
     snippet is empty, no rupiah value of a stake; news proofs carry outlet, date, lang="id" and the disclaimer;
     new copy keys have id/en parity.
AC4  gzip for `ego` and `/static/jaringan.js` (`Vary: Accept-Encoding`), plain and equal without it; the service sends
     no SQL write and imports 0 ML modules.
AC5 is the live run of `scripts/check_jaringan_p95.py`; here only its options.
No DB, no network. Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import ast
import gzip
import importlib.util
import json
import math
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Dict, List

import numpy as np
import pytest
from fastapi.testclient import TestClient

from newscrawler.core import entity_canon as ec
from newscrawler.core import general_network as gn
from newscrawler.core import web_copy as copy_id
from newscrawler.core import web_copy_en as copy_en
from newscrawler.web import app as app_mod
from newscrawler.web import jaringan

REPO = Path(__file__).resolve().parents[2]
WEB = REPO / "newscrawler" / "web"
BUILDER_PATH = REPO / "scripts" / "build_general_network.py"
CHECK_P95 = REPO / "scripts" / "check_jaringan_p95.py"
SNAP = date(2026, 11, 30)

SEED, SOLD, SPAIR, SKEPT = 1, 11, 2, 12
NAMES: Dict[int, str] = {
    1: "Wijaya Capital", 2: "Maju Jaya", 3: "Nusa Telekom", 4: "Dodi Pratama", 5: "Rina Kusuma", 6: "Hadi Gunawan",
    7: "Wati Lestari", 8: "Mega Hub", 9: "Jakarta Selatan", 10: "Penerbit Sepi", 11: "Sentosa Abadi",
    12: "Karya Mandiri", 13: "Penerbit Dua", 14: "Penerbit Tiga", 30: "Bank Titipan Custodian", 40: "Holding Besar",
}
TYPES: Dict[int, str] = {i: "PERSON" for i in range(1, 700)}
TYPES.update({1: "ORGANIZATION", 2: "ORGANIZATION", 3: "ORGANIZATION", 8: "ORGANIZATION", 9: "LOCATION",
              10: "ORGANIZATION", 11: "ORGANIZATION", 12: "ORGANIZATION", 13: "ORGANIZATION", 14: "ORGANIZATION",
              30: "ORGANIZATION", 40: "ORGANIZATION"})
TYPES.update({i: "ORGANIZATION" for i in range(60, 76)})
FILLERS = list(range(200, 400))                  # 200 provable news neighbours of the seed
TAILS = list(range(400, 600))                    # one more ring: filler + 200
CROWD = list(range(100, 130))                    # 30 provable news neighbours of node 2
IN_WINDOW = [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12] + CROWD + FILLERS + TAILS
OUTLETS = ("OUTA", "OUTB", "OUTC")


def _ev(base: int, k: int):
    """k naming articles from min(k, 2) outlets (sitemap ids base..base+k-1), newest first."""
    return [(base + j, j % 2) for j in range(k)]


def _edges_and_evidence():
    edges, ev = [], {}

    def add(x, y, npmi, k, out_k=2):
        edges.append((x, y, npmi, k, out_k))
        ev[(x, y)] = [(s, o if out_k > 1 else 0) for s, o in _ev(7000 + 10 * len(edges), k)]

    add(1, 11, 0.50, 3)                          # a pair with both layers (KSEI row too)
    add(1, 2, 0.90, 6)
    add(1, 3, 0.80, 5)
    add(1, 6, 0.95, 1, 1)                        # one article: not proof
    add(1, 7, 0.95, 4, 1)                        # four articles, one outlet: not proof
    add(1, 8, 0.99, 6)                           # proven, but 8 is a mega-hub
    add(1, 9, 0.99, 6)                           # proven, but 9 is a LOCATION
    add(2, 4, 0.60, 3)
    add(3, 5, 0.60, 3)
    for k, c in enumerate(CROWD):
        add(2, c, 0.30 + 0.01 * k, 2)
    for k, f in enumerate(FILLERS):
        add(1, f, 0.20 + 0.002 * k, 2 + k % 3)
    for f, t in zip(FILLERS, TAILS):
        add(f, t, 0.35, 2)
    return edges, ev


def _own_rows():
    rows = [(1, 10, 40.0, SNAP, "controller"), (1, 11, 25.0, SNAP, "affiliate"), (1, 12, 10.0, SNAP, "holder"),
            (2, 13, 30.0, SNAP, "controller"), (3, 14, 20.0, SNAP, "controller"),
            (30, 11, 15.0, SNAP, "custodian"), (40, 11, 5.0, SNAP, "holder")]
    return rows + [(40, 60 + k, 2.0 + k, SNAP, "holder") for k in range(16)]


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_general_network", BUILDER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write(directory: Path, evidence: bool = True, canon: bool = True) -> Path:
    edges, ev = _edges_and_evidence()
    net = gn.GeneralNetwork.from_edges(IN_WINDOW, TYPES, edges, mega=[8], evidence=ev if evidence else None)
    net.save(directory / "12m.npz")
    np.savez(directory / "shielded.npz", sitemap_id=np.zeros(0, dtype=np.int64))
    names = {**NAMES}
    _load_builder().build_ownership(_own_rows(), TYPES, names).save(directory / "ksei.npz")
    if canon:
        ec.write_canon(directory / "canon.npz", {901: 1, 1: 1})
    return directory


SITEMAPS: Dict[int, tuple] = {}


class EgoDB:
    """What the service needs from Postgres. `proofs` is the legacy per-hop scan: a strict window never calls it."""

    def __init__(self):
        self.proof_calls = 0
        self.dated_calls = 0

    def names(self, entity_ids):
        return {int(i): NAMES.get(int(i), "Entitas %d" % int(i)) for i in entity_ids}

    def proofs(self, nodes, shielded):
        self.proof_calls += 1
        raise AssertionError("strict windows must not scan the DB for proofs")

    def headlines(self, sitemap_ids):
        return {int(s): ("Wijaya Capital dan Maju Jaya teken kerja sama %d" % int(s), OUTLETS[int(s) % 3],
                         "https://berita.example/%d" % int(s)) for s in sitemap_ids}

    def dated_headlines(self, sitemap_ids):
        self.dated_calls += 1
        out = {}
        for s, (head, src, link) in self.headlines(sitemap_ids).items():
            out[s] = SITEMAPS.get(s, (head, src, link, "2026-11-%02d" % (1 + s % 28)))
        return out

    def snippets(self, sitemap_ids, entity_ids=None):
        return {int(s): [SITEMAPS_SNIP[int(s)]] for s in sitemap_ids if int(s) in SITEMAPS_SNIP}

    def search(self, prefix, limit):
        return []


SITEMAPS_SNIP: Dict[int, str] = {}


@pytest.fixture(scope="module")
def ego_dir(tmp_path_factory):
    return _write(tmp_path_factory.mktemp("sys354_ego"))


@pytest.fixture(autouse=True)
def _clean_world(monkeypatch):
    SITEMAPS.clear()
    SITEMAPS_SNIP.clear()
    monkeypatch.delenv("NUSARADAR_PUBLIC_SAFE", raising=False)


def _svc(directory, db=None):
    return jaringan.JaringanService(directory, db or EgoDB())


def _rows(cols: dict, size_key: str = "id") -> List[dict]:
    """Columnar arrays -> a list of dicts."""
    size = len(cols[size_key])
    return [{k: v[i] for k, v in cols.items() if isinstance(v, list)} for i in range(size)]


def _nodes(data) -> Dict[int, dict]:
    return {r["id"]: r for r in _rows(data["nodes"])}


def _links(data) -> List[dict]:
    return _rows(data["links"], "a")


def _pair(row) -> tuple:
    return (min(row["a"], row["b"]), max(row["a"], row["b"]))


# --------------------------------------------------------------------------------------------- AC1
class TestAC1HybridUnion:
    def test_an_issuer_in_no_window_is_a_node_typed_issuer_with_its_ownership_link(self, ego_dir):
        net = gn.load_window(ego_dir, "12m")
        assert net.index_of(10) is None                                           # in no window
        data = _svc(ego_dir).ego(1, n=150, lang="id")
        assert data["available"] is True and data["seed"] == 1
        nodes, links = _nodes(data), _links(data)
        assert nodes[10]["type"] == "issuer" and nodes[10]["name"] == "Penerbit Sepi"
        link = next(r for r in links if _pair(r) == (1, 10))
        assert link["kind"] == "own" and link["holder"] == 1 and link["holder_kind"] == "controller"
        assert link["stake_pct"] == pytest.approx(40.0) and link["as_of"] == "2026-11-30"
        assert link["n"] is None and link["npmi"] is None

    def test_every_news_link_has_two_naming_articles_from_two_outlets(self, ego_dir):
        data = _svc(ego_dir).ego(1, n=2000, lang="id")
        news = [r for r in _links(data) if r["kind"] in ("news", "both")]
        assert news
        for r in news:
            assert r["n"] >= 2 and r["outlets"] >= 2, r
        ids = set(_nodes(data))
        assert not ({6, 7} & ids)                                                  # 1 article / 1 outlet: no proof

    def test_a_pair_with_both_layers_is_one_link_with_both_field_sets(self, ego_dir):
        data = _svc(ego_dir).ego(1, n=150, lang="id")
        both = [r for r in _links(data) if _pair(r) == (1, 11)]
        assert len(both) == 1
        r = both[0]
        assert r["kind"] == "both" and r["holder_kind"] == "affiliate" and r["stake_pct"] == pytest.approx(25.0)
        assert r["as_of"] == "2026-11-30" and r["n"] == 3 and r["outlets"] == 2 and r["npmi"] == pytest.approx(0.5, abs=0.01)
        pairs = [_pair(x) for x in _links(data)]
        assert len(pairs) == len(set(pairs))                                       # no pair twice

    def test_no_custodian_mega_hub_or_location_other_than_the_seed(self, ego_dir):
        data = _svc(ego_dir).ego(1, n=2000, lang="id")
        ids = set(_nodes(data))
        assert 30 not in ids                                                       # custodian row never reaches ksei.npz
        assert 8 not in ids and 9 not in ids                                       # mega-hub and LOCATION
        mega_seed = _svc(ego_dir).ego(8, n=150, lang="id")
        assert 8 in _nodes(mega_seed) and mega_seed["seed"] == 8 and 1 in _nodes(mega_seed)
        loc_seed = _svc(ego_dir).ego(9, n=150, lang="id")
        assert 9 in _nodes(loc_seed) and 1 in _nodes(loc_seed)
        assert 9 not in _nodes(mega_seed) and 8 not in _nodes(loc_seed)

    def test_a_holder_of_more_than_15_issuers_is_never_grown_through_but_may_be_the_seed(self, ego_dir):
        ids = set(_nodes(_svc(ego_dir).ego(1, n=2000, lang="id")))
        assert 40 in ids                                                           # a leaf, holder of issuer 11
        assert not (set(range(60, 76)) & ids)                                      # its other issuers stay out
        seeded = _nodes(_svc(ego_dir).ego(40, n=150, lang="id"))
        assert set(range(60, 76)) <= set(seeded)

    def test_links_are_capped_at_four_per_node_and_every_node_links_to_its_parent(self, ego_dir):
        for n in (5, 150, 2000):
            data = _svc(ego_dir).ego(1, n=n, lang="id")
            nodes, links = _nodes(data), _links(data)
            assert len(links) <= 4 * len(nodes)
            pairs = {_pair(r) for r in links}
            for r in nodes.values():
                if r["parent"] is None:
                    assert r["id"] == data["seed"]
                else:
                    assert (min(r["id"], r["parent"]), max(r["id"], r["parent"])) in pairs, r
            assert all(r["a"] in nodes and r["b"] in nodes for r in links)

    def test_ring_order_is_ownership_first_then_news_by_proof_count(self, ego_dir):
        data = _svc(ego_dir).ego(1, n=7, lang="id")
        ids = data["nodes"]["id"]
        assert ids[0] == 1
        assert ids[1:4] == [10, 11, 12]                                             # controller, affiliate, holder
        assert ids[4:6] == [2, 3]                                                   # then the most-proven news links
        assert [r["ring"] for r in _rows(data["nodes"])][:6] == [0, 1, 1, 1, 1, 1]

    def test_clusters_are_computed_on_the_returned_graph(self, ego_dir):
        data = _svc(ego_dir).ego(1, n=150, lang="id")
        labels = data["nodes"]["cluster"]
        assert len(labels) == len(data["nodes"]["id"]) and all(isinstance(c, int) and c >= 0 for c in labels)
        assert len(set(labels)) >= 1


# --------------------------------------------------------------------------------------------- AC2
class TestAC2DeterminismAndEdges:
    def test_n150_twice_is_equal_and_n300_starts_with_the_n150_ids(self, ego_dir):
        a = _svc(ego_dir).ego(1, n=150, lang="id")                                 # two services: nothing is cached
        b = _svc(ego_dir).ego(1, n=150, lang="id")
        c = _svc(ego_dir).ego(1, n=300, lang="id")
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
        assert len(a["nodes"]["id"]) == 150 and len(c["nodes"]["id"]) == 300
        assert c["nodes"]["id"][:150] == a["nodes"]["id"]

    def test_every_node_has_finite_x_and_y(self, ego_dir):
        data = _svc(ego_dir).ego(1, n=300, lang="id")
        for key in ("x", "y"):
            col = data["nodes"][key]
            assert len(col) == len(data["nodes"]["id"])
            assert all(isinstance(v, (int, float)) and math.isfinite(v) for v in col)
        again = _svc(ego_dir).ego(1, n=300, lang="id")
        assert again["nodes"]["x"] == data["nodes"]["x"] and again["nodes"]["y"] == data["nodes"]["y"]

    def test_an_alias_id_returns_its_canonical_seed(self, ego_dir):
        canonical = _svc(ego_dir).ego(1, n=150, lang="id")
        via_alias = _svc(ego_dir).ego(901, n=150, lang="id")
        assert via_alias["seed"] == 1 and via_alias["nodes"]["id"] == canonical["nodes"]["id"]

    def test_x_adds_at_most_24_nodes_per_id_and_at_most_8_ids(self, ego_dir):
        base = _svc(ego_dir).ego(1, n=6, lang="id")
        assert base["nodes"]["id"] == [1, 10, 11, 12, 2, 3]
        grown = _svc(ego_dir).ego(1, n=6, x=[2], lang="id")
        added = [i for i in grown["nodes"]["id"] if i not in base["nodes"]["id"]]
        assert len(added) == 24 and grown["nodes"]["id"][:6] == base["nodes"]["id"]
        rows = _nodes(grown)
        assert all(rows[i]["parent"] == 2 for i in added)
        assert added[0] == 13                                                       # ownership first
        wide = _svc(ego_dir).ego(1, n=40, lang="id")
        listed = [2, 3] + [i for i in wide["nodes"]["id"] if i in FILLERS][:10]
        many = _svc(ego_dir).ego(1, n=40, x=listed, lang="id")
        extra = [r for r in _rows(many["nodes"]) if r["id"] not in wide["nodes"]["id"]]
        assert 24 < len(extra) <= 8 * 24
        assert not any(r["parent"] in listed[8:] for r in extra)                         # only the first 8 ids count
        assert all(sum(1 for r in extra if r["parent"] == x) <= 24 for x in listed)

    def test_n_is_clamped_to_2000_and_to_at_least_1(self, ego_dir):
        big = _svc(ego_dir).ego(1, n=5000, lang="id")
        assert len(big["nodes"]["id"]) <= 2000
        assert json.dumps(big, sort_keys=True) == json.dumps(_svc(ego_dir).ego(1, n=2000, lang="id"), sort_keys=True)
        assert _svc(ego_dir).ego(1, n=0, lang="id")["nodes"]["id"] == [1]

    def test_an_unknown_id_is_http_200_with_no_nodes_and_a_message(self, monkeypatch, ego_dir):
        client = _client(monkeypatch, ego_dir)
        for lang in ("id", "en"):
            r = client.get("/api/jaringan/ego?a=987654321&lang=" + lang)
            assert r.status_code == 200
            body = r.json()
            assert body["nodes"]["id"] == [] and body["links"]["a"] == []
            assert body["message"] == (copy_id if lang == "id" else copy_en).JARINGAN_EGO_UNKNOWN

    def test_a_window_without_evidence_arrays_returns_ownership_links_only(self, tmp_path):
        _write(tmp_path, evidence=False)
        assert gn.load_window(tmp_path, "12m").has_evidence is False
        data = _svc(tmp_path).ego(1, n=150, lang="id")
        links = _links(data)
        assert links and all(r["kind"] == "own" for r in links)
        assert {10, 11, 12} <= set(_nodes(data)) and not ({2, 3} & set(_nodes(data)))

    def test_without_a_the_default_seed_has_a_ksei_row_and_the_most_strict_news_links(self, ego_dir):
        svc = _svc(ego_dir)
        data = svc.ego(None, n=150, lang="id")
        assert data["seed"] == 1 and data["default"] is True
        assert [e["id"] for e in data["examples"]] == [1, 2, 3]
        assert all({"id", "name", "type", "lang"} <= set(e) for e in data["examples"])
        assert json.dumps(svc.ego(None, n=150, lang="id")["nodes"]) == json.dumps(data["nodes"])
        assert _svc(ego_dir).ego(1, n=150, lang="id")["default"] is False

    def test_the_http_route_takes_a_n_x_and_w(self, monkeypatch, ego_dir):
        client = _client(monkeypatch, ego_dir)
        r = client.get("/api/jaringan/ego?a=1&n=6&x=2&w=12m&lang=id")
        assert r.status_code == 200
        body = r.json()
        assert len(body["nodes"]["id"]) == 6 + 24 and body["window"] == "12m" and body["lang"] == "id"
        assert client.get("/api/jaringan/ego?a=1&n=150&x=2,zz,&w=bogus&lang=en").status_code == 200

    def test_other_endpoints_keep_their_shape(self, monkeypatch, ego_dir):
        client = _client(monkeypatch, ego_dir)
        sl = client.get("/api/jaringan/slice?lang=id").json()
        assert isinstance(sl["nodes"], list) and isinstance(sl["edges"], list) and "clusters" in sl
        ex = client.get("/api/jaringan/expand?entity_id=1&lang=id").json()
        assert isinstance(ex["nodes"], list) and isinstance(ex["edges"], list)
        p = client.get("/api/jaringan/path?a=1&z=4&lang=id").json()
        assert p["status"] == "hidden_path" and isinstance(p["hops"], list) and isinstance(p["nodes"], list)
        assert client.get("/api/jaringan/entities?q=zz&lang=id").json() == []


def _client(monkeypatch, directory, db=None):
    svc = _svc(directory, db)
    monkeypatch.setattr(app_mod, "_get_jaringan_service", lambda: svc)
    monkeypatch.setattr(app_mod, "_shell_context", lambda stats=None: {
        "latest_edition_date": None, "active_portals": 5, "total_portals": 6})
    return TestClient(app_mod.app)


# --------------------------------------------------------------------------------------------- AC3
WRAP_HEAD = "IHSG naik 1,2 persen, Wijaya Capital dan Maju Jaya diuntungkan"
WRAP_SNIP = "Rupiah melemah Rp 16.200 saat Wijaya Capital bertemu Maju Jaya di Jakarta."
STUB_A = "IHSG: ringkasan pasar di "


def _wrap_world():
    """The pair 1-2 is proven by sitemap ids 7020..7025; the two newest are wraps: 7025 by headline, 7024 by snippet."""
    edges, ev = _edges_and_evidence()
    sids = [s for s, _ in ev[(1, 2)]]
    SITEMAPS[sids[-1]] = (WRAP_HEAD, "OUTA", "https://berita.example/%d" % sids[-1], "2026-11-20")
    SITEMAPS[sids[-2]] = ("Wijaya Capital dan Maju Jaya teken kerja sama", "OUTB",
                          "https://berita.example/%d" % sids[-2], "2026-11-19")
    SITEMAPS_SNIP[sids[-2]] = WRAP_SNIP
    return sids[-1], sids[-2]


class TestAC3PublicSafeProof:
    def test_proof_replaces_a_wrap_headline_by_the_link_card_stub_and_empties_the_snippet(self, monkeypatch, ego_dir):
        wrap_head, wrap_snip = _wrap_world()
        client = _client(monkeypatch, ego_dir)
        r = client.get("/api/jaringan/proof?a=1&b=2&w=12m&lang=id")
        assert r.status_code == 200
        news = r.json()["news"]
        shown = {h["sitemap_id"]: h for h in news["headlines"]}
        assert shown[wrap_head]["headline"] == STUB_A + "OUTA"
        assert shown[wrap_head]["source"] == "OUTA" and shown[wrap_head]["url"].endswith(str(wrap_head))
        assert shown[wrap_snip]["headline"].endswith("OUTB") and "ringkasan pasar" in shown[wrap_snip]["headline"]
        assert all(h["snippet"] == "" for h in shown.values())
        text = json.dumps(r.json(), ensure_ascii=False)
        for leak in ("1,2 persen", "16.200", "Rp "):
            assert leak not in text, leak

    def test_path_does_the_same_on_its_news_hops(self, monkeypatch, ego_dir):
        sids = _wrap_world()
        body = _client(monkeypatch, ego_dir).get("/api/jaringan/path?a=1&z=4&w=12m&lang=id").json()
        hop = body["hops"][0]
        assert hop["kind"] == "news" and {h["sitemap_id"] for h in hop["headlines"]} == set(sids)
        for h in hop["headlines"]:
            if h["sitemap_id"] in sids:
                assert "ringkasan pasar" in h["headline"] and h["snippet"] == ""
        assert "1,2 persen" not in json.dumps(body, ensure_ascii=False)

    def test_the_private_view_keeps_the_original_headline(self, monkeypatch, ego_dir):
        wrap_head, _ = _wrap_world()
        monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
        news = _client(monkeypatch, ego_dir).get("/api/jaringan/proof?a=1&b=2&w=12m&lang=id").json()["news"]
        assert {h["sitemap_id"]: h["headline"] for h in news["headlines"]}[wrap_head] == WRAP_HEAD

    def test_news_proofs_carry_outlet_date_lang_and_the_disclaimer(self, monkeypatch, ego_dir):
        _wrap_world()
        for lang, text in (("id", "disebut bersama, bukan afiliasi atau pelanggaran"),
                           ("en", "co-mentioned, not affiliation or wrongdoing")):
            body = _client(monkeypatch, ego_dir).get("/api/jaringan/proof?a=1&b=2&w=12m&lang=" + lang).json()
            assert body["lang"] == lang and body["status"] == "ok"
            news = body["news"]
            assert news["disclaimer"] == text and news["shared"] == 6 and news["outlets"] == 2
            assert news["headlines"] and all(
                h["source"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", h["date"]) and h["lang"] == "id"
                for h in news["headlines"])
        path = _client(monkeypatch, ego_dir).get("/api/jaringan/path?a=1&z=4&w=12m&lang=en").json()
        assert path["hops"][0]["disclaimer"] == "co-mentioned, not affiliation or wrongdoing"
        assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", h["date"]) and h["lang"] == "id"
                   for h in path["hops"][0]["headlines"])

    def test_a_pair_with_both_layers_shows_ownership_without_any_rupiah_value(self, monkeypatch, ego_dir):
        body = _client(monkeypatch, ego_dir).get("/api/jaringan/proof?a=1&b=11&w=12m&lang=id").json()
        own = body["ownership"]
        assert len(own) == 1 and own[0]["holder_kind"] == "affiliate" and own[0]["stake_pct"] == pytest.approx(25.0)
        assert own[0]["as_of"] == "2026-11-30" and own[0]["source"] == "KSEI" and "25" in own[0]["label"]
        assert body["news"] is not None and body["news"]["shared"] == 3
        assert not re.search(r"Rp|rupiah|IDR", json.dumps(body, ensure_ascii=False), re.I)

    def test_a_pair_with_no_proof_is_a_status_not_an_error(self, monkeypatch, ego_dir):
        r = _client(monkeypatch, ego_dir).get("/api/jaringan/proof?a=1&b=6&w=12m&lang=en")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "none" and body["news"] is None and body["ownership"] == []
        assert body["message"] == copy_en.JARINGAN_PROOF_NONE

    def test_the_proof_is_read_through_the_dated_helper_and_headlines_keeps_its_three_tuple(self, monkeypatch, ego_dir):
        db = EgoDB()
        _client(monkeypatch, ego_dir, db).get("/api/jaringan/proof?a=1&b=2&w=12m&lang=id")
        assert db.dated_calls >= 1
        assert all(len(v) == 3 for v in db.headlines([7020, 7021]).values())

    def test_the_postgres_helper_selects_only_and_formats_the_date(self):
        log, rows = [], [(7020, "Judul", "OUTA", "https://x.example/1", 20261120)]

        class Cur:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                log.append(" ".join(str(sql).split()))

            def fetchall(self):
                return rows if log and "FROM sitemaps" in log[-1] else []

            def close(self):
                pass

        class Conn:
            autocommit = False
            closed = 0

            def cursor(self, *a, **k):
                return Cur()

            def rollback(self):
                pass

            def close(self):
                pass

        db = jaringan.PostgresJaringanDB(lambda: Conn())
        out = db.dated_headlines([7020])
        assert out[7020][:3] == ("Judul", "OUTA", "https://x.example/1") and out[7020][3] == "2026-11-20"
        assert not re.search(r"\b(INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|TRUNCATE)\b", "\n".join(log), re.I)

    def test_new_copy_keys_have_id_en_parity(self):
        keys = ["JARINGAN_EGO_UNKNOWN", "JARINGAN_PROOF_NONE", "JARINGAN_PROOF_DISCLAIMER"]
        for k in keys:
            assert isinstance(getattr(copy_id, k), str) and getattr(copy_id, k).strip(), k
            assert isinstance(getattr(copy_en, k), str) and getattr(copy_en, k).strip(), k
            assert re.findall(r"\{\w+\}", getattr(copy_id, k)) == re.findall(r"\{\w+\}", getattr(copy_en, k)), k
        assert copy_id.JARINGAN_PROOF_DISCLAIMER == "disebut bersama, bukan afiliasi atau pelanggaran"
        assert copy_en.JARINGAN_PROOF_DISCLAIMER == "co-mentioned, not affiliation or wrongdoing"
        ids = {k for k in dir(copy_id) if k.startswith("JARINGAN_")}
        ens = {k for k in dir(copy_en) if k.startswith("JARINGAN_")}
        assert ids == ens
        for word in ("terhubung", "connected"):
            assert word not in " ".join(getattr(copy_id, k) for k in keys).lower() + " ".join(
                getattr(copy_en, k) for k in keys).lower()


# --------------------------------------------------------------------------------------------- AC4
class TestAC4Gzip:
    def test_ego_is_gzipped_when_accepted_and_plain_and_equal_without(self, monkeypatch, ego_dir):
        client = _client(monkeypatch, ego_dir)
        url = "/api/jaringan/ego?a=1&n=150&lang=id"
        z = client.get(url, headers={"Accept-Encoding": "gzip"})
        plain = client.get(url, headers={"Accept-Encoding": "identity"})
        assert z.status_code == plain.status_code == 200
        assert z.headers["content-encoding"] == "gzip" and "accept-encoding" in z.headers["vary"].lower()
        assert "content-encoding" not in plain.headers and "accept-encoding" in plain.headers["vary"].lower()
        assert z.content == plain.content and z.json() == plain.json()

    def test_the_n150_body_is_at_most_15_kb_gzipped(self, monkeypatch, ego_dir):
        body = _client(monkeypatch, ego_dir).get("/api/jaringan/ego?a=1&n=150&lang=id",
                                                  headers={"Accept-Encoding": "identity"}).content
        assert len(gzip.compress(body)) <= 15 * 1024

    def test_the_static_script_is_gzipped_when_accepted(self, monkeypatch, ego_dir):
        client = _client(monkeypatch, ego_dir)
        z = client.get("/static/jaringan.js", headers={"Accept-Encoding": "gzip"})
        plain = client.get("/static/jaringan.js", headers={"Accept-Encoding": "identity"})
        assert z.status_code == plain.status_code == 200
        assert z.headers["content-encoding"] == "gzip" and "accept-encoding" in z.headers["vary"].lower()
        assert "content-encoding" not in plain.headers and z.content == plain.content
        assert plain.content == (WEB / "static" / "jaringan.js").read_bytes()

    def test_the_service_sends_no_write_and_imports_no_ml_module(self):
        write = re.compile(r"\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE|DROP\s+TABLE|TRUNCATE)\b", re.I)
        banned = {"torch", "onnxruntime", "sentence_transformers", "sklearn", "transformers", "faiss"}
        for path in sorted(WEB.glob("jaringan*.py")):
            text = path.read_text(encoding="utf-8")
            assert not write.search(text), path.name
            tree = ast.parse(text)
            names = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names |= {a.name.split(".")[0] for a in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names.add(node.module.split(".")[0])
            assert not (names & banned), path.name
        code = ("import sys, newscrawler.web.jaringan as j;"
                "bad=[m for m in sys.modules if m.split('.')[0] in "
                "('torch','onnxruntime','sentence_transformers','sklearn','transformers','faiss')];"
                "print(','.join(bad))")
        out = subprocess.run([sys.executable, "-c", code], cwd=str(REPO), capture_output=True, text=True, timeout=120)
        assert out.returncode == 0, out.stderr[-500:]
        assert out.stdout.strip() == ""

    def test_the_ego_and_proof_paths_never_call_a_db_write_or_the_legacy_scan(self, monkeypatch, ego_dir):
        db = EgoDB()
        client = _client(monkeypatch, ego_dir, db)
        client.get("/api/jaringan/ego?a=1&n=150")
        client.get("/api/jaringan/proof?a=1&b=2")
        assert db.proof_calls == 0


# --------------------------------------------------------------------------------------------- AC5 (live): options only
class TestAC5ScriptOptions:
    def test_the_p95_script_times_ego_and_proof_and_reports_size_and_ml_modules(self):
        text = CHECK_P95.read_text(encoding="utf-8")
        for needle in ("/api/jaringan/ego", "/api/jaringan/proof", "150", "300", "1000", "2000", "gzip", "ML modules"):
            assert needle in text, needle
        assert "8000" in text
