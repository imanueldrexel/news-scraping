"""SYS-377 (#777): readable Story Fingerprint and story-flow pages.

AC1  one summary block with the three counts, before the cascade and the publication list; a delay on each dated
     publication, no time or delay figure on an undated one.
AC4  no section h2 larger than the page h1; touch viewports get a tap hint without a key name.
AC2/AC3/AC5 are live runs (scripts/check_web_ux.py spektrum|alur, scripts/check_svg_surfaces_p95.py).
Frozen at the red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
import re
from pathlib import Path

import pytest

from newscrawler.core import web_copy as copy_id
from newscrawler.core import web_copy_en as copy_en
from tests.unit.test_sys341_acceptance import _build_client
from tests.unit.test_sys368_acceptance import (  # noqa: F401  (world is a fixture)
    EV_LONG, EV_UNDATED_SHOWN, _get, _items, _text, _tree, _walk, world)

CSS = re.sub(r"/\*.*?\*/", "", (Path(__file__).resolve().parents[2] / "newscrawler" / "web" / "static" /
                               "style.css").read_text(encoding="utf-8"), flags=re.S)
COPY = {"id": copy_id, "en": copy_en}
COUNT_IDS = ["sidik-outlets", "sidik-groups", "sidik-texts"]


def _nodes(markup):
    return list(_walk(_tree(markup)))


def _classes(node):
    return node["attrs"].get("class", "").split()


# ── AC1 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("lang", ["id", "en"])
@pytest.mark.parametrize("hx", [False, True])
def test_ac1_the_three_counts_share_one_summary_block_before_both_lists(world, lang, hx):
    html = _get(world, f"/peristiwa/{EV_LONG}/spektrum", lang, hx=hx)
    nodes = _nodes(html)
    blocks = [n for n in nodes if [k["attrs"].get("id") for k in n["kids"]] == COUNT_IDS]
    assert len(blocks) == 1, "the three counts, and nothing else, sit in one block"
    block = blocks[0]
    words = {"id": ("3 portal", "grup media independen", "62 teks berbeda"),
             "en": ("3 outlets", "independent media groups", "62 distinct texts")}[lang]
    for kid, expected in zip(block["kids"], words):
        assert expected in _text(kid)
    assert "data-stack" not in html

    at = nodes.index(block)
    cascade = [i for i, n in enumerate(nodes) if "svg-canvas-wrap" in _classes(n)]
    listed = [i for i, n in enumerate(nodes) if n["attrs"].get("id") == "sidik-publications"]
    assert len(cascade) == 1 and len(listed) == 1
    assert at < cascade[0] < listed[0]


@pytest.mark.parametrize("lang", ["id", "en"])
def test_ac1_each_dated_publication_shows_its_delay_and_an_undated_one_none(world, lang):
    copy = COPY[lang]
    items = _items(_get(world, f"/peristiwa/{EV_UNDATED_SHOWN}/spektrum", lang))
    texts = [_text(i) for i in items]
    assert len(texts) == 48
    assert copy.SVG_DELTA_PIONEER in texts[0]
    for n in range(1, 45):                                   # published one minute apart
        assert re.search(rf"{re.escape(copy.SVG_DELTA_MIN.format(n=n))}(?!\w)", texts[n]), (n, texts[n])
    for text in texts[45:]:
        meta = text.split("Tanpa Waktu", 1)[1][3:]           # after the headline's number
        assert not re.search(r"\d|WIB|\b(min|mnt)\b", meta), text
        assert copy.SVG_DELTA_UNDATED not in text and copy.SVG_DELTA_PIONEER not in text


# ── AC4 ──────────────────────────────────────────────────────────────────────

STEPS = {f"var(--{name})": float(value) * 16
         for name, value in re.findall(r"--(step-{1,2}\d|step-\d)\s*:\s*([\d.]+)rem", CSS)}
UA_SIZE = {"h1": 32.0, "h2": 24.0}


def _rules(css):
    """(selector, declarations) of every rule outside an @media block."""
    css = re.sub(r"@[\w-]+[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)
    return [(sel.strip(), body) for group, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
            for sel in group.split(",")]


def _px(value):
    value = value.strip()
    if value.startswith("clamp("):
        value = value[6:-1].split(",")[-1].strip()           # the largest it can be
    if value in STEPS:
        return STEPS[value]
    match = re.fullmatch(r"([\d.]+)(rem|px|em)", value)
    assert match, f"unreadable font size {value!r}"
    return float(match.group(1)) * (1 if match.group(2) == "px" else 16)


def _matches(simple, node):
    tag = re.match(r"[a-z][\w-]*", simple)
    if tag and node["tag"] != tag.group(0):
        return False
    return (all(c in _classes(node) for c in re.findall(r"\.([\w-]+)", simple))
            and all(node["attrs"].get("id") == i for i in re.findall(r"#([\w-]+)", simple)))


def _font_size(path):
    """The size style.css gives the last node of `path` (root first); only tag, class, id and descendant selectors."""
    best, size = (-1, -1, -1), UA_SIZE[path[-1]["tag"]]
    for selector, body in _rules(CSS):
        declared = re.findall(r"(?:^|;)\s*font-size\s*:\s*([^;]+)", body)
        parts = selector.split()
        if not declared or not parts or re.search(r"[:\[>+~*]", selector) or not _matches(parts[-1], path[-1]):
            continue
        ancestors = list(path[:-1])
        for part in reversed(parts[:-1]):
            while ancestors and not _matches(part, ancestors[-1]):
                ancestors.pop()
            if not ancestors:
                break
            ancestors.pop()
        else:
            weight = (selector.count("#"), selector.count("."), sum(bool(re.match(r"[a-z]", p)) for p in parts))
            if weight >= best:
                best, size = weight, _px(declared[-1])
    return size


def _paths(node, trail=()):
    for kid in node["kids"]:
        yield trail + (kid,)
        yield from _paths(kid, trail + (kid,))


def _pages(world, monkeypatch, lang):
    spektrum = _get(world, f"/peristiwa/{EV_LONG}/spektrum", lang)
    client, _ = _build_client(monkeypatch, include_optional_tables=True)
    alur = client.get("/entitas/101/alur", headers={"Cookie": f"ns2_lang={lang}"}).text
    return {"spektrum": spektrum, "alur": alur}


@pytest.mark.parametrize("lang", ["id", "en"])
def test_ac4_no_section_heading_is_larger_than_the_page_heading(world, monkeypatch, lang):
    for name, html in _pages(world, monkeypatch, lang).items():
        paths = list(_paths(_tree(html)))
        h1 = [p for p in paths if p[-1]["tag"] == "h1"]
        h2 = [p for p in paths if p[-1]["tag"] == "h2" and any(n["tag"] == "section" for n in p)]
        assert len(h1) == 1, name
        assert h2 or name == "alur", "the spektrum page has section headings"
        for p in h2:
            assert _font_size(p) <= _font_size(h1[0]), (name, _text(p[-1]), _font_size(p), _font_size(h1[0]))


def _coarse_block():
    match = re.search(r"@media\s*\(pointer:\s*coarse\)\s*\{((?:[^{}]*\{[^{}]*\})*)[^{}]*\}", CSS)
    assert match, "style.css has a (pointer: coarse) block"
    return match.group(1)


@pytest.mark.parametrize("lang", ["id", "en"])
def test_ac4_touch_viewports_get_a_tap_hint_and_others_keep_the_key_hint(world, monkeypatch, lang):
    copy = COPY[lang]
    for name, html in _pages(world, monkeypatch, lang).items():
        nodes = _nodes(html)
        keys = [n for n in nodes if "hint-keys" in _classes(n)]
        touch = [n for n in nodes if "hint-touch" in _classes(n)]
        assert [_text(n) for n in keys] == [copy.SVG_INSPECTOR_HINT], name
        assert [_text(n) for n in touch] == [copy.SVG_OUTLET_TAP_HINT if name == "spektrum" else copy.SVG_TAP_HINT], name
    assert not re.search(r"\b(enter|esc|escape|tab|keyboard)\b", copy.SVG_TAP_HINT, re.I)
    assert copy_id.SVG_TAP_HINT != copy_en.SVG_TAP_HINT
    assert re.search(r"(?<![\w-])\.svg-surface-hint\.hint-touch\s*\{[^}]*display:\s*none", CSS)
    coarse = _coarse_block()
    assert re.search(r"\.hint-keys\s*\{[^}]*display:\s*none", coarse)
    assert re.search(r"\.hint-touch\s*\{[^}]*display:\s*block", coarse)
