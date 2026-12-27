"""SYS-279 (#588): /entitas directory & search revamp -- entity-type filter chips, ticker pills, Timeline-aware hero.

Offline: fake entity store, no DB, no FAISS, no network.
"""
import re
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import comentions
from newscrawler.core import web_copy as copy
from newscrawler.web import entity_pages
from newscrawler.web.entity_pages import EntityRow, RisingRow
from tests.unit import test_rag_contrast, test_rag_page
from tests.unit.test_sys244_acceptance import RichFakeStore
from tests.unit.test_sys133_acceptance import World

TODAY = date.today()

ORG, PERSON, LISTED = 10, 11, 20
KIND = {ORG: "ORGANIZATION", PERSON: "PERSON", LISTED: "ORGANIZATION"}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(comentions, "load_credited_source_ids", lambda: frozenset())
    w = World()
    w.entity(ORG, "Bank Indonesia", "ORGANIZATION", count=420)
    w.entity(PERSON, "Bahlil Lahadalia", "PERSON", count=310)
    w.entity(LISTED, "Bank Central Asia", "ORGANIZATION", count=260, ticker="BBCA")
    w.article(101, "BI Tahan Suku Bunga", TODAY - timedelta(days=1), "Bank Indonesia menahan bunga.")
    w.mention(ORG, 101)
    rising_rows = [
        RisingRow(ORG, "Bank Indonesia", "ORGANIZATION", None, 420, 5),
        RisingRow(PERSON, "Bahlil Lahadalia", "PERSON", None, 310, 5),
        RisingRow(LISTED, "Bank Central Asia", "ORGANIZATION", "BBCA", 260, 5),
    ]
    store = RichFakeStore(w, recent_rows=rising_rows)
    store.macro_leaders_7d = lambda as_of, limit=20, kind="": [          # SYS-367
        EntityRow(r.entity_id, r.name, r.entity_type, r.r7, r.ticker) for r in rising_rows
        if kind in ("", r.entity_type)]

    def _forbid_faiss():
        raise AssertionError("/entitas must never load the FAISS processor")

    monkeypatch.setattr(app_mod, "_get_processor", _forbid_faiss)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store, raising=False)
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


def _ids(html):
    return {int(i) for i in re.findall(r'href="/entitas/(\d+)"', html)}


def _chips(html):
    return re.findall(r'<button\b[^>]*class="filter-chip[^"]*"[^>]*>.*?</button>', html, re.S)


# ── AC1 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("q", ["", "ba"])
@pytest.mark.parametrize("hx", [False, True])
@pytest.mark.parametrize("jenis, expected_value, expected_ids", [
    ("PERSON", "PERSON", {PERSON}),
    ("ORGANIZATION", "ORGANIZATION", {ORG, LISTED}),
    ("", "", {ORG, PERSON, LISTED}),
    ("LOCATION", "", {ORG, PERSON, LISTED}),
    ("bogus", "", {ORG, PERSON, LISTED}),
])
def test_ac1_jenis_filter_active_chip_and_htmx_fragment(env, q, hx, jenis, expected_value, expected_ids):
    headers = {"HX-Request": "true"} if hx else {}
    resp = env.get("/entitas", params={"q": q, "jenis": jenis, "tab": "makro"}, headers=headers)
    assert resp.status_code == 200
    html = resp.text

    assert _ids(html) == expected_ids, f"jenis={jenis!r} q={q!r} hx={hx}"
    if hx:
        assert "<!DOCTYPE html>" not in html and "<html" not in html
    else:
        assert "<!DOCTYPE html>" in html

    chips = _chips(html)
    assert len(chips) == 3, f"expected the Semua/Tokoh/Lembaga chips, got {len(chips)}"
    pressed = [c for c in chips if 'aria-pressed="true"' in c]
    assert len(pressed) == 1, pressed
    assert f'value="{expected_value}"' in pressed[0], pressed[0]
    assert all('aria-pressed="false"' in c for c in chips if c is not pressed[0])


# ── AC2 ──────────────────────────────────────────────────────────────────────


def _items(html):
    return re.findall(r"<li\b[^>]*>(.*?)</li>", html, re.S)


