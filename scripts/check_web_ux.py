#!/usr/bin/env python3
r"""SYS-375 (#775): browser checks of the reader's web UI, in headless Chrome.

    venv\Scripts\python.exe scripts\check_web_ux.py home      # calm phone home (AC4)
    venv\Scripts\python.exe scripts\check_web_ux.py spacing   # page spacing and desktop scrollbar (AC5)

SYS-376 (#776), stacked lead stories on /edisi/{date}:
    venv\Scripts\python.exe scripts\check_web_ux.py stack         # no hidden line, no overflow, contrast (AC2)
    venv\Scripts\python.exe scripts\check_web_ux.py stack-focus   # no covered link while tabbing (AC3)
    venv\Scripts\python.exe scripts\check_web_ux.py stack-off     # reduced motion or no JS: a normal list (AC4)
    venv\Scripts\python.exe scripts\check_web_ux.py stack-perf    # scroll frame times, source link height (AC5)
    venv\Scripts\python.exe scripts\check_web_ux.py stack-anchor  # a #story-N move shows the title (SYS-378 AC1)
    venv\Scripts\python.exe scripts\check_web_ux.py stack-drawer  # a tapped arc summary stays put (SYS-379 AC1)

SYS-377 (#777), Story Fingerprint and story-flow pages:
    venv\Scripts\python.exe scripts\check_web_ux.py spektrum      # one phone list with delays, height (AC2)
    venv\Scripts\python.exe scripts\check_web_ux.py alur          # readable diagram text in its own frame (AC3)

SYS-382 (#783), Story Fingerprint with a link or a headline:
    venv\Scripts\python.exe scripts\check_web_ux.py sidik         # suggestions, targets, no errors, p95 (AC5)

SYS-383 (#784), layout, diagrams, controls and dark overlays:
    venv\Scripts\python.exe scripts\check_web_ux.py layout        # jumps, gaps, tables, diagrams, /jaringan (AC3, AC4)

SYS-384 (#785), spacing, border depth, tags against chips:
    venv\Scripts\python.exe scripts\check_web_ux.py surfaces      # padding, boxes, borders, rings, targets (AC3, AC4)

SYS-385 (#786), type scale, serif headlines and icons:
    venv\Scripts\python.exe scripts\check_web_ux.py typography    # 12px floor, faces, icons, close targets (AC4)

Each run starts its own web server on a free port (never 8000, the owner's) with a read-only database session,
no API key and no .env, and stops it again. It only GETs pages and taps them; no question is ever asked, so no model is
called. Exit 0 = every check passed, 1 = a check failed, 2 = could not run.
A new ticket adds a subcommand: write `run_<name>(ux)` and register it in COMMANDS.
"""
import argparse
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
SKILL_SCRIPTS = ROOT / ".claude" / "skills" / "verify-web" / "scripts"
OWNER_PORT = 8000
PHONES = ((390, 844), (375, 812))
DESKTOP = (1440, 900)
LANGS = ("en", "id")
MAX_CONTROLS = 17
MIN_TARGET_PX = 24
MIN_CARD_PX = 44
MIN_TOP_GAP_PX = 12
READ_ONLY_OPTION = "-c default_transaction_read_only=on"
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|WEBHOOK", re.I)

# The server must not read a .env: it would put the API keys back (app.py loads it with override=True).
SERVER_CODE = ("import sys, dotenv; dotenv.load_dotenv = lambda *a, **k: False; import uvicorn; "
               "uvicorn.run('newscrawler.web.app:app', host='127.0.0.1', port=int(sys.argv[1]), log_level='warning')")

HELPERS_JS = r"""
const box = (el) => el.getBoundingClientRect();
const shown = (el) => {
  if (!el || el.closest('[hidden]')) { return false; }
  const closed = el.closest('details:not([open])');
  if (closed && !(el.tagName === 'SUMMARY' && el.parentElement === closed)) { return false; }
  if (getComputedStyle(el).visibility === 'hidden') { return false; }
  const r = box(el);                       // a visually-hidden 1x1 box is not on screen
  return r.width > 1 && r.height > 1;
};
const onScreen = (el) => { const r = box(el); return r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight; };
const label = (el) => (el.id ? '#' + el.id : el.tagName.toLowerCase() + '.' + String(el.className).split(' ')[0]);
const FILTERS = ['#filter-topic', '#filter-source', 'input[name=rentang][value=""]', 'input[name=rentang][value="7"]',
  'input[name=rentang][value="30"]', 'input[name=rentang][value="custom"]'];
"""

HOME_JS = "(() => {" + HELPERS_JS + r"""
  const controls = Array.from(document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, summary')).filter(shown);
  const nav = document.querySelector('.mobile-nav');
  const navTop = nav && shown(nav) ? box(nav).top : null;
  const below = (sel) => { const el = document.querySelector(sel); if (!el || !shown(el)) { return sel + ' missing'; }
    return box(el).bottom <= navTop + 0.5 && box(el).top >= 0 ? null : sel + ' ends at ' + Math.round(box(el).bottom) + ' (bar at ' + Math.round(navTop) + ')'; };
  const card = document.querySelector('#home-edition-card');
  const link = card && card.querySelector('.home-edition-link');
  let cardInfo = null;
  if (card && link) {
    const r = box(card);
    const points = {tl: [r.left + 2, r.top + 2], tr: [r.right - 2, r.top + 2], bl: [r.left + 2, r.bottom - 2],
      br: [r.right - 2, r.bottom - 2], centre: [r.left + r.width / 2, r.top + r.height / 2]};
    const misses = Object.entries(points).filter(([, p]) => { const hit = document.elementFromPoint(p[0], p[1]);
      return !hit || hit.closest('a') !== link; }).map(([k]) => k);
    cardInfo = {height: r.height, bottom: r.bottom, misses: misses, href: link.getAttribute('href')};
  }
  const button = document.querySelector('[data-filter-toggle]');
  return {
    controls: controls.filter(onScreen).map(label),
    small: controls.filter((el) => box(el).width < 23.5 || box(el).height < 23.5)
      .map((el) => label(el) + ' ' + Math.round(box(el).width) + 'x' + Math.round(box(el).height)),
    covered: navTop === null ? ['no bottom bar'] : ['#query-input', '#sidik-url', '#home-edition-card'].map(below).filter(Boolean),
    card: cardInfo,
    button: {shown: !!button && shown(button), expanded: button && button.getAttribute('aria-expanded')},
    filters_shown: FILTERS.filter((s) => shown(document.querySelector(s))).length,
    filters_total: FILTERS.length,
  };
})()"""

FOLDED_JS = "(() => {" + HELPERS_JS + r"""
  const nav = document.querySelector('.mobile-nav');
  const navTop = nav && shown(nav) ? box(nav).top : innerHeight;
  const chips = Array.from(document.querySelectorAll('#active-filters button'))
    .filter((el) => shown(el) && onScreen(el) && box(el).bottom <= navTop + 0.5).map((el) => el.textContent.replace('×', '').trim());
  const topic = document.querySelector('#filter-topic');
  const radio = document.querySelector('input[name=rentang]:checked');
  return {chips: chips, wanted: [topic.options[topic.selectedIndex].textContent.trim(), radio.nextElementSibling.textContent.trim()],
          filters_shown: FILTERS.filter((s) => shown(document.querySelector(s))).length,
          expanded: document.querySelector('[data-filter-toggle]').getAttribute('aria-expanded')};
})()"""

SPACING_JS = "(() => {" + HELPERS_JS + r"""
  const main = document.querySelector('main');
  const header = document.querySelector('.topbar');
  if (!main || !header) { return {gap: null}; }
  const painted = (el) => {
    if (!shown(el)) { return false; }
    if (['IMG', 'SVG', 'INPUT', 'SELECT', 'BUTTON', 'CANVAS'].includes(el.tagName.toUpperCase())) { return true; }
    if (Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim())) { return true; }
    const cs = getComputedStyle(el);
    return cs.borderTopWidth !== '0px' || (cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && cs.backgroundColor !== 'transparent');
  };
  const tops = Array.from(main.querySelectorAll('*')).filter(painted).map((el) => ({top: box(el).top, el: el}));
  const first = tops.sort((a, b) => a.top - b.top)[0];
  const de = document.documentElement;
  return {gap: first ? first.top - box(header).bottom : null, first: first ? label(first.el) : null,
          overflow_px: de.scrollWidth - de.clientWidth, scroll_px: de.scrollHeight - de.clientHeight};
})()"""


def _port(value: str) -> int:
    port = int(value)
    if port == OWNER_PORT:
        raise argparse.ArgumentTypeError("port 8000 is the owner's server (OPS-61)")
    return port


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Browser checks of the reader's web UI.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (_run, help_text) in COMMANDS.items():
        one = sub.add_parser(name, help=help_text)
        one.add_argument("--port", type=_port, default=None, help="server port (default: a free one)")
    return parser


def server_env(base: dict) -> dict:
    """The server's environment: no key or token, a read-only database session, no model warm-up."""
    env = {k: v for k, v in base.items() if not SECRET_NAME.search(k)}
    env["PGOPTIONS"] = f"{env.get('PGOPTIONS', '')} {READ_ONLY_OPTION}".strip()
    env.update(RAG_WARM_AT_STARTUP="0", PYTHONUNBUFFERED="1", TIMELINE_ENABLED="1")   # SYS-383: timelines to jump to
    return env


class Ux:
    """The private server, the browser, and one PASS/FAIL line per check."""

    def __init__(self, browser, base: str):
        self.browser, self.base = browser, base
        self.failed, self.count = 0, 0

    def check(self, where: str, name: str, ok: bool, detail: str = "") -> None:
        self.count += 1
        self.failed += not ok
        print(f"{'PASS' if ok else 'FAIL'} {where} | {name}" + (f" | {detail}" if detail else ""))

    def open(self, path: str, lang: str, size, javascript: bool = True, theme: str = "light") -> str:
        self.browser.call("Emulation.setScriptExecutionDisabled", value=not javascript)
        m = self.browser.measure(self.base + path, self.base, lang, theme, *size)
        where = f"{path} {lang} {size[0]}x{size[1]}" + ("" if javascript else " no-js")
        problems = [p for p, bad in (("page did not load", not m.get("ready")),
                                     (f"html lang={m.get('html_lang')}", m.get("html_lang") != lang),
                                     (f"foreign requests {m.get('foreign_requests')}", m.get("foreign_requests")),
                                     (f"policy violations {m.get('csp_violations')}", m.get("csp_violations"))) if bad]
        self.check(where, "page loads", not problems, "; ".join(problems))
        return where

    def js(self, expression: str) -> dict:
        value = self.browser._eval(expression)
        if value is None:
            raise RuntimeError(f"probe returned nothing: {expression[:80]}")
        return value

    def wait(self, expression: str):
        """Evaluate an expression that returns a promise (a scroll sweep needs real animation frames)."""
        self.browser.ws.settimeout(240)
        try:
            result = self.browser.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        finally:
            self.browser.ws.settimeout(30)
        if "exceptionDetails" in result or result.get("result", {}).get("value") is None:
            raise RuntimeError(f"probe failed: {result.get('exceptionDetails', {}).get('text')} {expression[:80]}")
        return result["result"]["value"]

    def tap(self, selector: str) -> None:
        """A real click at the element's centre, after bringing it on screen."""
        x, y = self.browser._eval(
            f"(() => {{ const e = document.querySelector({selector!r}); e.scrollIntoView({{block: 'nearest', behavior: 'instant'}});"
            " const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        for kind in ("mousePressed", "mouseReleased"):
            self.browser.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)
        self.browser._drain(0.3)


