"""SYS-365 (#763) acceptance tests AC1-AC5: ownership direction, a filtered and sectioned panel, plain labels.

The page scripts run for real in Node against a small DOM stub. The page, its copy block and its `data-*` state come
from the served `/jaringan` HTML; the API answers are fixtures in the documented shape. No DB, no network, no browser.
Frozen at the Red commit (.claude/qa-rules.md): never edit; add reproductions only.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from newscrawler.core import web_copy as copy_id
from newscrawler.core import web_copy_en as copy_en
from tests.unit import test_sys346_acceptance as t346
from tests.unit.test_sys346_acceptance import _get
from tests.unit.test_sys354_acceptance import _client as evidence_client, ego_dir  # noqa: F401
from tests.unit.test_sys356_acceptance import client  # noqa: F401 -- the wired /jaringan fixture

REPO = Path(__file__).resolve().parents[2]
STATIC = REPO / "newscrawler" / "web" / "static"
NODE = shutil.which("node")
DAY = "2026-11-30"
LANGS = ["id", "en"]

HARNESS = r"""
'use strict';
const fs = require('fs'), vm = require('vm');
const sc = JSON.parse(fs.readFileSync(0, 'utf8'));
class Text { constructor(t) { this.text = String(t); } get textContent() { return this.text; } }
class El {
  constructor(tag) { this.tagName = tag; this.children = []; this.dataset = {}; this.attrs = {}; this.listeners = {};
    this.className = ''; this.hidden = false; this.disabled = false; this.value = ''; this.lang = ''; this.style = {};
    this.clientWidth = 800; this.options = []; const me = this;
    this.classList = { toggle() {}, add() {}, remove() {}, contains: c => me.className.split(' ').includes(c) }; }
  get textContent() { return this.children.map(c => c.textContent).join(''); }
  set textContent(v) { this.children = v === '' || v == null ? [] : [new Text(v)]; }
  appendChild(c) { this.children.push(c); return c; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener(n, f) { (this.listeners[n] = this.listeners[n] || []).push(f); }
  dispatchEvent(e) { e.currentTarget = e.target = this; (this.listeners[e.type] || []).forEach(f => f(e)); return true; }
  click() { this.dispatchEvent({ type: 'click', preventDefault() {} }); }
  all() { return this.children.filter(c => c instanceof El).reduce((a, c) => a.concat(c, c.all()), []); }
  querySelector(s) { return this.querySelectorAll(s)[0] || new El('span'); }
  querySelectorAll(s) { const m = s.match(/^\.([\w-]+)$/);
    if (m) { return this.all().filter(e => e.className.split(' ').includes(m[1])); }
    return []; }
  getContext() { return new Proxy({}, { get: (t, k) => k in t ? t[k] : () => ({ data: [0, 0, 0, 0], width: 10 }),
    set: (t, k, v) => { t[k] = v; return true; } }); }
  getBoundingClientRect() { return { left: 0, top: 0 }; }
  focus() {} setPointerCapture() {}
}
const byId = {};
const $ = id => byId[id] || (byId[id] = new El('div'));
$('jaringan').dataset = sc.dataset;
$('jaringan-copy').textContent = JSON.stringify(sc.copy);
const layers = ['all', 'own', 'news'].map(l => { const b = new El('button'); b.dataset.layer = l; return b; });
const document = {
  documentElement: Object.assign(new El('html'), { lang: sc.lang }),
  getElementById: id => (sc.dataset.view || id !== 'jaringan3d-stage') ? $(id) : null,
  createElement: t => new El(t), createTextNode: t => new Text(t), addEventListener() {},
  querySelectorAll: s => s === 'button[data-layer]' ? layers : [],
  querySelector: () => new El('div'),
};
const requests = [];
const fetch = url => { requests.push(url); const key = Object.keys(sc.responses).find(k => url.startsWith(k));
  return Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(JSON.stringify(sc.responses[key] || {}))) }); };
const sandbox = { document, fetch, console, URL, encodeURIComponent, setTimeout, clearTimeout,
  location: { search: '', href: 'http://test/jaringan' }, history: { replaceState() {} }, navigator: {},
  requestAnimationFrame: () => {}, getComputedStyle: () => ({ getPropertyValue: () => '', fontFamily: 'x' }),
  MutationObserver: class { observe() {} }, CustomEvent: class { constructor(type, o) { this.type = type; this.detail = o.detail; } },
  addEventListener() {} };
