#!/usr/bin/env python3
"""SYS-355 (#729, ADR-057) AC4 and AC5, SYS-356 (#730) AC2 and AC3: the committed 3D engine, and the page around it,
in headless Chrome, on a private port.

    venv\\Scripts\\python.exe scripts/check_jaringan3d.py --engine            SYS-355 AC4
    venv\\Scripts\\python.exe scripts/check_jaringan3d.py --engine --faults   SYS-355 AC5
    venv\\Scripts\\python.exe scripts/check_jaringan3d.py --page              SYS-356 AC2 (1440x900 and 375x812)
    venv\\Scripts\\python.exe scripts/check_jaringan3d.py --page --faults     SYS-356 AC3

--page starts the real web app (uvicorn on a free port, never :8000) over data/general_network, read from this checkout or
from the main repo's copy; it only reads (0 DB writes, 0 LLM calls) and asserts api_usage_log did not move.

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
import re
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


# ------------------------------------------------------------------------------------------ SYS-356: the page

MAIN_DATA = r"C:\Users\bdrex\Documents\Personal\news-scraping 2\data\general_network"
FONT_HOSTS = ()     # SYS-360: every font is hosted by the app
VIEWPORTS = ((1440, 900), (375, 812))
NOTICE = {"id": "Peta 3D tidak tersedia di perangkat ini; menampilkan peta 2D dari data yang sama."}


def network_dir() -> str:
    """The read-only SYS-345 windows the page serves: $JARINGAN_NETWORK_DIR, this checkout's, else the main repo's."""
    for cand in (os.environ.get("JARINGAN_NETWORK_DIR"), os.path.join(ROOT, "data", "general_network"), MAIN_DATA):
        if cand and os.path.exists(os.path.join(cand, "12m.npz")) and os.path.exists(os.path.join(cand, "ksei.npz")):
            return cand
    raise SystemExit("no data/general_network with 12m.npz and ksei.npz (set JARINGAN_NETWORK_DIR)")


def web_spend_today():
    """(calls, cost) of the web UI in api_usage_log today, read-only; None when Postgres is unreachable."""
    import psycopg2
    try:
        conn = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST", "localhost"), port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
                                user=os.getenv("POSTGRES_DB_USER", "postgres"), password=os.getenv("POSTGRES_DB_PASS", "postgres"),
                                dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"), connect_timeout=5)
    except Exception:
        return None
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COALESCE(SUM(call_count), 0), COALESCE(SUM(cost_usd), 0) FROM api_usage_log "
                        "WHERE api_name LIKE 'web:%%' AND log_date = CURRENT_DATE")
            calls, cost = cur.fetchone()
            return int(calls), float(cost)
    finally:
        conn.close()


class App:
    """The real web app on a private free port (never :8000), reading `network_dir()`. Read-only, $0."""

    def __init__(self):
        try:
            from dotenv import load_dotenv
            load_dotenv(os.path.join(ROOT, ".env"))
        except Exception:
            pass
        self.port = _free_port()
        if self.port == 8000:
            raise SystemExit("refusing :8000")
        self.dir = network_dir()
        self.log = tempfile.NamedTemporaryFile("w", suffix=".log", prefix="jaringan-page-", delete=False)
        env = dict(os.environ, RAG_WARM_AT_STARTUP="0", PYTHONUNBUFFERED="1", JARINGAN_NETWORK_DIR=self.dir)
        env.pop("JARINGAN_3D", None)
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "newscrawler.web.app:app", "--host", "127.0.0.1",
                                      "--port", str(self.port)], cwd=ROOT, env=env, stdout=self.log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise SystemExit(f"uvicorn exited {self.proc.returncode}; see {self.log.name}")
            try:
                if requests.get(self.base + "/api/health", timeout=10).status_code == 200:
                    return
            except requests.RequestException:
                pass
            time.sleep(1)
        self.close()
        raise SystemExit("the app did not become healthy in 150 s")

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def get(self, path: str, **params):
        return requests.get(self.base + path, params=params, timeout=120).json()

    def close(self):
        if self.proc and self.proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False)


def viewport(b: "Browser", w: int, h: int) -> None:
    b.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=w <= 640)


def page_errors(b: "Browser", allow_blocked: bool = False) -> List[str]:
    """Console errors except the web fonts' (third party) and, when asked, the one blocked request itself."""
    out = []
    for e in b.console_errors():
        if any(h in e for h in FONT_HOSTS):
            continue
        if allow_blocked and ("ERR_BLOCKED_BY_CLIENT" in e or "jaringan3d.js" in e):
            continue
        out.append(e)
    return out


