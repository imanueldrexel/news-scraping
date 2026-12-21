"""SYS-281 (#590): /entitas/{id} Linimasa revamp -- month dividers, spine, zero-click single-angle moments.

Offline: SYS-262's fake timeline store, no DB, no FAISS, no network.
AC4 (live cold p95 < 1 s) is checked by scripts/check_timeline_p95.py.
"""
import html as html_lib
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy
from newscrawler.web import entity_pages
from tests.unit import test_rag_contrast, test_rag_page
from tests.unit.test_sys262_acceptance import AngleRow, TimelineFakeStore, TimelineWorld

EID = 1
FORBIDDEN = ("salience", "skor", "score", "penting", "peringkat", "utama", "bobot")


@pytest.fixture
def env(monkeypatch, tmp_path):
    w = TimelineWorld()
    w.entity(EID, "Bank Central Asia", count=2316, ticker="BBCA")
    store = TimelineFakeStore(w)

    def _forbid_faiss():
        raise AssertionError("/entitas/{id} must never load the FAISS processor")

    monkeypatch.setattr(app_mod, "_get_processor", _forbid_faiss)
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: store, raising=False)
    monkeypatch.setattr(entity_pages, "ENTITY_RAIL", "comention")
    monkeypatch.setattr(entity_pages, "TIMELINE_OFF_FLAG", tmp_path / "absent.flag")
    monkeypatch.setattr(entity_pages, "TIMELINE_ENABLED", True)
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"}), w


def _angle(sid, d, source="KOMPAS"):
    return AngleRow(f"atom-{sid}", sid, f"Judul artikel {sid}", f"https://berita.test/a{sid}", source, d)


def _section(html):
    m = re.search(r'<section[^>]*aria-labelledby="timeline-heading"[^>]*>.*?</section>', html, re.S)
    assert m is not None, "Linimasa section missing"
    return m.group(0)


def _moment(html, event_id):
    m = re.search(rf'<li class="timeline-moment" data-event-id="{event_id}">.*?</li>\s*(?=</ol>|<li class="timeline-)',
                  html, re.S)
    assert m is not None, f"moment {event_id} <li> missing"
    return m.group(0)


def _tokens(fragment):
    """('month', text) and ('moment', id) in document order."""
    out = []
    for m in re.finditer(r'<li class="timeline-month"[^>]*>(.*?)</li>|<li class="timeline-moment" data-event-id="(\d+)"',
                         fragment, re.S):
        if m.group(2):
            out.append(("moment", int(m.group(2))))
        else:
            out.append(("month", html_lib.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()))
    return out


# ── AC1 ──────────────────────────────────────────────────────────────────────


def test_ac1_one_month_divider_per_month_across_keyset_pages(env, monkeypatch):
    client, w = env
    monkeypatch.setattr(entity_pages, "TIMELINE_PAGE_SIZE", 3)
    specs = [
        (310, date(2027, 1, 3)),
        (309, date(2026, 12, 20)),
        (308, date(2026, 12, 10)),
        (307, date(2026, 12, 2)),   # page 2 opens inside December: no second divider
        (306, date(2026, 11, 28)),
        (305, date(2026, 11, 5)),
        (304, date(2026, 10, 30)),  # page 3 opens on a new month: its divider is shown
    ]
    for eid, d in specs:
        w.moment(EID, eid, d, label=f"Momen {eid}", angles=[_angle(1000 + eid, d)])

    section = _section(client.get(f"/entitas/{EID}").text)
    ol = re.search(r'<ol class="timeline-list">(.*)</ol>', section, re.S)
    assert ol is not None, 'no <ol class="timeline-list"> in Linimasa'
    tokens = _tokens(ol.group(1))
    assert ("month", "Januari 2027") in tokens, f"no month divider inside the list: {tokens}"

    next_match = re.search(r'hx-get="(/entitas/1/linimasa[^"]+)"', section)
    pages = 1
    while next_match is not None:
        frag = client.get(html_lib.unescape(next_match.group(1)))
        assert frag.status_code == 200
        assert re.match(r"\s*<li\b", frag.text), "a fragment must be <li> items for the same <ol>"
        tokens += _tokens(frag.text)
        next_match = re.search(r'hx-get="(/entitas/1/linimasa[^"]+)"', frag.text)
        pages += 1

    assert pages == 3
    assert tokens == [
        ("month", copy.bulan_tahun(date(2027, 1, 3))), ("moment", 310),
        ("month", copy.bulan_tahun(date(2026, 12, 1))), ("moment", 309), ("moment", 308),
        ("moment", 307),
        ("month", copy.bulan_tahun(date(2026, 11, 1))), ("moment", 306), ("moment", 305),
        ("month", copy.bulan_tahun(date(2026, 10, 1))), ("moment", 304),
    ]
    months = [t for kind, t in tokens if kind == "month"]
    assert months == ["Januari 2027", "Desember 2026", "November 2026", "Oktober 2026"]
    moments = [t for kind, t in tokens if kind == "moment"]
    assert moments == [310, 309, 308, 307, 306, 305, 304] and len(set(moments)) == 7


# ── AC2 ──────────────────────────────────────────────────────────────────────


