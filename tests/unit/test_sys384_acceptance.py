"""SYS-384 (#785) acceptance tests AC1-AC2: one spacing scale, one radius grammar, square tags vs pill chips.

AC1  The spacing, radius and jar3d-line tokens exist; every margin, padding and gap length from .05 to 2.25rem uses a
     spacing token; `999px` is only `--radius-pill` or its fallback; the dead selectors and tokens are gone.
AC2  Static and linked labels render; static labels are square, borderless and have no hover; linked and button chips
     are pills with a `--control-line` border; selected filters and tabs are solid accent through aria-pressed or
     aria-selected, the current nav item soft accent through aria-current; `.card` and `.timeline-moment` never hover.
AC3-AC5 are live runs (`scripts/check_web_ux.py`).
No DB, no network, no browser. Frozen at the Red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import copy as copymod
import json
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core.link_graph import Groups
from newscrawler.web import entity_pages
from newscrawler.web.entity_pages import PairRow
from newscrawler.web.newsletter_pages import NewsletterStore
from newscrawler.web.site_stats import SiteStats
from tests.unit import test_sys245_acceptance, test_sys318_acceptance as s318

STYLE_CSS = Path(app_mod.__file__).parent / "static" / "style.css"
CSS = re.sub(r"/\*.*?\*/", "", STYLE_CSS.read_text(encoding="utf-8"), flags=re.S)
RULES = test_sys245_acceptance._parse_rules(CSS)

SPACE = {"hair": 0.125, "1": 0.25, "2": 0.5, "3": 0.75, "4": 1.0, "5": 1.5, "6": 2.0}
SPACING_PROP = re.compile(r"^(?:margin|padding)(?:-[a-z-]+)?$|^(?:row-|column-)?gap$")


def _declarations():
    for media, selector, decls in RULES:
        for prop, value in decls:
            yield media, selector, prop.strip().lower(), value.strip()


def _root_value(token):
    m = re.search(r"(?m)^:root\s*\{(.*?)\n\}", CSS, re.S)
    found = re.search(r"%s\s*:\s*([^;]+);" % re.escape(token), m.group(1))
    return found.group(1).strip() if found else None


def _strip_vars(value):
    previous = None
    while previous != value:
        previous = value
        value = re.sub(r"var\((?:[^()]|\([^()]*\))*\)", " ", value)
    return value


# ── AC1 ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", sorted(SPACE))
def test_ac1_spacing_tokens_are_defined_in_rem(name):
    value = _root_value("--space-" + name)
    assert value and value.endswith("rem"), name
    assert float(value[:-3]) == SPACE[name]


def test_ac1_radius_and_stage_line_tokens_are_defined():
    assert _root_value("--radius-pill") == "999px"
    assert _root_value("--radius-tag") == "4px"
    assert _root_value("--jar3d-line")


def test_ac1_the_three_rhythm_tokens_stay():
    for token in ("--gap-section", "--gap-block", "--page-top"):
        assert _root_value(token), token


def test_ac1_every_small_margin_padding_and_gap_uses_a_spacing_token():
    raw = []
    for media, selector, prop, value in _declarations():
        if not SPACING_PROP.match(prop):
            continue
        for number, unit in re.findall(r"(\d*\.?\d+)(rem|em|px)", _strip_vars(value)):
            rem = float(number) / 16 if unit == "px" else float(number)
            if 0.05 - 1e-9 <= rem <= 2.25 + 1e-9:
                raw.append(f"{media or ''} {selector} {{ {prop}: {value} }}")
                break
    assert not raw, f"{len(raw)} raw spacing lengths, e.g. {raw[:8]}"


def test_ac1_999px_only_in_the_pill_token_or_its_fallback():
    left = re.sub(r"--radius-pill\s*:\s*999px|var\(--radius-pill\s*,\s*999px\)", "", CSS)
    assert "999px" not in left


def test_ac1_stage_borders_use_the_jar3d_line_token():
    left = re.sub(r"--jar3d-line\s*:\s*[^;]+;", "", CSS)
    for media, selector, prop, value in _declarations():
        if prop.startswith("border"):
            assert not re.search(r"rgba\(\s*232\s*,\s*236\s*,\s*245", value), f"{selector} {prop}: {value}"
    assert left.count("var(--jar3d-line)") >= 6


@pytest.mark.parametrize("dead", [
    r"\.trending-deck\b", r"\.deck-[a-z]", r"\.entity-pill", r"\.entity-dir-trigger\b", r"\.edisi-quick-filters\b",
    r"\.svg-heat-cell\b", r"\.svg-compass-axis\b", r"\.svg-coverage-footer\b", r"\.svg-spektrum-grid\b",
    r"\.rail-link-sub\b", r"--svg-heat-",
])
def test_ac1_dead_selectors_and_tokens_are_gone(dead):
    assert not re.search(dead, CSS), dead


# ── AC2: rendering ───────────────────────────────────────────────────────────

class _Store(s318._PolishEntityStore):
    def comention_pairs(self, eid, limit):
        return [PairRow(11, "Sri Mulyani", "PERSON", 9), PairRow(13, "Jakarta", "LOCATION", 4)] if eid == 10 else []


@pytest.fixture
def env(tmp_path, monkeypatch):
    edition = copymod.deepcopy(s318.EDITION_DEC)
    lead = edition["lead_stories"][0]
    lead["terkait_tickers"] = ["BBCA", "ZZZZ"]
    lead["sources"].append({"outlet": "Antara", "url": "", "headline": "Tanpa tautan", "sitemap_id": 1002})
    (tmp_path / "2026-12-16-edition.json").write_text(json.dumps(edition), encoding="utf-8")
    newsletter = NewsletterStore(db_client=None, digests_dir=tmp_path)
    newsletter.resolve_entity_links = lambda tickers: {"BBCA": 10}
    world = s318.TimelineWorld()
    world.entity(10, "Bank Central Asia", "ORGANIZATION", count=2316, ticker="BBCA")
    world.listed[10] = ("BBCA", "Keuangan")
    world.entity(11, "Sri Mulyani", "PERSON", count=410)
    world.entity(13, "Jakarta", "LOCATION", count=90)
    world.article(20, "Bank Central Asia dan Sri Mulyani Bahas Dividen", s318.TODAY, "Bank Central Asia.")
    store = _Store(world)
    stats = SiteStats(articles=1, portals=1, updated_wib=datetime(2026, 12, 16, 20, 16),
                      portal_options=(("KONTAN", "Kontan"),), rising_entities=(), active_portals=1, total_portals=1)
    monkeypatch.setattr(app_mod, "_get_site_stats", lambda: SimpleNamespace(get=lambda: stats))
    monkeypatch.setattr(app_mod, "_get_newsletter_store", lambda: newsletter)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store)
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", False)
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    monkeypatch.setattr(entity_pages.comentions, "load_credited_source_ids", lambda *a, **k: frozenset())
    monkeypatch.setattr(entity_pages, "build_groups", lambda edges: Groups([], []))
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


def test_ac2_static_and_linked_entity_and_source_labels_render(env):
    html = env.get("/edisi/2026-12-16").text
    for tag, cls in (("a", "edisi-entity-chip"), ("span", "edisi-entity-chip is-static"),
                     ("a", "edisi-source-chip"), ("span", "edisi-source-chip")):
        assert re.search(rf'<{tag} class="{cls}"', html), f"{tag}.{cls}"


def test_ac2_static_and_linked_comention_labels_render(env):
    html = env.get("/entitas/10/inspector").text
    assert re.search(r'<a class="inspector-comention-chip"', html)
    assert re.search(r'<span class="inspector-comention-chip"', html)


# ── AC2: the stylesheet ──────────────────────────────────────────────────────

def _compound(selector):
    """The subject compound of a complex selector."""
    return re.split(r"\s*[>+~]\s*|\s+(?![^\[]*\])", selector.strip())[-1]


def _matches(selector, tag, classes, hover):
    """Whether the selector's subject can match <tag class=...> (ancestors are not checked)."""
    part = _compound(selector)
    if "::" in part or "[" in part or ":focus" in part:
        return False
    if (":hover" in part) != hover:
        return False
    part = re.sub(r":[a-z-]+(\([^)]*\))?", "", part)
    want_tag = re.match(r"^[a-z]+", part)
    wanted = set(re.findall(r"\.([\w-]+)", part))
    if not wanted or "#" in part:
        return False
    return wanted <= set(classes) and (not want_tag or want_tag.group(0) == tag)


