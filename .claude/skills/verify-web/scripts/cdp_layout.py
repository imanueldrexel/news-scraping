"""SYS-344 (AC4): measure the header and the page in a real Chrome over the DevTools protocol.

No Playwright is installed (see SKILL.md "Not covered"), so this speaks CDP directly with
`websocket-client`: headless Chrome on a private debug port and a throwaway profile, one page
target, device metrics emulated per viewport. It reads, never writes: it only GETs the private
instance the caller started.
"""
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from typing import Dict, List, Optional

import requests
import websocket

CHROME_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
)
# Hosts a page may reach besides the instance under test: none.
THIRD_PARTY_HOSTS = ()     # SYS-360: every font is hosted by the app

CSP_LISTENER_JS = ("addEventListener('securitypolicyviolation', function (e) {"
                   " console.error('Content Security Policy violation: ' + e.violatedDirective + ' ' + e.blockedURI); });")

MEASURE_JS = r"""
(() => {
  // SYS-346: /jaringan draws on #jaringan-canvas. null on every other page; else its size and how many of its
  // pixels are painted (alpha > 0), so a blank or zero-width canvas is a finding, not a pass.
  function jaringanCanvas() {
    const c = document.getElementById('jaringan-canvas');
    if (!c) { return null; }
    const r = c.getBoundingClientRect();
    let painted = 0, colours = 0;
    try {
      const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
      const seen = new Set();
      for (let i = 0; i < d.length; i += 4) {
        if (d[i + 3] > 0) { painted++; if (seen.size < 8) { seen.add(d[i] + ',' + d[i + 1] + ',' + d[i + 2]); } }
      }
      colours = seen.size;
    } catch (e) { painted = -1; }
    return {w: r.width, h: r.height, pixel_w: c.width, painted: painted, colours: colours};
  }
  // SYS-347: the mobile "More" overflow entry (visible only when .mobile-nav is). Null when the bar is hidden.
  function moreProbe() {
    const nav = document.querySelector('.mobile-nav');
    const det = document.querySelector('.mobile-more');
    if (!nav || !det || getComputedStyle(nav).display === 'none') { return null; }
    const box = (el) => { const r = el.getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; };
    const hit = (a, b) => Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) > 0.5
      && Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) > 0.5;
    const tabs = Array.from(nav.querySelectorAll(':scope > a.mobile-nav-link, :scope > details > summary')).map(box);
    const overlaps = [];
    for (let i = 0; i < tabs.length; i++) { for (let j = i + 1; j < tabs.length; j++) { if (hit(tabs[i], tabs[j])) { overlaps.push('tab' + i + ' x tab' + j); } } }
    const toggle = box(det.querySelector('summary'));
    const wasOpen = det.open;
    det.open = true;
    const items = Array.from(det.querySelectorAll('.mobile-more-link')).map(box);
    const menu = box(det.querySelector('.mobile-more-menu'));
    for (let i = 0; i < items.length; i++) { for (let j = i + 1; j < items.length; j++) { if (hit(items[i], items[j])) { overlaps.push('item' + i + ' x item' + j); } } }
    if (hit(menu, toggle)) { overlaps.push('menu x toggle'); }
    const inView = menu.x >= -0.5 && menu.x + menu.w <= window.innerWidth + 0.5 && menu.y >= -0.5;
    det.open = wasOpen;
    return {toggle: toggle, items: items, in_view: inView, overlaps: overlaps, expanded: det.querySelector('summary').getAttribute('aria-expanded')};
  }
  const de = document.documentElement;
  const names = ['.brand', '.mode-nav', '.topbar-omni-btn', '.lang-toggle', '.theme-toggle'];
  const boxes = {};
  for (const sel of names) {
    const el = document.querySelector('.topbar ' + sel);
    if (!el) { continue; }
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if (cs.display === 'none' || cs.visibility === 'hidden' || r.width === 0 || r.height === 0) { continue; }
    boxes[sel] = {x: r.left, y: r.top, w: r.width, h: r.height};
  }
  const keys = Object.keys(boxes);
  const overlaps = [];
  for (let i = 0; i < keys.length; i++) {
    for (let j = i + 1; j < keys.length; j++) {
      const a = boxes[keys[i]], b = boxes[keys[j]];
      const ix = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
      const iy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      if (ix > 0.5 && iy > 0.5) { overlaps.push(keys[i] + ' x ' + keys[j]); }
    }
  }
  const toggle = boxes['.lang-toggle'] || null;
  const active = document.querySelector('.lang-toggle .lang-code.is-active');
  return {
    overflow_px: Math.max(0, de.scrollWidth - de.clientWidth),
    html_lang: de.getAttribute('lang'),
    overlaps: overlaps,
    toggle: toggle,
    toggle_active: active ? active.textContent.trim() : null,
    toggle_weight: active ? getComputedStyle(active).fontWeight : null,
    toggle_count: document.querySelectorAll('[data-lang-toggle]').length,
    title: document.title,
    canvas: jaringanCanvas(),
    more: moreProbe()
  };
})()
"""