def test_ac2_single_angle_moment_is_zero_click_and_multi_angle_keeps_drawer(env):
    client, w = env
    d1, d3 = date(2026, 12, 2), date(2026, 11, 29)
    w.moment(EID, 901, d1, label="DPK Valas BCA Tembus Rp 119 Triliun", n_articles=1, n_outlets=1,
             angles=[AngleRow("atom-1", 11, "DPK Valas BCA Tembus Rp 119 Triliun hingga September",
                              "https://berita.test/11", "KONTAN", d1)])
    w.moment(EID, 903, d3, label="Sari Roti dapat fasilitas pinjaman", n_articles=3, n_outlets=3,
             angles=[_angle(21, d3, "KOMPAS"), _angle(22, d3, "KONTAN"), _angle(23, d3, "CNBC")])

    section = _section(client.get(f"/entitas/{EID}").text)

    single = _moment(section, 901)
    assert "<details" not in single, "a 1-angle moment must not hide its article behind <details>"
    assert re.search(r'<a href="https://berita\.test/11"[^>]*>\s*DPK Valas BCA Tembus Rp 119 Triliun hingga September\s*</a>',
                     single), "the 1-angle headline link is not shown directly"
    assert 'target="_blank"' in single and 'rel="noopener noreferrer"' in single
    assert "Kontan" in single and copy.tanggal_kartu(d1) in single

    multi = _moment(section, 903)
    box = re.search(r'<details class="timeline-angles-box">(.*?)</details>', multi, re.S)
    assert box is not None, "a 3-angle moment must keep its angles in <details class=\"timeline-angles-box\">"
    for sid in (21, 22, 23):
        assert f'href="https://berita.test/a{sid}"' in box.group(1) and f"Judul artikel {sid}" in box.group(1)
    assert copy.ENTITY_TIMELINE_ANGLES.format(n=copy.angka(3)) in box.group(1)


# ── AC3 ──────────────────────────────────────────────────────────────────────


def _timeline_rules(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(sel.strip(), body) for sel, body in re.findall(r"([^{}]*\.timeline-[^{}]*)\{([^}]*)\}", css)]


def test_ac3_copy_escaping_forbidden_words_and_contrast(env):
    client, w = env
    for name in ("ENTITY_TIMELINE_SUB", "bulan_tahun"):
        assert hasattr(copy, name), f"web_copy.{name} must exist (SYS-281)"
    assert copy.bulan_tahun(date(2026, 12, 5)) == "Desember 2026"
    assert copy.bulan_tahun(date(2027, 2, 1)) == "Februari 2027"

    tpl = test_rag_page.TEMPLATES
    assert "copy.ENTITY_TIMELINE_SUB" in (tpl / "entitas.html").read_text(encoding="utf-8")
    for name in ("_entitas_timeline.html", "entitas.html"):
        source = (tpl / name).read_text(encoding="utf-8")
        assert not re.search(r"\|\s*safe\b", source), f"{name} uses | safe"
    checks = test_rag_page.TestTemplates()
    checks.test_no_template_turns_off_escaping()
    checks.test_no_literal_reader_text_in_templates()
    test_rag_page.TestCopyFormatters().test_every_copy_string_is_indonesian()

    d = date(2026, 12, 2)
    w.moment(EID, 901, d, label="Momen satu", n_articles=1, n_outlets=1, angles=[_angle(11, d)])
    w.moment(EID, 903, date(2026, 11, 29), label="Momen tiga", n_articles=3, n_outlets=3,
             angles=[_angle(21, d), _angle(22, d, "KONTAN"), _angle(23, d, "CNBC")])
    html = client.get(f"/entitas/{EID}").text
    section = _section(html)
    assert copy.ENTITY_TIMELINE_SUB in section
    visible = test_rag_page._visible_text(section)
    for text in [visible, copy.ENTITY_TIMELINE_SUB] + [copy.bulan_tahun(date(2026, m, 1)) for m in range(1, 13)]:
        for word in FORBIDDEN:
            assert not re.search(rf"\b{word}\b", text, re.I), f"forbidden word {word!r} in {text!r}"
    assert test_rag_page._reader_leaks(html) == []

    rules = _timeline_rules(test_rag_contrast.CSS)
    selectors = " ".join(sel for sel, _ in rules)
    for cls in (".timeline-month", ".timeline-list::before", ".timeline-moment::before", ".timeline-single-source"):
        assert cls in selectors, f"style.css has no {cls} rule"
    test_rag_contrast.test_no_literal_colour_outside_the_token_blocks()
    test_rag_contrast.test_both_dark_blocks_agree_and_define_every_light_token()

    fgs, bgs = set(), {"surface"}
    for sel, body in rules:
        fgs.update(re.findall(r"(?<![\w-])color:\s*var\(--([\w-]+)\)", body))
        if "::" not in sel:  # pseudo-elements carry no text
            bgs.update(re.findall(r"(?<![\w-])background(?:-color)?:\s*var\(--([\w-]+)\)", body))
    assert fgs, "no text colour set on any .timeline- rule"
    for theme, tokens in (("light", test_rag_contrast.LIGHT), ("dark", test_rag_contrast.DARK)):
        for fg in fgs:
            for bg in bgs:
                ratio = test_rag_contrast.contrast(tokens[fg], tokens[bg])
                assert ratio >= 4.5, f"{theme}: timeline --{fg} on --{bg} is {ratio:.2f}:1"