def run_home(ux: Ux) -> None:
    for lang in LANGS:
        for size in PHONES:
            where = ux.open("/", lang, size)
            m = ux.js(HOME_JS)
            n = len(m["controls"])
            ux.check(where, f"at most {MAX_CONTROLS} controls on screen", n <= MAX_CONTROLS, f"{n}: {' '.join(m['controls'])}")
            ux.check(where, f"no target under {MIN_TARGET_PX}px", not m["small"], ", ".join(m["small"]))
            ux.check(where, "question, link field and edition card above the bottom bar", not m["covered"],
                     "; ".join(m["covered"]))
            card = m["card"]
            ux.check(where, f"edition card is a {MIN_CARD_PX}px+ link at corners and centre",
                     bool(card) and card["height"] >= MIN_CARD_PX and not card["misses"],
                     f"height {card['height']:.0f}, ends {card['bottom']:.0f}, missed {card['misses']}, {card['href']}"
                     if card else "no card")
            ux.check(where, "filters folded behind the button",
                     m["button"] == {"shown": True, "expanded": "false"} and m["filters_shown"] == 0,
                     f"button {m['button']}, {m['filters_shown']} filters shown")
            if not m["button"]["shown"]:
                continue

            ux.tap("[data-filter-toggle]")
            m = ux.js(HOME_JS)
            ux.check(where, "one tap shows every filter",
                     m["button"]["expanded"] == "true" and m["filters_shown"] == m["filters_total"],
                     f"expanded={m['button']['expanded']}, {m['filters_shown']}/{m['filters_total']} shown")
            ux.tap('input[name=rentang][value="custom"]')
            dates = ux.js("(() => ['#filter-from', '#filter-to'].map((s) => document.querySelector(s).getBoundingClientRect().height))()")
            ux.check(where, "custom dates open inside the filters", all(h >= MIN_TARGET_PX for h in dates), f"heights {dates}")
            ux.tap('input[name=rentang][value="7"]')
            ux.browser._eval("(() => { const s = document.querySelector('#filter-topic'); s.selectedIndex = 1;"
                             " s.dispatchEvent(new Event('change', {bubbles: true})); })()")
            ux.tap("[data-filter-toggle]")
            folded = ux.js(FOLDED_JS)
            ux.check(where, "folded again, the chosen filters stay named on screen",
                     folded["expanded"] == "false" and folded["filters_shown"] == 0
                     and all(w in folded["chips"] for w in folded["wanted"]),
                     f"chips {folded['chips']}, wanted {folded['wanted']}")

        for size, javascript in [(s, False) for s in PHONES] + [(DESKTOP, True)]:
            where = ux.open("/", lang, size, javascript=javascript)
            m = ux.js(HOME_JS)
            ux.check(where, "filters inline, no Filter button",
                     not m["button"]["shown"] and m["filters_shown"] == m["filters_total"],
                     f"button shown={m['button']['shown']}, {m['filters_shown']}/{m['filters_total']} filters")


def _discover_paths(ux: Ux) -> list:
    """The five page kinds of AC5, with real ids (read-only lookups on the private server and database)."""
    import requests
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_svg_surfaces_p95 as svg_ids
    edition = re.search(r'href="(/edisi/\d{4}-\d\d-\d\d)"', requests.get(ux.base + "/edisi", timeout=60).text)
    if not edition:
        raise RuntimeError("/edisi lists no edition: set NEWSLETTER_DIGESTS_DIR to a folder with *-edition.json")
    _peta, alur, event = svg_ids._discover_ids()
    return ["/edisi", edition.group(1), "/sidik", f"/peristiwa/{event}/spektrum", f"/entitas/{alur}/alur"]


def run_spacing(ux: Ux) -> None:
    paths = _discover_paths(ux)
    for lang in LANGS:
        for path in paths:
            where = ux.open(path, lang, PHONES[0])
            m = ux.js(SPACING_JS)
            ux.check(where, f"content starts {MIN_TOP_GAP_PX}px+ below the header",
                     m["gap"] is not None and m["gap"] >= MIN_TOP_GAP_PX - 0.5, f"gap {m['gap']} at {m.get('first')}")
            ux.check(where, "no horizontal overflow", m.get("overflow_px") == 0, f"{m.get('overflow_px')}px")
        for path in ("/", "/sidik"):
            where = ux.open(path, lang, DESKTOP)
            m = ux.js(SPACING_JS)
            ux.check(where, "no vertical scrollbar", m["scroll_px"] <= 0, f"{m['scroll_px']}px beyond the window")


# ── SYS-376: stacked lead stories ────────────────────────────────────────────

STACK_EDITIONS = 8
STACK_SIZES = PHONES + (DESKTOP,)
MIN_CONTRAST = 4.5
MAX_PERF_RATIO = 1.25
PERF_RUNS = 5

STACK_HELPERS_JS = HELPERS_JS + r"""
const cards = Array.from(document.querySelectorAll('#berita-utama > .edisi-story-card'));
const frame = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
const maxScroll = () => document.documentElement.scrollHeight - innerHeight;
const go = (y) => window.scrollTo({top: y, behavior: 'instant'});
"""

# A text line is "hidden" if no scroll position shows it clear of later cards and of the top, jump and bottom bars.
# "Clear" is what a tap would hit: at every sample point of the line the topmost element belongs to its own card.
SWEEP_JS = "(async () => {" + STACK_HELPERS_JS + r"""
  const lines = [];
  for (const card of cards) {
    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const el = node.parentElement, closed = el.closest('details:not([open])');
      if (!node.textContent.trim() || (closed && !el.closest('summary'))) { continue; }
      const range = document.createRange();
      range.selectNodeContents(node);
      Array.from(range.getClientRects()).forEach((r, i) => {
        if (r.width > 1 && r.height > 1) { lines.push({card: card, range: range, i: i, text: node.textContent.trim().slice(0, 50)}); }
      });
    }
  }
  const clear = (line) => {
    const r = line.range.getClientRects()[line.i];
    if (!r || r.top < 0 || r.bottom > innerHeight) { return false; }
    const xs = [r.left + 1, r.left + r.width / 2, r.right - 1], ys = [r.top + 2, r.top + r.height / 2, r.bottom - 2];
    return xs.every((x) => ys.every((y) => { const hit = document.elementFromPoint(x, y); return !!hit && line.card.contains(hit); }));
  };
  let open = lines.slice(), stacked = 0, scaled = 0, veil = 0, overflow = 0;
  go(0); await frame();
  for (let y = 0; ; y += 24) {
    go(Math.min(y, maxScroll())); await frame();
    open = open.filter((line) => !clear(line));
    const boxes = cards.map(box);
    cards.forEach((card, i) => {
      const cs = getComputedStyle(card);
      if (cs.position === 'sticky' && i + 1 < cards.length && boxes[i + 1].top < boxes[i].bottom - 8) { stacked += 1; }
      if (cs.transform !== 'none') { scaled += 1; }
      veil = Math.max(veil, Number(getComputedStyle(card, '::after').opacity) * (getComputedStyle(card, '::after').content === 'none' ? 0 : 1));
    });
    overflow = Math.max(overflow, document.documentElement.scrollWidth - document.documentElement.clientWidth);
    if (y >= maxScroll()) { break; }
  }
  go(0);
  return {cards: cards.length, lines: lines.length, hidden: open.map((l) => l.card.id + ': ' + l.text), stacked: stacked,
          scaled: scaled, veil: veil, overflow_px: overflow};
})()"""

OPEN_ARCS_JS = "(async () => {" + STACK_HELPERS_JS + r"""
  const arcs = Array.from(document.querySelectorAll('#berita-utama details'));
  arcs.forEach((d) => { d.open = true; });
  await new Promise((done) => setTimeout(done, 300));      // the ResizeObserver re-measures
  return {arcs: arcs.length};
})()"""

# Every text colour on a card, dimmed by the strongest veil seen: both the text and its background move towards it.
CONTRAST_JS = "(() => {" + STACK_HELPERS_JS + r"""
  const veil = %f;
  const ctx = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  const rgba = (css) => { ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = css; ctx.fillRect(0, 0, 1, 1);
    const d = ctx.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat([1]);
  const paper = rgba(getComputedStyle(document.body).backgroundColor);
  const wash = rgba(getComputedStyle(cards[0], '::after').backgroundColor);
  const backdrop = (el) => { const layers = [];
    for (let n = el; n; n = n.parentElement) { const c = rgba(getComputedStyle(n).backgroundColor); if (c[3] > 0) { layers.push(c); } if (c[3] === 1) { break; } }
    return layers.reverse().reduce((under, c) => over(c, under), paper); };
  const lum = (c) => [0, 1, 2].map((i) => { const v = c[i] / 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); })
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
  let worst = {ratio: 99, what: 'no text'};
  for (const card of cards) {
    for (const el of [card, ...card.querySelectorAll('*')]) {
      const text = Array.from(el.childNodes).filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(' ').trim();
      if (!text || !shown(el)) { continue; }
      const bg = backdrop(el), fg = over(rgba(getComputedStyle(el).color), bg);
      const dim = (c) => over([wash[0], wash[1], wash[2], veil], c);
      const r = ratio(dim(fg), dim(bg));
      if (r < worst.ratio) { worst = {ratio: r, what: label(el) + ' "' + text.slice(0, 40) + '"'}; }
    }
  }
  return worst;
})()"""


def _editions(ux: Ux) -> list:
    """The latest editions' paths, newest first, with their number of lead stories."""
    import requests
    listing = requests.get(ux.base + "/edisi", timeout=60).text
    paths = sorted(set(re.findall(r'href="(/edisi/\d{4}-\d\d-\d\d)"', listing)), reverse=True)[:STACK_EDITIONS]
    if not paths:
        raise RuntimeError("/edisi lists no edition: set NEWSLETTER_DIGESTS_DIR to a folder with *-edition.json")
    return [(p, requests.get(ux.base + p, timeout=60).text.count('class="edisi-story-card"')) for p in paths]


def _latest_stacked(ux: Ux) -> str:
    for path, leads in _editions(ux):
        if leads >= 2:
            return path
    raise RuntimeError(f"none of the {STACK_EDITIONS} latest editions has 2 lead stories")


def run_stack(ux: Ux) -> None:
    editions = _editions(ux)
    ux.check("/edisi", f"{STACK_EDITIONS} latest editions, at least one with 2+ lead stories",
             len(editions) == STACK_EDITIONS and any(n >= 2 for _p, n in editions),
             " ".join(f"{p[7:]}={n}" for p, n in editions))
    worst = {"light": (99, ""), "dark": (99, "")}
    for path, leads in editions:
        for size in STACK_SIZES:
            veil = 0.0
            for theme in ("light", "dark"):
                where = ux.open(path, "id", size, theme=theme) + f" {theme}"
                for state in ("closed", "opened"):
                    if state == "opened":
                        ux.wait(OPEN_ARCS_JS)
                    at = f"{where} arcs {state}"
                    if theme == "light":
                        m = ux.wait(SWEEP_JS)
                        veil = max(veil, m["veil"])
                        stacks = m["stacked"] > 0 and m["veil"] > 0 and m["scaled"] > 0 if leads >= 2 else m["stacked"] == 0
                        ux.check(at, "lead stories stack" if leads >= 2 else "one story, nothing stacks", stacks,
                                 f"{m['cards']} cards, stacked at {m['stacked']} positions, veil {m['veil']:.3f}")
                        ux.check(at, "0 hidden text lines", not m["hidden"],
                                 f"{len(m['hidden'])} of {m['lines']} hidden {m['hidden'][:4]}")
                        ux.check(at, "0px horizontal overflow", m["overflow_px"] == 0, f"{m['overflow_px']}px")
                    if leads >= 2:
                        c = ux.js(CONTRAST_JS % veil)
                        worst[theme] = min(worst[theme], (c["ratio"], f"{path} {c['what']}"))
                        ux.check(at, f"text at veil {veil:.2f} keeps {MIN_CONTRAST}:1",
                                 veil > 0 and c["ratio"] >= MIN_CONTRAST, f"{c['ratio']:.2f}:1 at {c['what']}")
    for theme, (ratio, what) in worst.items():
        print(f"worst contrast under the veil, {theme}: {ratio:.2f}:1 at {what}")