def foreign_hosts(b: "Browser", base: str) -> List[str]:
    return [u for u in b.foreign_requests(base) if not any(h in u for h in FONT_HOSTS)]


def state(b: "Browser") -> dict:
    return b.js("JSON.stringify(window.JaringanPage ? window.JaringanPage.state() : null)") and json.loads(
        b.js("JSON.stringify(window.JaringanPage ? window.JaringanPage.state() : null)"))


def wait_ready(b: "Browser", timeout: float = 90) -> bool:
    return bool(b.wait_for("window.JaringanPage && window.JaringanPage.state().ready", timeout))


def rect(b: "Browser", selector: str) -> dict:
    return b.js("(() => { const e = document.querySelector(%s); if (!e) return null; e.scrollIntoView({block: 'start', behavior: 'instant'});"
                " const r = e.getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; })()" % json.dumps(selector))


def lit(b: "Browser", selector: str) -> float:
    """Share of the element's composited pixels that differ from the night gradient (0 = blank)."""
    from io import BytesIO
    from PIL import Image
    import numpy as np
    r = rect(b, selector)
    if not r or r["w"] <= 0 or r["h"] <= 0:
        return 0.0
    shot = b.call("Page.captureScreenshot", format="png", clip={"x": r["x"], "y": r["y"], "width": r["w"], "height": r["h"], "scale": 1},
                  captureBeyondViewport=False)
    arr = np.asarray(Image.open(BytesIO(__import__("base64").b64decode(shot["data"]))).convert("RGB")).astype(int)
    return float(((arr[..., 0] > 40) | (arr[..., 1] > 40) | (arr[..., 2] > 48)).mean())


def canvas2d_painted(b: "Browser") -> dict:
    return b.js("""(() => { const c = document.getElementById('jaringan-canvas'); if (!c) return null;
      const r = c.getBoundingClientRect(); let painted = 0; const seen = new Set();
      try { const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        for (let i = 0; i < d.length; i += 4) { if (d[i + 3] > 0) { painted++; if (seen.size < 8) seen.add(d[i] + ',' + d[i + 1] + ',' + d[i + 2]); } } } catch (e) { painted = -1; }
      return {w: r.width, h: r.height, painted: painted, colours: seen.size, visible: r.width > 0 && getComputedStyle(c.closest('#jaringan-wrap')).display !== 'none'}; })()""")


def click(b: "Browser", x: float, y: float) -> None:
    for t in ("mousePressed", "mouseReleased"):
        b.call("Input.dispatchMouseEvent", type=t, x=x, y=y, button="left", clickCount=1)
        b.drain(0.05)


def tap_a_node(b: "Browser", st: dict, prefer: int = -1) -> int:
    """Tap `prefer` when it is on screen, else the node nearest the middle of the stage that is not under the sheet."""
    r = rect(b, "#jaringan3d-stage")
    b.js("document.querySelector('[data-sheet=peek]').click()")
    b.drain(0.4)
    best, best_d = None, 1e9
    for nid in st["nodes"]:
        p = b.js("JSON.stringify(window.JaringanPage.screenPos(%d))" % nid)
        p = json.loads(p) if p else None
        if not p or not p["visible"] or p["y"] > r["h"] - 90:
            continue
        d = abs(p["x"] - r["w"] / 2) + abs(p["y"] - r["h"] / 2.5) - (1e6 if nid == prefer else 0)
        if d < best_d:
            best, best_d, where = nid, d, p
    if best is None:
        return -1
    click(b, r["x"] + where["x"], r["y"] + where["y"])
    b.drain(0.8)
    return best


