#!/usr/bin/env python3
"""SYS-355 (#729, ADR-057) AC4 and AC5: the committed 3D engine in headless Chrome, on a private port.

    venv\\Scripts\\python.exe scripts/check_jaringan3d.py --engine            AC4
    venv\\Scripts\\python.exe scripts/check_jaringan3d.py --engine --faults   AC5

AC4  frozen graphs of 150, 300, 600 and 1,000 nodes: the WebGL frame is not blank, stats() reports 0 label collisions,
     0 float render targets, <= 12 draw calls and a worker tick p95 <= 33 ms; 0 console errors; 0 requests to another host.
AC5  WebGL2 missing and a context lost for > 2.5 s each emit exactly one `fallback` with 0 console errors; a worker
     that fails to load leaves a static layout; with reduced motion the camera does not drift and no pulse moves.

It serves the committed bundle (newscrawler/web/static/jaringan3d*) and the harness page (frontend/jaringan3d/harness/)
from a throwaway server on a free port. No database, no network, no LLM: $0. It never touches 127.0.0.1:8000.
"""
import argparse
import json
import math
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List
from urllib.parse import urlparse

import requests
import websocket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "newscrawler", "web", "static")
HARNESS = os.path.join(ROOT, "frontend", "jaringan3d", "harness")
SIZES = (150, 300, 600, 1000)
CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium",
]
SETTLE_TIMEOUT_S = 90
LIMITS = {"draw_calls": 12, "tick_p95_ms": 33.0, "fallback_after_s": 2.5}
TYPES = ["PERSON", "ORGANIZATION", "issuer", "LOCATION", "PERSON", "ORGANIZATION", "issuer", "PERSON"]


# ------------------------------------------------------------------------------------------ frozen graphs

def frozen_graph(n: int) -> dict:
    """A deterministic SYS-354-shaped ego graph of n nodes: preferential attachment, ownership and news links."""
    rnd = random.Random(355_000 + n)
    ids = [1000 + i for i in range(n)]
    parent = [None]
    pairs = {}
    weight = [1]
    for i in range(1, n):
        j = rnd.choices(range(i), weights=weight)[0]
        parent.append(ids[j])
        weight[j] += 2
        weight.append(1)
        pairs[(j, i)] = None
    for _ in range(int(n * 1.2)):
        a, b = rnd.randrange(n), rnd.randrange(n)
        if a != b:
            pairs[(min(a, b), max(a, b))] = None
    cols = {k: [] for k in ("a", "b", "kind", "holder", "holder_kind", "stake_pct", "as_of", "n", "outlets", "npmi")}
    for (a, b) in pairs:
        kind = rnd.choice(["news", "news", "own", "both"])
        own = kind in ("own", "both")
        news = kind in ("news", "both")
        cols["a"].append(ids[a]), cols["b"].append(ids[b]), cols["kind"].append(kind)
        cols["holder"].append(ids[a] if own else None)
        cols["holder_kind"].append("CP" if own else None)
        cols["stake_pct"].append(round(rnd.uniform(1, 40), 2) if own else None)
        cols["as_of"].append("2026-11-30" if own else None)
        cols["n"].append(rnd.randint(2, 9) if news else None)
        cols["outlets"].append(rnd.randint(2, 4) if news else None)
        cols["npmi"].append(round(rnd.uniform(0.2, 0.9), 3) if news else None)
    nodes = {
        "id": ids,
        "name": [f"Entitas {i}" if i else "Entitas Pusat" for i in range(n)],
        "type": [TYPES[i % len(TYPES)] if i else "PERSON" for i in range(n)],
        "cluster": [i % 7 for i in range(n)],
        "x": [round(math.cos(i * 2.399) * math.sqrt(i + 1) * 3.0, 4) for i in range(n)],
        "y": [round(math.sin(i * 2.399) * math.sqrt(i + 1) * 3.0, 4) for i in range(n)],
        "ring": [0] + [1 + (i % 3) for i in range(1, n)],
        "parent": parent,
    }
    return {"seed": ids[0], "nodes": nodes, "links": cols, "stats": {"nodes": n, "links": len(cols["a"])}}


# ------------------------------------------------------------------------------------------ server