# A link is covered when a tap on it would land on something else: a later card or one of the bars.
FOCUS_JS = "(() => {" + STACK_HELPERS_JS + r"""
  const el = document.activeElement, deck = document.querySelector('#berita-utama');
  if (!el || !deck.contains(el) || el.tagName !== 'A') { return {inside: !!el && deck.contains(el), link: null}; }
  // Middle of each edge and the centre: the corners of a pill-shaped chip are not part of it.
  const covered = Array.from(el.getClientRects()).some((r) => {
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2, inset = Math.min(r.height, r.width) / 2;
    return [[cx, cy], [cx, r.top + 2], [cx, r.bottom - 2], [r.left + inset, cy], [r.right - inset, cy]]
      .some((p) => { const hit = document.elementFromPoint(p[0], p[1]); return !hit || hit.closest('a') !== el; });
  });
  return {inside: true, link: Array.from(deck.querySelectorAll('a[href]')).indexOf(el), covered: covered,
          name: el.closest('.edisi-story-card').id + ' ' + el.textContent.trim().slice(0, 30)};
})()"""

# Put focus just outside the deck, after scrolling to where the deck is stacked, so the Tab key walks into it.
ENTER_JS = "(async () => {" + STACK_HELPERS_JS + r"""
  const forward = %s, deck = document.querySelector('#berita-utama');
  const all = Array.from(document.querySelectorAll('a[href], button, input, summary, select, textarea'))
    .filter((el) => el.getClientRects().length && !el.closest('[hidden]'));
  const outside = all.filter((el) => !deck.contains(el) && (deck.compareDocumentPosition(el) & (forward ? 2 : 4)));
  const start = forward ? outside[outside.length - 1] : outside[0];
  go(deck.getBoundingClientRect().bottom + scrollY - innerHeight); await frame();
  const stacked = deck.classList.contains('is-stack');
  if (start) { start.focus({preventScroll: true}); }
  return {start: !!start, stacked: stacked, links: deck.querySelectorAll('a[href]').length};
})()"""


def _tab(ux: Ux, back: bool) -> None:
    for kind in ("rawKeyDown", "keyUp"):
        ux.browser.call("Input.dispatchKeyEvent", type=kind, key="Tab", code="Tab", windowsVirtualKeyCode=9,
                        nativeVirtualKeyCode=9, modifiers=8 if back else 0)
    ux.browser._drain(0.1)


def run_stack_focus(ux: Ux) -> None:
    path = _latest_stacked(ux)
    for lang in LANGS:
        for size in (PHONES[0], DESKTOP):
            for back in (False, True):
                # A fresh load each way: the backward walk must start on a stacked deck too.
                where = ux.open(path, lang, size) + (" backwards" if back else " forwards")
                entry = ux.wait(ENTER_JS % ("false" if back else "true"))
                ux.check(where, "the deck is stacked before the first Tab", entry["stacked"] and entry["start"], str(entry))
                seen, covered, entered = set(), [], False
                for _ in range(entry["links"] * 3 + 40):
                    _tab(ux, back)
                    at = ux.js(FOCUS_JS)
                    if at["inside"]:
                        entered = True
                        if at["link"] is not None:
                            seen.add(at["link"])
                            if at["covered"]:
                                covered.append(at["name"])
                    elif entered:
                        break
                ux.check(where, "every link in the deck gets focus", entry["links"] > 0 and len(seen) == entry["links"],
                         f"{len(seen)}/{entry['links']}")
                ux.check(where, "0 focused links covered", not covered, f"{len(covered)} covered {covered[:4]}")


# Waits for animation frames at every position: stack.js paints in requestAnimationFrame, so a synchronous sweep
# never sees a transform (SYS-380).
LIST_JS = "(async () => {" + STACK_HELPERS_JS + r"""
  const bad = new Set();
  let overlap = 0;
  for (let y = 0; ; y += 80) {
    go(Math.min(y, maxScroll())); await frame();
    cards.forEach((card, i) => {
      const cs = getComputedStyle(card), after = getComputedStyle(card, '::after');
      if (cs.position === 'sticky') { bad.add(card.id + ' sticky'); }
      if (cs.transform !== 'none') { bad.add(card.id + ' scaled'); }
      if (after.content !== 'none' && Number(after.opacity) > 0) { bad.add(card.id + ' dimmed'); }
      if (cs.opacity !== '1' || !shown(card)) { bad.add(card.id + ' not shown'); }
      if (i + 1 < cards.length && box(cards[i + 1]).top < box(card).bottom - 0.5) { overlap += 1; }
    });
    if (y >= maxScroll()) { break; }
  }
  go(0);
  return {cards: cards.length, bad: Array.from(bad), overlap: overlap};
})()"""

# With JavaScript off there is no animation frame to wait for, and nothing may move anyway.
NO_JS_LIST_JS = LIST_JS.replace("(async () => {", "(() => {", 1).replace(" await frame();", "")


def run_stack_off(ux: Ux) -> None:
    path = _latest_stacked(ux)
    for lang in LANGS:
        for size in (PHONES[0], DESKTOP):
            where = ux.open(path, lang, size)
            m = ux.wait(SWEEP_JS)
            ux.check(where, "control: with motion and JavaScript the stories do stack", m["stacked"] > 0,
                     f"stacked at {m['stacked']} positions")
            for off in ("reduced-motion", "no-js"):
                if off == "no-js":
                    where = ux.open(path, lang, size, javascript=False)
                else:
                    where = ux.open(path, lang, size)
                    ux.browser.call("Emulation.setEmulatedMedia", features=[
                        {"name": "prefers-color-scheme", "value": "light"},
                        {"name": "prefers-reduced-motion", "value": "reduce"}])
                    ux.browser.call("Page.reload")           # "when the page loads", with the preference already set
                    ux.browser._drain(2.0)
                    where += " reduced-motion"
                    reduced = ux.js("(() => ({reduce: matchMedia('(prefers-reduced-motion: reduce)').matches}))()")
                    ux.check(where, "the preference is in force", reduced["reduce"])
                m = ux.js(NO_JS_LIST_JS) if off == "no-js" else ux.wait(LIST_JS)
                ux.check(where, "no lead story is sticky, scaled or dimmed", m["cards"] >= 2 and not m["bad"],
                         f"{m['cards']} cards {m['bad'][:4]}")
                ux.check(where, "stories show as a normal list", m["overlap"] == 0, f"{m['overlap']} overlaps")


# The same page without the stack: data-stack leaves before the deferred script runs (readyState "interactive").
NO_STACK_JS = ("document.addEventListener('readystatechange', () => { if (document.readyState === 'interactive') {"
               " document.querySelectorAll('[data-stack]').forEach((el) => el.removeAttribute('data-stack')); } });")

FRAMES_JS = "(async () => {" + STACK_HELPERS_JS + r"""
  go(0); await frame();
  const deltas = [], end = maxScroll();
  await new Promise((done) => {
    let y = 0, last = null;
    const step = (now) => {
      if (last !== null) { deltas.push(now - last); }
      last = now;
      if (y >= end) { done(); return; }
      y += 40; go(y); requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
  go(0);
  deltas.sort((a, b) => a - b);
  return {p95: deltas[Math.min(deltas.length - 1, Math.floor(deltas.length * 0.95))], frames: deltas.length,
          stack: !!document.querySelector('.is-stack')};
})()"""

SOURCE_LINKS_JS = "(() => {" + STACK_HELPERS_JS + r"""
  const links = Array.from(document.querySelectorAll('.edisi-page a[target="_blank"]')).filter(shown);
  return {count: links.length, small: links.map((a) => ({a: a, h: Math.min(...Array.from(a.getClientRects()).map((r) => r.height))}))
    .filter((l) => l.h < 23.5).map((l) => label(l.a) + ' ' + l.h.toFixed(1) + 'px')};
})()"""


def run_stack_perf(ux: Ux) -> None:
    path = _latest_stacked(ux)
    for size in (PHONES[0], DESKTOP):
        for lang in LANGS:
            where = ux.open(path, lang, size)
            m = ux.js(SOURCE_LINKS_JS)
            ux.check(where, f"every source link is {MIN_TARGET_PX}px+ tall", m["count"] > 0 and not m["small"],
                     f"{m['count']} links, small: {m['small'][:5]}")

    p95 = {"with": [], "without": []}
    try:
        for run in range(PERF_RUNS):
            for kind in (("with", "without") if run % 2 == 0 else ("without", "with")):
                script = (ux.browser.call("Page.addScriptToEvaluateOnNewDocument", source=NO_STACK_JS)["identifier"]
                          if kind == "without" else None)
                ux.open(path, "id", PHONES[0])
                ux.browser.call("Emulation.setCPUThrottlingRate", rate=4)
                m = ux.wait(FRAMES_JS)
                ux.browser.call("Emulation.setCPUThrottlingRate", rate=1)
                if script:
                    ux.browser.call("Page.removeScriptToEvaluateOnNewDocument", identifier=script)
                ux.check(f"{path} run {run + 1} {kind}", "the stack is " + ("on" if kind == "with" else "off"),
                         m["stack"] == (kind == "with"), f"p95 {m['p95']:.1f}ms over {m['frames']} frames")
                p95[kind].append(m["p95"])
    finally:
        ux.browser.call("Emulation.setCPUThrottlingRate", rate=1)
    with_stack, without = statistics.median(p95["with"]), statistics.median(p95["without"])
    ux.check(path, f"median p95 frame time with the stack at most {MAX_PERF_RATIO}x without",
             with_stack <= MAX_PERF_RATIO * without,
             f"{with_stack:.1f}ms vs {without:.1f}ms = {with_stack / without:.2f}x;"
             f" with {[round(v, 1) for v in p95['with']]} without {[round(v, 1) for v in p95['without']]}")


# SYS-378: move to #story-N (or take the fresh load), wait until the page is still, then hit-test the story title.
# A title point is a miss when it is off screen or the topmost element there is not part of its own card.
ANCHOR_JS = "(async () => {" + STACK_HELPERS_JS + r"""
  const id = %s, from = %s;
  const still = async () => { for (let last = null, same = 0, n = 0; same < 5 && n < 300; n += 1) {
    await frame(); same = scrollY === last ? same + 1 : 0; last = scrollY; } };
  await still();
  if (from !== 'load') { go(from === 'top' ? 0 : maxScroll()); await still(); location.hash = '#' + id; await still(); }
  if (from === 'repeat') {                  // SYS-402: the same link again from the page end fires no hashchange
    go(maxScroll()); await still();
    const link = document.body.appendChild(document.createElement('a'));
    link.href = '#' + id; link.click(); link.remove(); await still();
  }
  const card = document.getElementById(id), title = card.querySelector('.edisi-story-title');
  const range = document.createRange();
  range.selectNodeContents(title);
  const lines = Array.from(range.getClientRects()).filter((r) => r.width > 1 && r.height > 1);
  const missed = lines.filter((r) => r.top < 0 || r.bottom > innerHeight
    || [r.left + 1, r.left + r.width / 2, r.right - 1].some((x) => [r.top + 2, r.top + r.height / 2, r.bottom - 2]
      .some((y) => { const hit = document.elementFromPoint(x, y); return !hit || !card.contains(hit); })));
  return {lines: lines.length, missed: missed.length, top: Math.round(box(title).top)};
})()"""


def run_stack_anchor(ux: Ux) -> None:
    path = _latest_stacked(ux)
    for size in (PHONES[0], DESKTOP):
        ux.open(path, "id", size)
        ids = ux.js("(() => Array.from(document.querySelectorAll('#berita-utama > .edisi-story-card'), (c) => c.id))()")
        ux.check(path, "2+ lead stories to move to", len(ids) >= 2, " ".join(ids))
        for story in ids:
            for start in ("load", "top", "end") + (("repeat",) if size == PHONES[0] else ()):
                where = ux.open(f"{path}#{story}" if start == "load" else path, "id", size)
                m = ux.wait(ANCHOR_JS % (repr(story), repr(start)))
                ux.check(f"{where} from {start}", f"#{story} title is not covered", m["lines"] > 0 and not m["missed"],
                         f"{m['missed']}/{m['lines']} lines missed, title top {m['top']}px")