def pick_by_search(b: "Browser", app: "App", side: str, ent_id: int, name: str) -> bool:
    """Type the start of `name` in the A or Z box and click the suggestion that is `ent_id` (real omnibox, real API)."""
    q = name
    rows = app.get("/api/jaringan/entities", q=q)
    idx = next((i for i, r in enumerate(rows) if r["id"] == ent_id), None)
    if idx is None:
        return False
    b.js("(() => { const x = document.querySelector('[data-pick-clear=%s]'); if (x && !document.getElementById('jaringan-%s-chip').hidden) x.click();"
         " const i = document.getElementById('jaringan-%s'); i.hidden = false; i.value = %s; i.dispatchEvent(new Event('input', {bubbles: true})); })()"
         % (side, side, side, json.dumps(q)))
    if not b.wait_for("document.querySelectorAll('#jaringan-%s-list [role=option]').length > %d" % (side, idx), 10):
        return False
    b.js("document.querySelectorAll('#jaringan-%s-list [role=option]')[%d].dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))" % (side, idx))
    b.drain(0.5)
    return True


def sheet_text(b: "Browser") -> str:
    return b.js("document.getElementById('jaringan-drawer').innerText") or ""


def discover(app: "App") -> dict:
    """A (the default seed), and a Z that a path of >= 2 hops joins to A, preferably one ownership and one news hop."""
    ego = app.get("/api/jaringan/ego", w="12m", n=300)
    nodes = ego["nodes"]
    seed = ego["seed"]
    name = dict(zip(nodes["id"], nodes["name"]))
    best, best_score = None, -1
    for z in nodes["id"][1:200]:
        d = app.get("/api/jaringan/path", a=seed, z=z, w="12m")
        if d.get("status") == "no_clean_path" or len(d.get("hops", [])) < 2:
            continue
        if not any(r["id"] == z for r in app.get("/api/jaringan/entities", q=name[z])):
            continue                       # Z must be findable through the search box
        kinds = {h.get("kind") == "ownership" for h in d["hops"]}
        cand = {"a": seed, "a_name": name[seed], "z": z, "z_name": name[z], "hops": len(d["hops"]), "mixed": len(kinds) == 2}
        score = (2 if cand["mixed"] else 0) + (1 if cand["hops"] <= 4 else 0)
        if score > best_score:
            best, best_score = cand, score
        if best_score == 3:
            break
    if best is None:
        raise SystemExit("no A to Z path of >= 2 hops found in the default ego graph")
    return best