# SYS-356 (#730): the /jaringan probe. The map's controls (toolbar, A/Z boxes, sheet, 2D zoom) that are on screen: each
# >= 44x44, none over another, none under the fixed mobile nav once scrolled to the middle of the view.
JARINGAN_PROBE_JS = r"""
(() => {
  const nav = document.querySelector('.mobile-nav');
  const navOn = !!nav && getComputedStyle(nav).display !== 'none';
  const sels = '#jaringan-controls button, #jaringan-controls summary, #jaringan-controls input, #jaringan-controls select, ' +
    '#jaringan3d-bar button, #jaringan3d-bar summary, #jaringan3d-bar input, #jaringan-drawer button, #jaringan-wrap button';
  const els = Array.from(new Set(document.querySelectorAll(sels))).filter((el) => {
    if (el.closest('[hidden]')) { return false; }
    const closed = el.closest('details:not([open])');   // a closed block's content is not on screen, though Chrome lays it out
    if (closed && !(el.tagName === 'SUMMARY' && el.parentElement === closed)) { return false; }
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') { return false; }
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  });
  const tag = (el) => el.dataset && (el.dataset.layer || el.dataset.color || el.dataset.sheet || el.dataset.zoom);
  const name = (el) => (el.id ? '#' + el.id : el.tagName.toLowerCase() + (tag(el) ? '[' + tag(el) + ']' : '.' + String(el.className).split(' ')[0]));
  const doc = els.map((el) => { const r = el.getBoundingClientRect(); return {el: el, n: name(el), x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height}; });
  const small = doc.filter((d) => d.w < 43.5 || d.h < 43.5).map((d) => d.n + ' ' + Math.round(d.w) + 'x' + Math.round(d.h));
  const overlaps = [];
  for (let i = 0; i < doc.length; i++) {
    for (let j = i + 1; j < doc.length; j++) {
      const a = doc[i], b = doc[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) { continue; }
      const ix = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), iy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      if (ix > 0.5 && iy > 0.5) { overlaps.push(a.n + ' x ' + b.n); }
    }
  }
  const navOverlaps = [];
  if (navOn) {
    for (const d of doc) {
      d.el.scrollIntoView({block: 'center', behavior: 'instant'});
      const r = d.el.getBoundingClientRect(), n = nav.getBoundingClientRect();
      if (Math.min(r.right, n.right) - Math.max(r.left, n.left) > 0.5 && Math.min(r.bottom, n.bottom) - Math.max(r.top, n.top) > 0.5) { navOverlaps.push(d.n); }
    }
    window.scrollTo({top: 0, behavior: 'instant'});
  }
  const page = window.JaringanPage ? window.JaringanPage.state() : null;
  const stats = window.JaringanPage ? window.JaringanPage.stats() : null;
  return {controls: doc.length, small: small, overlaps: overlaps, nav_overlaps: navOverlaps, nav: navOn,
          page: page ? {view: page.view, fell: page.fell, reason: page.reason, nodes: page.nodes.length, ready: page.ready} : null,
          label_collisions: stats ? stats.labelCollisions : null, ticks: stats ? stats.ticks : null,
          overflow_px: Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)};
})()
"""