# SYS-379: put an arc summary `past` px beyond mid-screen (by its place in the list), and report where a tap would land.
DRAWERS = "Array.from(document.querySelectorAll('#berita-utama .edisi-arc-summary'))"
AIM_JS = "(async () => {" + STACK_HELPERS_JS + r"""
  const i = %d, past = %d, opened = %d;
  const summaries = """ + DRAWERS + r""";
  summaries.forEach((s, n) => { s.parentElement.open = !!opened && n === i; });
  const settle = () => new Promise((done) => setTimeout(done, 150));      // the ResizeObserver re-measures
  go(0); await settle(); await frame();
  const el = summaries[i];
  go(Math.min(box(el).top + scrollY - innerHeight / 2 + past, maxScroll())); await frame(); await frame();
  const r = box(el), x = r.left + r.width / 2, y = r.top + r.height / 2, hit = document.elementFromPoint(x, y);
  return {name: el.closest('.edisi-story-card').id, x: x, y: y, top: r.top, reachable: !!hit && el.contains(hit)};
})()"""

MOVED_JS = "(async () => {" + STACK_HELPERS_JS + r"""
  const el = """ + DRAWERS + r"""[%d];
  await new Promise((done) => setTimeout(done, 300)); await frame(); await frame();
  return {top: box(el).top, open: el.parentElement.open, end: scrollY >= maxScroll() - 1};
})()"""

DRAWER_EDITIONS = 3
DRAWER_PAST_PX = (0, 60, 200)
DRAWER_TAPS = tuple((size, DRAWER_PAST_PX) for size in STACK_SIZES) + (((768, 1024), (400,)),)   # SYS-400
# SYS-400 was seen on this edition; newer editions push it out of the latest 3, where nothing at +400 is tappable.
SYS400_CASE = ("/edisi/2026-12-26", (768, 1024), (400,))
MAX_SUMMARY_MOVE_PX = 8


def _tap_drawer(ux: Ux, i: int, aim: dict) -> dict:
    for kind in ("mousePressed", "mouseReleased"):
        ux.browser.call("Input.dispatchMouseEvent", type=kind, x=aim["x"], y=aim["y"], button="left", clickCount=1)
    return ux.wait(MOVED_JS % i)


def _close_drawers(ux: Ux, where: str, count: int) -> int:
    """SYS-401: tap each open drawer closed. A move down with the page at its end is the end clamping it: not counted."""
    taps, clamped, moved = 0, 0, []
    for i in range(count):
        for past in DRAWER_PAST_PX:
            aim = ux.wait(AIM_JS % (i, past, 1))
            if not aim["reachable"]:
                continue
            after = _tap_drawer(ux, i, aim)
            delta = after["top"] - aim["top"]
            if after["end"] and delta > MAX_SUMMARY_MOVE_PX and not after["open"]:
                clamped += 1
                continue
            taps += 1
            if after["open"] or abs(delta) > MAX_SUMMARY_MOVE_PX:
                moved.append(f"{aim['name']} +{past}: {aim['top']:.0f}->{after['top']:.0f}px"
                             + (" (did not close)" if after["open"] else ""))
    ux.check(where, f"an arc summary tapped closed moves at most {MAX_SUMMARY_MOVE_PX}px", not moved,
             f"{len(moved)} of {taps} closes on {count} drawers moved {moved}; {clamped} clamped by the page end")
    return taps


def run_stack_drawer(ux: Ux) -> None:
    paths = [p for p, leads in _editions(ux) if leads >= 2][:DRAWER_EDITIONS]
    ux.check("/edisi", f"{DRAWER_EDITIONS} latest editions with 2+ lead stories", len(paths) == DRAWER_EDITIONS,
             " ".join(paths))
    total = closed = 0
    for path, size, pasts in [(p, s, q) for p in paths for s, q in DRAWER_TAPS] + [SYS400_CASE]:
        where = ux.open(path, "id", size)
        count = ux.js(f"(() => ({{n: {DRAWERS}.length}}))()")["n"]
        taps, moved = 0, []
        for i in range(count):
            for past in pasts:
                aim = ux.wait(AIM_JS % (i, past, 0))
                if not aim["reachable"]:
                    continue
                after = _tap_drawer(ux, i, aim)
                taps += 1
                delta = after["top"] - aim["top"]
                if not after["open"] or abs(delta) > MAX_SUMMARY_MOVE_PX:
                    moved.append(f"{aim['name']} +{past}: {aim['top']:.0f}->{after['top']:.0f}px"
                                 + ("" if after["open"] else " (did not open)"))
        total += taps
        ux.check(where, f"a tapped arc summary moves at most {MAX_SUMMARY_MOVE_PX}px", not moved,
                 f"{len(moved)} of {taps} taps on {count} drawers moved {moved}")
        if size in STACK_SIZES:
            closed += _close_drawers(ux, where, count)
    ux.check("/edisi", "arc summaries were reachable and tapped", total > 0 and closed > 0,
             f"{total} opening taps, {closed} closing taps")


# ── SYS-377: Story Fingerprint and story-flow pages ──────────────────────────

SPEKTRUM_EVENTS = (61332, 5278)
HEIGHT_EVENT = 61332                 # AC2 bounds the height of this page
MAX_SPEKTRUM_HEIGHT = 3000
PUBLICATION_LIMIT = 48
ALUR_ENTITY = 301
ALUR_WIDTHS = ((600, 900), (768, 1024), (1440, 900))
MIN_TEXT_PX = 11

SPEKTRUM_JS = "(() => {" + HELPERS_JS + r"""
  const main = document.querySelector('main.page'), de = document.documentElement;
  const rows = Array.from(document.querySelectorAll('#sidik-publications > li'));
  const more = document.querySelector('#sidik-more');
  return {
    links: Array.from(main.querySelectorAll('a[href]')).filter(shown).map((a) => a.getAttribute('href')),
    listed: Array.from(main.querySelectorAll('li')).filter(shown).length,
    rows: rows.map((li) => ({href: (li.querySelector('a') || {getAttribute: () => ''}).getAttribute('href'),
      meta: li.querySelector('.svg-tree-meta').textContent.replace(/\s+/g, ' ').trim()})),
    more: more && shown(more) ? more.textContent.trim() : '',
    height: de.scrollHeight, overflow_px: de.scrollWidth - de.clientWidth,
    hints: ['.hint-keys', '.hint-touch'].map((c) => shown(document.querySelector(c))),
  };
})()"""

ALUR_JS = "(() => {" + HELPERS_JS + r"""
  const de = document.documentElement, frame = document.querySelector('.svg-canvas-desktop');
  const svg = frame.querySelector('svg'), list = document.querySelector('.svg-mobile-fallback');
  const out = {canvas: shown(frame), list: shown(list), overflow_px: de.scrollWidth - de.clientWidth,
               hints: ['.hint-keys', '.hint-touch'].map((c) => shown(document.querySelector(c)))};
  if (!out.canvas) { return out; }
  const scale = svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
  const texts = Array.from(svg.querySelectorAll('text'));
  out.texts = texts.length;
  out.min_px = Math.min(...texts.map((t) => parseFloat(getComputedStyle(t).fontSize) * scale));
  out.frame = [frame.clientWidth, frame.scrollWidth, getComputedStyle(frame).overflowX];
  frame.scrollLeft = 1e6;
  out.scrolled = frame.scrollLeft;
  frame.scrollLeft = 0;
  return out;
})()"""


def _publications(event_id: int) -> list:
    """(link, minutes after the first published article or None) of every article, earliest first.

    Plain psycopg2, as verify_web does: importing newscrawler would need a .env, which this script never loads."""
    import psycopg2
    conn = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST", "localhost"), port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
                            user=os.getenv("POSTGRES_DB_USER", "postgres"), password=os.getenv("POSTGRES_DB_PASS", "postgres"),
                            dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"), connect_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT s.link, s.published_at FROM event_members m JOIN sitemaps s ON s.sitemap_id = m.sitemap_id "
                        "WHERE m.event_id = %s ORDER BY s.published_at ASC NULLS LAST, m.sitemap_id ASC", (event_id,))
            rows = cur.fetchall()
    finally:
        conn.close()
    first = min((at for _link, at in rows if at), default=None)
    return [(link, (at - first).total_seconds() / 60 if at else None) for link, at in rows]


def _delay_shown(meta: str, minutes, lang: str) -> bool:
    pioneer, after = (("First mover (0 min)", "+{} min") if lang == "en" else ("Pelopor (0 mnt)", "+{} mnt"))
    if minutes is None:
        return not re.search(r"WIB|Pelopor|First mover|\+\d+ (min|mnt)", meta)
    shown = round(minutes, 1)
    return (pioneer if shown < 1.0 else after.format(int(round(shown)))) + " \u00b7" in meta


def _touch(ux: Ux, on: bool) -> None:
    ux.browser.call("Emulation.setTouchEmulationEnabled", enabled=on)


def run_spektrum(ux: Ux) -> None:
    for event_id in SPEKTRUM_EVENTS:
        members = _publications(event_id)
        expected = members[:PUBLICATION_LIMIT]
        for lang in LANGS:
            _touch(ux, True)
            where = ux.open(f"/peristiwa/{event_id}/spektrum", lang, PHONES[0])
            m = ux.js(SPEKTRUM_JS)
            wanted = sorted(link for link, _d in expected)
            ux.check(where, "every listed article visible exactly once with its outbound link",
                     bool(expected) and sorted(m["links"]) == wanted and m["listed"] == len(expected)
                     and [r["href"] for r in m["rows"]] == [link for link, _d in expected],
                     f"{len(members)} articles, {len(expected)} expected, {len(m['links'])} links, {m['listed']} rows")
            late = [r["meta"] for r, (_l, d) in zip(m["rows"], expected) if not _delay_shown(r["meta"], d, lang)]
            ux.check(where, "each dated article shows its delay", not late, f"{len(late)} wrong {late[:3]}")
            hidden = len(members) - len(expected)
            ux.check(where, "the +N line matches the articles not listed",
                     (f"+{hidden} " in m["more"]) if hidden else not m["more"], f"{hidden} hidden, line {m['more']!r}")
            if event_id == HEIGHT_EVENT:
                ux.check(where, f"page at most {MAX_SPEKTRUM_HEIGHT}px tall", m["height"] <= MAX_SPEKTRUM_HEIGHT,
                         f"{m['height']}px")
            ux.check(where, "0px horizontal overflow", m["overflow_px"] == 0, f"{m['overflow_px']}px")
            ux.check(where, "touch shows the tap hint only", m["hints"] == [False, True], f"[keys, tap]={m['hints']}")
            ux.tap(".svg-outlet-btn")
            ux.browser._drain(1.0)
            opened = ux.js("(() => ({open: !document.querySelector('#context-inspector').hidden}))()")
            ux.check(where, "tapping an outlet name opens its details", opened["open"])
            _touch(ux, False)
            where = ux.open(f"/peristiwa/{event_id}/spektrum", lang, DESKTOP)
            m = ux.js(SPEKTRUM_JS)
            ux.check(where, "without touch the key hint stays", m["hints"] == [True, False], f"[keys, tap]={m['hints']}")


def run_alur(ux: Ux) -> None:
    path = f"/entitas/{ALUR_ENTITY}/alur"
    for lang in LANGS:
        for size in ALUR_WIDTHS:
            _touch(ux, False)
            where = ux.open(path, lang, size)
            m = ux.js(ALUR_JS)
            ux.check(where, "the diagram is shown", m["canvas"] and not m["list"] and m.get("texts", 0) > 0,
                     f"{m.get('texts')} texts")
            if not m["canvas"]:
                continue
            ux.check(where, f"every diagram text at least {MIN_TEXT_PX}px", m["min_px"] >= MIN_TEXT_PX - 0.01,
                     f"smallest {m['min_px']:.2f}px")
            client, content, overflow = m["frame"]
            ux.check(where, "the diagram scrolls sideways inside its own frame",
                     content > client and overflow == "auto" and m["scrolled"] > 0,
                     f"frame {client}px, content {content}px, scrolled to {m['scrolled']}")
            ux.check(where, "0px page overflow", m["overflow_px"] == 0, f"{m['overflow_px']}px")
            ux.check(where, "without touch the key hint stays", m["hints"] == [True, False], f"[keys, tap]={m['hints']}")
        _touch(ux, True)
        where = ux.open(path, lang, PHONES[0])
        m = ux.js(ALUR_JS)
        ux.check(where, "the list shows instead of the diagram", m["list"] and not m["canvas"],
                 f"list={m['list']} diagram={m['canvas']}")
        ux.check(where, "0px page overflow", m["overflow_px"] == 0, f"{m['overflow_px']}px")
        ux.check(where, "touch shows the tap hint only", m["hints"] == [False, True], f"[keys, tap]={m['hints']}")
        _touch(ux, False)