def run_page(b: "Browser", app: "App", rep: Report, plan: dict) -> None:
    print("AC2: the page, searched, tapped, grown, filtered, pathed and reloaded in a clean profile")
    for (w, h) in VIEWPORTS:
        tag = f"{w}x{h}"
        viewport(b, w, h)
        b.open(f"{app.base}/jaringan?lang=id")
        ok = wait_ready(b)
        rep.check(f"[{tag}] page loads and fetches the ego graph", ok)
        if not ok:
            continue
        st0 = state(b)
        b.wait_for("window.JaringanPage.stats() && window.JaringanPage.stats().ticks > 5", 60)
        rep.check(f"[{tag}] 3D map is up with a default seed", not st0["fell"] and st0["view"] == "3d" and st0["seed"] is not None and len(st0["nodes"]) >= 20,
                  f"{len(st0['nodes'])} nodes, seed {st0['seed']}")
        rep.check(f"[{tag}] stage is painted", lit(b, "#jaringan3d-stage") > 0.001, f"{lit(b, '#jaringan3d-stage') * 100:.2f}% lit")

        # 1. search a name
        found = pick_by_search(b, app, "a", plan["a"], plan["a_name"])
        b.drain(1.0)
        ok = found and wait_ready(b)
        st1 = state(b)
        rep.check(f"[{tag}] search: typing {plan['a_name'][:6]!r} and choosing the hit sets A and reloads the map",
                  bool(ok) and st1["a"] == plan["a"] and st1["n"] == 150, f"a={st1['a']} n={st1['n']}")

        # 2. tap a node
        before = sheet_text(b)
        tapped = tap_a_node(b, st1, prefer=plan["a"])
        st2 = state(b)
        rep.check(f"[{tag}] tap focuses a node and the sheet shows it", tapped > 0 and st2["sel"] == tapped and sheet_text(b) != before,
                  f"tapped {tapped}, selected {st2['sel']}")

        # 3. the proof cards of an ownership link and of a news link of the tapped node, as sheet text
        def link_proof(kind):
            raw = b.js("""(async () => { const kind = %s;
              const btn = Array.from(document.querySelectorAll('#jaringan-proof .jaringan-link-btn')).find(x => kind === 'own' ? /KSEI/.test(x.textContent) : !/KSEI/.test(x.textContent));
              if (!btn) return JSON.stringify(null);
              btn.click();
              const box = document.querySelector('#jaringan-proof .jaringan-linkproof');
              for (let i = 0; i < 80 && !box.querySelector('.jaringan-card'); i++) await new Promise(r => setTimeout(r, 200));
              const outlets = new Set(Array.from(box.querySelectorAll('.jaringan-proofs small')).map(s => s.textContent.trim().split(' \\u00b7 ')[0]));
              return JSON.stringify({text: box.innerText, outlets: Array.from(outlets)}); })()""" % json.dumps(kind))
            return json.loads(raw) if raw else None
        own, nws = link_proof("own"), link_proof("news")
        rep.check(f"[{tag}] an ownership link shows stake and date", bool(own) and bool(re.search(r"\d+(?:[.,]\d+)?\s*%", own["text"]))
                  and bool(re.search(r"\d{4}-\d{2}-\d{2}", own["text"])), (own or {}).get("text", "the tapped node has no ownership link")[:110].replace("\n", " "))
        rep.check(f"[{tag}] a news link shows >= 2 outlets", bool(nws) and len(nws["outlets"]) >= 2, str((nws or {}).get("outlets", "the tapped node has no news link")))

        # 4. grow to 300
        n_before = len(state(b)["nodes"])
        b.js("document.getElementById('jaringan-grow').click()")
        b.wait_for("window.JaringanPage.state().n === 300 && window.JaringanPage.state().nodes.length > %d" % n_before, 60)
        st3 = state(b)
        rep.check(f"[{tag}] grow: 150 -> 300 nodes", st3["n"] == 300 and len(st3["nodes"]) > n_before, f"{n_before} -> {len(st3['nodes'])}")

        # 5. layer and colour
        links_all = st3["links"]
        b.js("document.querySelector('button[data-layer=own]').click()")
        b.drain(0.8)
        st4 = state(b)
        b.js("document.querySelector('button[data-layer=news]').click()")
        b.drain(0.8)
        st5 = state(b)
        b.js("document.querySelector('button[data-color=cluster]').click()")
        b.drain(0.5)
        st6 = state(b)
        rep.check(f"[{tag}] layer pills change the map", st4["layer"] == "own" and st5["layer"] == "news" and len({links_all, st4["links"], st5["links"]}) >= 2,
                  f"links all={links_all} own={st4['links']} news={st5['links']}")
        rep.check(f"[{tag}] colour toggle sets cluster colours", st6["color"] == "cluster" and lit(b, "#jaringan3d-stage") > 0.001)

        # 6. path A -> Z and its hops
        okz = pick_by_search(b, app, "z", plan["z"], plan["z_name"])
        got = b.wait_for("window.JaringanPage.state().hops >= 2", 90)
        sp = state(b)
        rep.check(f"[{tag}] path: Z chosen by search gives a path of >= 2 hops", bool(okz and got), f"hops={sp['hops']} status={sp['pathStatus']}")
        steps, texts = [], []
        for k in range(1, sp["hops"] + 1):
            b.js("document.getElementById('jaringan-hop-next').click()")
            b.wait_for("window.JaringanPage.state().hop === %d && document.querySelector('#jaringan-proof .jaringan-card')" % k, 30)
            b.drain(0.6)
            s = state(b)
            steps.append((tuple(s["path"]), s["sel"]))
            texts.append(b.js("document.getElementById('jaringan-proof').innerText"))
        rep.check(f"[{tag}] each hop step changes the map and the sheet", len(set(steps)) == len(steps) and len(set(texts)) == len(texts) and all(texts),
                  f"{len(set(steps))} distinct map states, {len(set(texts))} distinct cards of {len(steps)}")
        final = state(b)
        hop_lines = sheet_text(b)
        rep.check(f"[{tag}] the sheet has the hop text and the disclaimers", "disebut bersama" in hop_lines.lower() and "KSEI" in hop_lines)

        # 7. the URL reproduces it in a clean profile
        url = b.js("location.href")
        other = Browser()
        try:
            viewport(other, w, h)
            other.open(url)
            ok = wait_ready(other)
            other.wait_for("window.JaringanPage.state().pathStatus !== null", 90)
            other.drain(1.5)
            again = state(other) if ok else {}
        finally:
            other.close()
        keys = ("a", "z", "w", "n", "layer", "color", "hop", "view", "nodes", "path")
        diff = [k for k in keys if again.get(k) != final.get(k)]
        rep.check(f"[{tag}] clean-profile reload gives the same nodes, layer, colour, path and hop", ok and not diff,
                  "same " + url.split("/jaringan")[1][:90] if not diff else f"differs in {diff}")
        errs = page_errors(b)
        rep.check(f"[{tag}] 0 console errors", not errs, "; ".join(errs[:3]))
        foreign = foreign_hosts(b, app.base)
        rep.check(f"[{tag}] 0 requests to another host", not foreign, "; ".join(foreign[:3]))


