"""SYS-282 (#591): /entitas/{id} context rail polish -- 26-week scale and readout, co-mention pills, one KSEI card.

Offline: SYS-262's fake timeline store, no DB, no FAISS, no network.
"""
import re
from datetime import date, timedelta
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy
from newscrawler.core.link_graph import Groups
from newscrawler.web import entity_pages
from newscrawler.web.entity_pages import HolderRow, PairRow
from tests.unit import test_rag_contrast, test_rag_page
from tests.unit.test_sys262_acceptance import TimelineFakeStore, TimelineWorld

TODAY = date.today()
FIRST = TODAY - timedelta(days=TODAY.weekday()) - timedelta(weeks=entity_pages.WEEKS - 1)
LAST = FIRST + timedelta(weeks=entity_pages.WEEKS - 1)
PEAK = FIRST + timedelta(weeks=10)
LISTED, PERSON, MEMBER = 1, 2, 3
AS_OF = date(2026, 10, 30)
HOLDERS = [HolderRow("PT Dwimuria Investama Andalan", 54.94, AS_OF), HolderRow("Data Rusak", 130.0, AS_OF),
           HolderRow("Sri Mulyani", 1.15, AS_OF), HolderRow("Data Negatif", -2.0, AS_OF)]
PAGE_JS = Path(app_mod.__file__).parent / "static" / "page.js"


class RailStore(TimelineFakeStore):
    """The fake store with KSEI holders, a group member, co-mention pairs and edition stories."""

    def ksei_holders(self, eid):
        return HOLDERS if eid == LISTED else []

    def listed_entities(self, ids):
        return {i: ("PT Global Digital Niaga Tbk", "BELI") for i in ids if i == MEMBER}

    def comention_pairs(self, eid, limit):
        return [PairRow(PERSON, "Sri Mulyani", "PERSON", 7)] if eid == LISTED else []

    def shared_articles(self, eid, others, since):
        return {PERSON: [self.w.articles[20]]} if eid == LISTED else {}

    def edition_stories(self, since):
        return [(TODAY, [{"judul": "Cerita Dividen Bank Central Asia", "cluster_ids": [20], "terkait_ids": [20]}])]


@pytest.fixture
def env(monkeypatch):
    w = TimelineWorld()
    w.entity(LISTED, "Bank Central Asia", count=2316, ticker="BBCA")
    w.listed[LISTED] = ("BBCA", "Keuangan")
    w.entity(PERSON, "Sri Mulyani", "PERSON", count=300)
    sid = 100
    for k, n in ((0, 1), (10, 3), (entity_pages.WEEKS - 1, 2)):
        for _ in range(n):
            w.article(sid, f"Bank Central Asia Kabar {sid}", FIRST + timedelta(weeks=k), "Bank Central Asia.")
            w.mention(LISTED, sid)
            sid += 1
    w.article(20, "Bank Central Asia dan Sri Mulyani Bahas Dividen", TODAY - timedelta(days=1), "Bank Central Asia.")
    w.mention(LISTED, 20)
    w.mention(PERSON, 20)
    store = RailStore(w)

    def _forbid_faiss():
        raise AssertionError("/entitas/{id} must never load the FAISS processor")

    monkeypatch.setattr(app_mod, "_get_processor", _forbid_faiss)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store, raising=False)
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    monkeypatch.setattr(entity_pages.comentions, "load_credited_source_ids", lambda *a, **k: frozenset())
    monkeypatch.setattr(entity_pages, "build_groups", lambda edges: Groups([frozenset({LISTED, MEMBER})], []))
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", False)
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"})


