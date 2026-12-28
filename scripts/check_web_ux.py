#!/usr/bin/env python3
r"""SYS-375 (#775): browser checks of the reader's web UI, in headless Chrome.

    venv\Scripts\python.exe scripts\check_web_ux.py home      # calm phone home (AC4)
    venv\Scripts\python.exe scripts\check_web_ux.py spacing   # page spacing and desktop scrollbar (AC5)

Each run starts its own web server on a free port (never 8000, the owner's) with a read-only database session,
no API key and no .env, and stops it again. It only GETs pages and taps them; no question is ever asked, so no model is
called. Exit 0 = every check passed, 1 = a check failed, 2 = could not run.
A new ticket adds a subcommand: write `run_<name>(ux)` and register it in COMMANDS.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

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
    env.update(RAG_WARM_AT_STARTUP="0", PYTHONUNBUFFERED="1")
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

    def open(self, path: str, lang: str, size, javascript: bool = True) -> str:
        self.browser.call("Emulation.setScriptExecutionDisabled", value=not javascript)
        m = self.browser.measure(self.base + path, self.base, lang, "light", *size)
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


COMMANDS = {
    "home": (run_home, "calm phone home (SYS-375 AC4)"),
    "spacing": (run_spacing, "space under the header, overflow, desktop scrollbar (SYS-375 AC5)"),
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