BLOCK_BUNDLE = "jaringan3d.js"


def run_page_faults(b: "Browser", app: "App", rep: Report, plan: dict) -> None:
    print("AC3: the page when 3D cannot run, and with reduced motion")
    seed = plan["a"]
    for (w, h) in VIEWPORTS:
        tag = f"{w}x{h}"
        viewport(b, w, h)
        for fault in ("webgl2-off", "context-lost", "bundle-blocked", "reduced-motion"):
            b.call("Network.setBlockedURLs", urls=[f"*{BLOCK_BUNDLE}*"] if fault == "bundle-blocked" else [])
            b.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce" if fault == "reduced-motion" else "no-preference"}])
            b.open(f"{app.base}/jaringan?lang=id&a={seed}&z={plan['z']}", NO_WEBGL2 if fault == "webgl2-off" else "")
            ok = wait_ready(b)
            if fault == "context-lost" and ok:
                b.wait_for("window.JaringanPage.stats() && window.JaringanPage.stats().ticks > 3", 60)
                b.js("(() => { const c = document.querySelector('#jaringan3d-stage canvas'); const e = c.getContext('webgl2').getExtension('WEBGL_lose_context'); e.loseContext(); })()")
                b.wait_for("window.JaringanPage.state().fell", 15)
            elif fault != "reduced-motion":
                b.wait_for("window.JaringanPage.state().fell", 20)
            b.drain(1.5)
            st = state(b)
            label = f"[{tag}] {fault}"
            rep.check(f"{label}: page loads", ok)
            if fault != "reduced-motion":
                painted = canvas2d_painted(b)
                notice = b.js("(() => { const n = document.getElementById('jaringan-notice'); return n && !n.hidden ? n.innerText : ''; })()") or ""
                rep.check(f"{label}: painted #jaringan-canvas", bool(painted) and painted["visible"] and painted["painted"] > 50 and painted["colours"] >= 2,
                          str(painted))
                rep.check(f"{label}: same seed ({seed})", st["a"] == seed and st["seed"] == seed, f"a={st['a']} seed={st['seed']}")
                rep.check(f"{label}: one-line notice", notice == NOTICE["id"] and "\n" not in notice, repr(notice[:60]))
            else:
                stats = b.js("JSON.stringify(window.JaringanPage.stats())")
                stats = json.loads(stats) if stats else {}
                b.drain(1.0)
                stats2 = json.loads(b.js("JSON.stringify(window.JaringanPage.stats())") or "{}")
                rep.check(f"{label}: still a 3D map", not st["fell"] and st["view"] == "3d" and bool(stats) and not stats.get("fallback") and lit(b, "#jaringan3d-stage") > 0.001)
                rep.check(f"{label}: the map holds still", stats.get("reducedMotion") is True and abs(stats["yaw"] - stats2["yaw"]) < 1e-9,
                          f"yaw {stats.get('yaw')} -> {stats2.get('yaw')}")
            # the sheet works: three heights and the path text
            heights = []
            for size in ("half", "full", "peek"):
                b.js("document.querySelector('#jaringan-drawer [data-sheet=%s]').click()" % size)
                b.drain(0.2)
                heights.append(b.js("document.getElementById('jaringan-drawer').dataset.sheetState"))
            b.wait_for("window.JaringanPage.state().hops >= 1", 60)
            b.js("document.querySelector('#jaringan-drawer [data-sheet=half]').click()")
            text = sheet_text(b)
            rep.check(f"{label}: the sheet opens at 3 heights and shows the path", heights == ["half", "full", "peek"] and "KSEI" in text and len(text) > 80,
                      f"{heights}, {len(text)} chars")
            errs = page_errors(b, allow_blocked=(fault == "bundle-blocked"))
            rep.check(f"{label}: 0 console errors" + (" besides the blocked request" if fault == "bundle-blocked" else ""), not errs, "; ".join(errs[:3]))
    b.call("Network.setBlockedURLs", urls=[])
    b.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])




