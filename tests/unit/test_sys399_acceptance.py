"""SYS-399 (#808): the /jaringan panel lists both stakes of a mutual holding that reaches the graph only by a path.

AC1  Two parties that hold each other, in the graph only through a path: under All or Ownership the panel of either
     lists both stakes, one under Shareholders and one under Stakes held.
AC2  A path hop with one ownership row between its parties: that stake is listed once.

The path is the real `JaringanService.path` answer, the ego answer lacks the pair, and the served page script renders
both in Node (the SYS-365 harness). No DB, no network, no browser. Frozen at the Red commit
(.claude/qa-rules.md): never edit; add reproductions only.
"""
from datetime import date

import numpy as np
import pytest

from newscrawler.core import general_network as gn
from newscrawler.web import jaringan
from tests.unit.test_sys345_acceptance import _load_builder
from tests.unit.test_sys356_acceptance import client  # noqa: F401
from tests.unit.test_sys365_acceptance import LANGS, _js_copy, _page, _run, by_class, text_of

A, B, C = 10, 20, 11
TYPES = {A: "ORGANIZATION", B: "ORGANIZATION", C: "ORGANIZATION"}
NAMES = {A: "PT Satu", B: "PT Dua", C: "PT Tiga"}
DAY = date(2026, 11, 30)
MUTUAL = [(B, A, 2.88, DAY, "holder"), (A, B, 4.91, DAY, "holder")]    # A has 2.88% from B and 4.91% of B
TAIL = [(B, C, 12.5, DAY, "controller")]
STAKE = {"en": {2.88: "2.88%", 4.91: "4.91%", 12.5: "12.5%"}, "id": {2.88: "2,88%", 4.91: "4,91%", 12.5: "12,5%"}}


class DB:
    def names(self, entity_ids):
        return {int(i): NAMES.get(int(i), "") for i in entity_ids}


def _path(tmp_path, rows, lang):
    d = tmp_path / "net"
    d.mkdir()
    gn.GeneralNetwork.from_edges([A, C], TYPES, [], evidence={}).save(d / "12m.npz")
    np.savez(d / "shielded.npz", sitemap_id=np.zeros(0, dtype=np.int64))
    _load_builder().build_ownership(rows, TYPES, NAMES).save(d / "ksei.npz")
    data = jaringan.JaringanService(d, DB()).path(A, C, "12m", lang)
    assert [n["id"] for n in data["nodes"]] == [A, B, C], data
    return data


def _sections(client, tmp_path, lang, rows, selected, layer):
    """{section: [button texts]} of the panel of `selected`; the ego answer holds only A, so the path brings the rest."""
    ego = {"seed": A, "message": "", "stats": {"nodes": 1}, "legend": {"P": "P", "O": "O", "L": "L"},
           "nodes": {"id": [A], "name": [NAMES[A]], "type": ["ORGANIZATION"], "cluster": [0], "x": [0], "y": [0],
                     "ring": [0], "parent": [None]},
           "links": {k: [] for k in ("a", "b", "kind", "holder", "holder_kind", "stake_pct", "as_of",
                                     "back_holder_kind", "back_stake_pct", "back_as_of", "n", "outlets", "npmi")}}
    out = _run(tmp_path, ["jaringan3d_page.js"], _js_copy(_page(client, lang)), lang,
               {"view": "3d", "a": str(A), "z": str(C)},
               {"/api/jaringan/ego": ego, "/api/jaringan/path": _path(tmp_path, rows, lang)},
               [{"do": "choose", "id": selected}, {"do": "layer", "layer": layer, "snap": "jaringan-proof"}])
    return {s["data"]["section"]: [text_of(b) for b in by_class(s, "jaringan-link-btn")]
            for s in by_class(out["snaps"][0], "jaringan-section")}


def _listed(rows_of_section, lang, other, stake):
    return [t for t in rows_of_section if NAMES[other] in t and STAKE[lang][stake] in t]


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("layer", ["all", "own"])
@pytest.mark.parametrize("selected,other,held_by_other,held_by_selected", [(A, B, 2.88, 4.91), (B, A, 4.91, 2.88)])
def test_ac1_both_stakes_of_a_mutual_holding_on_a_path_are_listed(client, tmp_path, lang, layer, selected, other,
                                                                  held_by_other, held_by_selected):
    sections = _sections(client, tmp_path, lang, MUTUAL + TAIL, selected, layer)
    assert len(_listed(sections.get("holders", []), lang, other, held_by_other)) == 1, sections
    assert len(_listed(sections.get("stakes", []), lang, other, held_by_selected)) == 1, sections


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("selected,section,other", [(A, "holders", B), (B, "stakes", A)])
def test_ac2_one_row_of_a_path_hop_is_listed_once(client, tmp_path, lang, selected, section, other):
    sections = _sections(client, tmp_path, lang, MUTUAL[:1] + TAIL, selected, "all")
    texts = [(key, t) for key, ts in sections.items() for t in ts if NAMES[other] in t]
    assert len(texts) == 1 and texts[0][0] == section and STAKE[lang][2.88] in texts[0][1], sections