def _applying(tag, classes, hover=False):
    """(specificity, order, media, selector, decls) of the rules that apply to the element, weakest first."""
    out = []
    for order, (media, selector, decls) in enumerate(RULES):
        for one in selector.split(","):
            if _matches(one, tag, classes, hover):
                spec = (len(re.findall(r"\.[\w-]+|:hover|\[", one)), len(re.findall(r"(?:^|\s)[a-z]+", one.strip())))
                out.append((spec, order, media or "", one.strip(), decls))
    return sorted(out, key=lambda r: (r[0], r[1]))


def _cascade(tag, classes):
    """radius and border as the cascade leaves them, outside media queries; media values are listed apart."""
    radius, width, colour, media_radius = None, None, None, []
    for _spec, _order, media, _selector, decls in _applying(tag, classes):
        for prop, value in decls:
            prop, value = prop.strip().lower(), value.strip()
            if media:
                if prop == "border-radius":
                    media_radius.append(value)
                continue
            if prop == "border-radius":
                radius = value
            elif prop == "border":
                width = None if value in ("0", "none") else value
                found = re.search(r"var\(--[\w-]+\)|transparent|color-mix\(.*\)", value)
                colour = found.group(0) if found and width else None
            elif prop == "border-color":
                colour = value
    return radius, width, colour, media_radius