def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # card text holds arrows and dots
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", action="store_true", help="SYS-355 AC4 (with --faults: AC5 instead)")
    ap.add_argument("--page", action="store_true", help="SYS-356 AC2 (with --faults: AC3 instead): the real /jaringan page")
    ap.add_argument("--faults", action="store_true", help="WebGL2 missing, context lost, worker failure (--engine) or "
                    "WebGL2 off, lost context, blocked bundle, reduced motion (--page)")
    args = ap.parse_args()
    if not args.engine and not args.page:
        ap.error("pass --engine or --page")
    for name in ("jaringan3d.js", "jaringan3d.worker.js"):
        if not os.path.exists(os.path.join(STATIC, name)):
            raise SystemExit(f"{name} is missing: npm --prefix frontend/jaringan3d run build")
    rep = Report()
    if args.page:
        app = App()
        print(f"private app {app.base} (never :8000), reading {app.dir} read-only; Chrome headless with a throwaway profile")
        spend_before = web_spend_today()
        browser = None
        try:
            plan = discover(app)
            print(f"A = {plan['a_name']} ({plan['a']}), Z = {plan['z_name']} ({plan['z']}), {plan['hops']} hops, mixed layers: {plan['mixed']}")
            browser = Browser()
            (run_page_faults if args.faults else run_page)(browser, app, rep, plan)
        finally:
            if browser:
                browser.close()
            app.close()
        spend_after = web_spend_today()
        rep.check("api_usage_log did not move ($0.00)", spend_before is not None and spend_before == spend_after,
                  f"before={spend_before} after={spend_after}")
    else:
        srv = Server()
        print(f"private server {srv.base} (never :8000); Chrome headless with a throwaway profile")
        browser = Browser()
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