class Server:
    def __init__(self):
        graphs = {n: json.dumps(frozen_graph(n), separators=(",", ":")).encode() for n in SIZES}
        files = {
            "/": (os.path.join(HARNESS, "index.html"), "text/html; charset=utf-8"),
            "/harness.js": (os.path.join(HARNESS, "harness.js"), "text/javascript"),
            "/jaringan3d.js": (os.path.join(STATIC, "jaringan3d.js"), "text/javascript"),
            "/jaringan3d.worker.js": (os.path.join(STATIC, "jaringan3d.worker.js"), "text/javascript"),
        }
        self.hits: List[str] = []
        hits = self.hits

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                path = urlparse(self.path).path
                hits.append(path)
                body, ctype = None, "text/plain"
                if path in files:
                    with open(files[path][0], "rb") as f:
                        body, ctype = f.read(), files[path][1]
                elif path.startswith("/graph/") and path.endswith(".json"):
                    try:
                        body, ctype = graphs[int(path[7:-5])], "application/json"
                    except (KeyError, ValueError):
                        pass
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        if self.port == 8000:
            raise SystemExit("refusing to use :8000 (the owner's server)")
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self):
        self.httpd.shutdown()


# ------------------------------------------------------------------------------------------ browser

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Browser:
    def __init__(self):
        chrome = next((p for p in CHROME_CANDIDATES if os.path.exists(p)), None)
        if not chrome:
            raise SystemExit("no Chrome or Edge found")
        self.port = _free_port()
        self.profile = tempfile.mkdtemp(prefix="jaringan3d-chrome-")
        self.proc = subprocess.Popen(
            [chrome, "--headless=new", f"--remote-debugging-port={self.port}", f"--user-data-dir={self.profile}",
             "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--window-size=1280,800",
             "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist",
             "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.ws = None
        self._id = 0
        self.events: List[dict] = []
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self.ws is None:
            try:
                targets = requests.get(f"http://127.0.0.1:{self.port}/json", timeout=2).json()
                page = next(t for t in targets if t.get("type") == "page")
                self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60, suppress_origin=True)
            except Exception:
                time.sleep(0.3)
        if self.ws is None:
            self.close()
            raise SystemExit("could not attach to Chrome's DevTools port")
        for m in ("Page.enable", "Runtime.enable", "Log.enable", "Network.enable"):
            self.call(m)
        self.call("Emulation.setDeviceMetricsOverride", width=1280, height=800, deviceScaleFactor=1, mobile=False)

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

    def drain(self, seconds: float) -> None:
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
            self.ws.settimeout(60)

    def js(self, expression: str):
        res = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in res:
            raise RuntimeError(f"js failed: {res['exceptionDetails'].get('text')} {res['exceptionDetails'].get('exception', {}).get('description', '')}")
        return res.get("result", {}).get("value")

    def open(self, url: str, init_script: str = "") -> None:
        self.call("Page.navigate", url="about:blank")
        self.drain(0.3)
        for ident in getattr(self, "_scripts", []):
            self.call("Page.removeScriptToEvaluateOnNewDocument", identifier=ident)
        self._scripts = []
        if init_script:
            self._scripts.append(self.call("Page.addScriptToEvaluateOnNewDocument", source=init_script)["identifier"])
        self.events.clear()
        self.call("Page.navigate", url=url)

    def wait_for(self, expression: str, timeout: float, step: float = 0.4):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.drain(step)
            try:
                value = self.js(expression)
            except RuntimeError:
                value = None
            if value:
                return value
        return None

    def console_errors(self) -> List[str]:
        out = []
        for ev in self.events:
            m, p = ev.get("method"), ev.get("params", {})
            if m == "Runtime.exceptionThrown":
                out.append("exception: " + str(p.get("exceptionDetails", {}).get("text")))
            elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
                out.append("console.error: " + " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", [])))
            elif m == "Log.entryAdded" and p.get("entry", {}).get("level") == "error":
                out.append("log: " + str(p["entry"].get("text")) + " " + str(p["entry"].get("url", "")))
        return out

    def foreign_requests(self, base: str) -> List[str]:
        host = urlparse(base).netloc
        out = []
        for ev in self.events:
            if ev.get("method") == "Network.requestWillBeSent":
                url = ev["params"]["request"]["url"]
                if url.startswith("about:") or url.startswith("data:"):
                    continue
                if urlparse(url).netloc != host or url.startswith("blob:"):
                    out.append(url)
        return out

    def close(self):
        try:
            if self.ws is not None:
                self.ws.close()
        except Exception:
            pass
        if self.proc and self.proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False)
        shutil.rmtree(self.profile, ignore_errors=True)