class _Weeks(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.bars = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "li" and "data-week" in a:
            self.bars.append(a)


def _section(html, sid):
    assert html.count(f'id="{sid}"') == 1, f"#{sid} must render exactly once"
    m = re.search(rf'<section\b[^>]*id="{sid}"[^>]*>(.*?)</section>', html, re.S)
    return m.group(1)


def _text(fragment):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _by_class(fragment, cls):
    m = re.search(rf'<(\w+)\b[^>]*class="[^"]*\b{cls}\b[^"]*"[^>]*>(.*?)</\1>', fragment, re.S)
    assert m, f"no .{cls} element"
    return _text(m.group(2))


def _js_literals():
    source = re.sub(r"//[^\n]*", "", PAGE_JS.read_text(encoding="utf-8"))
    return re.findall(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'', source)


# ── AC1 ──────────────────────────────────────────────────────────────────────


def test_ac1_weeks_axis_peak_readout_and_page_js_wiring(env):
    html = env.get(f"/entitas/{LISTED}").text
    card = _section(html, "aktivitas-section")

    bars = _Weeks(card).bars
    assert len(bars) == entity_pages.WEEKS == 26
    assert [b["data-week"] for b in bars] == [(FIRST + timedelta(weeks=k)).isoformat() for k in range(26)]
    counts = {b["data-week"]: int(b["data-count"]) for b in bars}
    assert counts[FIRST.isoformat()] == 1 and counts[PEAK.isoformat()] == 3
    for b in bars:
        start = date.fromisoformat(b["data-week"])
        assert b.get("data-readout") == copy.ENTITY_WEEK.format(
            tanggal=copy.tanggal_singkat(start), n=copy.angka(int(b["data-count"]))), b

    axis = _by_class(card, "weeks-axis")
    assert copy.tanggal_singkat(FIRST) in axis and copy.tanggal_singkat(LAST) in axis, axis
    assert hasattr(copy, "ENTITY_WEEKS_PEAK"), "no peak readout copy in web_copy.py"
    assert _by_class(card, "weeks-readout") == copy.ENTITY_WEEKS_PEAK.format(
        n=copy.angka(3), tanggal=copy.tanggal_singkat(PEAK))

    js = PAGE_JS.read_text(encoding="utf-8")
    assert re.search(r"dataset\.readout|data-readout", js), "page.js does not read the bars' data-readout"
    assert "weeks-readout" in js, "page.js does not write the readout"
    # Owner-approved amendment (2026-12-05): a word overlap flagged DOM ids and field names ("filter-topic",
    # "rentang", "[data-theme-toggle]"); reader text is a web_copy string or a fixed fragment of one.
    fragments = {f.strip() for k, v in vars(copy).items() if k.isupper() and isinstance(v, str)
                 for f in re.split(r"\{[^}]*\}", v) if len(re.findall(r"[^\W\d_]", f)) >= 4}
    for dq, sq in _js_literals():
        hits = [f for f in fragments if f in (dq or sq)]
        assert not hits, f"page.js hardcodes reader text {hits} in {dq or sq!r}"
    for word in ("Pekan", "Puncak", "artikel"):
        assert word.casefold() not in js.casefold(), f"page.js hardcodes the readout word {word!r}"


# ── AC2 ──────────────────────────────────────────────────────────────────────


def test_ac2_one_ksei_card_with_sector_holder_bars_and_group_pills(env):
    html = env.get(f"/entitas/{LISTED}").text
    card = _section(html, "ksei-section")
    text = _text(card)
    for key in ("ENTITY_SECTOR", "ENTITY_HOLDERS", "ENTITY_GROUP"):
        assert getattr(copy, key) in text, f"{key} not in the KSEI card"
    assert re.search(r'<span class="badge-pill">\s*Keuangan\s*</span>', card), "no sector pill in the KSEI card"

    widths = [float(x) for x in re.findall(r'class="ksei-bar-fill"[^>]*style="width:\s*([-\d.]+)%', card)]
    assert widths == [54.94, 100.0, 1.15, 0.0], widths
    labels = [_text(x) for x in re.findall(r'<span class="ksei-holder-pct">(.*?)</span>', card, re.S)]
    assert labels == [copy.persen(h.stake_pct) for h in HOLDERS], labels
    assert re.search(r'<span class="badge-pill badge-accent">\s*BELI\s*</span>', card), "no ticker pill on the group"
    assert 'href="/entitas/3"' in card


def test_ac2_person_holder_renders_no_ksei_card(env):
    html = env.get(f"/entitas/{PERSON}").text
    assert 'id="ksei-section"' not in html
    text = _text(html)
    for key in ("ENTITY_SECTOR", "ENTITY_HOLDERS", "ENTITY_GROUP", "ENTITY_KSEI"):
        assert getattr(copy, key) not in text, f"a person's page shows {key}"
    assert copy.persen(1.15) not in text and "ksei-bar-fill" not in html and "BELI" not in text


# ── AC3 ──────────────────────────────────────────────────────────────────────


def test_ac3_comention_count_pills_and_same_story_mode(env, monkeypatch):
    card = _section(env.get(f"/entitas/{LISTED}").text, "rail-section")
    pill = re.escape(copy.ENTITY_COMENTION.format(n=copy.angka(7)))
    assert re.search(rf'<p class="rail-name">.*?<span class="rail-count">\s*{pill}\s*</span>.*?</p>', card, re.S), \
        "no count pill on the co-mention entry"
    details = re.search(r"<details>(.*?)</details>", card, re.S)
    assert details and copy.ENTITY_SHARED in details.group(1)
    assert "Bank Central Asia dan Sri Mulyani Bahas Dividen" in details.group(1)
    assert re.search(r'\.rail-count\s*\{[^}]*border-radius:\s*var\(--radius-tag\)', test_rag_contrast.CSS), "no .rail-count tag rule"

    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "same_story")
    story = _section(env.get(f"/entitas/{LISTED}").text, "rail-section")
    text = _text(story)
    assert text.startswith(copy.ENTITY_RAIL_STORIES)
    assert "Cerita Dividen Bank Central Asia" in text
    assert copy.ENTITY_RAIL_PAIRS not in text and "rail-count" not in story and "{" not in text