# ── SYS-382: link or headline, similar headlines ─────────────────────────────

SIDIK_PICKS = 80                 # recent links and headlines tried until one has suggestions
SIDIK_WARM_RUNS = 20
MAX_SIDIK_PAGE_MS = 100
MAX_SIDIK_MATCH_MS = 5

SIDIK_JS = "(() => {" + HELPERS_JS + r"""
  const de = document.documentElement;
  const targets = Array.from(document.querySelectorAll('#sidik-similar-list a, #sidik-form input, #sidik-form button'))
    .filter(shown);
  return {
    rows: document.querySelectorAll('#sidik-similar-list > li').length,
    grouped: document.querySelectorAll('#sidik-similar-list a[href^="/peristiwa/"]').length,
    links: document.querySelectorAll('#sidik-similar-list a').length,
    controls: document.querySelectorAll('#sidik-form input, #sidik-form button').length,
    small: targets.filter((el) => box(el).width < 23.5 || box(el).height < 23.5)
      .map((el) => label(el) + ' ' + Math.round(box(el).width) + 'x' + Math.round(box(el).height)),
    overflow_px: Math.max(0, de.scrollWidth - de.clientWidth), scroll_px: de.scrollHeight - de.clientHeight,
  };
})()"""


def _recent_inputs() -> tuple:
    """(recent links without an event page, recent headlines of grouped articles), newest first. Read-only."""
    import psycopg2
    conn = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST", "localhost"), port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
                            user=os.getenv("POSTGRES_DB_USER", "postgres"), password=os.getenv("POSTGRES_DB_PASS", "postgres"),
                            dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"), connect_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT f.link FROM fast_lane_items f LEFT JOIN sitemaps s ON s.link = f.link "
                        "WHERE s.link IS NULL AND f.first_seen_at > now() - interval '24 hours' "
                        "ORDER BY f.first_seen_at DESC LIMIT %s", (SIDIK_PICKS,))
            links = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT s.headline FROM sitemaps s JOIN event_members m ON m.sitemap_id = s.sitemap_id "
                        "ORDER BY s.sitemap_id DESC LIMIT %s", (SIDIK_PICKS,))
            headlines = [r[0] for r in cur.fetchall() if r[0]]
    finally:
        conn.close()
    return links, headlines


def _pick(session, base: str, values: list):
    """(path, has a grouped suggestion) of the first value whose page lists headlines, preferring a grouped one."""
    fallback = None
    for value in values:
        path = "/sidik?" + urlencode({"url": value})
        page = session.get(base + path, timeout=60, allow_redirects=False)
        if page.status_code != 200 or 'id="sidik-similar-list"' not in page.text:
            continue
        if 'class="sidik-similar-event"' in page.text:
            return path, True
        fallback = fallback or (path, False)
    return fallback


def _p95(values: list) -> float:
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def _warm_times(session, base: str, path: str) -> tuple:
    """(page ms, matching ms from Server-Timing) of SIDIK_WARM_RUNS lookups after one warm-up."""
    session.get(base + path, timeout=60)
    page_ms, match_ms = [], []
    for _ in range(SIDIK_WARM_RUNS):
        started = time.perf_counter()
        r = session.get(base + path, timeout=60)
        page_ms.append((time.perf_counter() - started) * 1000)
        timing = re.search(r"sidik-match;dur=([\d.]+)", r.headers.get("Server-Timing", ""))
        if r.status_code != 200 or not timing:
            raise RuntimeError(f"warm lookup {r.status_code}, Server-Timing {r.headers.get('Server-Timing')!r}")
        match_ms.append(float(timing.group(1)))
    return page_ms, match_ms


def run_sidik(ux: Ux) -> None:
    import requests
    session = requests.Session()
    links, headlines = _recent_inputs()
    picks = {"link": _pick(session, ux.base, links), "headline": _pick(session, ux.base, headlines)}
    for kind, pick in picks.items():
        ux.check("sidik", f"a current {kind} with suggestions", bool(pick), pick[0] if pick else "none found")
    ux.check("sidik", "at least one suggestion is grouped", any(p and p[1] for p in picks.values()))
    if not all(picks.values()):
        return
    for kind, (path, _grouped) in picks.items():
        page_ms, match_ms = _warm_times(session, ux.base, path)
        ux.check(f"sidik {kind}", f"page p95 under {MAX_SIDIK_PAGE_MS}ms over {SIDIK_WARM_RUNS} warm lookups",
                 _p95(page_ms) < MAX_SIDIK_PAGE_MS,
                 f"p95 {_p95(page_ms):.1f}ms median {statistics.median(page_ms):.1f}ms")
        ux.check(f"sidik {kind}", f"matching p95 under {MAX_SIDIK_MATCH_MS}ms", _p95(match_ms) < MAX_SIDIK_MATCH_MS,
                 f"p95 {_p95(match_ms):.2f}ms median {statistics.median(match_ms):.2f}ms")
    for lang in LANGS:
        for size in PHONES + (DESKTOP,):
            for kind, path in [(k, p[0]) for k, p in picks.items()] + [("bare", "/sidik")]:
                where = ux.open(path, lang, size)
                errors = ux.browser._console_errors()
                if kind == "bare":   # the contracted 400 of a bare /sidik (S6) is Chrome's own log line, not a page error
                    errors = [e for e in errors if not ("status of 400" in e and e.endswith(ux.base + "/sidik"))]
                m = ux.js(SIDIK_JS)
                ux.check(where, "0 console errors", not errors, "; ".join(errors[:3]))
                ux.check(where, "0px horizontal overflow", m["overflow_px"] == 0, f"{m['overflow_px']}px")
                ux.check(where, f"suggestion links and form controls at least {MIN_TARGET_PX}px",
                         m["controls"] == 2 and not m["small"] and (kind == "bare" or (m["rows"] > 0 and m["links"] > 0)),
                         f"{m['rows']} rows, {m['links']} links, {m['grouped']} grouped, small {m['small']}")
                if kind == "bare" and size == DESKTOP:
                    ux.check(where, "no vertical scroll", m["scroll_px"] <= 0, f"{m['scroll_px']}px beyond the window")


# ── SYS-383: layout, diagrams, controls and overlays ─────────────────────────

LAYOUT_SIZES = (DESKTOP, PHONES[0])
JUMP_ENTITIES = (20, 301)
FIRST_CARD_PAGES = ("/sidik", "/jaringan", "/grup", "/grup/492017", "/entitas/20", "/entitas/301/alur",
                    "/entitas/20/peta-grup", "/peristiwa/61332/spektrum")
TOP_GAP = (16, 24)
MIN_CARD_GAP_PX = 12
MIN_NON_TEXT = 3.0
MIN_MAP_PX = 338

LAYOUT_JS = HELPERS_JS + r"""
const bar = () => box(document.querySelector('.topbar')).bottom;
const ctx = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
const rgba = (css) => { ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = css; ctx.fillRect(0, 0, 1, 1);
  const d = ctx.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat([1]);
const backdrop = (el) => { const layers = [];
  for (let n = el; n; n = n.parentElement) { const c = rgba(getComputedStyle(n).backgroundColor); if (c[3] > 0) { layers.push(c); } if (c[3] === 1) { break; } }
  return layers.reverse().reduce((under, c) => over(c, under), [255, 255, 255, 1]); };
const lum = (c) => [0, 1, 2].map((i) => { const v = c[i] / 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); })
  .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
"""


def _layout_js(body: str) -> str:
    return "(() => {" + LAYOUT_JS + body + "})()"


JUMPS_JS = "(async () => {" + LAYOUT_JS + r"""
  document.documentElement.style.scrollBehavior = 'auto';
  const frame = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const pills = Array.from(document.querySelectorAll('.jump-pill[href^="#"]')).filter(shown);
  const jumps = [], tops = [];
  for (const pill of pills) {
    const href = pill.getAttribute('href'), section = document.querySelector(href);
    const heading = section && section.querySelector('h1, h2, h3');
    if (!heading) { jumps.push({href: href, top: null}); continue; }
    window.scrollTo(0, 0); history.replaceState(null, '', location.pathname); await frame();
    pill.click(); await frame();
    jumps.push({href: href, top: box(heading).top, bar: bar()});
    window.scrollTo(0, 0); await frame();
    tops.push({href: href, top: box(section).top + scrollY});
  }
  window.scrollTo(0, 0);
  return {jumps: jumps, tops: tops};
})()"""

FIRST_CARD_JS = _layout_js(r"""
  const first = Array.from(document.querySelector('main').children).find(shown);
  return {gap: first ? box(first).top - bar() : null, first: first ? label(first) : null};
""")

CARD_GAP_JS = _layout_js(r"""
  const cards = Array.from(document.querySelectorAll('main > .svg-surface')).filter(shown);
  return {cards: cards.length, gaps: cards.slice(1).map((c, i) => box(c).top - box(cards[i]).bottom)};
""")

NUMBERS_JS = _layout_js(r"""
  const columns = {}, wrong = [];
  Array.from(document.querySelectorAll('table')).forEach((table, t) => {
    table.querySelectorAll('td.radar-num').forEach((td) => {
      if (!shown(td)) { return; }
      const range = document.createRange(); range.selectNodeContents(td);
      const rects = Array.from(range.getClientRects()).filter((r) => r.width > 1);
      if (getComputedStyle(td).textAlign !== 'right') { wrong.push(td.textContent.trim()); }
      if (rects.length) { (columns[t + ':' + td.cellIndex] ||= []).push(Math.max(...rects.map((r) => r.right))); }
    });
  });
  const spread = Object.values(columns).map((xs) => Math.max(...xs) - Math.min(...xs));
  return {cells: Object.values(columns).reduce((n, xs) => n + xs.length, 0), wrong: wrong, spread: Math.max(0, ...spread)};
""")

GROUP_TITLES_JS = _layout_js(r"""
  return {titles: Array.from(document.querySelectorAll('.radar-group-title')).map((el) => {
    const cs = getComputedStyle(el); return [cs.fontSize, cs.marginTop]; })};
""")

DIAGRAM_JS = _layout_js(r"""
  const svg = document.querySelector('.svg-canvas-desktop svg');
  if (!svg || !shown(svg)) { return {shown: false}; }
  const inside = (t, r) => t.left >= r.left - 0.5 && t.right <= r.right + 0.5 && t.top >= r.top - 0.5 && t.bottom <= r.bottom + 0.5;
  const hit = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0.5
    && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0.5;
  const out = [];
  let titles = 0;
  svg.querySelectorAll('g.svg-node').forEach((g) => {
    const rect = g.querySelector('rect.svg-node-box'), title = g.querySelector('.svg-node-title');
    if (!rect || !title) { return; }
    titles += 1;
    if (!inside(box(title), box(rect))) { out.push(title.textContent.trim()); }
  });
  const rects = Array.from(svg.querySelectorAll('rect.svg-node-box')).map(box);
  const labels = Array.from(svg.querySelectorAll(':scope > text'));
  return {shown: true, titles: titles, out: out, labels: labels.length,
          touching: labels.filter((t) => rects.some((r) => hit(box(t), r))).map((t) => t.textContent.trim())};
""")

FIELD_JS = _layout_js(r"""
  const input = document.querySelector('.sidik-row input');
  const line = rgba(getComputedStyle(input).borderTopColor);
  return {ratio: Math.min(ratio(line, backdrop(input)), ratio(line, backdrop(input.parentElement)))};
""")