# ------------------------------------------------------------------------------------------ checks

class Report:
    def __init__(self):
        self.failures: List[str] = []

    def check(self, label: str, ok: bool, detail: str = "") -> bool:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}{(' -- ' + detail) if detail else ''}")
        if not ok:
            self.failures.append(label)
        return ok


def run_engine(b: Browser, srv: Server, rep: Report) -> None:
    print("AC4: engine on frozen graphs")
    for n in SIZES:
        b.open(f"{srv.base}/?n={n}")
        ok = b.wait_for("window.__h && window.__h.ready", 30)
        rep.check(f"n={n}: harness mounted", bool(ok))
        if not ok:
            continue
        settled = b.wait_for("window.__h.stats().settled", SETTLE_TIMEOUT_S)
        b.drain(1.5)
        s = b.js("window.__h.stats()")
        blank = b.js("window.__h.nonBlank()")
        rep.check(f"n={n}: layout settled with {s['nodes']} nodes and {s['links']} links",
                  bool(settled) and s["nodes"] == n, f"ticks={s['ticks']}")
        rep.check(f"n={n}: WebGL frame is not blank", blank > 0.001, f"{blank * 100:.2f}% of pixels lit")
        rep.check(f"n={n}: 0 label collisions", s["labelCollisions"] == 0,
                  f"{s['labelsShown']} labels shown, {s['labelCollisions']} overlapping")
        rep.check(f"n={n}: 0 float render targets", s["floatRenderTargets"] == 0)
        rep.check(f"n={n}: draw calls <= {LIMITS['draw_calls']}", 0 < s["drawCalls"] <= LIMITS["draw_calls"],
                  f"{s['drawCalls']}")
        rep.check(f"n={n}: worker tick p95 <= {LIMITS['tick_p95_ms']:.0f} ms", s["ticks"] > 0 and s["tickP95"] <= LIMITS["tick_p95_ms"],
                  f"{s['tickP95']:.2f} ms over {s['ticks']} ticks")
        errs = b.console_errors()
        rep.check(f"n={n}: 0 console errors", not errs, "; ".join(errs[:3]))
        foreign = b.foreign_requests(srv.base)
        rep.check(f"n={n}: 0 requests to another host", not foreign, "; ".join(foreign[:3]))
        print(f"       frame p95 {s['frameP95']:.1f} ms, pixel ratio {s['pixelRatio']}, cap {s['cap']}, layout {s['layout']}")


NO_WEBGL2 = """
(() => {
  const real = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (type, ...rest) {
    if (type === 'webgl2' || type === 'webgl' || type === 'experimental-webgl') return null;
    return real.call(this, type, ...rest);
  };
})();
"""


