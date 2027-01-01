"""SYS-356 (#730, ADR-057) acceptance test AC1: the /jaringan page is a 3D map with a 2D fallback and shareable links.

AC1  `/jaringan` in `id` and `en` holds the 3D stage, one hashed `jaringan3d.js` tag, every SYS-346 control (the old
     filters inside a closed "Lanjutan" / "Advanced" block), both disclaimers in their language, `og:title` and
     `og:description` naming A, Z and the KSEI date, and no external `src` or `href` except the existing fonts; the
     new copy keys have id/en parity and never say "connect" or "terhubung"; `JARINGAN_3D=0` serves the SYS-346 page
     with no 3D stage and no `jaringan3d.js` tag.
AC2 / AC3 (`scripts/check_jaringan3d.py --page [--faults]`) and AC4 (`verify_web.py smoke --lang both`) are live runs;
here only their options are checked.
No DB, no network, no browser. Frozen at the Red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest

from newscrawler.core import web_copy as copy_id
from newscrawler.core import web_copy_en as copy_en
from scripts.export_springboard_features import FORBIDDEN_BOUNDARY_TERMS
from tests.unit import test_sys346_acceptance as t346
from tests.unit.test_sys346_acceptance import _get, _wire
from tests.unit.test_sys354_acceptance import _load_builder

REPO = Path(__file__).resolve().parents[2]
WEB = REPO / "newscrawler" / "web"
STATIC = WEB / "static"
KSEI_DAY = date(2026, 11, 30)

NEW_KEYS = (
    "JARINGAN_ADVANCED", "JARINGAN_MOTION", "JARINGAN_GRAVITY", "JARINGAN_STRETCH", "JARINGAN_FREEZE",
    "JARINGAN_MOTION_RESET", "JARINGAN_LAYER_ALL", "JARINGAN_LAYER_OWN", "JARINGAN_LAYER_NEWS", "JARINGAN_COLOR_TYPE",
    "JARINGAN_COLOR_CLUSTER", "JARINGAN_GROW", "JARINGAN_SHARE", "JARINGAN_NOTICE_FALLBACK", "JARINGAN_KSEI_DISCLAIMER",
    "JARINGAN_STAGE_LABEL", "JARINGAN_OG_TITLE", "JARINGAN_OG_TITLE_ONE", "JARINGAN_OG_DESC", "JARINGAN_OG_DESC_ONE",
)


@pytest.fixture
def client(monkeypatch, tmp_path):
    t346._write_windows(tmp_path)
    rows = [(1, 2, 30.0, KSEI_DAY, "controller"), (1, 6, 12.0, KSEI_DAY, "holder")]
    _load_builder().build_ownership(rows, t346.TYPES, dict(t346.NAMES)).save(tmp_path / "ksei.npz")
    monkeypatch.delenv("JARINGAN_3D", raising=False)
    return _wire(monkeypatch, tmp_path, t346.FakeDB())


def _copy(lang):
    return copy_id if lang == "id" else copy_en


def _html(client, path="/jaringan", lang="id"):
    r = _get(client, path, lang)
    assert r.status_code == 200
    return r.text


def _meta(html, prop):
    m = re.search(r'<meta\s+property="%s"\s+content="([^"]*)"' % re.escape(prop), html)
    assert m, "no <meta property=%s>" % prop
    return m.group(1).replace("&#39;", "'").replace("&amp;", "&")


class TestAC1Page:
    @pytest.mark.parametrize("lang", ["id", "en"])
    def test_stage_and_one_hashed_bundle_tag(self, client, lang):
        html = _html(client, lang=lang)
        assert 'id="jaringan3d-stage"' in html
        tags = re.findall(r'<script[^>]*src="/static/jaringan3d\.js\?v=([0-9a-f]{12})"', html)
        assert len(tags) == 1
        built = json.loads((STATIC / "jaringan3d.build.json").read_text(encoding="utf-8"))
        assert tags[0] == built["outputs"]["newscrawler/web/static/jaringan3d.js"][:12]
        assert html.count("jaringan3d.js") == 1
        assert 'src="/static/jaringan3d_page.js' in html
        assert 'data-view="3d"' in html

    @pytest.mark.parametrize("lang", ["id", "en"])
    def test_every_sys346_control_with_the_old_filters_in_a_closed_block(self, client, lang):
        html, c = _html(client, lang=lang), _copy(lang)
        for needle in ('id="jaringan-canvas"', 'id="jaringan-window"', 'id="jaringan-cluster"', 'id="jaringan-a"',
                       'id="jaringan-z"', 'id="jaringan-drawer"', 'src="/static/jaringan.js"', "<canvas"):
            assert needle in html, needle
        assert len(re.findall(r'<option[^>]*value="(?:\d+m|\d+y|all)"', html)) == 28
        assert {m for m in re.findall(r'data-type="([POL])"', html)} == {"P", "O", "L"}
        block = re.search(r'<details class="jaringan-advanced"([^>]*)>(.*?)</details>', html, re.S)
        assert block, "the old filters belong in a <details class=jaringan-advanced>"
        assert "open" not in block.group(1).split(), "the Lanjutan block starts closed"
        assert c.JARINGAN_ADVANCED in block.group(2)
        for needle in ('id="jaringan-window"', 'data-type="P"', 'id="jaringan-cluster"'):
            assert needle in block.group(2), needle
        assert 'id="jaringan-a"' not in block.group(2) and 'id="jaringan-z"' not in block.group(2)

    @pytest.mark.parametrize("lang", ["id", "en"])
    def test_map_controls_are_on_the_page(self, client, lang):
        html, c = _html(client, lang=lang), _copy(lang)
        assert "3D / 2D" in html
        for key in ("JARINGAN_LAYER_ALL", "JARINGAN_LAYER_OWN", "JARINGAN_LAYER_NEWS", "JARINGAN_COLOR_TYPE",
                    "JARINGAN_COLOR_CLUSTER", "JARINGAN_GROW", "JARINGAN_SHARE"):
            assert re.search(r">\s*%s\s*<" % re.escape(getattr(c, key)), html), key
        for layer in ("all", "own", "news"):
            assert 'data-layer="%s"' % layer in html
        for color in ("type", "cluster"):
            assert 'data-color="%s"' % color in html
        motion = re.search(r'<details class="jaringan-motion"([^>]*)>(.*?)</details>', html, re.S)
        assert motion and "open" not in motion.group(1).split()
        for key in ("JARINGAN_MOTION", "JARINGAN_GRAVITY", "JARINGAN_STRETCH", "JARINGAN_FREEZE", "JARINGAN_MOTION_RESET"):
            assert getattr(c, key) in motion.group(0), key
        for sheet in ("peek", "half", "full"):
            assert 'data-sheet="%s"' % sheet in html
        assert 'id="jaringan-notice"' in html
        assert c.JARINGAN_STAGE_LABEL in html

    def test_the_ids_pin_the_wording_the_ticket_names(self):
        assert (copy_id.JARINGAN_LAYER_ALL, copy_id.JARINGAN_LAYER_OWN, copy_id.JARINGAN_LAYER_NEWS) == (
            "Semua", "Kepemilikan", "Berita")
        assert copy_id.JARINGAN_GROW == "Perluas" and copy_id.JARINGAN_MOTION == "Atur gerak"
        assert copy_id.JARINGAN_ADVANCED == "Lanjutan" and copy_en.JARINGAN_ADVANCED == "Advanced"
        assert (copy_id.JARINGAN_GRAVITY, copy_id.JARINGAN_STRETCH, copy_id.JARINGAN_FREEZE) == (
            "Gravitasi", "Regangan", "Bekukan")
        assert copy_id.JARINGAN_MOTION_RESET == "Reset"

    @pytest.mark.parametrize("lang", ["id", "en"])
    def test_both_disclaimers_in_their_language(self, client, lang):
        html, c, other = _html(client, lang=lang), _copy(lang), _copy("en" if lang == "id" else "id")
        for key in ("JARINGAN_PROOF_DISCLAIMER", "JARINGAN_KSEI_DISCLAIMER"):
            assert getattr(c, key) in html, key
            assert getattr(other, key) not in html, key

    @pytest.mark.parametrize("lang", ["id", "en"])
    def test_og_title_and_description_name_a_z_and_the_ksei_date(self, client, lang):
        html = _html(client, "/jaringan?a=1&z=4&w=12m", lang)
        title, desc = _meta(html, "og:title"), _meta(html, "og:description")
        for text in (title, desc):
            assert "Joko Widodo" in text and "Prabowo Subianto" in text
        assert KSEI_DAY.isoformat() in desc
        assert "{" not in title + desc
        assert _meta(html, "og:type") == "website"
        one = _html(client, "/jaringan?a=1", lang)
        assert "Joko Widodo" in _meta(one, "og:title") and "Joko Widodo" in _meta(one, "og:description")
        assert KSEI_DAY.isoformat() in _meta(one, "og:description")
        bare = _html(client, "/jaringan", lang)
        assert _meta(bare, "og:title") and KSEI_DAY.isoformat() in _meta(bare, "og:description")

    @pytest.mark.parametrize("lang", ["id", "en"])
    def test_no_external_src_or_href_but_the_fonts_and_no_wa_me_in_the_html(self, client, lang):
        for path in ("/jaringan", "/jaringan?a=1&z=4&m=2d"):
            html = _html(client, path, lang)
            assert not re.search(r'(?:src|href)="(?:https?:)?//(?!fonts\.g)', html)
            assert "wa.me" not in html            # the share link is built on tap only
            assert html.count('src="/static/jaringan.js"') == 1

    def test_url_state_reaches_the_page_and_junk_is_cleaned(self, client):
        html = _html(client, "/jaringan?a=1&z=4&w=2m&n=300&x=2,3&l=own&c=cluster&m=2d&hop=2")
        root = re.search(r'<main[^>]*id="jaringan"[^>]*>', html).group(0)
        for want in ('data-a="1"', 'data-z="4"', 'data-window="2m"', 'data-n="300"', 'data-x="2,3"', 'data-layer="own"',
                     'data-color="cluster"', 'data-view="2d"', 'data-hop="2"'):
            assert want in root, want
        junk = re.search(r'<main[^>]*id="jaringan"[^>]*>', _html(client, "/jaringan?n=abc&x=q,5&l=zz&c=zz&m=zz&hop=-4")).group(0)
        for want in ('data-n="150"', 'data-x="5"', 'data-layer="all"', 'data-color="type"', 'data-view="3d"', 'data-hop="0"'):
            assert want in junk, want
        old = re.search(r'<main[^>]*id="jaringan"[^>]*>', _html(client, "/jaringan?a=1")).group(0)
        assert 'data-a="1"' in old and 'data-view="3d"' in old

    @pytest.mark.parametrize("lang", ["id", "en"])
    def test_off_switch_serves_the_sys346_page(self, client, monkeypatch, lang):
        monkeypatch.setenv("JARINGAN_3D", "0")
        html = _html(client, "/jaringan?a=1&z=4", lang)
        for gone in ("jaringan3d-stage", "jaringan3d.js", "jaringan3d_page", "data-view", "jaringan-advanced",
                     "jaringan-motion", "3D / 2D"):
            assert gone not in html, gone
        for needle in ('id="jaringan-canvas"', 'id="jaringan-window"', 'id="jaringan-cluster"', 'id="jaringan-a"',
                       'id="jaringan-z"', 'id="jaringan-drawer"', 'src="/static/jaringan.js"'):
            assert needle in html, needle
        monkeypatch.setenv("JARINGAN_3D", "1")
        assert "jaringan3d-stage" in _html(client, "/jaringan", lang)


class TestAC1Copy:
    def test_new_keys_have_parity_and_differ_between_languages(self):
        for name in NEW_KEYS:
            va, vb = getattr(copy_id, name), getattr(copy_en, name)
            assert isinstance(va, str) and isinstance(vb, str) and va.strip() and vb.strip(), name
            assert va != vb, "%s is identical in id and en" % name
            assert sorted(re.findall(r"\{[^{}]*\}", va)) == sorted(re.findall(r"\{[^{}]*\}", vb)), name
        ids = {k for k in dir(copy_id) if k.startswith("JARINGAN_")}
        assert ids == {k for k in dir(copy_en) if k.startswith("JARINGAN_")}
        assert set(NEW_KEYS) <= ids

    def test_3d_2d_is_not_a_copy_key(self):
        for mod in (copy_id, copy_en):
            for name in dir(mod):
                if name.startswith("JARINGAN_") and isinstance(getattr(mod, name), str):
                    assert getattr(mod, name).strip() != "3D / 2D", name

    def test_copy_never_says_connect_or_terhubung(self):
        for mod in (copy_id, copy_en):
            for name in dir(mod):
                value = getattr(mod, name)
                if name.startswith("JARINGAN_") and isinstance(value, str):
                    assert not re.search(r"connect|terhubung", value, re.I), (name, value)
        for path in ("templates/jaringan.html", "static/jaringan3d_page.js"):
            assert not re.search(r"connect|terhubung", (WEB / path).read_text(encoding="utf-8"), re.I), path

    def test_og_copy_keeps_the_co_mention_wording(self):
        assert "{a}" in copy_id.JARINGAN_OG_DESC and "{z}" in copy_id.JARINGAN_OG_DESC and "{date}" in copy_id.JARINGAN_OG_DESC
        assert "{a}" in copy_en.JARINGAN_OG_TITLE and "{z}" in copy_en.JARINGAN_OG_TITLE
        assert "{date}" in copy_en.JARINGAN_OG_DESC_ONE and "{a}" in copy_en.JARINGAN_OG_DESC_ONE


class TestAC1Files:
    def _js(self):
        return (STATIC / "jaringan3d_page.js").read_text(encoding="utf-8")

    def test_page_script_drives_the_api_the_engine_and_the_fallback(self):
        js = self._js()
        for needle in ("/api/jaringan/ego", "/api/jaringan/proof", "/api/jaringan/path", "Jaringan3D.mount", "fallback",
                       "Jaringan2D", "prefers-reduced-motion", "webglcontextlost", "history.replaceState", "lang=",
                       "location.search", "navigator.share"):
            assert needle in js or needle.lower() in js.lower(), needle
        assert not re.search(r"\beval\s*\(|new\s+Function|new\s+Blob", js)
        assert set(re.findall(r"https?://[^\s\"'`<>)\\]+", js)) <= {"https://wa.me/"}
        assert js.count("wa.me") == 1                       # built inside the tap handler only

    def test_sys346_script_stays_free_of_webgl_and_absolute_urls(self):
        js = (STATIC / "jaringan.js").read_text(encoding="utf-8")
        assert not re.search(r"https?://|webgl", js, re.I)
        assert "window.Jaringan2D" in js

    def test_dark_stage_stays_dark_and_the_sheet_rules_exist(self):
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        rule = re.search(r"\.jaringan3d-stage\s*\{([^}]*)\}", css)
        assert rule and "#0" in rule.group(1) and "var(--surface" not in rule.group(1)
        for needle in (".jaringan-sheet", '[data-sheet-state="peek"]', '[data-sheet-state="half"]',
                       '[data-sheet-state="full"]', ".jaringan-pills", ".jaringan-motion"):
            assert needle in css, needle

    def test_no_price_boundary_term_in_the_new_files(self):
        for path in ("static/jaringan3d_page.js", "static/jaringan.js", "templates/jaringan.html", "static/style.css"):
            text = (WEB / path).read_text(encoding="utf-8").lower()
            for term in FORBIDDEN_BOUNDARY_TERMS:
                assert term.lower() not in text, (path, term)

    def test_live_checks_know_the_page_and_the_fault_options(self):
        check = (REPO / "scripts" / "check_jaringan3d.py").read_text(encoding="utf-8")
        for needle in ('"--page"', '"--faults"', "8000", "375", "1440", "general_network"):
            assert needle in check, needle
        verify = (REPO / ".claude" / "skills" / "verify-web" / "scripts" / "verify_web.py").read_text(encoding="utf-8")
        for needle in ("m=2d", "jaringan3d-stage", "mobile-nav"):
            assert needle in verify, needle
