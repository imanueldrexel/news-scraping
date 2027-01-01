"""SYS-376 (#776): stacked lead stories on /edisi/{date} (AC1 offline).

AC1  data-stack and one /static/stack.js script only when an edition has 2+ lead stories; no other page loads it;
     stack.js has no setInterval, no import and no external URL.
AC2-AC5 are live checks: scripts/check_web_ux.py stack | stack-focus | stack-off | stack-perf.

No Postgres, no model, no network. Frozen at the red commit (.claude/qa-rules.md): add, never edit.
"""
import copy
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from tests.unit.test_sys317_acceptance import EDITION_DEC, mobile_env  # noqa: F401 -- fixture
from tests.unit.test_sys368_acceptance import EV_SIMPLE, _get, world  # noqa: F401 -- fixture
from tests.unit.test_sys375_acceptance import _by_id, _tree, _walk

ROOT = Path(__file__).resolve().parents[2]
STACK_JS = ROOT / "newscrawler" / "web" / "static" / "stack.js"
LANGS = ["en", "id"]


def _scripts(html):
    return [n for n in _walk(_tree(html)) if n["tag"] == "script" and "stack.js" in n["attrs"].get("src", "")]


def _stacked(html):
    return [n for n in _walk(_tree(html)) if "data-stack" in n["attrs"]]


def _edition_page(tmp_path, n, lang):
    """/edisi/{date} of the SYS-317 edition with `n` lead stories, served from the same NewsletterStore."""
    edition = copy.deepcopy(EDITION_DEC)
    edition["date"] = "2026-12-10"
    base = edition["lead_stories"][0]
    edition["lead_stories"] = [dict(base, id=i + 1, judul=f"Berita {i + 1}") for i in range(n)]
    (tmp_path / "2026-12-10-edition.json").write_text(json.dumps(edition), encoding="utf-8")
    response = TestClient(app_mod.app, cookies={"ns2_lang": lang}).get("/edisi/2026-12-10")
    assert response.status_code == 200
    return response.text


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("n", [0, 1])
def test_ac1_fewer_than_two_lead_stories_do_not_stack(mobile_env, tmp_path, n, lang):  # noqa: F811
    html = _edition_page(tmp_path, n, lang)
    assert html.count('class="edisi-story-card"') == n
    assert not _stacked(html) and not _scripts(html)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("n", [2, 4])
def test_ac1_two_or_more_lead_stories_stack(mobile_env, tmp_path, n, lang):  # noqa: F811
    html = _edition_page(tmp_path, n, lang)
    assert html.count('class="edisi-story-card"') == n
    deck = _by_id(_tree(html), "berita-utama")
    [stacked] = _stacked(html)
    assert stacked["attrs"] == deck["attrs"], "data-stack is on #berita-utama only"
    [script] = _scripts(html)
    assert script["attrs"]["src"] == "/static/stack.js"
    assert "defer" in script["attrs"], "it reads the deck, so it must run after parsing"


@pytest.mark.parametrize("path", ["/", "/edisi", "/entitas", "/sidik"])
def test_ac1_other_pages_never_load_it(mobile_env, path):  # noqa: F811
    response = TestClient(app_mod.app).get(path)
    assert response.status_code == (400 if path == "/sidik" else 200)   # /sidik without a link is its error page
    assert not _stacked(response.text) and not _scripts(response.text)


def test_ac1_the_spektrum_page_never_loads_it(world):  # noqa: F811
    html = _get(world, f"/peristiwa/{EV_SIMPLE}/spektrum")
    assert not _stacked(html) and not _scripts(html)


def test_ac1_stack_js_has_no_timer_import_or_external_url():
    js = STACK_JS.read_text(encoding="utf-8")
    assert "setInterval" not in js
    assert not re.search(r"\bimport\b", js)
    assert not re.search(r"(https?:)?//[\w.-]+\.[a-z]{2,}", js, re.I)
    assert not re.search(r"""["'`]//""", js), "no protocol-relative URL"
