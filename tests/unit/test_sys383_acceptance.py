"""SYS-383 (#784) acceptance tests AC1-AC2: dark-mode overlay tokens, the /sidik field border and the group map's root tag.

AC1  `--scrim` and `--shadow-color` are 6-digit hex colours of relative luminance <= 0.05 in the light block and both
     dark blocks; both backdrops use `--scrim`, both `--shadow-*` tokens use `--shadow-color`, none uses `--ink`;
     `.sidik-row input` uses `--control-line`; bare `/sidik` still answers 400.
AC2  On `/entitas/{id}/peta-grup` with two holders (one in the top row), "Main entity" / "Entitas utama" labels exactly
     one node, the page's company, in the diagram, its aria-labels and the phone list; each holder shows its own percentage.
AC3-AC5 are live runs (`scripts/check_web_ux.py`).
No DB, no network, no browser. Frozen at the Red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import html as htmllib
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from newscrawler.web import app as web_app
from newscrawler.web import svg_surfaces

CSS = (Path(__file__).resolve().parents[2] / "newscrawler" / "web" / "static" / "style.css").read_text(encoding="utf-8")
CSS_CODE = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)

THEME_BLOCKS = {
    "light": r"(?m)^:root",
    "dark": r':root\[data-theme="dark"\]',
    "dark-media": r':root:not\(\[data-theme="light"\]\)',
}


def _block(selector_regex):
    m = re.search(selector_regex + r"\s*\{(.*?)\}", CSS_CODE, re.S)
    assert m, selector_regex
    return m.group(1)


def _luminance(hex_colour):
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _rules(selector):
    """The declarations of every rule that names exactly this selector."""
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", CSS_CODE):
        if selector in [s.strip() for s in m.group(1).split(",")]:
            out.append(m.group(2))
    assert out, "no rule for " + selector
    return out


def _values(selector, prop):
    return [v.strip() for body in _rules(selector)
            for v in re.findall(r"(?:^|;)\s*" + re.escape(prop) + r"\s*:\s*([^;]+)", body)]


@pytest.mark.parametrize("theme", sorted(THEME_BLOCKS))
@pytest.mark.parametrize("token", ["scrim", "shadow-color"])
def test_ac1_scrim_and_shadow_colour_are_dark_hex_in_every_theme(theme, token):
    m = re.search(r"--%s\s*:\s*(#[0-9a-fA-F]{6})\s*;" % token, _block(THEME_BLOCKS[theme]))
    assert m, "--%s is not a 6-digit hex in the %s block" % (token, theme)
    assert _luminance(m.group(1)) <= 0.05, "%s %s is too light: %s" % (theme, token, m.group(1))


@pytest.mark.parametrize("selector", [".inspector-backdrop", ".omni-backdrop"])
def test_ac1_backdrops_use_the_scrim_and_not_ink(selector):
    painted = _values(selector, "background")
    assert painted, selector + " paints nothing"
    for value in painted:
        assert "var(--scrim)" in value, value
        assert "var(--ink)" not in value, value


@pytest.mark.parametrize("token", ["shadow-sm", "shadow-md"])
def test_ac1_shadows_use_the_shadow_colour_and_not_ink(token):
    values = re.findall(r"--%s\s*:\s*([^;]+);" % token, CSS_CODE)
    assert values
    for value in values:
        assert "var(--shadow-color)" in value, value
        assert "var(--ink)" not in value, value


def test_ac1_sidik_field_border_is_the_control_line():
    borders = _values(".sidik-row input", "border") + _values(".sidik-row input", "border-color")
    assert borders
    for value in borders:
        assert "var(--control-line)" in value, value


def test_ac1_bare_sidik_still_answers_400(monkeypatch):
    monkeypatch.setattr(web_app, "_shell_context", lambda stats=None: {
        "latest_edition_date": None, "active_portals": 1, "total_portals": 1})
    assert TestClient(web_app.app).get("/sidik", follow_redirects=False).status_code == 400


# ── AC2 ──────────────────────────────────────────────────────────────────────

PAGE_ID, TOP_HOLDER, DEEP_HOLDER = 101, 201, 202
NAMES = {PAGE_ID: "Perusahaan Halaman", TOP_HOLDER: "Pemegang Atas", DEEP_HOLDER: "Pemegang Bawah"}
OWN_PCT = {TOP_HOLDER: "40,0%", DEEP_HOLDER: "12,5%"}
TAGS = {"en": "Main entity", "id": "Entitas utama"}


class _Result:
    def __init__(self, rows=(), value=None):
        self._rows, self._value = list(rows), value

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows

    def scalar(self):
        return self._value


def _stake(holder, pct, hop):
    return SimpleNamespace(
        holder_entity_id=holder, holder_name=NAMES[holder], holder_ticker=None,
        target_entity_id=PAGE_ID, target_name=NAMES[PAGE_ID], target_ticker="HLMN",
        direct_pct=pct, effective_pct=pct, hop_count=hop, is_cycle_member=False, target_mentions=50)


class _Session:
    def execute(self, stmt, params=None):
        low = " ".join(str(stmt).lower().split())
        if "from entities where entity_id = :eid" in low:
            return _Result([SimpleNamespace(entity_id=PAGE_ID, name=NAMES[PAGE_ID], entity_type="ORGANIZATION",
                                            ticker="HLMN", mention_count=50)])
        if "select max(as_of) from entity_effective_ownership" in low:
            return _Result(value=date(2026, 12, 20))
        if "from entity_effective_ownership" in low:
            return _Result([_stake(TOP_HOLDER, 40.0, 1), _stake(DEEP_HOLDER, 12.5, 2)])
        return _Result()

    def rollback(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def fragment(monkeypatch):
    store = svg_surfaces.SvgSurfaceStore(SimpleNamespace(get_session=_Session), ttl_s=0)
    monkeypatch.setattr(web_app, "_get_svg_surface_store", lambda: store)

    def _get(lang):
        r = TestClient(web_app.app, cookies={"ns2_lang": lang}).get(
            f"/entitas/{PAGE_ID}/peta-grup", headers={"HX-Request": "true"})
        assert r.status_code == 200
        return htmllib.unescape(r.text)

    return _get


def _surfaces(html):
    """{surface: {entity id: the text that labels its node}} for the diagram, its aria-labels and the phone list."""
    diagram, aria = {}, {}
    for attrs, body in re.findall(r'<g class="svg-node"(.*?)>(.*?)</g>', html, re.S):
        eid = int(re.search(r'hx-get="/entitas/(\d+)/inspector"', attrs).group(1))
        diagram[eid] = " ".join(re.findall(r'<text class="svg-node-meta"[^>]*>(.*?)</text>', body, re.S))
        aria[eid] = re.search(r'aria-label="([^"]*)"', attrs).group(1)
    listed = {}
    for item in re.findall(r'<li class="svg-tree-item"[^>]*>(.*?)</li>', html, re.S):
        eid = int(re.search(r'href="/entitas/(\d+)"', item).group(1))
        listed[eid] = re.search(r'<span class="svg-tree-meta">(.*?)</span>', item, re.S).group(1)
    return {"diagram": diagram, "aria-label": aria, "phone list": listed}


@pytest.mark.parametrize("lang", ["en", "id"])
def test_ac2_the_main_entity_tag_labels_only_the_page_company(fragment, lang):
    html = fragment(lang)
    for surface, nodes in _surfaces(html).items():
        assert sorted(nodes) == sorted(NAMES), surface
        tagged = [eid for eid, label in nodes.items() if TAGS[lang] in label]
        assert tagged == [PAGE_ID], (surface, nodes)


@pytest.mark.parametrize("lang", ["en", "id"])
def test_ac2_each_holder_shows_its_own_percentage(fragment, lang):
    for surface, nodes in _surfaces(fragment(lang)).items():
        for holder, pct in OWN_PCT.items():
            assert pct in nodes[holder], (surface, holder, nodes[holder])
            for other, other_pct in OWN_PCT.items():
                if other != holder:
                    assert other_pct not in nodes[holder], (surface, holder, nodes[holder])
