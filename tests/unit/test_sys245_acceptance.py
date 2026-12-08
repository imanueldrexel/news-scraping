"""SYS-245 (#529): Desktop sources rail must not create an inner scrollbar or clamp max-height to viewport."""
import re
from pathlib import Path

from tests.unit import test_rag_contrast

STYLE_CSS = Path(__file__).resolve().parents[2] / "newscrawler" / "web" / "static" / "style.css"
VIEWPORT_HEIGHT_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:d|s|l)?vh\b", re.IGNORECASE)


def _strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _parse_declarations(body: str):
    decls = []
    for part in body.split(";"):
        if ":" not in part:
            continue
        prop, val = part.split(":", 1)
        prop = prop.strip().lower()
        val = val.strip()
        if prop:
            decls.append((prop, val))
    return decls


def _parse_rules(css: str, media: str = ""):
    """Return a list of (media_query, selector, [(prop, value), ...]) tuples."""
    rules = []
    i = 0
    n = len(css)
    while i < n:
        open_idx = css.find("{", i)
        if open_idx == -1:
            break
        header = re.sub(r"\s+", " ", css[i:open_idx]).strip()
        # Find matching closing brace for nested @-rules.
        depth = 1
        j = open_idx + 1
        while j < n and depth > 0:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
            j += 1
        body = css[open_idx + 1 : j - 1]
        i = j

        if not header:
            continue
        if header.lower().startswith("@media"):
            nested_media = f"{media} & {header}" if media else header
            rules.extend(_parse_rules(body, media=nested_media))
        elif header.startswith("@"):
            continue
        else:
            rules.append((media, header, _parse_declarations(body)))
    return rules


def _selector_targets(selector_group: str, target: str) -> bool:
    return any(sel.strip() == target for sel in selector_group.split(","))


def _overflow_tokens(val: str):
    cleaned = re.sub(r"\s*!important\s*$", "", val.strip(), flags=re.IGNORECASE)
    return [tok.lower() for tok in cleaned.split()]


# ── AC1 ──────────────────────────────────────────────────────────────────────


def test_ac1_no_nested_scroll_containers():
    css = _strip_comments(STYLE_CSS.read_text(encoding="utf-8"))
    rules = _parse_rules(css)
    assert rules, "style.css parsed zero CSS rules"

    offenders = []
    for media, selector, decls in rules:
        for prop, val in decls:
            if prop in ("overflow", "overflow-y"):
                tokens = _overflow_tokens(val)
                if any(tok in ("auto", "scroll") for tok in tokens):
                    offenders.append((media or "<root>", selector, f"{prop}: {val}"))

    assert offenders == [], f"Found nested scroll container declarations in style.css: {offenders}"


# ── AC2 ──────────────────────────────────────────────────────────────────────


def test_ac2_desktop_sources_no_viewport_max_height_preserves_grid_and_contrast():
    css = _strip_comments(STYLE_CSS.read_text(encoding="utf-8"))
    rules = _parse_rules(css)

    desktop_rules = [
        (selector, decls)
        for media, selector, decls in rules
        if "min-width: 960px" in media.lower()
    ]
    assert desktop_rules, "Expected @media (min-width: 960px) desktop layout block in style.css"

    # Desktop 2-column .turn-grid layout must remain intact.
    turn_grid_cols = [
        val
        for selector, decls in desktop_rules
        if _selector_targets(selector, ".turn-grid")
        for prop, val in decls
        if prop == "grid-template-columns"
    ]
    assert turn_grid_cols, "Expected .turn-grid grid-template-columns inside @media (min-width: 960px)"
    assert any(
        "minmax(0, 1.5fr)" in val and "minmax(0, 1fr)" in val for val in turn_grid_cols
    ), f"Expected 2-column desktop .turn-grid ratio preserved, got {turn_grid_cols}"

    # .sources must not clamp max-height to a viewport height unit (vh/dvh/svh) in desktop or base rules.
    clamped = [
        (media or "<root>", selector, f"{prop}: {val}")
        for media, selector, decls in rules
        if _selector_targets(selector, ".sources")
        for prop, val in decls
        if prop == "max-height" and VIEWPORT_HEIGHT_RE.search(val)
    ]
    assert clamped == [], f".sources must not set a viewport-clamped max-height: {clamped}"

    # All existing WCAG 2.2 AA contrast and token checks must still pass.
    test_rag_contrast.test_both_dark_blocks_agree_and_define_every_light_token()
    test_rag_contrast.test_no_literal_colour_outside_the_token_blocks()
    test_rag_contrast.test_focus_is_visible_on_every_control()
    test_rag_contrast.test_the_search_indicator_is_hidden_at_rest()
    for theme in ("light", "dark"):
        for fg, bg in test_rag_contrast.TEXT_PAIRS:
            test_rag_contrast.test_text_contrast(theme, fg, bg)
        for fg, bg in test_rag_contrast.NON_TEXT_PAIRS:
            test_rag_contrast.test_non_text_contrast(theme, fg, bg)