def find_chrome() -> Optional[str]:
    return next((p for p in CHROME_CANDIDATES if os.path.exists(p)), None)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Browser:
    def __init__(self, chrome: Optional[str] = None):
        self.chrome = chrome or find_chrome()
        if not self.chrome:
            raise RuntimeError("no Chrome or Edge found")
        self.port = _free_port()
        self.profile = tempfile.mkdtemp(prefix="verify-web-chrome-")
        self.proc = subprocess.Popen(
            [self.chrome, "--headless=new", f"--remote-debugging-port={self.port}",
             f"--user-data-dir={self.profile}", "--no-first-run", "--no-default-browser-check",
             "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist",   # SYS-356: WebGL2 for the 3D map
             "--disable-extensions", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.ws = None
        self._id = 0
        self.events: List[dict] = []
        self._attach()

    def _attach(self) -> None:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                targets = requests.get(f"http://127.0.0.1:{self.port}/json", timeout=2).json()
                page = next(t for t in targets if t.get("type") == "page")
                self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=30,
                                                      suppress_origin=True)
                break
            except Exception:
                time.sleep(0.3)
        if self.ws is None:
            self.close()
            raise RuntimeError("could not attach to Chrome's DevTools port")
        for method in ("Page.enable", "Runtime.enable", "Log.enable", "Network.enable"):
            self.call(method)
        self.call("Page.addScriptToEvaluateOnNewDocument", source=CSP_LISTENER_JS)

    def csp_violations(self) -> List[str]:
        """SYS-360: what the report-only policy would have blocked (the page's event, or Chrome's own log for a worker)."""
        out = []
        for ev in self.events:
            params = ev.get("params", {})
            if ev.get("method") == "Log.entryAdded":
                text = params.get("entry", {}).get("text", "")
            elif ev.get("method") == "Runtime.consoleAPICalled":
                text = " ".join(str(a.get("value", "")) for a in params.get("args", []))
            else:
                continue
            if "Content Security Policy" in text:
                out.append(text)
        return out

    def call(self, method: str, **params) -> dict:
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)

    def _drain(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        self.ws.settimeout(0.2)
        try:
            while time.monotonic() < end:
                try:
                    msg = json.loads(self.ws.recv())
                except websocket.WebSocketTimeoutException:
                    continue
                if "method" in msg:
                    self.events.append(msg)
        finally:
            self.ws.settimeout(30)

    def foreign_requests(self, base: str) -> List[str]:
        """SYS-356: requests to a host other than the private instance (and any in THIRD_PARTY_HOSTS: none)."""
        host = base.split("//", 1)[-1].split("/", 1)[0]
        out = []
        for ev in self.events:
            if ev.get("method") != "Network.requestWillBeSent":
                continue
            url = ev["params"]["request"]["url"]
            if url.startswith(("about:", "data:", "blob:")):
                continue
            netloc = url.split("//", 1)[-1].split("/", 1)[0]
            if netloc != host and not any(h in netloc for h in THIRD_PARTY_HOSTS):
                out.append(url)
        return out

    def _eval(self, expression: str):
        return self.call("Runtime.evaluate", expression=expression, returnByValue=True).get("result", {}).get("value")

    def measure_jaringan(self, base: str, lang: str, theme: str, width: int, height: int, view: str) -> Dict:
        """SYS-356: /jaringan in its 3D view (view="3d") or `?m=2d` (view="2d"): painted, controls >= 44x44 with no overlap,
        0 label collisions (3D), 0 console errors, 0 foreign requests, 0 px overflow."""
        url = base + "/jaringan" + ("?m=2d" if view == "2d" else "")
        value = self.measure(url, base, lang, theme, width, height, settle_canvas=False)
        ready = "window.JaringanPage && window.JaringanPage.state().ready && " + (
            "window.JaringanPage.stats() && window.JaringanPage.stats().ticks > 3" if view == "3d" else
            "(() => { const c = document.getElementById('jaringan-canvas'); return c && c.width > 0 && c.getBoundingClientRect().width > 0; })()")
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            self._drain(0.5)
            if self._eval("try { !!(" + ready + ") } catch (e) { false }"):
                break
        self._drain(1.2)
        probe = self._eval(JARINGAN_PROBE_JS) or {}
        value["jaringan"] = probe
        if view == "3d":
            value["stage_lit"] = self._lit("#jaringan3d-stage")
        else:
            for _ in range(20):
                value["canvas"] = (self._eval(MEASURE_JS) or {}).get("canvas")
                if value["canvas"] and value["canvas"].get("painted", 0) > 50:
                    break
                self._drain(0.4)
        value["overflow_px"] = max(value.get("overflow_px", 0), probe.get("overflow_px", 0))
        value["console_errors"] = self._console_errors()
        value["foreign_requests"] = self.foreign_requests(base)
        value["csp_violations"] = self.csp_violations()
        return value

    def _lit(self, selector: str) -> float:
        """Share of an element's composited pixels that differ from the night gradient (0 = blank); a screenshot sees WebGL."""
        import base64
        from io import BytesIO
        from PIL import Image
        import numpy as np
        rect = self._eval(
            "(() => { const e = document.querySelector(%r); if (!e) return null; e.scrollIntoView({block: 'start', behavior: 'instant'});"
            " const r = e.getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; })()" % selector)
        if not rect or rect["w"] <= 0 or rect["h"] <= 0:
            return 0.0
        self._drain(0.4)
        shot = self.call("Page.captureScreenshot", format="png", captureBeyondViewport=False,
                         clip={"x": rect["x"], "y": rect["y"], "width": rect["w"], "height": rect["h"], "scale": 1})
        arr = np.asarray(Image.open(BytesIO(base64.b64decode(shot["data"]))).convert("RGB")).astype(int)
        self._eval("window.scrollTo({top: 0, behavior: 'instant'})")
        return float(((arr[..., 0] > 40) | (arr[..., 1] > 40) | (arr[..., 2] > 48)).mean())

    def measure(self, url: str, base: str, lang: str, theme: str, width: int, height: int, settle_canvas: bool = True) -> Dict:
        """Open `url` at the viewport in a language and theme; return the measurements and console errors."""
        self.events.clear()
        self.call("Network.setCookie", name="ns2_lang", value=lang, url=base, path="/")
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1,
                  mobile=width <= 640)
        self.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": theme}])
        self.call("Page.navigate", url="about:blank")
        self.call("Runtime.evaluate", expression=f"try{{localStorage.setItem('na-theme','{theme}')}}catch(e){{}}")
        self.call("Page.navigate", url=url)
        deadline = time.monotonic() + 40
        ready = False
        while time.monotonic() < deadline:
            self._drain(0.4)
            state = self.call("Runtime.evaluate", expression="document.readyState", returnByValue=True)
            if state.get("result", {}).get("value") == "complete":
                ready = True
                break
        self._drain(0.8)   # let htmx / page.js settle
        res = self.call("Runtime.evaluate", expression=MEASURE_JS, returnByValue=True)
        value = res.get("result", {}).get("value") or {}
        for _ in range(25 if settle_canvas else 0):   # SYS-346: the canvas fills after its JSON arrives; wait for the first paint
            cv = value.get("canvas")
            if not cv or cv.get("painted", 0) > 0:
                break
            self._drain(0.4)
            res = self.call("Runtime.evaluate", expression=MEASURE_JS, returnByValue=True)
            value = res.get("result", {}).get("value") or {}
        value["ready"] = ready
        value["console_errors"] = self._console_errors()
        value["foreign_requests"] = self.foreign_requests(base)
        value["csp_violations"] = self.csp_violations()
        return value

    def _console_errors(self) -> List[str]:
        out = []
        for ev in self.events:
            m, p = ev.get("method"), ev.get("params", {})
            if m == "Runtime.exceptionThrown":
                out.append("exception: " + str(p.get("exceptionDetails", {}).get("text")))
            elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
                out.append("console.error: " + " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", [])))
            elif m == "Log.entryAdded" and p.get("entry", {}).get("level") == "error":
                entry = p["entry"]
                if any(h in str(entry.get("url", "")) + str(entry.get("text", "")) for h in THIRD_PARTY_HOSTS):
                    continue
                out.append(f"log: {entry.get('text')} {entry.get('url', '')}")
        return out

    def close(self) -> None:
        try:
            if self.ws is not None:
                self.ws.close()
        except Exception:
            pass
        if self.proc and self.proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        shutil.rmtree(self.profile, ignore_errors=True)