def _is_radius(value, token):
    return bool(value) and re.fullmatch(r"var\(--radius-%s(?:\s*,\s*[\d.]+px)?\)" % token, value) is not None


STATIC_LABELS = [
    ("span", ("edisi-entity-chip", "is-static")), ("span", ("edisi-source-chip",)),
    ("span", ("inspector-comention-chip",)), ("span", ("topic",)), ("span", ("badge-pill",)),
    ("span", ("badge-pill", "badge-accent")), ("span", ("badge-pill", "badge-cycle")), ("span", ("rail-count",)),
    ("li", ("timeline-month",)), ("span", ("timeline-counts-pill",)), ("span", ("edisi-story-kicker",)),
    ("span", ("edisi-quick-tag",)), ("span", ("edisi-badge-coral",)), ("span", ("edisi-badge-mint",)),
    ("span", ("edisi-consensus-pill",)),
]


@pytest.mark.parametrize("tag, classes", STATIC_LABELS, ids=lambda v: ".".join(v) if isinstance(v, tuple) else v)
def test_ac2_static_labels_are_square_borderless_and_do_not_hover(tag, classes):
    radius, width, _colour, media_radius = _cascade(tag, classes)
    assert _is_radius(radius, "tag"), f"border-radius {radius}"
    assert all(_is_radius(v, "tag") for v in media_radius), media_radius
    assert width is None, f"border {width}"
    hovers = [r[3] for r in _applying(tag, classes, hover=True)]
    assert not hovers, f"hover rules on a static label: {hovers}"


LINKED_CHIPS = [
    ("a", ("edisi-entity-chip",)), ("a", ("edisi-source-chip",)), ("a", ("inspector-comention-chip",)),
    ("a", ("entity-chip",)), ("a", ("jump-pill",)), ("a", ("jump-pill", "jump-pill-primary")),
    ("button", ("filter-chip",)), ("a", ("edisi-jump-link",)), ("button", ("edisi-topic-chip",)),
    ("a", ("entity-tab",)), ("a", ("radar-member-chip",)), ("a", ("ksei-group-chip",)),
    ("a", ("edisi-month-pill",)), ("a", ("lang-toggle",)), ("button", ("jaringan-pill",)),
]


@pytest.mark.parametrize("tag, classes", LINKED_CHIPS, ids=lambda v: ".".join(v) if isinstance(v, tuple) else v)
def test_ac2_linked_and_button_chips_are_pills_with_a_control_border(tag, classes):
    radius, width, colour, media_radius = _cascade(tag, classes)
    assert _is_radius(radius, "pill"), f"border-radius {radius}"
    assert all(_is_radius(v, "pill") for v in media_radius), media_radius
    assert width, "no border"
    assert colour == "var(--control-line)", f"border colour {colour}"


def _exact(selector, prop):
    values = [v for media, sel, p, v in _declarations()
              if p == prop and selector in [s.strip() for s in sel.split(",")]]
    assert values, f"no {prop} for {selector}"
    return values


@pytest.mark.parametrize("selector", [".chip-radio span", ".examples button", ".active-filters button"])
def test_ac2_chips_styled_by_element_are_pills_with_a_control_border(selector):
    assert _is_radius(_exact(selector, "border-radius")[0], "pill")
    assert "var(--control-line)" in _exact(selector, "border")[0]


@pytest.mark.parametrize("selector", [
    '.filter-chip[aria-pressed="true"]', '.edisi-topic-chip[aria-pressed="true"]',
    '.entity-tab[aria-selected="true"]', '.jaringan-pill[aria-pressed="true"]',
])
def test_ac2_selected_filters_and_tabs_are_solid_accent(selector):
    assert _exact(selector, "background") == ["var(--accent)"]
    assert _exact(selector, "color") == ["var(--accent-ink)"]


def test_ac2_selected_state_is_read_from_aria_only():
    assert not re.search(r"\.(?:edisi-topic-chip|entity-tab|filter-chip|jaringan-pill)\.is-active", CSS)


@pytest.mark.parametrize("selector", [
    '.mode-link[aria-current="page"]', '.rail-link[aria-current="page"]',
    '.mobile-nav-link[aria-current="page"]', '.mobile-more-link[aria-current="page"]',
])
def test_ac2_the_current_nav_item_is_soft_accent(selector):
    assert _exact(selector, "background") == ["var(--accent-soft)"]
    assert _exact(selector, "color") == ["var(--accent)"]


@pytest.mark.parametrize("subject", ["card", "timeline-moment"])
def test_ac2_cards_and_moments_have_no_hover_rule(subject):
    hovers = [sel for _m, selector, _d in RULES for sel in selector.split(",")
              if re.search(r"\.%s(?![\w-])[^\s>+~]*:hover" % subject, sel)]
    assert not hovers, hovers
