"""SYS-351 (#725, ADR-056): strict hop proof for /jaringan paths, KSEI ownership hops, the LOCATION middle ban.

AC1  fixture hops through the real streaming builder and the real service: only a hop with >= 2 naming articles from
     >= 2 outlets (headline or one stored context_snippet names both ends, whole words) is proven; 1-outlet,
     body-only, rich-list / stock-list, shared-with-another-hop and older-than-window routes are `no_clean_path`;
     a LOCATION is never a middle stepping stone but may be endpoint A or Z.
AC2  KSEI ownership rows (controller / affiliate / holder) prove a hop with stake_pct, holder_kind and as_of;
     custodians, guarded persons and 16-issuer holders are never a middle node; ownership beats an equally long
     news route; only the latest snapshot counts.
AC3  a window file without the evidence arrays keeps the SYS-345/346/347 behaviour; new copy has id/en parity and
     never says "connected"; snippets carry lang="id"; public-safe mode withholds a snippet that is a price wrap.
AC4 / AC5 are live runs (check_jaringan_paths.py / check_jaringan_p95.py); here only their options and hygiene.
No DB, no network. Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List

import numpy as np
import pytest

from newscrawler.core import general_network as gn
from newscrawler.core import web_copy as copy_id
from newscrawler.core import web_copy_en as copy_en
from newscrawler.web import jaringan

REPO = Path(__file__).resolve().parents[2]
BUILDER_PATH = REPO / "scripts" / "build_general_network.py"
CHECK_PATHS = REPO / "scripts" / "check_jaringan_paths.py"
CHECK_P95 = REPO / "scripts" / "check_jaringan_p95.py"
ANCHOR = date(2026, 12, 1)
PARAMS = gn.GraphParams(min_articles=2, min_outlets=1, npmi_min=-1.0, hub_share=0.95, mega_share=0.95)


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_general_network", BUILDER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------------------------------ the fixture world
NAMES: Dict[int, str] = {
    1: "Anto Wijaya", 2: "Maju Jaya", 3: "Siti Aminah",
    4: "Dodi Pratama", 5: "Nusa Telekom", 6: "Rina Kusuma",
    7: "Hadi Gunawan", 8: "Sentosa Abadi", 9: "Wati Lestari",
    10: "Bayu Saputra", 11: "Karya Mandiri", 12: "Lina Hartono",
    13: "Joni Iskandar", 14: "Cahaya Utama", 15: "Maya Sari",
    16: "Rudi Hermawan", 17: "Bumi Persada", 18: "Dewi Anggraini",
    19: "Agus Salim Putra", 20: "Jakarta Selatan", 21: "Tono Wibowo",
    22: "Pulau Seribu", 23: "Eko Prasetyo", 24: "Mega Lestari",
}
TYPES: Dict[int, str] = {i: ("ORGANIZATION" if i % 3 == 2 else "PERSON") for i in NAMES}
TYPES[20] = TYPES[22] = "LOCATION"
OUTLETS = ("OUTA", "OUTB", "OUTC")
_INFO: Dict[int, tuple] = {}          # sitemap_id -> (headline, source, snippets)


def _art(sid, source, ents, headline, snippets=(), age=5) -> gn.Article:
    _INFO[sid] = (headline, source, tuple(snippets))
    return gn.Article(sid, source, tuple(sorted(ents)), None, headline, ANCHOR - timedelta(days=age), tuple(snippets))


def _named(x, y):
    return "%s dan %s teken kerja sama baru" % (NAMES[x], NAMES[y])


def _snip(x, y):
    return "Dalam pertemuan itu %s bertemu %s untuk membahas rencana bersama." % (NAMES[x], NAMES[y])


def _articles() -> List[gn.Article]:
    _INFO.clear()
    a: List[gn.Article] = []
    # (i) 1-2-3: each hop proven twice, once by the headline and once by a stored snippet, from two outlets
    a += [_art(101, "OUTA", (1, 2), _named(1, 2)),
          _art(102, "OUTB", (1, 2), "Kerja sama baru diteken pekan ini", (_snip(1, 2),)),
          _art(103, "OUTA", (2, 3), _named(2, 3)),
          _art(104, "OUTB", (2, 3), "Kerja sama baru diteken pekan ini", (_snip(2, 3),))]
    # (ii) 4-5-6: two naming articles but both from one outlet
    a += [_art(111, "OUTA", (4, 5), _named(4, 5)), _art(112, "OUTA", (4, 5), _named(4, 5)),
          _art(113, "OUTA", (5, 6), _named(5, 6)), _art(114, "OUTA", (5, 6), _named(5, 6))]
    # (iii) 7-8-9: both entities are in the body, no headline or snippet names the pair
    a += [_art(121 + k, OUTLETS[k % 2], (7, 8) if k < 2 else (8, 9), "Ekonomi RI tumbuh solid kuartal ini")
          for k in range(4)]
    # (iv) 10-11-12: the only articles are a rich list and a stock list, both naming the pair
    a += [_art(131, "OUTA", (10, 11), "Daftar orang terkaya Indonesia 2026: %s dan %s" % (NAMES[10], NAMES[11])),
          _art(132, "OUTB", (10, 11), "Daftar orang terkaya Indonesia 2026: %s dan %s" % (NAMES[10], NAMES[11])),
          _art(133, "OUTA", (11, 12), "Saham pilihan hari ini: %s, %s" % (NAMES[11], NAMES[12])),
          _art(134, "OUTB", (11, 12), "Saham pilihan hari ini: %s, %s" % (NAMES[11], NAMES[12]))]
    # (v) 13-14-15: article 141 names all three, so it is a proof of both hops and exclusive to neither
    a += [_art(141, "OUTA", (13, 14, 15), "%s, %s dan %s bahas proyek" % (NAMES[13], NAMES[14], NAMES[15])),
          _art(142, "OUTB", (13, 14), _named(13, 14)), _art(143, "OUTB", (14, 15), _named(14, 15))]
    # (v-b) 16-17-18: every naming article is 45 days old, so it is outside 1m and inside 2m
    a += [_art(151, "OUTA", (16, 17), _named(16, 17), age=45), _art(152, "OUTB", (16, 17), _named(16, 17), age=45),
          _art(153, "OUTA", (17, 18), _named(17, 18), age=45), _art(154, "OUTB", (17, 18), _named(17, 18), age=45)]
    # (vi) 19-20-21: fully proven, but the only middle node, 20, is a LOCATION
    a += [_art(161, "OUTA", (19, 20), _named(19, 20)), _art(162, "OUTB", (19, 20), _named(19, 20)),
          _art(163, "OUTA", (20, 21), _named(20, 21)), _art(164, "OUTB", (20, 21), _named(20, 21))]
    # (vi-b) 22-23-24: the LOCATION is an endpoint
    a += [_art(171, "OUTA", (22, 23), _named(22, 23)), _art(172, "OUTB", (22, 23), _named(22, 23)),
          _art(173, "OUTA", (23, 24), _named(23, 24)), _art(174, "OUTB", (23, 24), _named(23, 24))]
    return a


class WorldDB:
    """What the service needs from Postgres. `proofs` is the legacy per-hop scan: strict mode must never call it."""

    def __init__(self):
        self.proof_calls = 0

    def names(self, entity_ids):
        return {int(i): NAMES.get(int(i), "Entitas %d" % int(i)) for i in entity_ids}

    def proofs(self, nodes, shielded):
        self.proof_calls += 1
        raise AssertionError("strict windows must not scan the DB for proofs")

    def headlines(self, sitemap_ids):
        return {int(s): (_INFO[int(s)][0], _INFO[int(s)][1], "https://berita.example/%d" % int(s))
                for s in sitemap_ids if int(s) in _INFO}

    def snippets(self, sitemap_ids, entity_ids):
        return {int(s): list(_INFO[int(s)][2]) for s in sitemap_ids if int(s) in _INFO and _INFO[int(s)][2]}

    def search(self, prefix, limit):
        return []


def _name_table():
    return {i: [n] for i, n in NAMES.items()}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    b = _load_builder()
    out = tmp_path_factory.mktemp("sys351_world")
    arts = _articles()
    b.build_network(b.InMemorySource(arts, ANCHOR), out, TYPES, params=PARAMS, names=_name_table())
    return out


def _svc(directory):
    return jaringan.JaringanService(directory, WorldDB())


def _path(svc, a, z, w="12m", lang="id"):
    return svc.path(a, z, w, lang)


def _fold(text):
    return gn.fold_text(text)


def _shown_names_both(hop, x, y):
    for h in hop["headlines"]:
        texts = [h["headline"]] + ([h["snippet"]] if h.get("snippet") else [])
        assert any(_fold(NAMES[x]).strip() in _fold(t) and _fold(NAMES[y]).strip() in _fold(t) for t in texts), (h, x, y)


# --------------------------------------------------------------------------------------------- AC1
class TestAC1StrictHopProof:
    def test_windows_built_with_names_carry_the_evidence_arrays(self, world):
        net = gn.load_window(world, "12m")
        assert net.has_evidence is True
        for name in ("ev_edge", "ev_cnt", "ev_out", "ev_ptr", "ev_sid", "ev_src"):
            assert getattr(net, name) is not None and len(getattr(net, name)) >= 0, name
        assert net.ev_cnt.dtype == np.uint16 and net.ev_sid.dtype == np.int32 and net.ev_src.dtype == np.uint8

    def test_i_two_naming_articles_from_two_outlets_prove_the_route(self, world):
        db_svc = _svc(world)
        data = _path(db_svc, 1, 3)
        assert data["status"] == "hidden_path"
        assert [n["id"] for n in data["nodes"]] == [1, 2, 3]
        assert len(data["hops"]) == 2
        for hop, (x, y) in zip(data["hops"], [(1, 2), (2, 3)]):
            assert hop["kind"] == "news"
            assert len(hop["headlines"]) == 2
            assert len({h["source"] for h in hop["headlines"]}) == 2          # two outlets
            _shown_names_both(hop, x, y)                                       # both shown proofs name both ends
        sids = [h["sitemap_id"] for hop in data["hops"] for h in hop["headlines"]]
        assert len(set(sids)) == 4
        assert db_svc.db.proof_calls == 0

    def test_a_snippet_names_the_pair_when_the_headline_does_not(self, world):
        hop = _path(_svc(world), 1, 3)["hops"][0]
        shown = {h["sitemap_id"]: h for h in hop["headlines"]}
        assert shown[102]["snippet"] == _snip(1, 2) and shown[102]["snippet_lang"] == "id"
        assert not shown[101].get("snippet")                                   # the headline already names both

    @pytest.mark.parametrize("a,z,why", [
        (4, 6, "ii: two articles, one outlet"),
        (7, 9, "iii: body-only mentions"),
        (10, 12, "iv: rich list and stock list headlines"),
        (13, 15, "v: the proofs are shared between the hops"),
        (19, 21, "vi: the only middle node is a LOCATION"),
    ])
    def test_ii_to_vi_are_no_clean_path(self, world, a, z, why):
        data = _path(_svc(world), a, z)
        assert data["status"] == "no_clean_path", why
        assert data["nodes"] == [] and data["hops"] == []

    def test_a_single_hop_without_two_outlets_is_not_even_direct(self, world):
        for a, z in ((4, 5), (7, 8), (10, 11)):
            assert _path(_svc(world), a, z)["status"] == "no_clean_path", (a, z)

    def test_v_older_than_the_window_is_not_proof_but_inside_a_longer_window_it_is(self, world):
        svc = _svc(world)
        assert _path(svc, 16, 18, "1m")["status"] == "no_clean_path"
        longer = _path(svc, 16, 18, "2m")
        assert longer["status"] == "hidden_path" and [n["id"] for n in longer["nodes"]] == [16, 17, 18]

    def test_vi_a_location_may_be_endpoint_a_or_z_but_never_the_middle(self, world):
        svc = _svc(world)
        to_loc = _path(svc, 19, 20)
        assert to_loc["status"] == "direct" and [n["id"] for n in to_loc["nodes"]] == [19, 20]
        a_loc = _path(svc, 22, 24)
        z_loc = _path(svc, 24, 22)
        assert a_loc["status"] == "hidden_path" and [n["id"] for n in a_loc["nodes"]] == [22, 23, 24]
        assert z_loc["status"] == "hidden_path" and [n["id"] for n in z_loc["nodes"]] == [24, 23, 22]
        assert all(n["type"] != "LOCATION" for n in a_loc["nodes"][1:-1])

    def test_listicle_headlines_are_not_evidence(self):
        for headline in ("Daftar orang terkaya Indonesia 2026", "10 orang terkaya RI versi Forbes",
                         "Saham pilihan hari ini: BBCA, TLKM", "Rekomendasi saham untuk Senin", "Top gainers dan top losers",
                         "Ringkasan berita ekonomi sepekan", "Rangkuman pasar akhir pekan", "Rekap IHSG sepanjang 2026",
                         "Kaleidoskop ekonomi 2026"):
            assert gn.is_listicle_headline(headline), headline
        for headline in ("Anto Wijaya dan Maju Jaya teken kerja sama", "Presiden bertemu pengusaha di Istana"):
            assert not gn.is_listicle_headline(headline), headline

    def test_whole_word_matching_only(self):
        text = gn.fold_text("Pak Budi Santoso dan Bank Mandiri Taspen")
        assert gn.names_in(text, [gn.fold_text("Budi Santoso")]) is True
        assert gn.names_in(text, [gn.fold_text("Mandiri")]) is True
        assert gn.names_in(text, [gn.fold_text("Budi San")]) is False       # a prefix of a word is not the word
        assert gn.names_in(text, [gn.fold_text("Santo")]) is False

    def test_evidence_state_keeps_newest_first_with_a_per_outlet_cap(self):
        b = _load_builder()
        st = b.EvidenceState()
        key = (5 << 32) | 9
        st.merge(np.array([key] * 5, dtype=np.int64), np.array([10, 40, 30, 20, 50], dtype=np.int64),
                 np.array([0, 0, 0, 0, 0], dtype=np.uint8))
        assert st.count(key) == 5 and st.outlet_count(key) == 1
        assert [s for s, _ in st.slots(key)] == [50, 40, 30]                  # one outlet fills at most 3 slots
        st.merge(np.array([key], dtype=np.int64), np.array([5], dtype=np.int64), np.array([1], dtype=np.uint8))
        assert st.count(key) == 6 and st.outlet_count(key) == 2
        assert [s for s, _ in st.slots(key)] == [50, 40, 30, 5]              # an older article of a new outlet still gets in
        assert st.keys.dtype == np.int64 and st.sid.dtype == np.int32 and st.cnt.dtype == np.uint16

    def test_build_with_checkpoint_resume_is_byte_identical_with_the_evidence_arrays(self, tmp_path):
        b = _load_builder()
        arts = _articles()
        out1, ckpt = tmp_path / "run1", tmp_path / "ckpt"
        b.build_network(b.InMemorySource(arts, ANCHOR), out1, TYPES, params=PARAMS, names=_name_table(),
                        checkpoint_dir=ckpt, checkpoint_days=(30,))
        first = {p.name: p.read_bytes() for p in out1.glob("*.npz")}
        assert gn.load_window(out1, "2m").has_evidence
        for name in ("2m", "3m", "12m", "2y", "all"):
            (out1 / ("%s.npz" % name)).unlink()
        b.build_network(b.InMemorySource(arts, ANCHOR), out1, TYPES, params=PARAMS, names=_name_table(),
                        checkpoint_dir=ckpt, checkpoint_days=(30,), resume=True)
        assert {p.name: p.read_bytes() for p in out1.glob("*.npz")} == first
        out2 = tmp_path / "run2"
        b.build_network(b.InMemorySource(arts, ANCHOR), out2, TYPES, params=PARAMS, names=_name_table())
        assert {p.name: p.read_bytes() for p in out2.glob("*.npz")} == first

    def test_a_build_without_names_is_the_sys345_build(self, tmp_path):
        b = _load_builder()
        b.build_network(b.InMemorySource(_articles(), ANCHOR), tmp_path, TYPES, params=PARAMS)
        net = gn.load_window(tmp_path, "12m")
        assert net.has_evidence is False and net.ev_cnt is None


# --------------------------------------------------------------------------------------------- AC2
OWN_NAMES = {20: "Holding Utama", 21: "Garuda Capital", 22: "Rangga Wibisana", 23: "Bank Titipan Custodian",
             24: "Budi", 25: "Mega Holding", 60: "Perantara Berita", 61: "Perantara Dua"}
OWN_TYPES = {**{i: "ORGANIZATION" for i in range(10, 20)}, **{i: "ORGANIZATION" for i in range(30, 46)},
             20: "ORGANIZATION", 21: "ORGANIZATION", 22: "PERSON", 23: "ORGANIZATION", 24: "PERSON",
             25: "ORGANIZATION", 60: "ORGANIZATION", 61: "ORGANIZATION"}
SNAP, OLD = date(2026, 11, 30), date(2026, 10, 31)
OWN_ROWS = [
    (20, 10, 51.0, SNAP, "controller"), (20, 11, 12.5, SNAP, "controller"),
    (21, 12, 30.0, SNAP, "affiliate"), (21, 13, 8.0, SNAP, "affiliate"),
    (22, 14, 6.5, SNAP, "holder"), (22, 15, 5.0, SNAP, "holder"),
    (23, 16, 40.0, SNAP, "custodian"), (23, 17, 22.0, SNAP, "custodian"),
    (24, 18, 10.0, SNAP, "holder"), (24, 19, 9.0, SNAP, "holder"),
    (20, 12, 99.0, OLD, "controller"),                                       # an older snapshot: never used
] + [(25, 30 + k, 3.0 + k, SNAP, "holder") for k in range(16)]               # one holder of 16 issuers


class OwnDB(WorldDB):
    def names(self, entity_ids):
        return {int(i): OWN_NAMES.get(int(i), "Penerbit %d" % int(i)) for i in entity_ids}

    def headlines(self, sitemap_ids):
        return {int(s): ("Judul %d" % int(s), "OUT%d" % (int(s) % 2), "https://berita.example/%d" % int(s))
                for s in sitemap_ids}

    def snippets(self, sitemap_ids, entity_ids):
        return {}


@pytest.fixture(scope="module")
def own_dir(tmp_path_factory):
    b = _load_builder()
    d = tmp_path_factory.mktemp("sys351_own")
    ids = sorted(set(OWN_TYPES))
    # news route 10 - 60 - 11 is as long as the ownership route 10 - 20 - 11 and fully proven
    evidence = {(10, 60): [(2001, 0), (2002, 1)], (60, 11): [(2003, 0), (2004, 1)],
                (11, 61): [(2005, 0), (2006, 1)], (61, 12): [(2007, 0), (2008, 1)]}
    edges = [(10, 60, 0.9, 2, 2), (60, 11, 0.9, 2, 2), (11, 61, 0.9, 2, 2), (61, 12, 0.9, 2, 2)]
    gn.GeneralNetwork.from_edges([10, 11, 12, 60, 61], OWN_TYPES, edges, evidence=evidence).save(d / "12m.npz")
    np.savez(d / "shielded.npz", sitemap_id=np.zeros(0, dtype=np.int64))
    own = b.build_ownership(OWN_ROWS, OWN_TYPES, OWN_NAMES)
    own.save(d / "ksei.npz")
    assert ids
    return d


def _own_svc(d):
    return jaringan.JaringanService(d, OwnDB())


class TestAC2KseiOwnership:
    def test_build_ownership_keeps_the_latest_snapshot_and_drops_custodian_and_guarded_rows(self):
        b = _load_builder()
        own = b.build_ownership(OWN_ROWS, OWN_TYPES, OWN_NAMES)
        held = set(zip(own.holder.tolist(), own.issuer.tolist()))
        assert (20, 10) in held and (21, 12) in held and (22, 14) in held
        assert not {(23, 16), (23, 17)} & held                               # custodian
        assert not {(24, 18), (24, 19)} & held                               # is_ksei_person_guarded("Budi")
        assert (20, 12) not in held                                          # older snapshot
        assert set(own.kind.tolist()) <= {1, 2, 3}

    def test_controller_row_proves_a_hop_and_beats_the_equally_long_news_route(self, own_dir):
        data = _own_svc(own_dir).path(10, 11, "12m", "id")
        assert data["status"] == "hidden_path" and [n["id"] for n in data["nodes"]] == [10, 20, 11]
        assert [h["kind"] for h in data["hops"]] == ["ownership", "ownership"]
        first = data["hops"][0]["ownership"]
        assert first["holder"] == 20 and first["issuer"] == 10
        assert first["stake_pct"] == pytest.approx(51.0) and first["holder_kind"] == "controller"
        assert first["as_of"] == "2026-11-30"
        assert data["hops"][1]["ownership"]["stake_pct"] == pytest.approx(12.5)
        assert all(h["headlines"] == [] for h in data["hops"])

    def test_affiliate_and_holder_rows_prove_a_hop(self, own_dir):
        svc = _own_svc(own_dir)
        aff = svc.path(12, 13, "12m", "en")
        assert aff["status"] == "hidden_path" and [n["id"] for n in aff["nodes"]] == [12, 21, 13]
        assert aff["hops"][0]["ownership"]["holder_kind"] == "affiliate"
        hold = svc.path(14, 15, "12m", "en")
        assert hold["status"] == "hidden_path" and [n["id"] for n in hold["nodes"]] == [14, 22, 15]
        assert hold["hops"][1]["ownership"]["holder_kind"] == "holder"
        assert hold["hops"][1]["ownership"]["stake_pct"] == pytest.approx(5.0)

    def test_a_direct_ownership_link_is_direct(self, own_dir):
        data = _own_svc(own_dir).path(20, 10, "12m", "id")
        assert data["status"] == "direct" and data["hops"][0]["kind"] == "ownership"
        assert data["hops"][0]["ownership"]["holder_kind"] == "controller"

    def test_custodian_guarded_person_and_the_16_issuer_holder_are_never_a_middle(self, own_dir):
        svc = _own_svc(own_dir)
        assert svc.path(16, 17, "12m", "id")["status"] == "no_clean_path"      # via the custodian
        assert svc.path(18, 19, "12m", "id")["status"] == "no_clean_path"      # via the guarded person
        assert svc.path(30, 31, "12m", "id")["status"] == "no_clean_path"      # via a holder of 16 issuers
        endpoint = svc.path(25, 30, "12m", "id")                               # ... who may still be an endpoint
        assert endpoint["status"] == "direct" and endpoint["hops"][0]["ownership"]["stake_pct"] == pytest.approx(3.0)

    def test_only_the_latest_snapshot_is_walked(self, own_dir):
        # 11 - 20 - 12 would exist only through the October row; 11 - 61 - 12 is a news route of 2 hops, proven
        data = _own_svc(own_dir).path(11, 12, "12m", "id")
        assert data["status"] == "hidden_path" and [n["id"] for n in data["nodes"]] == [11, 61, 12]
        assert [h["kind"] for h in data["hops"]] == ["news", "news"]


# --------------------------------------------------------------------------------------------- AC3
NEW_KEYS = ["JARINGAN_NAMED_TOGETHER", "JARINGAN_OWNERSHIP_LINE", "JARINGAN_OWN_KIND_CONTROLLER",
            "JARINGAN_OWN_KIND_AFFILIATE", "JARINGAN_OWN_KIND_HOLDER", "JARINGAN_STRICT_NOTE"]


class SnippetDB(WorldDB):
    """Article 102 carries a snippet that is a benchmark wrap (an ADR-037 price pattern) and names both ends."""

    def snippets(self, sitemap_ids, entity_ids):
        wrap = "IHSG naik 1,2 persen setelah %s bertemu %s." % (NAMES[1], NAMES[2])
        out = super().snippets(sitemap_ids, entity_ids)
        if 102 in {int(s) for s in sitemap_ids}:
            out[102] = [wrap]
        return out


class TestAC3CompatibilityAndCopy:
    def test_a_window_without_the_evidence_arrays_keeps_the_legacy_engine(self, tmp_path):
        from tests.unit import test_sys346_acceptance as t346
        t346._write_windows(tmp_path)
        db = t346.FakeDB()
        svc = jaringan.JaringanService(tmp_path, db)
        data = svc.path(1, 4, "12m", "id")
        assert gn.load_window(tmp_path, "12m").has_evidence is False
        assert data["status"] == "hidden_path" and [n["id"] for n in data["nodes"]] == [1, 2, 3, 4]
        assert db.proof_calls, "legacy windows still ask the DB for proofs"
        assert all(len(h["headlines"]) == 2 for h in data["hops"])

    def test_the_legacy_suites_still_pass_unedited(self):
        files = [str(REPO / "tests" / "unit" / ("test_sys%d_acceptance.py" % n)) for n in (345, 346, 347)]
        run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *files],
                             cwd=REPO, capture_output=True, text=True)
        assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-500:]

    def test_new_copy_keys_exist_in_both_languages_with_matching_placeholders(self):
        for name in NEW_KEYS:
            assert hasattr(copy_id, name) and hasattr(copy_en, name), name
            a, b = getattr(copy_id, name), getattr(copy_en, name)
            assert isinstance(a, str) and isinstance(b, str) and a.strip() and b.strip() and a != b, name
            assert sorted(re.findall(r"\{[^{}]*\}", a)) == sorted(re.findall(r"\{[^{}]*\}", b)), name

    def test_copy_says_named_together_and_never_connected(self):
        assert "named together" in copy_en.JARINGAN_NAMED_TOGETHER.lower()
        assert "disebut bersama" in copy_id.JARINGAN_NAMED_TOGETHER.lower()
        for name in NEW_KEYS:
            assert not re.search(r"connect|terhubung|tersambung", getattr(copy_en, name), re.I), name
            assert not re.search(r"connect|terhubung|tersambung", getattr(copy_id, name), re.I), name

    def test_proven_path_has_id_and_en_labels_and_unchanged_news(self, world):
        svc = _svc(world)
        d_id, d_en = svc.path(1, 3, "12m", "id"), svc.path(1, 3, "12m", "en")
        assert d_id["lang"] == "id" and d_en["lang"] == "en"
        want_id = copy_id.JARINGAN_NAMED_TOGETHER.format(n=2, outlets=2)
        want_en = copy_en.JARINGAN_NAMED_TOGETHER.format(n=2, outlets=2)
        assert d_id["hops"][0]["label"] == want_id and d_en["hops"][0]["label"] == want_en
        assert want_id != want_en
        for d in (d_id, d_en):
            for hop in d["hops"]:
                for h in hop["headlines"]:
                    assert h["lang"] == "id" and h["headline"]
        assert [h.get("snippet") for h in d_id["hops"][0]["headlines"]] == [h.get("snippet") for h in d_en["hops"][0]["headlines"]]

    def test_ownership_label_names_ksei_stake_and_date_in_both_languages(self, own_dir):
        svc = _own_svc(own_dir)
        for lang, table in (("id", copy_id), ("en", copy_en)):
            label = svc.path(10, 11, "12m", lang)["hops"][0]["label"]
            assert "KSEI" in label and "51" in label and "2026" in label
            kind = getattr(table, "JARINGAN_OWN_KIND_CONTROLLER")
            assert kind in label

    def test_snippets_carry_lang_id_in_the_json_and_the_page_script(self):
        js = (REPO / "newscrawler" / "web" / "static" / "jaringan.js").read_text(encoding="utf-8")
        assert re.search(r"snippet[\s\S]{0,400}tag\(\w+, true\)", js), "the snippet element must be tagged lang=id"
        assert "ownership" in js and "label" in js
        css = (REPO / "newscrawler" / "web" / "static" / "style.css").read_text(encoding="utf-8")
        assert ".jaringan-snippet" in css

    def test_public_safe_mode_withholds_a_price_pattern_snippet(self, world, monkeypatch):
        monkeypatch.delenv("NUSARADAR_PUBLIC_SAFE", raising=False)             # ON unless "0"
        svc = jaringan.JaringanService(world, SnippetDB())
        hop = svc.path(1, 3, "12m", "id")["hops"][0]
        shown = {h["sitemap_id"]: h for h in hop["headlines"]}
        assert shown[102]["snippet"] == ""
        assert shown[102]["headline"]                                          # the proof article itself stays
        monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
        private = jaringan.JaringanService(world, SnippetDB()).path(1, 3, "12m", "id")["hops"][0]
        assert {h["sitemap_id"]: h for h in private["headlines"]}[102]["snippet"].startswith("IHSG naik 1,2 persen")


# ------------------------------------------------------------------------------------- AC4 / AC5 hygiene
class TestLiveGateScripts:
    def test_check_jaringan_paths_exists_with_the_documented_options(self):
        text = CHECK_PATHS.read_text(encoding="utf-8")
        for token in ("--pairs", "--seed", "--dir", "open_readonly", "peak_mb"):
            assert token in text, token
        assert not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE)\b", text), "the check is read-only"

    def test_check_jaringan_p95_can_point_at_another_network_directory(self):
        assert "--dir" in CHECK_P95.read_text(encoding="utf-8")

    def test_new_code_stays_read_only_and_ml_free(self):
        for path in (BUILDER_PATH, REPO / "newscrawler" / "core" / "general_network.py",
                     REPO / "newscrawler" / "web" / "jaringan.py", CHECK_PATHS):
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"^\s*(import|from)\s+(torch|onnxruntime|sentence_transformers|sklearn|transformers|faiss)\b",
                                 text, re.M), path.name
            assert not re.search(r"""["']\s*(INSERT INTO|UPDATE |DELETE FROM|DROP |ALTER TABLE|CREATE TABLE)""", text), path.name