@pytest.mark.parametrize("q", ["", "ba"])
def test_ac2_kind_and_ticker_pills_count_and_hero_copy(env, q):
    html = env.get("/entitas", params={"q": q, "tab": "makro"}).text

    items = _items(html)
    assert len(items) == 3, items
    for item in items:
        eid = int(re.search(r'href="/entitas/(\d+)"', item).group(1))
        kind = copy.ENTITY_KINDS[KIND[eid]]
        assert re.search(rf'<span class="badge-pill">\s*{kind}\s*</span>', item), f"{eid}: no kind pill"
        tickers = re.findall(r'<span class="badge-pill badge-accent">\s*([A-Z]+)\s*</span>', item)
        assert tickers == (["BBCA"] if eid == LISTED else []), f"{eid}: ticker pills {tickers}"

    assert copy.ENTITY_COUNT.format(n=copy.angka(3)) in html

    heading = re.search(r'<h1 id="entity-heading">(.*?)</h1>', html, re.S).group(1).strip()
    assert heading == copy.ENTITY_HEADING
    assert "linimasa" in copy.ENTITY_HEADING.lower(), "hero heading should name the Linimasa"
    assert re.search(rf'<p class="hero-sub">\s*{re.escape(copy.ENTITY_SUBTITLE)}\s*</p>', html)


def test_ac2_count_follows_the_filter(env):
    frag = env.get("/entitas", params={"q": "", "jenis": "PERSON", "tab": "makro"},
                   headers={"HX-Request": "true"}).text
    assert hasattr(copy, "ENTITY_COUNT"), "the results count has no web_copy string"
    assert copy.ENTITY_COUNT.format(n=copy.angka(1)) in frag


# ── AC3 ──────────────────────────────────────────────────────────────────────


def test_ac3_templates_copy_contrast_and_no_faiss(env):
    checks = test_rag_page.TestTemplates()
    checks.test_no_template_turns_off_escaping()
    checks.test_no_literal_reader_text_in_templates()
    test_rag_page.TestCopyFormatters().test_every_copy_string_is_indonesian()

    # The chip labels and their group name are copy, not template text.
    templates = test_rag_page.TEMPLATES
    source = (templates / "entitas_cari.html").read_text(encoding="utf-8") \
        + (templates / "_entitas_results.html").read_text(encoding="utf-8")
    for key in ("ENTITY_FILTER_LABEL", "ENTITY_FILTER_ALL", "ENTITY_SUBTITLE", "ENTITY_COUNT"):
        assert f"copy.{key}" in source, f"{key} not rendered from web_copy"
    for s in (copy.ENTITY_FILTER_LABEL, copy.ENTITY_FILTER_ALL, copy.ENTITY_SUBTITLE, copy.ENTITY_COUNT):
        assert not re.search(r"\b(the|and|filter|all|search|results?)\b", s, re.I), s

    # WCAG 2.2 AA: the pressed chip draws accent on accent-soft, a pair the contrast suite checks.
    css = test_rag_contrast.CSS
    rule = re.search(r'\.filter-chip\[aria-pressed="true"\]\s*\{([^}]*)\}', css)
    assert rule, "no style for the pressed filter chip"
    assert "color: var(--accent)" in rule.group(1) and "background: var(--accent-soft)" in rule.group(1)
    assert ("accent", "accent-soft") in test_rag_contrast.TEXT_PAIRS
    test_rag_contrast.test_both_dark_blocks_agree_and_define_every_light_token()
    test_rag_contrast.test_no_literal_colour_outside_the_token_blocks()
    test_rag_contrast.test_focus_is_visible_on_every_control()
    for theme in ("light", "dark"):
        for fg, bg in test_rag_contrast.TEXT_PAIRS:
            test_rag_contrast.test_text_contrast(theme, fg, bg)
        for fg, bg in test_rag_contrast.NON_TEXT_PAIRS:
            test_rag_contrast.test_non_text_contrast(theme, fg, bg)

    # /entitas never loads FAISS (the fixture's _get_processor raises), with every filter, page or fragment.
    for jenis in ("", "PERSON", "ORGANIZATION", "bogus"):
        for q in ("", "ba"):
            for headers in ({}, {"HX-Request": "true"}):
                html = env.get("/entitas", params={"q": q, "jenis": jenis}, headers=headers).text
                test_rag_page._assert_labelled(html)
                assert test_rag_page._reader_leaks(html) == []