RING_JS = _layout_js(r"""
  const input = document.querySelector('#omni-input');
  input.focus();
  const cs = getComputedStyle(input);
  return {focused: document.activeElement === input, style: cs.outlineStyle, width: parseFloat(cs.outlineWidth),
          ratio: ratio(rgba(cs.outlineColor), backdrop(input))};
""")

PRESSED_JS = _layout_js(r"""
  return Object.fromEntries(['jaringan-view', 'jaringan-freeze'].map((id) => {
    const el = document.getElementById(id), was = el.getAttribute('aria-pressed');
    el.style.transition = 'none';
    const look = (on) => { el.setAttribute('aria-pressed', on); const cs = getComputedStyle(el);
      return cs.backgroundColor + ' / ' + cs.borderTopColor; };
    const out = {off: look('false'), on: look('true')};
    el.setAttribute('aria-pressed', was);
    return [id, out];
  }));
""")

# The page behind an overlay: each surface colour with the overlay's paint on top is no lighter than without it.
OVERLAY_JS = r"""
  const el = document.querySelector(%r);
  if (!el || !shown(el)) { return {shown: false}; }
  const paint = rgba(getComputedStyle(el).backgroundColor), root = getComputedStyle(document.documentElement);
  const behind = ['--bg', '--surface', '--surface-2', '--ink', '--ink-2', '--accent'];
  return {shown: true, alpha: paint[3], lighter: behind.filter((name) => {
    const c = rgba(root.getPropertyValue(name).trim()); return lum(over(paint, c)) > lum(c) + 1e-6; })};
"""

MAP_JS = _layout_js(r"""
  const nav = document.querySelector('.mobile-nav');
  const map = Array.from(document.querySelectorAll('#jaringan3d-stage, #jaringan-wrap')).find(shown);
  if (!map) { return {map: null, visible: 0}; }
  window.scrollTo(0, 0);
  const r = box(map), floor = nav && shown(nav) ? box(nav).top : innerHeight;
  return {map: label(map), visible: Math.min(r.bottom, floor) - Math.max(r.top, bar())};
""")

# The controls of the map's form and toolbar; a closed <details> keeps its own content, its summary counts.
CONTROLS_JS = _layout_js(r"""
  const all = Array.from(document.querySelectorAll('#jaringan-controls :is(button, input, select, summary),'
    + ' #jaringan3d-bar :is(button, input, select, summary)')).filter((el) => {
    const closed = el.closest('details:not([open])');
    return !el.closest('[hidden]') && !(closed && !(el.tagName === 'SUMMARY' && el.parentElement === closed));
  });
  const key = (el, i) => i + ' ' + label(el);
  const onPage = (el) => { if (!el.checkVisibility()) { return false; } const r = box(el); return r.width > 0 && r.height > 0; };
  return {total: all.length, hidden: all.map((el, i) => [el, i]).filter(([el]) => !onPage(el)).map(([el, i]) => key(el, i))};
""")