# ── AC4 ──────────────────────────────────────────────────────────────────────


def test_ac4_templates_copy_tokens_contrast_and_no_faiss(env):
    checks = test_rag_page.TestTemplates()
    checks.test_no_template_turns_off_escaping()
    checks.test_no_literal_reader_text_in_templates()
    test_rag_page.TestCopyFormatters().test_every_copy_string_is_indonesian()

    source = (test_rag_page.TEMPLATES / "entitas.html").read_text(encoding="utf-8")
    assert "| safe" not in source and "|safe" not in source
    for key in ("ENTITY_WEEKS_PEAK", "ENTITY_COMENTION", "ENTITY_SECTOR", "ENTITY_HOLDERS", "ENTITY_GROUP"):
        assert f"copy.{key}" in source, f"{key} not rendered from web_copy"

    css = test_rag_contrast.CSS
    for rule in (r"\.weeks-readout\s*\{", r"\.weeks-axis\s*\{", r"\.rail-count\s*\{", r"\.ksei-bar-track\s*\{",
                 r"\.ksei-bar-fill\s*\{", r"\.ksei-group-chip\s*\{", r"\.ksei-block\b"):
        assert re.search(rule, css), f"style.css has no {rule} rule"
    test_rag_contrast.test_no_literal_colour_outside_the_token_blocks()
    test_rag_contrast.test_both_dark_blocks_agree_and_define_every_light_token()
    test_rag_contrast.test_focus_is_visible_on_every_control()
    for theme in ("light", "dark"):
        for fg, bg in test_rag_contrast.TEXT_PAIRS:
            test_rag_contrast.test_text_contrast(theme, fg, bg)
        for fg, bg in test_rag_contrast.NON_TEXT_PAIRS:
            test_rag_contrast.test_non_text_contrast(theme, fg, bg)

    # The fixture's _get_processor raises: every render below proves the page never loads FAISS.
    for eid in (LISTED, PERSON):
        html = env.get(f"/entitas/{eid}").text
        test_rag_page._assert_labelled(html)
        assert test_rag_page._reader_leaks(html) == []
