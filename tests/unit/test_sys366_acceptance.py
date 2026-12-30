"""SYS-366 (#764): the /jaringan panel lists both stakes of a mutual cross-holding.

AC1  Two parties that hold each other: under All or Ownership the panel of either lists both stakes, one under
     Shareholders and one under Stakes held.
AC2  One ownership row between two parties: listed once, in the section that matches its holder.

The links come from the real `EgoIndex`, and the served page script renders them in Node (the SYS-365 harness).
No DB, no network, no browser. Frozen at the Red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import pytest

from newscrawler.core import general_network as gn
from newscrawler.web import jaringan_ego as ego
from tests.unit.test_sys354_acceptance import ego_dir  # noqa: F401
from tests.unit.test_sys356_acceptance import client  # noqa: F401
from tests.unit.test_sys365_acceptance import LANGS, _js_copy, _page, _run, by_class, text_of

A, B = 900001, 900002
STAKES = {"en": {A: "2.88", B: "4.91"}, "id": {A: "2,88", B: "4,91"}}


def _links(ego_dir, rows):
    kind = next(iter(gn.OWN_KIND_NAMES))
    holder, issuer, stake = zip(*rows)
    own = gn.Ownership(holder, issuer, stake, [kind] * len(rows), [20000] * len(rows), [A, B], [1, 1])
    return ego.build(ego.EgoIndex(gn.load_window(ego_dir, "12m"), own), A, 50, []).links


def _sections(client, tmp_path, lang, links, selected, layer):
    ids = [A, B]
    data = {"seed": A, "message": "", "stats": {"nodes": 2}, "legend": {"P": "P", "O": "O", "L": "L"},
            "nodes": {"id": ids, "name": ["PT Satu", "PT Dua"], "type": ["ORGANIZATION"] * 2, "cluster": [0, 0],
                      "x": [0, 0], "y": [0, 0], "ring": [0, 1], "parent": [None, A]},
            "links": links}
    out = _run(tmp_path, ["jaringan3d_page.js"], _js_copy(_page(client, lang)), lang, {"view": "3d"},
               {"/api/jaringan/ego": data},
               [{"do": "choose", "id": selected}, {"do": "layer", "layer": layer, "snap": "jaringan-proof"}])
    return {s["data"]["section"]: [text_of(b) for b in by_class(s, "jaringan-link-btn")]
            for s in by_class(out["snaps"][0], "jaringan-section")}


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("layer", ["all", "own"])
@pytest.mark.parametrize("selected,other", [(A, B), (B, A)])
def test_ac1_both_stakes_of_a_mutual_holding_are_listed(ego_dir, client, tmp_path, lang, layer, selected, other):
    links = _links(ego_dir, [(A, B, 2.88), (B, A, 4.91)])
    sections = _sections(client, tmp_path, lang, links, selected, layer)
    assert set(sections) == {"holders", "stakes"}, sections
    assert len(sections["holders"]) == 1 and STAKES[lang][other] + "%" in sections["holders"][0], sections
    assert len(sections["stakes"]) == 1 and STAKES[lang][selected] + "%" in sections["stakes"][0], sections


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("selected,section", [(A, "stakes"), (B, "holders")])
def test_ac2_one_row_is_listed_once_under_its_holder(ego_dir, client, tmp_path, lang, selected, section):
    sections = _sections(client, tmp_path, lang, _links(ego_dir, [(A, B, 2.88)]), selected, "all")
    assert set(sections) == {section} and len(sections[section]) == 1, sections
    assert STAKES[lang][A] + "%" in sections[section][0], sections
