"""SYS-385 (#786) acceptance tests AC1-AC3: six text sizes, serif news headlines, one self-hosted icon sprite.

AC1  The six `--step-*` tokens hold 12/13/16/18/23/36 px in rem; every `font-size` is one of them, `inherit` or in the
     one `h1` rule; serif rules ask for weight 600; headings do not keep the 1.6 line height; the number-heavy labels
     use tabular numbers; Nusa Serif is preloaded where headlines show; the 12 font files are unchanged.
AC2  One hidden sprite of 13 symbols (24px viewBox), one `icon(name, size)` macro at 16/20px, a notice file for the
     icons' source and licence, nothing from another host.
AC3  Publisher links that open a new tab carry the `external` icon; no arrows in web copy; chevron, close, zoom icons;
     `Ctrl K` (`⌘K` on a Mac); newsletter copy unchanged.
AC4-AC5 are live runs (`scripts/check_web_ux.py`).
No DB, no network, no browser. Frozen at the Red commit (.claude/qa-rules.md): never edit; add reproductions only.
The body size may fall back to 15.5px (ticket: "If `home` fails at 16 px body text, keep 15.5 px").
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

import newscrawler.web.app as app_mod
from newscrawler.core import newsletter_copy, web_copy, web_copy_en
from tests.unit import test_sys245_acceptance
from tests.unit.test_sys341_acceptance import _build_client
from tests.unit.test_sys384_acceptance import env  # noqa: F401  (fixture)

WEB = Path(app_mod.__file__).parent
TEMPLATES = WEB / "templates"
STATIC = WEB / "static"
FONTS = STATIC / "fonts"
CSS = re.sub(r"/\*.*?\*/", "", (STATIC / "style.css").read_text(encoding="utf-8"), flags=re.S)
RULES = test_sys245_acceptance._parse_rules(CSS)

ICONS = ("search", "newspaper", "calendar", "people", "more", "sun", "moon", "close", "chevron", "external", "plus",
         "minus", "fit")
STEPS = {"step--2": 0.75, "step--1": 0.8125, "step-0": (1.0, 0.96875), "step-1": 1.125, "step-2": 1.4375,
         "step-3": 2.25}
H1_CLAMP = "clamp(1.625rem, 4vw, var(--step-3))"
SERIF_LATIN = "nusa-serif-latin-e9fce95e.woff2"


def _template(name):
    return re.sub(r"\{#.*?#\}", "", (TEMPLATES / name).read_text(encoding="utf-8"), flags=re.S)


def _templates():
    return {p.name: _template(p.name) for p in sorted(TEMPLATES.glob("*.html"))}


def _rule_values(prop):
    for media, selector, decls in RULES:
        for name, value in decls:
            if name.strip().lower() == prop:
                yield media, selector, value.strip()


def _values(selector, prop):
    return [v for _m, sel, v in _rule_values(prop) if selector in [s.strip() for s in sel.split(",")]]


# ── AC1 ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", sorted(STEPS))
def test_ac1_the_six_step_tokens_hold_their_sizes_in_rem(name):
    found = re.findall(r"--%s\s*:\s*([^;]+);" % name, CSS)
    assert len(found) == 1, found
    assert found[0].strip().endswith("rem"), found
    wanted = STEPS[name] if isinstance(STEPS[name], tuple) else (STEPS[name],)
    assert float(found[0].strip()[:-3]) in wanted, found


def test_ac1_no_other_step_token_exists():
    assert sorted(set(re.findall(r"--(step-{1,2}\d)\s*:", CSS))) == sorted(STEPS)


def test_ac1_the_h1_rule_holds_the_clamp():
    assert _values("h1", "font-size") == [H1_CLAMP]


def test_ac1_every_font_size_is_a_step_inherit_or_the_h1_rule():
    allowed = {"inherit"} | {f"var(--{n})" for n in STEPS}
    for name in STEPS:      # a fallback is allowed only when it repeats that token's own rem value
        rem = float(re.search(r"--%s\s*:\s*([\d.]+)rem" % name, CSS).group(1))
        allowed |= {f"var(--{name}, {text}rem)" for text in (f"{rem:g}", f"{rem:g}".lstrip("0"))}
    bad = [f"{sel} {{ {value} }}" for _m, sel, value in _rule_values("font-size")
           if value.replace("!important", "").strip() not in allowed and not (sel.strip() == "h1" and value == H1_CLAMP)]
    assert not bad, f"{len(bad)} off-scale sizes, e.g. {bad[:10]}"


def test_ac1_the_font_shorthand_only_inherits():
    assert [(s, v) for _m, s, v in _rule_values("font") if v != "inherit"] == []


def test_ac1_serif_rules_ask_for_weight_600():
    serif = [(m, s) for m, s, decls in RULES
             if any(p.strip() == "font-family" and "var(--font-serif)" in v for p, v in decls)]
    assert serif
    for media, selector, decls in RULES:
        if not any(p.strip() == "font-family" and "var(--font-serif)" in v for p, v in decls):
            continue
        weights = [v.strip() for p, v in decls if p.strip() == "font-weight"]
        assert weights == ["600"], f"{selector}: {weights}"


@pytest.mark.parametrize("selector", [
    ".card-title", ".entity-articles li", ".timeline-label", ".edisi-quick-text", "#sidik-publications .svg-tree-link",
    ".sidik-similar-link", ".inspector-angles a", ".inspector-list-item", ".edisi-story-title", ".edisi-title",
    ".edisi-archive-item-title",
])
def test_ac1_news_headlines_use_the_serif(selector):
    assert _values(selector, "font-family") == ["var(--font-serif)"]


def test_ac1_the_single_timeline_headline_uses_the_serif():
    serif = [s for m, s, v in _rule_values("font-family") if "var(--font-serif)" in v]
    assert any(".timeline-single-source" in s for s in serif), serif


@pytest.mark.parametrize("heading", ["h1", "h2", "h3"])
def test_ac1_headings_do_not_keep_the_body_line_height(heading):
    values = _values(heading, "line-height")
    assert values and all(float(v) <= 1.3 for v in values), values


@pytest.mark.parametrize("selector", [
    ".entity-meta", ".svg-tree-meta", ".badge-pill", ".edisi-dateline", '.inspector-inner[data-inspector-kind="media"]',
])
def test_ac1_number_heavy_labels_use_tabular_numbers(selector):
    assert "tabular-nums" in _values(selector, "font-variant-numeric")


@pytest.mark.parametrize("path", ["/", "/edisi", "/edisi/2026-12-16", "/entitas/10"])
def test_ac1_pages_with_headlines_preload_the_serif(env, path):
    html = env.get(path).text
    assert re.search(r'<link rel="preload" href="/static/fonts/%s" as="font"' % re.escape(SERIF_LATIN), html), path


def test_ac1_the_twelve_font_files_are_unchanged():
    files = sorted(FONTS.glob("*.woff2"))
    assert len(files) == 12
    for path in files:
        assert path.name.endswith(hashlib.sha256(path.read_bytes()).hexdigest()[:8] + ".woff2"), path.name
    assert (FONTS / SERIF_LATIN).is_file()


# ── AC2 ──────────────────────────────────────────────────────────────────────

def _symbols(html):
    return re.findall(r'<symbol\b[^>]*\bid="i-([\w-]+)"[^>]*>', html)


def _svg_icons(html):
    """Every <svg> of the page that is neither the sprite nor a data drawing."""
    out = []
    for tag, body in re.findall(r"<svg\b([^>]*)>(.*?)</svg>", html, re.S):
        if "<symbol" in body or "svg-diagram" in tag or "inspector-sparkbar" in tag:
            continue
        out.append((tag, body))
    return out


def _assert_icons_are_uses(html, where):
    for tag, body in _svg_icons(html):
        assert 'aria-hidden="true"' in tag, (where, tag)
        size = re.search(r'\bwidth="(\d+)"', tag)
        assert size and size.group(1) in ("16", "20"), (where, tag)
        assert re.search(r'\bheight="%s"' % size.group(1), tag), (where, tag)
        use = re.fullmatch(r'\s*<use href="#i-([\w-]+)"\s*(?:/>|></use>)\s*', body)
        assert use and use.group(1) in ICONS, (where, body)


@pytest.mark.parametrize("lang", ["id", "en"])
@pytest.mark.parametrize("path", ["/", "/edisi", "/edisi/2026-12-16", "/entitas/10", "/entitas/10/inspector"])
def test_ac2_pages_draw_icons_from_the_one_sprite(env, path, lang):
    html = env.get(path, headers={"Cookie": f"ns2_lang={lang}"}).text
    _assert_icons_are_uses(html, path)
    if "<!DOCTYPE" in html:
        assert sorted(_symbols(html)) == sorted(ICONS)
        for symbol in re.findall(r"<symbol\b[^>]*>", html):
            assert 'viewBox="0 0 24 24"' in symbol
        sprite = re.search(r'<svg\b([^>]*)>\s*<symbol', html)
        assert sprite and 'aria-hidden="true"' in sprite.group(1) and "icon-sprite" in sprite.group(1)


@pytest.mark.parametrize("path", ["/entitas/101/peta-grup", "/entitas/101/alur", "/peristiwa/502/spektrum"])
def test_ac2_diagram_pages_draw_icons_from_the_one_sprite(monkeypatch, path):
    client, _ = _build_client(monkeypatch, include_optional_tables=True)
    html = client.get(path).text
    assert sorted(_symbols(html)) == sorted(ICONS)
    _assert_icons_are_uses(html, path)


def test_ac2_no_template_draws_its_own_icon():
    for name, source in _templates().items():
        if name == "_icons.html":
            continue
        source = re.sub(r'<svg\b[^>]*class="[^"]*(?:svg-diagram|inspector-sparkbar|icon-sprite)[^>]*>.*?</svg>', "",
                        source, flags=re.S)
        assert "<svg" not in source, name


def test_ac2_one_macro_renders_the_use():
    macros = _template("_icons.html")
    assert len(re.findall(r"\{%-?\s*macro\s+icon\(name,\s*size\)", macros)) == 1
    assert '<use href="#i-{{ name }}"' in macros


def test_ac2_icon_strokes_render_at_one_and_a_half_pixels():
    for size in (16, 20):
        values = _values(f".icon-{size}", "stroke-width")
        assert len(values) == 1 and abs(float(values[0]) * size / 24 - 1.5) <= 0.1, (size, values)


def test_ac2_the_icon_source_and_licence_are_noted_in_static():
    notice = (STATIC / "icons-NOTICE.txt").read_text(encoding="utf-8")
    assert "Lucide" in notice and "ISC" in notice and "Permission to use, copy, modify" in notice


def test_ac2_nothing_loads_from_another_host():
    for name, source in _templates().items():
        assert not re.search(r'<(?:script|link|img|use)\b[^>]*(?:src|href)="(?:https?:)?//', source), name
    assert not re.search(r"url\(\s*[\"']?(?:https?:)?//", CSS)
    for script in ("jaringan.js", "jaringan3d_page.js"):
        assert "w3.org" not in (STATIC / script).read_text(encoding="utf-8"), script


# ── AC3 ──────────────────────────────────────────────────────────────────────

def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            yield from _strings(item)


@pytest.mark.parametrize("module", [web_copy, web_copy_en], ids=["id", "en"])
def test_ac3_web_copy_has_no_arrows(module):
    bad = [(name, text) for name, value in vars(module).items() if name.isupper()
           for text in _strings(value) if "→" in text or "←" in text]
    assert not bad, bad


@pytest.mark.parametrize("module", [web_copy, web_copy_en], ids=["id", "en"])
def test_ac3_the_shortcut_reads_ctrl_k(module):
    assert module.OMNI_SHORTCUT == "Ctrl K"


def test_ac3_page_js_shows_the_command_key_on_a_mac():
    js = (STATIC / "page.js").read_text(encoding="utf-8")
    assert "⌘K" in js and re.search(r"Mac", js) and ".omni-kbd" in js


def test_ac3_newsletter_copy_is_unchanged():
    assert newsletter_copy.READ_AT == "Baca di {outlet} →"


EXTERNAL = re.compile(r'icon\(\s*"external"')


def test_ac3_every_new_tab_link_ends_with_the_external_icon():
    links = 0
    for name, source in _templates().items():
        jinja = r"\{\{(?:(?!\}\}).)*\}\}|\{%(?:(?!%\}).)*%\}"      # each stops at its first closing braces
        for match in re.finditer(r'<a\b(?:[^<>{}]|' + jinja + r')*?target="_blank"(?:[^<>{}]|' + jinja + r')*>'
                                 r'(.*?)</a>', source, re.S):
            links += 1
            inside = re.search(r'\{\{\s*icon\(\s*"external",\s*16\s*\)\s*\}\}\s*$', match.group(1))
            after = re.match(r'\s*\{\{\s*icon\(\s*"external",\s*16\s*\)\s*\}\}', source[match.end():])
            assert inside or after, (name, match.group(0))
    assert links == 14, links


@pytest.mark.parametrize("script", ["jaringan.js", "jaringan3d_page.js"])
def test_ac3_scripted_publisher_links_clone_the_external_icon(script):
    assert "icon-external" in (STATIC / script).read_text(encoding="utf-8")


def test_ac3_close_buttons_use_the_close_icon_and_have_a_name():
    found = 0
    for name, source in _templates().items():
        for tag, body in re.findall(r"<button\b([^>]*(?:data-omni-close|data-inspector-close|data-pick-clear|"
                                    r"data-remove-filter)(?:[^>]|\{\{.*?\}\})*)>(.*?)</button>", source, re.S):
            found += 1
            assert "aria-label=" in tag, (name, tag)
            assert re.search(r'icon\(\s*"close"', body), (name, body)
    assert found >= 5, found
    page_js = (STATIC / "page.js").read_text(encoding="utf-8")
    assert "icon-close" in page_js


def test_ac3_no_text_glyph_icons_are_left():
    for name, source in _templates().items():
        assert not re.search(r"[×✕⤢‹›▸▾▴＋−]", source), name
    for script in ("page.js", "jaringan.js", "jaringan3d_page.js"):
        text = (STATIC / script).read_text(encoding="utf-8")
        assert not re.search(r"""["'](?:×|✕|⤢|‹|›|▸|▾|▴)["']""", text), script
    for _m, selector, value in _rule_values("content"):
        assert not re.search(r"[▸▾▴]|\\25B[89ABCDE]", value), selector


def test_ac3_zoom_uses_plus_minus_and_fit():
    source = _template("jaringan.html")
    for zoom, icon_name in (("in", "plus"), ("out", "minus"), ("fit", "fit")):
        bodies = re.findall(r'<button\b[^>]*data-zoom="%s"(?:[^>]|\{\{.*?\}\})*>(.*?)</button>' % zoom, source, re.S)
        assert len(bodies) == 2
        assert all(re.search(r'icon\(\s*"%s"' % icon_name, b) for b in bodies), (zoom, bodies)


def test_ac3_back_links_disclosures_and_steppers_use_the_chevron():
    templates = _templates()
    for name, cls in (("entitas.html", "entity-breadcrumb"), ("grup_detail.html", "entity-breadcrumb"),
                      ("edisi.html", "edisi-back-link")):
        body = re.search(r'<a class="%s"[^>]*>(.*?)</a>' % cls, templates[name], re.S).group(1)
        assert 'icon("chevron"' in body, name
    summaries = [(n, b) for n, s in templates.items() for a, b in
                 re.findall(r"<summary\b((?:[^>]|\{\{.*?\}\})*)>(.*?)</summary>", s, re.S)
                 if "mobile-more" not in a for b in [b]]
    assert len(summaries) >= 5, summaries
    for name, body in summaries:
        assert 'icon("chevron"' in body, (name, body)
    for ident in ("jaringan-hop-prev", "jaringan-hop-next"):
        body = re.search(r'id="%s"(?:[^>]|\{\{.*?\}\})*>(.*?)</button>' % ident, templates["jaringan.html"],
                         re.S).group(1)
        assert 'icon("chevron"' in body, ident
    for name, marker in (("index.html", "data-filter-toggle"), ("jaringan.html", "data-filter-toggle")):
        body = re.search(r'%s(?:[^>]|\{\{.*?\}\})*>(.*?)</button>' % marker, templates[name], re.S).group(1)
        assert 'icon("chevron"' in body, name


@pytest.mark.parametrize("name", ["grup_index.html", "grup_detail.html"])
def test_ac3_the_two_way_arrow_stays_decorative(name):
    for span in re.findall(r"<span([^>]*)>↔</span>", _template(name)):
        assert 'aria-hidden="true"' in span


def test_ac3_up_and_down_marks_stay():
    for name in ("index.html", "_market_strip.html"):
        assert "▲" in _template(name) and "▼" in _template(name)


def test_ac3_rendered_publisher_links_and_back_link(env):
    edition = env.get("/edisi/2026-12-16").text
    chips = re.findall(r'<a class="edisi-source-chip"[^>]*target="_blank"[^>]*>(.*?)</a>', edition, re.S)
    assert chips and all('href="#i-external"' in c and "→" not in c for c in chips), chips
    entity = env.get("/entitas/10").text
    back = re.search(r'<a class="entity-breadcrumb"[^>]*>(.*?)</a>', entity, re.S).group(1)
    assert 'href="#i-chevron"' in back and "←" not in back