def _until(ux: Ux, expression: str, seconds: float = 60.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if ux.browser._eval(expression):
            return True
        ux.browser._drain(0.3)
    return False


def _jumps(ux: Ux) -> None:
    for entity in JUMP_ENTITIES:
        for lang in LANGS:
            for size in LAYOUT_SIZES:
                where = ux.open(f"/entitas/{entity}", lang, size)
                m = ux.wait(JUMPS_JS)
                under = [f"{j['href']} {j['top'] if j['top'] is None else round(j['top'])}" for j in m["jumps"]
                         if j["top"] is None or j["top"] < j["bar"] - 0.5 or j["top"] > size[1]]
                ux.check(where, "every jump pill shows its heading below the top bar", len(m["jumps"]) >= 4 and not under,
                         f"{len(m['jumps'])} pills, hidden {under}")
                if size[0] < 960:
                    order = [t["href"] for t in sorted(m["tops"], key=lambda t: t["top"])]
                    wanted = [t["href"] for t in m["tops"]]
                    ux.check(where, "sections follow the pill order", order == wanted, f"pills {wanted}, sections {order}")


def _spacing_and_tables(ux: Ux) -> None:
    for lang in LANGS:
        for size in LAYOUT_SIZES:
            for path in FIRST_CARD_PAGES:
                where = ux.open(path, lang, size)
                m = ux.js(FIRST_CARD_JS)
                ux.check(where, f"first card starts {TOP_GAP[0]} to {TOP_GAP[1]}px below the top bar",
                         m["gap"] is not None and TOP_GAP[0] - 0.5 <= m["gap"] <= TOP_GAP[1] + 0.5,
                         f"{m['gap']}px at {m['first']}")
                if path.endswith("/spektrum"):
                    m = ux.js(CARD_GAP_JS)
                    ux.check(where, f"the two cards are {MIN_CARD_GAP_PX}px+ apart",
                             m["cards"] == 2 and min(m["gaps"]) >= MIN_CARD_GAP_PX - 0.5, str(m))
                elif path == "/grup/492017":
                    m = ux.js(NUMBERS_JS)
                    ux.check(where, "numbers right-aligned, one right edge per column",
                             m["cells"] > 0 and not m["wrong"] and m["spread"] <= 1,
                             f"{m['cells']} cells, {len(m['wrong'])} not right, spread {m['spread']:.2f}px")
                elif path == "/grup":
                    titles = ux.js(GROUP_TITLES_JS)["titles"]
                    ux.check(where, "group titles are 18px with no top margin",
                             bool(titles) and all(t == ["18px", "0px"] for t in titles),
                             f"{len(titles)} titles {sorted(set(map(tuple, titles)))}")


def _diagrams(ux: Ux) -> None:
    for path in ("/entitas/301/alur", "/entitas/20/alur", "/entitas/20/peta-grup"):
        for lang in LANGS:
            where = ux.open(path, lang, DESKTOP)
            m = ux.js(DIAGRAM_JS)
            ux.check(where, "every node title lies inside its box", m["shown"] and m["titles"] > 0 and not m["out"],
                     f"{m.get('titles')} titles, outside {m.get('out', [])[:4]}")
            if path.endswith("peta-grup"):
                ux.check(where, "no ownership label touches a box", m["shown"] and m["labels"] > 0 and not m["touching"],
                         f"{m.get('labels')} labels, touching {m.get('touching', [])[:6]}")


def _controls(ux: Ux) -> None:
    for lang in LANGS:
        for theme in ("light", "dark"):
            where = ux.open("/sidik", lang, DESKTOP, theme=theme) + f" {theme}"
            m = ux.js(FIELD_JS)
            ux.check(where, f"link field border at least {MIN_NON_TEXT}:1", m["ratio"] >= MIN_NON_TEXT, f"{m['ratio']:.2f}:1")
            ux.tap("[data-omni-open]")
            m = ux.js(RING_JS)
            ux.check(where, f"focused search field shows a 2px+ ring at {MIN_NON_TEXT}:1",
                     m["focused"] and m["style"] != "none" and m["width"] >= 2 and m["ratio"] >= MIN_NON_TEXT,
                     f"{m['style']} {m['width']}px {m['ratio']:.2f}:1 focused={m['focused']}")
            if theme == "dark":
                m = ux.js(_layout_js(OVERLAY_JS % ".omni-backdrop"))
                ux.check(where, "the search overlay makes the page no lighter",
                         m["shown"] and m["alpha"] > 0 and not m["lighter"], str(m))
        where = ux.open("/jaringan", lang, DESKTOP)
        for name, look in ux.js(PRESSED_JS).items():
            ux.check(where, f"#{name} looks different when pressed", look["off"] != look["on"], str(look))
        where = ux.open("/peristiwa/61332/spektrum", lang, PHONES[0], theme="dark") + " dark"
        ux.tap(".svg-outlet-btn")
        _until(ux, "!document.querySelector('#context-inspector').hidden", 20)
        ux.browser._drain(0.5)
        m = ux.js(_layout_js(OVERLAY_JS % ".inspector-backdrop"))
        ux.check(where, "the details overlay makes the page no lighter",
                 m["shown"] and m["alpha"] > 0 and not m["lighter"], str(m))


def _jaringan(ux: Ux) -> None:
    for lang in LANGS:
        for view, path in (("3d", "/jaringan"), ("2d", "/jaringan?m=2d")):
            where = ux.open(path, lang, PHONES[0])
            _until(ux, "!window.JaringanPage || window.JaringanPage.state().ready", 90)
            ux.browser._drain(1.0)
            m = ux.js(MAP_JS)
            ux.check(where, f"the map shows {MIN_MAP_PX}px+ between the bars",
                     m["visible"] >= MIN_MAP_PX - 0.5 and (view == "3d" or m["map"] == "#jaringan-wrap"),
                     f"{m['visible']:.0f}px of {m['map']}")
            before = ux.js(CONTROLS_JS)
            ux.tap(".jaringan-toggle")
            after = ux.js(CONTROLS_JS)
            ux.check(where, "one tap reaches every folded control", bool(before["hidden"]) and not after["hidden"],
                     f"{len(before['hidden'])} of {before['total']} folded, still hidden {after['hidden']}")


def run_layout(ux: Ux) -> None:
    _jumps(ux)
    _spacing_and_tables(ux)
    _diagrams(ux)
    _controls(ux)
    _jaringan(ux)


# ── SYS-384: one spacing scale, two border levels, square tags against pill chips ──

SURFACE_PAGES = ("/", "/sidik", "/entitas", "/entitas/20", "/entitas/301", "/entitas/301/alur", "/entitas/20/peta-grup",
                 "/peristiwa/61332/spektrum", "/jaringan", "/edisi", "/grup", "/grup/492017")
TARGET_PAGES = ("/entitas", "/grup")
MAX_BOX_DEPTH = 2
MAX_EDGE_SPREAD_PX = 1
MAX_INNER_DIFF_PX = 2

STATIC_LABEL_SELECTORS = ("span.edisi-entity-chip", "span.edisi-source-chip", "span.inspector-comention-chip", ".topic",
                          ".badge-pill", ".rail-count", ".timeline-month", ".timeline-counts-pill",
                          ".edisi-story-kicker", ".edisi-quick-tag", ".edisi-badge-coral", ".edisi-badge-mint",
                          ".edisi-consensus-pill")
CHIP_SELECTORS = ("a.edisi-entity-chip, a.edisi-source-chip, a.inspector-comention-chip, .entity-chip, a.jump-pill,"
                  " .filter-chip, .chip-radio span, .examples button, .edisi-jump-link, .edisi-topic-chip, .entity-tab,"
                  " .radar-member-chip, .ksei-group-chip, .edisi-month-pill, .lang-toggle, .jaringan-pill,"
                  " .active-filters button, .mobile-pinned-chip")
FIELD_SELECTORS = (".command-shell, .followup, input[type=text], input[type=url], input[type=search],"
                   " input[type=date], input:not([type]), select, textarea")
STRIP_SELECTORS = (".mobile-pinned-strip, .edisi-month-jump, .examples, .edisi-jump-bar, .edisi-topic-chips,"
                   " .entity-tabs, .entity-jump-nav, .chips, .home-market-strip")

BOXES_JS = _layout_js(r"""
  const boxed = (el) => { const cs = getComputedStyle(el);
    return ['Top', 'Right', 'Bottom', 'Left'].every((s) => parseFloat(cs['border' + s + 'Width']) > 0
      && cs['border' + s + 'Style'] !== 'none' && rgba(cs['border' + s + 'Color'])[3] > 0); };
  let depth = 0, deepest = '';
  const dashed = [];
  Array.from(document.body.querySelectorAll('*')).filter((el) => !el.closest('svg') && shown(el) && boxed(el)).forEach((el) => {
    const chain = [el];
    for (let n = el.parentElement; n; n = n.parentElement) { if (boxed(n)) { chain.push(n); } }
    if (chain.length > depth) { depth = chain.length; deepest = chain.reverse().map(label).join(' > '); }
  });
  Array.from(document.querySelectorAll('.empty')).filter(shown).forEach((el) => {
    let inside = false;
    for (let n = el.parentElement; n; n = n.parentElement) { inside = inside || boxed(n); }
    if (inside && getComputedStyle(el).borderTopStyle === 'dashed' && parseFloat(getComputedStyle(el).borderTopWidth) > 0) {
      dashed.push(el.textContent.trim().slice(0, 40)); }
  });
  return {depth: depth, deepest: deepest, dashed: dashed};
""")

EDITION_JS = _layout_js(r"""
  const cards = Array.from(document.querySelectorAll('.edisi-masthead, .edisi-notice, .edisi-market-strip, .edisi-sixty,'
    + ' .edisi-story-card, .edisi-sponsor, .edisi-quick-hits, .edisi-stat, .edisi-poll, .edisi-watch-next,'
    + ' .edisi-fallback-body')).filter(shown);
  const textLeft = (card) => { let left = Infinity;
    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (!node.textContent.trim() || !shown(node.parentElement)) { continue; }
      const range = document.createRange(); range.selectNodeContents(node);
      Array.from(range.getClientRects()).filter((r) => r.width > 1).forEach((r) => { left = Math.min(left, r.left); });
    }
    return left; };
  const lefts = cards.map((c) => [label(c), textLeft(c)]).filter(([, x]) => x !== Infinity);
  const stories = document.querySelector('#berita-utama');
  let heading = null;
  if (stories) {
    const h = stories.querySelector('.edisi-section-kicker'), first = stories.querySelector('.edisi-story-card');
    let above = stories.previousElementSibling;
    while (above && !shown(above)) { above = above.previousElementSibling; }
    heading = {below: box(first).top - box(h).bottom, above: above ? box(h).top - box(above).bottom : null};
  }
  return {lefts: lefts, heading: heading};
""")

HOME_CARD_JS = _layout_js(r"""
  const card = document.querySelector('#home-edition-card');
  if (!card || !shown(card)) { return {shown: false}; }
  const r = box(card), cs = getComputedStyle(card), kids = Array.from(card.children).filter(shown).map(box);
  return {shown: true, top: Math.min(...kids.map((k) => k.top)) - r.top - parseFloat(cs.borderTopWidth),
          bottom: r.bottom - parseFloat(cs.borderBottomWidth) - Math.max(...kids.map((k) => k.bottom))};
""")

# A static label and a linked chip of the same name, both built by the page's own stylesheet.
PAIRS_JS = _layout_js(r"""
  return ['edisi-entity-chip', 'edisi-source-chip', 'inspector-comention-chip'].map((cls) => {
    const made = ['span', 'a'].map((tag) => { const el = document.createElement(tag); el.className = cls; el.textContent = 'x';
      if (tag === 'a') { el.href = '#'; } document.body.appendChild(el); return el; });
    const [s, a] = made.map((el) => { const cs = getComputedStyle(el); return [cs.borderTopLeftRadius, cs.borderTopWidth]; });
    made.forEach((el) => el.remove());
    return {cls: cls, fixed: s, linked: a};
  });
""")

BORDERS_JS = "(() => {" + LAYOUT_JS + r"""
  const out = [];
  let count = 0;
  Array.from(document.querySelectorAll(%r)).filter(shown).forEach((el) => {
    const cs = getComputedStyle(el);
    if (parseFloat(cs.borderTopWidth) === 0 || cs.borderTopStyle === 'none') {
      if (el.matches('input, select, textarea')) { return; }     // a field inside a shell: the shell carries the border
      out.push(label(el) + ' no border'); return; }
    count += 1;
    const under = backdrop(el.parentElement), r = ratio(over(rgba(cs.borderTopColor), under), under);
    if (r < 3) { out.push(label(el) + ' ' + r.toFixed(2)); }
  });
  return {count: count, low: out};
})()"""

# Every focusable element in a scrolling strip: the whole ring stays inside the strip's own box.
RINGS_JS = "(() => {" + LAYOUT_JS + r"""
  const clipped = [];
  let count = 0;
  Array.from(document.querySelectorAll(%r)).filter(shown).forEach((strip) => {
    if (getComputedStyle(strip).overflowX !== 'auto') { return; }
    Array.from(strip.querySelectorAll('a[href], button, input')).filter((el) => !el.closest('[hidden]')).forEach((el) => {
      el.focus({focusVisible: true});
      el.scrollIntoView({block: 'nearest', inline: 'nearest', behavior: 'instant'});
      const ringed = el.matches('.chip-radio input') ? el.nextElementSibling : el;
      const cs = getComputedStyle(ringed);
      if (cs.outlineStyle === 'none') { clipped.push(label(ringed) + ' no ring'); return; }
      count += 1;
      const reach = parseFloat(cs.outlineOffset) + parseFloat(cs.outlineWidth), r = box(ringed), s = box(strip);
      if (r.left - reach < s.left - 0.5 || r.right + reach > s.right + 0.5 || r.top - reach < s.top - 0.5
          || r.bottom + reach > s.bottom + 0.5) { clipped.push(label(ringed) + ' ' + el.textContent.trim().slice(0, 20)); }
    });
    strip.scrollLeft = 0;
  });
  if (document.activeElement) { document.activeElement.blur(); }
  window.scrollTo(0, 0);
  return {count: count, clipped: clipped};
})()"""

# Links, buttons and chips outside a sentence: an inline link next to loose text is part of that sentence.
TARGETS_JS = "(() => {" + HELPERS_JS + r"""
  const inSentence = (el) => getComputedStyle(el).display === 'inline'
    && Array.from(el.parentElement.childNodes).some((n) => n.nodeType === 3 && /\p{L}/u.test(n.textContent));
  const all = Array.from(document.querySelectorAll('a[href], button, summary')).filter((el) => shown(el) && !inSentence(el));
  return {count: all.length, small: all.filter((el) => box(el).height < 43.5)
    .map((el) => label(el) + ' "' + el.textContent.trim().slice(0, 20) + '" ' + Math.round(box(el).height))};
})()"""

STYLE_OF_JS = """(() => { const el = document.querySelector('[data-hover-probe]'); const cs = getComputedStyle(el);
  return [cs.color, cs.backgroundColor, cs.borderTopColor, cs.transform, cs.boxShadow, cs.textDecorationLine].join('|'); })()"""


def _static_hover(ux: Ux) -> tuple:
    """Hover the first static label of each kind on the page; (hovered, those whose look changed)."""
    hovered, changed = 0, []
    ux.browser._eval("(() => { const s = document.createElement('style'); s.textContent = '*{transition:none!important}';"
                     " document.head.appendChild(s); return true; })()")
    for selector in STATIC_LABEL_SELECTORS:
        point = ux.browser._eval(
            "(() => {" + HELPERS_JS + f" document.querySelectorAll('[data-hover-probe]').forEach((e) => e.removeAttribute('data-hover-probe'));"
            f" const el = Array.from(document.querySelectorAll({selector!r})).find(shown); if (!el) {{ return false; }}"
            " el.setAttribute('data-hover-probe', ''); el.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});"
            " const r = box(el); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        if not point:
            continue
        ux.browser.call("Input.dispatchMouseEvent", type="mouseMoved", x=0, y=0)
        before = ux.js(STYLE_OF_JS)
        ux.browser.call("Input.dispatchMouseEvent", type="mouseMoved", x=point[0], y=point[1])
        ux.browser._drain(0.1)
        hovered += 1
        if ux.js(STYLE_OF_JS) != before:
            changed.append(selector)
    ux.browser.call("Input.dispatchMouseEvent", type="mouseMoved", x=0, y=0)
    return hovered, changed


def run_surfaces(ux: Ux) -> None:
    latest = [path for path, _leads in _editions(ux)[:2]]
    ux.browser.call("Emulation.setFocusEmulationEnabled", enabled=True)    # or :focus never matches headless
    hovered_total = 0
    for lang in LANGS:
        for size in LAYOUT_SIZES:
            for theme in ("light", "dark"):
                for path in SURFACE_PAGES + tuple(latest):
                    where = ux.open(path, lang, size, theme=theme) + f" {theme}"
                    if path == "/jaringan":
                        _until(ux, "!window.JaringanPage || window.JaringanPage.state().ready", 90)
                    m = ux.js(BOXES_JS)
                    ux.check(where, f"at most {MAX_BOX_DEPTH} nested bordered boxes", m["depth"] <= MAX_BOX_DEPTH,
                             f"{m['depth']}: {m['deepest']}")
                    ux.check(where, "no dashed empty box inside a card", not m["dashed"], str(m["dashed"]))
                    if path in latest:
                        m = ux.js(EDITION_JS)
                        xs = [x for _n, x in m["lefts"]]
                        ux.check(where, f"card text left edges within {MAX_EDGE_SPREAD_PX}px",
                                 len(xs) >= 2 and max(xs) - min(xs) <= MAX_EDGE_SPREAD_PX,
                                 str([(n, round(x, 1)) for n, x in m["lefts"]]))
                        h = m["heading"]
                        if h:
                            ux.check(where, "Top stories is closer to its first card than to the section above",
                                     h["above"] is not None and h["below"] < h["above"],
                                     f"{h['below']:.1f}px below, {h['above']}px above")
                    if path == "/":
                        m = ux.js(HOME_CARD_JS)
                        ux.check(where, f"home edition card inner space top and bottom within {MAX_INNER_DIFF_PX}px",
                                 m["shown"] and abs(m["top"] - m["bottom"]) <= MAX_INNER_DIFF_PX, str(m))
                        pairs = ux.js(PAIRS_JS)
                        same = [p["cls"] for p in pairs if p["fixed"][0] == p["linked"][0] or p["fixed"][1] == p["linked"][1]]
                        ux.check(where, "static and linked labels differ in radius and border", not same, str(pairs))
                    m = ux.js(BORDERS_JS % CHIP_SELECTORS)
                    ux.check(where, "chip borders at least 3:1", not m["low"], f"{m['count']} chips, low {m['low'][:5]}")
                    m = ux.js(BORDERS_JS % FIELD_SELECTORS)
                    ux.check(where, "text field borders at least 3:1", not m["low"], f"{m['count']} fields, low {m['low'][:5]}")
                    m = ux.js(RINGS_JS % STRIP_SELECTORS)
                    ux.check(where, "no clipped focus ring in a scrolling strip", not m["clipped"],
                             f"{m['count']} rings, clipped {m['clipped'][:5]}")
                    if path in TARGET_PAGES and size == PHONES[0]:
                        m = ux.js(TARGETS_JS)
                        ux.check(where, "links, buttons and chips are 44px+ high", m["count"] > 0 and not m["small"],
                                 f"{len(m['small'])} of {m['count']} small {m['small'][:8]}")
                    hovered, changed = _static_hover(ux)
                    hovered_total += hovered
                    ux.check(where, "hovering a static label changes nothing", not changed, f"{hovered} hovered, changed {changed}")
    ux.check("surfaces", "static labels were found to hover", hovered_total > 0, f"{hovered_total}")


# ── SYS-385: type scale, serif headlines, icons ──────────────────────────────

MIN_TEXT_PX = 12
MIN_FIELD_PX = 16
MIN_CLOSE_PX = 44
ICON_STROKE_PX = 1.5
HEADLINES = (".card-title", ".entity-articles li", ".timeline-label", ".timeline-single-source a", ".edisi-quick-text",
             "#sidik-publications .svg-tree-link", ".sidik-similar-link", ".inspector-angles a", ".inspector-list-item",
             ".inspector-moment-label", ".edisi-story-title")
TOOLS = ("button:not(.svg-tree-link)", "nav a", "table th", "table td", "input", "select", "textarea", ".filter-chip",
         ".chip-radio span")
CLOSERS = ("button[data-omni-close]", "[data-inspector-close]", "[data-pick-clear]", ".rail-unpin-btn",
           "[data-remove-filter]")

TYPE_JS = "(() => {" + HELPERS_JS + r"""
  const family = (el) => getComputedStyle(el).fontFamily.split(',')[0].replace(/["']/g, '').trim();
  const name = (el) => label(el) + ' "' + (el.textContent || el.value || '').trim().slice(0, 30) + '"';
  const small = [], arial = [];
  let texts = 0;
  for (const el of document.querySelectorAll('body *')) {
    if (el.closest('template, script, style, .icon-sprite')) { continue; }
    const svg = el instanceof SVGElement;
    const field = el.matches('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=range]), select, textarea');
    const text = field || Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!text || el.tagName === 'OPTION' || !shown(el)) { continue; }
    texts += 1;
    let px = parseFloat(getComputedStyle(el).fontSize);
    if (svg && el.getScreenCTM) { const m = el.getScreenCTM(); px *= Math.hypot(m.a, m.b); }
    if (px < MIN - 0.05) { small.push(name(el) + ' ' + px.toFixed(1) + 'px'); }
    if (/^arial$/i.test(family(el))) { arial.push(name(el)); }
  }
  const fields = Array.from(document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=range]), select, textarea'))
    .filter(shown).filter((el) => parseFloat(getComputedStyle(el).fontSize) < FIELD - 0.05)
    .map((el) => name(el) + ' ' + getComputedStyle(el).fontSize);
  const faces = (selectors, want) => {
    let count = 0; const wrong = [];
    for (const sel of selectors) {
      for (const el of document.querySelectorAll(sel)) {
        if (!shown(el)) { continue; }
        count += 1;
        if (family(el) !== want) { wrong.push(sel + ' ' + name(el) + ' ' + family(el)); }
      }
    }
    return {count: count, wrong: wrong};
  };
  const bigger = [];
  let h3 = null;
  for (const el of document.querySelectorAll('h3, h4')) {
    if (!shown(el)) { continue; }
    if (el.tagName === 'H3') { h3 = el; continue; }
    if (h3 && parseFloat(getComputedStyle(el).fontSize) > parseFloat(getComputedStyle(h3).fontSize) + 0.05) {
      bigger.push(name(el) + ' over ' + name(h3));
    }
  }
  let icons = 0; const strokes = [];
  for (const el of document.querySelectorAll('svg.icon')) {
    if (!shown(el)) { continue; }
    icons += 1;
    const width = el.clientWidth || parseFloat(getComputedStyle(el).width);
    const px = parseFloat(getComputedStyle(el).strokeWidth) * width / 24;
    const use = el.querySelector('use');
    if (Math.abs(px - STROKE) > 0.1 || !use || !use.getAttribute('href').startsWith('#') || !document.querySelector(use.getAttribute('href'))) {
      strokes.push(label(el.parentElement) + ' ' + px.toFixed(2) + 'px');
    }
  }
  let closers = 0; const tight = [];
  for (const sel of CLOSE) {
    for (const el of document.querySelectorAll(sel)) {
      if (!shown(el)) { continue; }
      closers += 1;
      const r = box(el);
      if (r.width < TARGET - 0.5 || r.height < TARGET - 0.5 || !el.getAttribute('aria-label')) {
        tight.push(sel + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
      }
    }
  }
  const foreign = performance.getEntriesByType('resource').map((e) => e.name).filter((u) => !u.startsWith(location.origin) && !u.startsWith('data:'));
  return {texts: texts, small: small, arial: arial, fields: fields, serif: faces(SERIF, 'Nusa Serif'), sans: faces(SANS, 'Nusa Sans'),
          bigger: bigger, icons: icons, strokes: strokes, closers: closers, tight: tight, foreign: foreign};
})()"""


def _type_checks(ux: Ux, where: str, size, totals: dict) -> None:
    import json
    probe = TYPE_JS
    for key, value in (("MIN", MIN_TEXT_PX), ("FIELD", MIN_FIELD_PX), ("TARGET", MIN_CLOSE_PX),
                       ("STROKE", ICON_STROKE_PX), ("SERIF", list(HEADLINES)), ("SANS", list(TOOLS)),
                       ("CLOSE", list(CLOSERS))):
        probe = re.sub(r"(?<![\w.])%s(?![\w:])" % key, lambda _m: json.dumps(value), probe)
    m = ux.js(probe)
    phone = size == PHONES[0]
    ux.check(where, f"no visible text under {MIN_TEXT_PX}px", m["texts"] > 0 and not m["small"],
             f"{m['texts']} texts, small {m['small'][:6]}")
    ux.check(where, "no text in Arial", not m["arial"], str(m["arial"][:6]))
    if phone:
        ux.check(where, f"fields at least {MIN_FIELD_PX}px", not m["fields"], str(m["fields"][:6]))
        ux.check(where, f"close targets at least {MIN_CLOSE_PX}px with a name", not m["tight"],
                 f"{m['closers']} closers, {m['tight'][:6]}")
    ux.check(where, "headlines in Nusa Serif", not m["serif"]["wrong"], f"{m['serif']['count']} headlines, {m['serif']['wrong'][:5]}")
    ux.check(where, "tools in Nusa Sans", not m["sans"]["wrong"], f"{m['sans']['count']} tools, {m['sans']['wrong'][:5]}")
    ux.check(where, "no h4 larger than the h3 above it", not m["bigger"], str(m["bigger"][:5]))
    ux.check(where, f"icon strokes {ICON_STROKE_PX}px", not m["strokes"], f"{m['icons']} icons, {m['strokes'][:5]}")
    ux.check(where, "nothing loads from another host", not m["foreign"], str(m["foreign"][:5]))
    totals["serif"] += m["serif"]["count"]
    totals["icons"] += m["icons"]
    totals["closers"] += m["closers"] if phone else 0


def _open_inspector(ux: Ux, path: str, lang: str, size, trigger: str) -> str:
    where = ux.open(path, lang, size) + f" {trigger}"
    ux.browser._eval(f"(() => {{ const el = Array.from(document.querySelectorAll({trigger!r}))"
                     ".find((e) => e.getBoundingClientRect().width > 1); if (el) { el.dispatchEvent("
                     "new MouseEvent('click', {bubbles: true, cancelable: true})); } })()")
    opened = _until(ux, "!!document.querySelector('#context-inspector:not([hidden]) .inspector-header')", 30)
    ux.check(where, "the inspector opens", opened)
    return where


def run_typography(ux: Ux) -> None:
    latest = [path for path, _leads in _editions(ux)[:2]]
    headline = _recent_inputs()[1][0]
    similar = "/sidik?" + urlencode({"url": headline})
    totals = {"serif": 0, "icons": 0, "closers": 0}
    for lang in LANGS:
        for size in (PHONES[0], DESKTOP):
            for path in SURFACE_PAGES + tuple(latest) + (similar,):
                where = ux.open(path, lang, size)
                if path == "/jaringan":
                    _until(ux, "!window.JaringanPage || window.JaringanPage.state().ready", 90)
                _type_checks(ux, where, size, totals)
            # the search dialog, with one pinned entity so its remove button is measured
            ux.open("/", lang, size)
            ux.browser._eval("localStorage.setItem('na-pinned-entities', JSON.stringify([{id: '20', name: 'Bank Indonesia', ticker: ''}]))")
            where = ux.open("/", lang, size) + " search dialog"
            ux.browser._eval("document.querySelector('.topbar-omni-btn').click()")
            _type_checks(ux, where, size, totals)
            ux.browser._eval("localStorage.removeItem('na-pinned-entities')")
            for path, trigger in (("/entitas", ".entity-dir-card"), ("/entitas/301/alur", ".svg-node, .svg-tree-link"),
                                  ("/peristiwa/61332/spektrum", ".svg-outlet-btn")):
                _type_checks(ux, _open_inspector(ux, path, lang, size, trigger), size, totals)
    ux.check("typography", "headlines, icons and close buttons were found", all(totals.values()), str(totals))



COMMANDS = {
    "home": (run_home, "calm phone home (SYS-375 AC4)"),
    "spacing": (run_spacing, "space under the header, overflow, desktop scrollbar (SYS-375 AC5)"),
    "stack": (run_stack, "stacked lead stories hide no line and keep contrast (SYS-376 AC2)"),
    "stack-focus": (run_stack_focus, "no focused link is covered (SYS-376 AC3)"),
    "stack-off": (run_stack_off, "reduced motion or no JavaScript: a normal list (SYS-376 AC4)"),
    "stack-anchor": (run_stack_anchor, "a #story-N move shows the story title (SYS-378 AC1)"),
    "stack-drawer": (run_stack_drawer, "opening an arc drawer keeps its summary still (SYS-379 AC1)"),
    "stack-perf": (run_stack_perf, "scroll frame times and source link height (SYS-376 AC5)"),
    "spektrum": (run_spektrum, "one phone publication list with delays, page height (SYS-377 AC2)"),
    "alur": (run_alur, "diagram text of 11px+ in its own scroll frame (SYS-377 AC3)"),
    "sidik": (run_sidik, "link or headline with similar headlines (SYS-382 AC5)"),
    "layout": (run_layout, "jumps, gaps, tables, diagrams, controls and /jaringan (SYS-383 AC3, AC4)"),
    "surfaces": (run_surfaces, "card padding, border depth, tags against chips, focus and targets (SYS-384 AC3, AC4)"),
    "typography": (run_typography, "text size, faces, icons and close targets (SYS-385 AC4)"),
}


def _wait_ready(base: str, proc: subprocess.Popen) -> None:
    import requests
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"the server exited with code {proc.returncode}")
        try:
            r = requests.get(base + "/api/health", timeout=10)
            if r.status_code == 200 and r.json().get("status") == "ok":
                return
        except requests.RequestException:
            pass
        time.sleep(1)
    raise RuntimeError("/api/health did not answer ok within 120s")


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    sys.stdout.reconfigure(errors="replace")     # edition text has characters a cp1252 console cannot print
    sys.path.insert(0, str(SKILL_SCRIPTS))
    import cdp_layout
    import verify_web   # its port, spend and main-checkout data helpers; launching stays here (no .env, no keys)

    for name in [k for k in os.environ if SECRET_NAME.search(k)]:
        del os.environ[name]
    os.environ["PGOPTIONS"] = server_env(os.environ)["PGOPTIONS"]     # this process reads ids and spend too
    owner_before = verify_web._listener_pid(OWNER_PORT)
    spend_before = verify_web._web_spend_today()
    port = args.port or verify_web._free_port()
    if verify_web._listener_pid(port) is not None:
        print(f"REFUSED: port {port} is in use")
        return 2
    base = f"http://127.0.0.1:{port}"
    env = server_env(dict(os.environ, **verify_web._network_dir_env()))
    log = tempfile.NamedTemporaryFile(prefix="check-web-ux-", suffix=".log", delete=False)
    proc = browser = ux = None
    try:
        proc = subprocess.Popen([sys.executable, "-c", SERVER_CODE, str(port)], cwd=ROOT, env=env,
                                stdout=log, stderr=subprocess.STDOUT)
        _wait_ready(base, proc)
        browser = cdp_layout.Browser()
        ux = Ux(browser, base)
        print(f"server {base} (read-only database session, no API key)")
        COMMANDS[args.command][0](ux)
        spend_after = verify_web._web_spend_today()
        ux.check(args.command, "no model spend", spend_before is not None and spend_before == spend_after,
                 f"web:% api_usage_log today before={spend_before} after={spend_after}")
        ux.check(args.command, "owner's server on :8000 untouched",
                 verify_web._listener_pid(OWNER_PORT) == owner_before, f"listener pid {owner_before}")
    except Exception as e:  # noqa: BLE001 -- a check that cannot run is exit 2, never a pass
        print(f"ERROR could not finish: {type(e).__name__}: {e}\nserver log: {log.name}")
        return 2
    finally:
        if browser is not None:
            browser.close()
        if proc is not None and proc.poll() is None:
            # venv\Scripts\python.exe is a launcher: kill the tree this script started, by pid only.
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
        log.close()
    print(f"{args.command}: {'PASS' if not ux.failed else 'FAIL'} ({ux.count - ux.failed}/{ux.count} checks passed)")
    if ux.failed:
        print(f"server log: {log.name}")
        return 1
    os.unlink(log.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