def run_faults(b: Browser, srv: Server, rep: Report) -> None:
    print("AC5: faults")
    # 1. WebGL2 missing: probed before three.js is built, so exactly one fallback and no console error at all.
    b.open(f"{srv.base}/?n=150", NO_WEBGL2)
    b.wait_for("window.__h && window.__h.ready", 30)
    b.drain(1.5)
    fb = b.js("window.__h.count('fallback')")
    errs = b.console_errors()
    rep.check("WebGL2 missing: exactly 1 fallback event", fb == 1, f"{fb} (reason {b.js('JSON.stringify(window.__h.events.map(e=>e.detail))')})")
    rep.check("WebGL2 missing: 0 console errors", not errs, "; ".join(errs[:3]))

    # 2. context lost for more than 2.5 s.
    b.open(f"{srv.base}/?n=150")
    b.wait_for("window.__h && window.__h.ready && window.__h.stats().ticks > 5", 30)
    b.js("window.__h.loseContext()")
    b.drain(1.5)
    early = b.js("window.__h.count('fallback')")
    rep.check("context lost: no fallback before 2.5 s", early == 0, f"{early} after 1.5 s")
    b.drain(LIMITS["fallback_after_s"] + 1.5)
    fb = b.js("window.__h.count('fallback')")
    errs = b.console_errors()
    rep.check("context lost > 2.5 s: exactly 1 fallback event", fb == 1, f"{fb}")
    rep.check("context lost > 2.5 s: 0 console errors", not errs, "; ".join(errs[:3]))

    # 2b. a context that is back within 2.5 s is not a fallback.
    b.open(f"{srv.base}/?n=150")
    b.wait_for("window.__h && window.__h.ready && window.__h.stats().ticks > 5", 30)
    b.js("window.__h.loseContext()")
    b.drain(0.8)
    b.js("window.__h.restoreContext()")
    b.drain(LIMITS["fallback_after_s"] + 1.0)
    fb = b.js("window.__h.count('fallback')")
    rep.check("context restored within 2.5 s: 0 fallback events", fb == 0, f"{fb}")

    # 3. the worker fails to load: a static layout is shown.
    b.open(f"{srv.base}/?n=300&workerUrl=/missing.worker.js")
    b.wait_for("window.__h && window.__h.ready", 30)
    b.wait_for("window.__h.stats().layout === 'static'", 15)
    b.drain(1.5)
    s = b.js("window.__h.stats()")
    blank = b.js("window.__h.nonBlank()")
    rep.check("worker load fails: static layout", s["layout"] == "static" and s["nodes"] == 300, f"layout={s['layout']} nodes={s['nodes']}")
    rep.check("worker load fails: the static layout is drawn", blank > 0.001, f"{blank * 100:.2f}% of pixels lit")
    rep.check("worker load fails: no fallback event", b.js("window.__h.count('fallback')") == 0)

    # 4. reduced motion: no camera drift, no pulse movement. Without it both move (the control).
    for reduced in (False, True):
        b.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce" if reduced else "no-preference"}])
        b.open(f"{srv.base}/?n=150&path=1")
        b.wait_for("window.__h && window.__h.ready && window.__h.stats().settled", 30)
        b.drain(0.5)
        a = b.js("window.__h.stats()")
        b.drain(1.5)
        c = b.js("window.__h.stats()")
        yaw_moved, pulse_moved = abs(c["yaw"] - a["yaw"]) > 1e-9, abs(c["pulsePhase"] - a["pulsePhase"]) > 1e-9
        if reduced:
            rep.check("reduced motion: reported by the engine", a["reducedMotion"] is True)
            rep.check("reduced motion: camera does not drift", not yaw_moved, f"yaw {a['yaw']:.6f} -> {c['yaw']:.6f}")
            rep.check("reduced motion: no pulse moves", not pulse_moved, f"phase {a['pulsePhase']:.6f} -> {c['pulsePhase']:.6f}")
            rep.check("reduced motion: the path is still drawn", b.js("window.__h.nonBlank()") > 0.001)
        else:
            rep.check("control (motion allowed): camera drifts", yaw_moved, f"yaw {a['yaw']:.4f} -> {c['yaw']:.4f}")
            rep.check("control (motion allowed): pulses move", pulse_moved, f"phase {a['pulsePhase']:.4f} -> {c['pulsePhase']:.4f}")
    b.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", action="store_true", help="AC4 (with --faults: AC5 instead)")
    ap.add_argument("--faults", action="store_true", help="AC5: WebGL2 missing, context lost, worker failure, reduced motion")
    args = ap.parse_args()
    if not args.engine:
        ap.error("pass --engine")
    for name in ("jaringan3d.js", "jaringan3d.worker.js"):
        if not os.path.exists(os.path.join(STATIC, name)):
            raise SystemExit(f"{name} is missing: npm --prefix frontend/jaringan3d run build")
    srv = Server()
    print(f"private server {srv.base} (never :8000); Chrome headless with a throwaway profile")
    browser = Browser()
    rep = Report()
    try:
        (run_faults if args.faults else run_engine)(browser, srv, rep)
    finally:
        browser.close()
        srv.close()
    print()
    if rep.failures:
        print(f"FAIL: {len(rep.failures)} check(s) failed: " + "; ".join(rep.failures))
        return 1
    print("PASS: every check held")
    return 0


if __name__ == "__main__":
    sys.exit(main())
