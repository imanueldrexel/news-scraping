"""Regression test for QA Round 1 blocker #677 on SYS-317 (#676).

Verifies that #quick-hits-filters (.edisi-topic-chips) in edisi.html is matched
by @media (max-width: 640px) rules setting flex-wrap: nowrap and overflow-x: auto,
matching the #edisi-jump-bar control without modifying frozen test_sys317_acceptance.py.
"""
import re
from pathlib import Path

from tests.unit import test_sys245_acceptance

REPO_ROOT = Path(__file__).resolve().parents[2]
EDISI_HTML = REPO_ROOT / "newscrawler" / "web" / "templates" / "edisi.html"
STYLE_CSS = REPO_ROOT / "newscrawler" / "web" / "static" / "style.css"


def _mobile_640_decls_for_element(element_id: str):
    html = EDISI_HTML.read_text(encoding="utf-8")
    m = re.search(rf'<[^>]*id="{re.escape(element_id)}"[^>]*>', html)
    assert m is not None, f"Element #{element_id} not found in edisi.html"
    tag = m.group(0)
    cm = re.search(r'class="([^"]+)"', tag)
    classes = cm.group(1).split() if cm else []
    tokens = {f"#{element_id}"} | {f".{c}" for c in classes}

    css = test_sys245_acceptance._strip_comments(STYLE_CSS.read_text(encoding="utf-8"))
    rules = test_sys245_acceptance._parse_rules(css)
    matched = {}
    for media, selector, decls in rules:
        if "640px" not in (media or "").lower():
            continue
        for sel in (s.strip() for s in selector.split(",")):
            if sel in tokens:
                for p, v in decls:
                    matched[p.lower()] = v.strip()
    return tokens, matched


def test_control_edisi_jump_bar_is_1row_horizontal_at_640px():
    tokens, matched = _mobile_640_decls_for_element("edisi-jump-bar")
    assert matched.get("flex-wrap") == "nowrap", f"Control failed for {tokens}: {matched}"
    assert matched.get("overflow-x") == "auto", f"Control failed for {tokens}: {matched}"


def test_blocker_677_quick_hits_filters_is_1row_horizontal_at_640px():
    tokens, matched = _mobile_640_decls_for_element("quick-hits-filters")
    assert matched.get("flex-wrap") == "nowrap", (
        f"#quick-hits-filters ({tokens}) must have @media (max-width: 640px) flex-wrap: nowrap; matched={matched}"
    )
    assert matched.get("overflow-x") == "auto", (
        f"#quick-hits-filters ({tokens}) must have @media (max-width: 640px) overflow-x: auto; matched={matched}"
    )