sandbox.window = sandbox;
vm.createContext(sandbox);
sc.scripts.forEach(f => vm.runInContext(fs.readFileSync(f, 'utf8'), sandbox, { filename: f }));
const tick = async () => { for (let i = 0; i < 20; i++) { await new Promise(r => setImmediate(r)); } };
const snap = e => e instanceof Text ? e.text : { tag: e.tagName, cls: e.className, lang: e.lang, data: e.dataset,
  hidden: e.hidden, children: e.children.map(snap) };
(async () => {
  const out = [];
  await tick();
  for (const a of sc.actions) {
    if (a.do === 'choose') { $('jaringan').dispatchEvent({ type: 'jaringan:choose', detail: { id: a.id } }); }
    else if (a.do === 'layer') { layers.find(b => b.dataset.layer === a.layer).click(); }
    else if (a.do === 'click') { $(a.id).click(); }
    else if (a.do === 'row') { $('jaringan-proof').querySelectorAll('.jaringan-link-btn')[a.index].click(); }
    await tick();
    if (a.snap) { out.push(snap($(a.snap))); }
  }
  process.stdout.write(JSON.stringify({ snaps: out, requests }));
})().catch(e => { console.error(e.stack); process.exit(1); });
"""


# ── tree helpers ──────────────────────────────────────────────────────────────────────────────────────────────
def text_of(node) -> str:
    return node if isinstance(node, str) else "".join(text_of(c) for c in node["children"])


def walk(node):
    if isinstance(node, str):
        return
    yield node
    for c in node["children"]:
        yield from walk(c)


def by_tag(node, tag):
    return [n for n in walk(node) if n["tag"] == tag]


def by_class(node, cls):
    return [n for n in walk(node) if cls in n["cls"].split()]


# ── page + harness ────────────────────────────────────────────────────────────────────────────────────────────
def _page(client, lang, path="/jaringan"):
    r = _get(client, path, lang)
    assert r.status_code == 200
    return r.text


def _js_copy(page: str) -> dict:
    return json.loads(re.search(r'<script type="application/json" id="jaringan-copy">(.*?)</script>', page, re.S).group(1))


def _run(tmp_path, scripts, copy, lang, dataset, responses, actions):
    assert NODE, "node is required to run the page scripts"
    harness = tmp_path / "harness.js"
    harness.write_text(HARNESS, encoding="utf-8")
    scenario = {"scripts": [str(STATIC / s) for s in scripts], "copy": copy, "lang": lang, "dataset": dataset,
                "responses": responses, "actions": actions}
    p = subprocess.run([NODE, str(harness)], input=json.dumps(scenario).encode("utf-8"), capture_output=True, timeout=60)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")
    return json.loads(p.stdout.decode("utf-8"))


NAMES = {1: "PT Holder Utama", 2: "PT Issuer Makmur", 3: "PT Pemegang Besar", 4: "PT Anak Usaha", 5: "Budi Santoso",
         6: "Sari Dewi", 7: "Andi Wijaya"}


def _ego(links):
    ids = sorted(NAMES)
    cols = ("a", "b", "kind", "holder", "holder_kind", "stake_pct", "as_of", "n", "outlets", "npmi")
    return {"seed": 1, "message": "", "stats": {"nodes": len(ids)}, "legend": {"P": "P", "O": "O", "L": "L"},
            "nodes": {"id": ids, "name": [NAMES[i] for i in ids], "type": ["ORGANIZATION"] * len(ids),
                      "cluster": [0] * len(ids), "x": [0.0] * len(ids), "y": [0.0] * len(ids), "ring": [1] * len(ids),
                      "parent": [None] * len(ids)},
            "links": {c: [row.get(c) for row in links] for c in cols}}


def _own(holder, issuer, pct, kind="holder"):
    return {"holder": holder, "issuer": issuer, "stake_pct": pct, "holder_kind": kind, "as_of": DAY}


def _own_link(other, holder, issuer, pct, kind="own", **news):
    a, b = sorted((1, other))
    return {"a": a, "b": b, "kind": kind, **_own(holder, issuer, pct), **news}


def _news_link(other, n):
    a, b = sorted((1, other))
    return {"a": a, "b": b, "kind": "news", "n": n, "outlets": 2}


def _proof(a, b, rows, news=None):
    end = lambda i: {"id": i, "name": NAMES[i], "lang": "id", "type": "ORGANIZATION"}  # noqa: E731
    return {"status": "ok", "a": end(a), "b": end(b), "news": news,
            "ownership": [{**r, "source": "KSEI", "label": "label"} for r in rows]}


def _sentence(lang, holder, issuer, pct):
    if lang == "id":
        return "%s memegang %s%% saham %s" % (NAMES[holder], pct.replace(".", ","), NAMES[issuer])
    return "%s holds %s%% of %s" % (NAMES[holder], pct, NAMES[issuer])


HOLDER_WORD = {"id": "pemegang saham", "en": "shareholder"}


def _assert_ownership(text, lang, holder, issuer, pct):
    assert _sentence(lang, holder, issuer, pct) in text, text
    for needle in ("KSEI", DAY, HOLDER_WORD[lang]):
        assert needle in text, (needle, text)


def _panel(client, tmp_path, lang, links, extra=None, actions=None, dataset=None):
    page = _page(client, lang)
    responses = {"/api/jaringan/ego": _ego(links), **(extra or {})}
    return _run(tmp_path, ["jaringan3d_page.js"], _js_copy(page), lang,
                {"view": "3d", **(dataset or {})}, responses, actions)


def _path_hops(own_pair):
    nodes = [{"id": i, "name": NAMES[i], "type": "ORGANIZATION", "cluster": 0, "x": 0, "y": 0, "lang": "id"}
             for i in (own_pair[0], own_pair[1], 5)]
    return {"status": "hidden_path", "message": "m", "nodes": nodes, "hops": [
        {"a": own_pair[0], "b": own_pair[1], "kind": "ownership", "shared": 0, "headlines": [], "label": "label",
         "ownership": {**_own(1, 2, 12.5), "source": "KSEI"}},
        {"a": own_pair[1], "b": 5, "kind": "news", "shared": 3, "headlines": [], "label": "named",
         "disclaimer": "d"}]}


# ── AC1 ───────────────────────────────────────────────────────────────────────────────────────────────────────
class TestAC1Direction:
    @pytest.mark.parametrize("lang", LANGS)
    @pytest.mark.parametrize("pair", [(1, 2), (2, 1)])
    def test_proof_card(self, client, tmp_path, lang, pair):
        a, b = pair
        out = _panel(client, tmp_path, lang, [_own_link(2, 1, 2, 12.5)],
                     {"/api/jaringan/proof": _proof(a, b, [_own(1, 2, 12.5)])},
                     [{"do": "choose", "id": 1}, {"do": "row", "index": 0, "snap": "jaringan-proof"}])
        card = by_class(out["snaps"][0], "jaringan-linkproof")[0]
        _assert_ownership(text_of(card), lang, 1, 2, "12.5")
        heading = text_of(by_tag(card, "h3")[0])
        assert "→" not in heading and NAMES[a] in heading and NAMES[b] in heading
        named = [n for n in walk(card) if n["tag"] == "span" and text_of(n) in (NAMES[1], NAMES[2])]
        assert named and all(n["lang"] == "id" for n in named)

    @pytest.mark.parametrize("lang", LANGS)
    @pytest.mark.parametrize("pair", [(1, 2), (2, 1)])
    def test_3d_path_step_and_news_heading(self, client, tmp_path, lang, pair):
        out = _panel(client, tmp_path, lang, [], {"/api/jaringan/path": _path_hops(pair),
                                                  "/api/jaringan/proof": _proof(1, 2, [_own(1, 2, 12.5)])},
                     [{"do": "noop", "snap": "jaringan-hops"}], {"a": str(pair[0]), "z": "5"})
        steps = by_tag(out["snaps"][0], "li")
        assert len(steps) == 2
        _assert_ownership(text_of(steps[0]), lang, 1, 2, "12.5")
        for step in steps:
            assert "→" not in text_of(by_tag(step, "h3")[0])
        assert NAMES[5] in text_of(by_tag(steps[1], "h3")[0])

    @pytest.mark.parametrize("lang", LANGS)
    @pytest.mark.parametrize("pair", [(1, 2), (2, 1)])
    def test_2d_path_step_and_news_heading(self, client, monkeypatch, tmp_path, lang, pair):
        monkeypatch.setenv("JARINGAN_3D", "0")
        page = _page(client, lang)
        slice_ = {"nodes": [], "edges": [], "clusters": [], "stats_text": ""}
        out = _run(tmp_path, ["jaringan.js"], _js_copy(page), lang, {"a": str(pair[0]), "z": "5"},
                   {"/api/jaringan/slice": slice_, "/api/jaringan/path": _path_hops(pair)},
                   [{"do": "noop", "snap": "jaringan-hops"}])
        steps = [n for n in out["snaps"][0]["children"]]
        assert len(steps) == 2
        _assert_ownership(text_of(steps[0]), lang, 1, 2, "12.5")
        for step in steps:
            assert "→" not in text_of(by_tag(step, "h3")[0])


# ── AC2 ───────────────────────────────────────────────────────────────────────────────────────────────────────
class TestAC2Mutual:
    @pytest.mark.parametrize("lang", LANGS)
    def test_two_sentences_one_per_direction(self, client, tmp_path, lang):
        rows = [_own(1, 2, 12.5), {**_own(2, 1, 7.25), "as_of": "2026-10-31"}]
        out = _panel(client, tmp_path, lang, [_own_link(2, 1, 2, 12.5)], {"/api/jaringan/proof": _proof(1, 2, rows)},
                     [{"do": "choose", "id": 1}, {"do": "row", "index": 0, "snap": "jaringan-proof"}])
        card = by_class(out["snaps"][0], "jaringan-linkproof")[0]
        owns = [text_of(n) for n in by_class(card, "jaringan-own")]
        assert len(owns) == 2
        _assert_ownership(owns[0], lang, 1, 2, "12.5")
        assert _sentence(lang, 2, 1, "7.25") in owns[1]
        for needle in ("KSEI", "2026-10-31", HOLDER_WORD[lang]):
            assert needle in owns[1], needle


# ── AC3 / AC5 ─────────────────────────────────────────────────────────────────────────────────────────────────
MIXED = [
    _own_link(3, 3, 1, 40.0),                                  # 3 holds the selected party: a shareholder
    _own_link(4, 1, 4, 55.0),                                  # the selected party holds 4: a stake held
    _news_link(5, 9),                                          # news only
    _own_link(6, 1, 6, 6.0, kind="both", n=4, outlets=2),      # both kinds
]
TITLES = {"id": {"holders": "Pemegang saham", "stakes": "Saham yang dipegang", "news": "Disebut dalam berita"},
          "en": {"holders": "Shareholders", "stakes": "Stakes held", "news": "News mentions"}}


def _sections(panel):
    out = {}
    for sec in by_class(panel, "jaringan-section"):
        out[sec["data"]["section"]] = sec
    return out


def _rows(section):
    return [text_of(b) for b in by_class(section, "jaringan-link-btn")]


class TestAC3Sections:
    @pytest.mark.parametrize("lang", LANGS)
    def test_sections_follow_the_filter(self, client, tmp_path, lang):
        out = _panel(client, tmp_path, lang, MIXED, actions=[
            {"do": "choose", "id": 1, "snap": "jaringan-proof"},
            {"do": "layer", "layer": "own", "snap": "jaringan-proof"},
            {"do": "layer", "layer": "news", "snap": "jaringan-proof"},
            {"do": "layer", "layer": "all", "snap": "jaringan-proof"}])
        all_, own, news, again = (_sections(s) for s in out["snaps"])
        assert list(all_) == ["holders", "stakes", "news"]
        assert list(own) == ["holders", "stakes"]
        assert list(news) == ["news"]
        assert list(again) == ["holders", "stakes", "news"]
        for view in (all_, own, news):
            for key, sec in view.items():
                assert text_of(by_tag(sec, "h4")[0]) == TITLES[lang][key]
                for row in _rows(sec):
                    assert ("KSEI" in row) == (key != "news"), (key, row)
        for view in (all_, own):
            assert [r.split(" KSEI")[0] for r in _rows(view["holders"])] == [NAMES[3]]
            assert sorted(r.split(" KSEI")[0] for r in _rows(view["stakes"])) == sorted([NAMES[4], NAMES[6]])
        for view in (all_, news):
            joined = " | ".join(_rows(view["news"]))
            assert len(_rows(view["news"])) == 2 and NAMES[5] in joined and NAMES[6] in joined

    def test_the_section_titles_are_copy_keys_in_both_languages(self):
        for mod, lang in ((copy_id, "id"), (copy_en, "en")):
            assert (mod.JARINGAN_SECTION_HOLDERS, mod.JARINGAN_SECTION_STAKES, mod.JARINGAN_SECTION_NEWS) == tuple(
                TITLES[lang].values())


class TestAC5Notice:
    @pytest.mark.parametrize("lang", LANGS)
    def test_once_in_the_news_section_and_on_no_row(self, client, tmp_path, lang):
        notice = (copy_id if lang == "id" else copy_en).JARINGAN_PROOF_DISCLAIMER
        links = [_news_link(5, 9), _news_link(6, 5), _news_link(7, 3)]
        out = _panel(client, tmp_path, lang, links, actions=[
            {"do": "choose", "id": 1, "snap": "jaringan-proof"}, {"do": "layer", "layer": "news", "snap": "jaringan-proof"}])
        for panel in out["snaps"]:
            news = _sections(panel)["news"]
            assert len(_rows(news)) == 3
            assert text_of(panel).count(notice) == 1
            assert text_of(news).count(notice) == 1
            assert not any(notice in row for row in _rows(news))
            assert not any(n["hidden"] for n in walk(news))

    @pytest.mark.parametrize("lang", LANGS)
    def test_it_stays_on_the_proof_card_the_api_and_the_footer(self, client, monkeypatch, tmp_path, ego_dir, lang):
        notice = (copy_id if lang == "id" else copy_en).JARINGAN_PROOF_DISCLAIMER
        news = {"label": "named", "disclaimer": notice, "headlines": []}
        out = _panel(client, tmp_path, lang, [_news_link(5, 9)], {"/api/jaringan/proof": _proof(1, 5, [], news)},
                     [{"do": "choose", "id": 1}, {"do": "row", "index": 0, "snap": "jaringan-proof"}])
        card = by_class(out["snaps"][0], "jaringan-linkproof")[0]
        assert text_of(card).count(notice) == 1
        assert "→" not in text_of(by_tag(card, "h3")[0])
        footer = re.findall(r'<p class="jaringan-disclaimer">(.*?)</p>', _page(client, lang), re.S)
        assert notice in [html_lib.unescape(f).strip() for f in footer]
        api = _get(evidence_client(monkeypatch, ego_dir), "/api/jaringan/proof?a=1&b=2&w=12m", lang).json()
        assert api["news"]["disclaimer"] == notice


# ── AC4 ───────────────────────────────────────────────────────────────────────────────────────────────────────
LABEL_KEYS = ("JARINGAN_DRAWER_HEADING", "JARINGAN_DRAWER_HOP", "JARINGAN_HOP_PREV", "JARINGAN_HOP_NEXT",
              "JARINGAN_NODE_SUMMARY", "JARINGAN_SHEET_PEEK", "JARINGAN_SHEET_HALF", "JARINGAN_SHEET_FULL")
NEW_KEYS = ("JARINGAN_HOLDS", "JARINGAN_KSEI_META", "JARINGAN_SECTION_HOLDERS", "JARINGAN_SECTION_STAKES",
            "JARINGAN_SECTION_NEWS")
OLD_SIZES = {"small", "medium", "full", "kecil", "sedang", "penuh"}
INTERNAL = re.compile(r"\b(hops?|nodes?|lompatan|simpul)\b", re.I)


class TestAC4Labels:
    @pytest.mark.parametrize("lang", LANGS)
    def test_rendered_labels_have_no_internal_terms(self, client, tmp_path, lang):
        page = _page(client, lang)
        shown = [text for text in (
            re.search(r'<h2 id="jaringan-drawer-title">(.*?)</h2>', page, re.S).group(1),
            *re.findall(r'id="jaringan-hop-(?:prev|next)" aria-label="([^"]*)"', page),
            *re.findall(r'data-sheet="(?:peek|half|full)"[^>]*>(.*?)</button>', page, re.S))]
        assert len(shown) == 6
        out = _panel(client, tmp_path, lang, [], {"/api/jaringan/path": _path_hops((1, 2)),
                                                  "/api/jaringan/proof": _proof(1, 2, [_own(1, 2, 12.5)])},
                     [{"do": "click", "id": "jaringan-hop-next", "snap": "jaringan-hop-label"},
                      {"do": "noop", "snap": "jaringan-hops"}, {"do": "noop", "snap": "jaringan-summary"}],
                     {"a": "1", "z": "5"})
        label, hops, summary = out["snaps"]
        shown += [text_of(label), text_of(summary)] + [text_of(by_tag(li, "h3")[0]) for li in by_tag(hops, "li")]
        assert text_of(summary).strip()
        for text in shown:
            assert not INTERNAL.search(html_lib.unescape(text)), text
        assert not {s.strip().lower() for s in shown[3:6]} & OLD_SIZES, shown[3:6]

    def test_changed_and_new_keys_have_parity_and_no_banned_words(self):
        for name in LABEL_KEYS + NEW_KEYS:
            va, vb = getattr(copy_id, name), getattr(copy_en, name)
            assert va.strip() and vb.strip() and va != vb, name
            assert sorted(re.findall(r"\{[^{}]*\}", va)) == sorted(re.findall(r"\{[^{}]*\}", vb)), name
            for value in (va, vb):
                assert not INTERNAL.search(value), (name, value)
                assert not re.search(r"connect|terhubung", value, re.I), (name, value)
