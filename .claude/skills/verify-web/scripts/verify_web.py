#!/usr/bin/env python3
r"""OPS-68 (#614): launch, doctor, drive and tear down a private copy of the web UI.

Every command runs from the repo root with the venv interpreter:

    venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py smoke
    venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py launch [--warm] [--port N]
    venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py doctor
    venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py drive entitas [--query NAME]
    venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py drive home
    venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py drive search --question "..."
    venv\Scripts\python.exe .claude\skills\verify-web\scripts\verify_web.py cleanup

`launch` writes reports/verify-web/.instance.json; doctor/drive/cleanup read it, so
they always act on the instance this script started and never on the owner's
server on 127.0.0.1:8000. Evidence goes to reports/verify-web/<timestamp>/ and is
never deleted by cleanup. Exit 0 = every step ok, 1 = a step failed, 2 = refused.
"""
import argparse
import datetime as dt
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

REPO = Path(__file__).resolve().parents[4]
EVIDENCE_ROOT = REPO / "reports" / "verify-web"
STATE_FILE = EVIDENCE_ROOT / ".instance.json"
OWNER_PORT = 8000
READY_TIMEOUT_S = 120
PYTHON = REPO / "venv" / "Scripts" / "python.exe"

sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO / ".env")

import psutil  # noqa: E402
import requests  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402


# ── instance state ───────────────────────────────────────────────────────────

def _git_head() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True,
                          text=True).stdout.strip()


def _listener_pid(port: int) -> Optional[int]:
    for c in psutil.net_connections(kind="tcp"):
        if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port:
            return c.pid
    return None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _load_state() -> dict:
    if not STATE_FILE.exists():
        sys.exit(f"REFUSED: no {STATE_FILE.relative_to(REPO)}; run `launch` first")
    return json.loads(STATE_FILE.read_text(encoding="utf-8"))


def _new_run_dir() -> Path:
    d = EVIDENCE_ROOT / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    return d


# ── evidence ─────────────────────────────────────────────────────────────────

class Recorder:
    """One transcript line per request, the body saved beside it, one verdict per step."""

    def __init__(self, run_dir: Path):
        self.run_dir = run_dir
        transcript = run_dir / "transcript.jsonl"
        # `drive` after `launch` appends to the same run: keep numbering bodies after the last one.
        self.n = len(transcript.read_text(encoding="utf-8").splitlines()) if transcript.exists() else 0
        self.steps = []
        self.http = requests.Session()

    def request(self, method: str, url: str, slug: str, hx: bool = False, **kw) -> requests.Response:
        self.n += 1
        headers = {"HX-Request": "true"} if hx else {}
        t0 = time.monotonic()
        r = self.http.request(method, url, headers=headers, timeout=300, **kw)
        ms = round((time.monotonic() - t0) * 1000)
        body_name = f"{self.n:02d}-{slug}.{'json' if 'json' in r.headers.get('content-type', '') else 'html'}"
        (self.run_dir / body_name).write_text(r.text, encoding="utf-8")
        with open(self.run_dir / "transcript.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"n": self.n, "method": method, "url": url, "hx": hx,
                                "form": kw.get("data"), "status": r.status_code, "ms": ms,
                                "body": body_name}, ensure_ascii=False) + "\n")
        return r

    def step(self, name: str, ok: bool, detail: str) -> bool:
        self.steps.append({"step": name, "ok": bool(ok), "detail": detail})
        print(f"[{'ok' if ok else 'FAIL'}] {name}: {detail}")
        return bool(ok)

    def verdict(self, extra: Optional[dict] = None) -> bool:
        ok = bool(self.steps) and all(s["ok"] for s in self.steps)
        payload = {"ok": ok, "git_head": _git_head(), "steps": self.steps, **(extra or {})}
        (self.run_dir / "verdict.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                                                   encoding="utf-8")
        print(f"verdict: {'PASS' if ok else 'FAIL'} -> {(self.run_dir / 'verdict.json').relative_to(REPO)}")
        return ok


def _web_spend_today() -> Optional[tuple]:
    """(calls, cost) the web UI logged today: a read-only journey must not move it."""
    import psycopg2
    try:
        conn = psycopg2.connect(host=os.getenv("POSTGRES_DB_HOST", "localhost"),
                                port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
                                user=os.getenv("POSTGRES_DB_USER", "postgres"),
                                password=os.getenv("POSTGRES_DB_PASS", "postgres"),
                                dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"), connect_timeout=5)
    except Exception as e:  # noqa: BLE001 -- reported as a failed step by the caller
        print(f"spend check unavailable: {type(e).__name__}: {e}")
        return None
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COALESCE(SUM(call_count), 0), COALESCE(SUM(cost_usd), 0) FROM api_usage_log "
                        "WHERE api_name LIKE 'web:%%' AND log_date = CURRENT_DATE")
            calls, cost = cur.fetchone()
            return int(calls), float(cost)
    finally:
        conn.close()


# ── launch / doctor / cleanup ────────────────────────────────────────────────

def _network_dir_env() -> dict:
    """SYS-356: a worktree has neither data/general_network nor digests/ (neither is tracked). Point the private instance at
    the main checkout's copies, read-only, unless the variable is set or this checkout already has the data."""
    out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=REPO,
                         capture_output=True, text=True).stdout.strip()
    main = Path(out).parent if out else None
    env = {}
    if main and not os.environ.get("JARINGAN_NETWORK_DIR") and not (REPO / "data" / "general_network" / "12m.npz").exists() \
            and (main / "data" / "general_network" / "12m.npz").exists():
        env["JARINGAN_NETWORK_DIR"] = str(main / "data" / "general_network")
    if main and not os.environ.get("NEWSLETTER_DIGESTS_DIR") and not any((REPO / "digests").glob("*-edition.json")) \
            and any((main / "digests").glob("*-edition.json")):
        env["NEWSLETTER_DIGESTS_DIR"] = str(main / "digests")
    return env


def launch(port: Optional[int], warm: bool, run_dir: Optional[Path] = None) -> dict:
    if STATE_FILE.exists():
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if psutil.pid_exists(state["pid"]):
            sys.exit(f"REFUSED: an instance this script started is still up (pid {state['pid']}, "
                     f"port {state['port']}); run `cleanup` first")
        STATE_FILE.unlink()
    port = port or _free_port()
    if port == OWNER_PORT:
        sys.exit("REFUSED: port 8000 is the owner's server (OPS-61); pick another or omit --port")
    if _listener_pid(port) is not None:
        sys.exit(f"REFUSED: port {port} is already in use")
    run_dir = run_dir or _new_run_dir()
    env = dict(os.environ, RAG_WARM_AT_STARTUP="1" if warm else "0", PYTHONUNBUFFERED="1", **_network_dir_env())
    log = open(run_dir / "server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([str(PYTHON), "-m", "uvicorn", "newscrawler.web.app:app",
                             "--host", "127.0.0.1", "--port", str(port)],
                            cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    state = {"pid": proc.pid, "port": port, "base": f"http://127.0.0.1:{port}", "run_dir": str(run_dir),
             "git_head": _git_head(), "warm": warm, "started": dt.datetime.now().isoformat(timespec="seconds")}
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    deadline = time.monotonic() + READY_TIMEOUT_S
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            sys.exit(f"FAIL: uvicorn exited {proc.returncode} before it was ready; see {run_dir / 'server.log'}")
        try:
            r = requests.get(state["base"] + "/api/health", timeout=10)
            if r.status_code == 200 and r.json().get("status") == "ok":
                print(f"ready: {state['base']} (pid {proc.pid}, warm={warm}) evidence -> {run_dir}")
                return state
        except requests.RequestException:
            pass
        time.sleep(1)
    sys.exit(f"FAIL: {state['base']}/api/health not ok within {READY_TIMEOUT_S}s; run `cleanup`")


def doctor(rec: Recorder, state: dict) -> bool:
    ok = rec.step("instance alive", psutil.pid_exists(state["pid"]), f"pid {state['pid']}")
    owner = _listener_pid(state["port"])
    # venv\Scripts\python.exe is a launcher: the interpreter that binds the port is its child.
    ours = {state["pid"]}
    if psutil.pid_exists(state["pid"]):
        ours |= {c.pid for c in psutil.Process(state["pid"]).children(recursive=True)}
    ok &= rec.step("port owned by our process tree", owner in ours,
                   f"port {state['port']} listener pid {owner}, started pid {state['pid']}")
    head = _git_head()
    ok &= rec.step("same checkout as launch", head == state["git_head"],
                   f"launched at {state['git_head'][:10]}, HEAD now {head[:10]} (relaunch after a code change)")
    r = rec.request("GET", state["base"] + "/api/health", "health")
    body = r.json() if r.status_code in (200, 503) else {}
    ok &= rec.step("/api/health ok", r.status_code == 200 and body.get("status") == "ok",
                   f"HTTP {r.status_code} status={body.get('status')} articles={body.get('articles_indexed')} "
                   f"errors={body.get('errors') or body.get('error')}")
    ok &= rec.step("corpus not empty", (body.get("articles_indexed") or 0) > 0,
                   f"articles_indexed={body.get('articles_indexed')}")
    return ok


def cleanup(verbose: bool = True) -> bool:
    if not STATE_FILE.exists():
        if verbose:
            print("nothing to clean up: no instance state")
        return True
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    pid = state["pid"]
    tree = []
    if psutil.pid_exists(pid):
        root = psutil.Process(pid)
        tree = [root] + root.children(recursive=True)
        # Kill only the pid this script started, and its children; never by name.
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        # The interpreter that holds the port is the launcher's child; with --warm it
        # frees a few GB and exits after its parent.
        psutil.wait_procs(tree, timeout=30)
    deadline = time.monotonic() + 30
    while _listener_pid(state["port"]) is not None and time.monotonic() < deadline:
        time.sleep(0.5)
    gone = not any(psutil.pid_exists(p.pid) for p in tree) and not psutil.pid_exists(pid)
    port_free = _listener_pid(state["port"]) is None
    if gone and port_free:
        STATE_FILE.unlink()
    print(f"cleanup: pid {pid} gone={gone}, port {state['port']} free={port_free}; "
          f"evidence kept in {state['run_dir']}")
    return gone and port_free


# ── journeys ─────────────────────────────────────────────────────────────────

def drive_home(rec: Recorder, base: str) -> bool:
    r = rec.request("GET", base + "/", "home")
    soup = BeautifulSoup(r.text, "html.parser")
    form = soup.select_one("form#search-form")
    ok = rec.step("home renders", r.status_code == 200 and form is not None,
                  f"HTTP {r.status_code}, #search-form posts to {form.get('hx-post') if form else None}")
    hero = soup.select_one("#hero-heading")
    ok &= rec.step("hero line", hero is not None and bool(hero.get_text(strip=True)),
                   (hero.get_text(" ", strip=True)[:120] if hero else "missing #hero-heading"))
    portals = soup.select("#filter-source option")
    ok &= rec.step("portal filter populated", len(portals) > 1, f"{len(portals)} options in #filter-source")
    return ok


def drive_entitas(rec: Recorder, base: str, query: Optional[str]) -> bool:
    r = rec.request("GET", base + "/entitas", "entitas-landing")
    soup = BeautifulSoup(r.text, "html.parser")
    ok = rec.step("entitas landing", r.status_code == 200 and soup.select_one("#entity-q") is not None
                  and soup.select_one("#entity-results-box") is not None,
                  f"HTTP {r.status_code}, search box and results box present")
    cards = soup.select("a.entity-dir-card")
    if query is None:
        if not cards:
            return rec.step("rising directory", False, "no a.entity-dir-card on /entitas and no --query given")
        query = cards[0].select_one(".entity-dir-name").get_text(strip=True)
    rec.step("rising directory", True, f"{len(cards)} cards; searching for {query!r}")

    # What htmx sends while the reader types: GET /entitas?q=..&jenis= with HX-Request.
    r = rec.request("GET", base + "/entitas", "entitas-search-fragment", hx=True, params={"q": query, "jenis": ""})
    frag = BeautifulSoup(r.text, "html.parser")
    rows = frag.select("a.entity-row-link")
    ok &= rec.step("live search fragment", r.status_code == 200 and not frag.select_one("html") and bool(rows),
                   f"HTTP {r.status_code}, fragment with {len(rows)} a.entity-row-link")
    if not rows:
        return False
    names = [(a.get("href"), a.select_one(".entity-row-name").get_text(strip=True)) for a in rows]
    href, name = next(((h, n) for h, n in names if n.lower() == query.lower()), names[0])
    ok &= rec.step("query found by name", name.lower() == query.lower(), f"picked {name!r} at {href}")

    r = rec.request("GET", base + href, "entitas-page")
    page = BeautifulSoup(r.text, "html.parser")
    h1 = page.select_one("#entity-name")
    ok &= rec.step("entity page", r.status_code == 200 and h1 is not None and
                   h1.get_text(strip=True).lower() == name.lower(),
                   f"HTTP {r.status_code}, #entity-name={h1.get_text(strip=True) if h1 else None!r}")
    sections = [s for s in ("linimasa-section", "berita-section", "aktivitas-section", "rail-section", "ksei-section")
                if page.select_one(f"#{s}")]
    moments = page.select("li.timeline-moment")
    ok &= rec.step("dossier sections", "berita-section" in sections,
                   f"sections {sections}; {len(moments)} Linimasa moments on first page")

    more = page.select_one("li.timeline-more button[hx-get]")
    if more is None:
        rec.step("Linimasa load-more", True, "skipped: this entity has no second Linimasa page")
    else:
        r = rec.request("GET", base + more["hx-get"], "linimasa-next", hx=True)
        nxt = BeautifulSoup(r.text, "html.parser").select("li.timeline-moment")
        first_ids = {m.get("data-event-id") for m in moments}
        dup = [m.get("data-event-id") for m in nxt if m.get("data-event-id") in first_ids]
        ok &= rec.step("Linimasa load-more", r.status_code == 200 and bool(nxt) and not dup,
                       f"HTTP {r.status_code}, {len(nxt)} more moments, {len(dup)} repeated from page 1")
    return ok


def drive_search(rec: Recorder, base: str, question: str) -> bool:
    """Step one of a turn only: the reader's search box POST. The answer (step two,
    /api/answer/{turn_id}) spends LLM money and is never called here."""
    r = rec.request("POST", base + "/api/query/form", "query-form", hx=True,
                    data={"query": question, "topic": "", "source": "", "rentang": "", "date_from": "",
                          "date_to": "", "session_id": ""})
    frag = BeautifulSoup(r.text, "html.parser")
    turn = frag.select_one("[id^=turn-]")
    cards = [c for c in frag.select("[id^=src-]") if not c.get("id", "").startswith("src-h-")]
    ok = rec.step("turn rendered", r.status_code == 200 and turn is not None,
                  f"HTTP {r.status_code}, {turn.get('id') if turn else 'no turn'}")
    ok &= rec.step("source cards", bool(cards), f"{len(cards)} source cards")
    placeholder = frag.select_one("[hx-post^='/api/answer/']")
    rec.step("answer placeholder (not called)", placeholder is not None,
             f"{placeholder.get('hx-post') if placeholder else None} -- a browser would POST it on load")
    sid = frag.select_one("input[name=session_id]")
    ok &= rec.step("follow-up form carries a session", sid is not None and bool(sid.get("value")),
                   f"session_id={'set' if sid is not None and sid.get('value') else 'missing'}")
    return ok


def _drive(rec: Recorder, state: dict, journey: str, args) -> bool:
    before = _web_spend_today()
    if journey == "home":
        ok = drive_home(rec, state["base"])
    elif journey == "entitas":
        ok = drive_entitas(rec, state["base"], args.query)
    else:
        ok = drive_search(rec, state["base"], args.question)
    after = _web_spend_today()
    ok &= rec.step("no LLM spend", before is not None and before == after,
                   f"web:% api_usage_log today before={before} after={after}")
    return ok


# ── SYS-344: the ID | EN toggle, in a real browser ───────────────────────────

# SYS-347: 700x900 sits in the old 641-700px header-overlap band
_BASE_VIEWPORTS = ((1440, 900), (768, 1024), (375, 812))
VIEWPORTS = (*_BASE_VIEWPORTS, (700, 900))
THEMES = ("light", "dark")


def _discover_pages(rec: Recorder, base: str) -> list:
    """(label, path) of the 12 page kinds: /, /entitas, an entity, /grup, a group, /edisi, an edition, the
    four SVG surfaces and /jaringan (SYS-346). Ids come from the private instance's own links and a read-only id lookup."""
    pages = [("home", "/"), ("entitas", "/entitas")]

    def first_href(path: str, pattern: str) -> Optional[str]:
        r = rec.request("GET", base + path, "discover" + path.strip("/").replace("/", "-"))
        a = BeautifulSoup(r.text, "html.parser").select_one(f"a[href^='{pattern}']")
        return a.get("href") if a else None

    for label, index, prefix in (("entity", "/entitas", "/entitas/"), ("group", "/grup", "/grup/"),
                                 ("edition", "/edisi", "/edisi/20")):
        href = first_href(index, prefix)
        if label == "group":
            pages.append(("grup", "/grup"))
        if label == "edition":
            pages.append(("edisi", "/edisi"))
        if href:
            pages.append((label, href))
    sys.path.insert(0, str(REPO / "scripts"))
    import check_svg_surfaces_p95 as svg_ids   # read-only id lookup
    peta_eid, alur_eid, ev_id = svg_ids._discover_ids()
    pages += [("svg-peta-grup", f"/entitas/{peta_eid}/peta-grup"), ("svg-alur", f"/entitas/{alur_eid}/alur"),
              ("svg-spektrum", f"/peristiwa/{ev_id}/spektrum"), ("svg-media-peta", "/media/peta"),
              ("jaringan", "/jaringan")]
    return pages


PROBE_TOTALS = {"views": 0, "max_overflow_px": 0, "controls": 0, "controls_under_44": 0, "control_overlaps": 0,
                "nav_overlaps": 0, "label_collisions": 0, "console_errors": 0, "foreign_requests": 0,
                "csp_violations": 0,
                "unpainted_views": 0}


def _page_problems(m: dict, label: str, lang: str, w: int) -> list:
    """What one measured page (or /jaringan view) breaks: overflow, header, toggle, More menu, canvas, console, hosts."""
    problems = []
    if not m.get("ready"):
        problems.append("page did not finish loading")
    if m.get("overflow_px"):
        problems.append(f"overflow {m['overflow_px']}px")
    if m.get("overlaps"):
        problems.append("header overlap " + ", ".join(m["overlaps"]))
    if m.get("html_lang") != lang:
        problems.append(f"html lang={m.get('html_lang')}")
    tg = m.get("toggle")
    if not tg:
        problems.append("toggle not visible")
    elif w <= 640 and (tg["w"] < 44 or tg["h"] < 44):
        problems.append(f"mobile toggle {tg['w']:.0f}x{tg['h']:.0f} < 44x44")
    if m.get("toggle_active", "").lower() != lang:
        problems.append(f"active code {m.get('toggle_active')!r}")
    mo = m.get("more")
    if w <= 640 and not mo:
        problems.append("mobile More menu missing")
    elif mo:   # SYS-347: the overflow entry and what it opens
        t = mo["toggle"]
        if t["w"] < 44 or t["h"] < 44:
            problems.append(f"More toggle {t['w']:.0f}x{t['h']:.0f} < 44x44")
        small = [f"{i['w']:.0f}x{i['h']:.0f}" for i in mo["items"] if i["w"] < 44 or i["h"] < 44]
        if small or len(mo["items"]) < 2:
            problems.append(f"More menu items {small or len(mo['items'])}")
        if mo["overlaps"] or not mo["in_view"]:
            problems.append(f"More menu overlap {mo['overlaps']} in_view={mo['in_view']}")
    cv = m.get("canvas")
    if label != "jaringan" and cv and (cv.get("w", 0) <= 0 or cv.get("painted", 0) < 50 or cv.get("colours", 0) < 2):
        problems.append(f"canvas blank: {cv}")
    if m.get("console_errors"):
        problems.append("console: " + " | ".join(m["console_errors"][:2]))
    if m.get("csp_violations"):     # SYS-360: the report-only policy must have nothing to report
        problems.append("policy violations: " + ", ".join(m["csp_violations"][:2]))
    PROBE_TOTALS["csp_violations"] += len(m.get("csp_violations") or [])
    if m.get("foreign_requests"):   # SYS-360: nothing leaves the instance
        problems.append("foreign requests: " + ", ".join(m["foreign_requests"][:2]))
    PROBE_TOTALS["views"] += 1
    PROBE_TOTALS["max_overflow_px"] = max(PROBE_TOTALS["max_overflow_px"], m.get("overflow_px") or 0)
    PROBE_TOTALS["console_errors"] += len(m.get("console_errors") or [])
    PROBE_TOTALS["foreign_requests"] += len(m.get("foreign_requests") or [])
    return problems


def _jaringan_problems(m: dict, view: str) -> list:
    """SYS-356: the 3D stage (`#jaringan3d-stage`, view 3d) or the 2D canvas (`/jaringan?m=2d`) is painted; the map's
    visible controls are >= 44x44 and none overlaps another or the fixed `.mobile-nav`; the 3D labels never collide."""
    pr, problems = m.get("jaringan") or {}, []
    page = pr.get("page") or {}
    if not page.get("ready"):
        problems.append("the page script never became ready")
    if view == "3d":
        if page.get("fell"):
            problems.append(f"the 3D map fell back ({page.get('reason')})")
        if page.get("view") != "3d" or (m.get("stage_lit") or 0) <= 0.001:
            problems.append(f"3D stage not painted (lit={m.get('stage_lit')})")
        if pr.get("label_collisions"):
            problems.append(f"{pr['label_collisions']} label collisions")
            PROBE_TOTALS["label_collisions"] += pr["label_collisions"]
    else:
        cv = m.get("canvas")
        if page.get("view") != "2d" or not cv or cv.get("w", 0) <= 0 or cv.get("painted", 0) < 50 or cv.get("colours", 0) < 2:
            problems.append(f"2D canvas not painted: {cv}")
    if problems and any("not painted" in p or "fell back" in p for p in problems):
        PROBE_TOTALS["unpainted_views"] += 1
    if not pr.get("controls"):
        problems.append("no map control found")
    PROBE_TOTALS["controls"] += pr.get("controls") or 0
    if pr.get("small"):
        problems.append("controls under 44x44: " + ", ".join(pr["small"][:4]))
        PROBE_TOTALS["controls_under_44"] += len(pr["small"])
    if pr.get("overlaps"):
        problems.append("controls overlap: " + ", ".join(pr["overlaps"][:4]))
        PROBE_TOTALS["control_overlaps"] += len(pr["overlaps"])
    if pr.get("nav_overlaps"):
        problems.append("controls under the mobile nav: " + ", ".join(pr["nav_overlaps"][:4]))
        PROBE_TOTALS["nav_overlaps"] += len(pr["nav_overlaps"])
    return problems


def drive_lang(rec: Recorder, state: dict, langs: tuple) -> bool:
    """Every page kind in each language: HTTP first (status, <html lang>, one toggle), then Chrome at three
    viewports in light and dark: 0 px horizontal overflow, no header overlap, a mobile toggle >= 44x44,
    the mobile More menu (>= 44x44, no overlap), no console errors."""
    import cdp_layout
    base = state["base"]
    pages = _discover_pages(rec, base)
    ok = rec.step("page kinds discovered", len(pages) == 12, f"{len(pages)}: " + ", ".join(p for _, p in pages))
    for lang in langs:
        rec.http.cookies.set("ns2_lang", lang, domain="127.0.0.1")
        bad = []
        for label, path in pages:
            r = rec.request("GET", base + path, f"lang-{lang}-{label}")
            soup = BeautifulSoup(r.text, "html.parser")
            html_lang = (soup.find("html") or {}).get("lang")
            toggles = soup.select("[data-lang-toggle]")
            if r.status_code != 200 or html_lang != lang or len(toggles) != 1:
                bad.append(f"{path}: HTTP {r.status_code} html lang={html_lang} toggles={len(toggles)}")
        ok &= rec.step(f"[{lang}] {len(pages)} pages: 200, <html lang>, one toggle", not bad, "; ".join(bad) or "all match")
    rec.http.cookies.clear()

    try:
        browser = cdp_layout.Browser()
    except Exception as exc:   # noqa: BLE001
        return rec.step("Chrome available", False, f"{type(exc).__name__}: {exc}")
    try:
        for lang in langs:
            for theme in THEMES:
                for (w, h) in VIEWPORTS:
                    fails, cells = [], 0
                    for label, path in pages:
                        if label == "jaringan":     # SYS-356: the 3D stage and `?m=2d` are two views of one page kind
                            runs = [(f"{label} {path}" + ("" if v == "3d" else "?m=2d"), browser.measure_jaringan(base, lang, theme, w, h, v), v)
                                    for v in ("3d", "2d")]
                        else:
                            runs = [(f"{label} {path}", browser.measure(base + path, base, lang, theme, w, h), None)]
                        for name, m, view in runs:
                            cells += 1
                            problems = _page_problems(m, label, lang, w)
                            if view:
                                problems += _jaringan_problems(m, view)
                            if problems:
                                fails.append(f"{name}: " + "; ".join(problems))
                    ok &= rec.step(f"[{lang}/{theme}/{w}x{h}] {cells} views: 0px overflow, no header overlap, toggle ok, 3D and 2D "
                                   f"painted, controls >= 44x44 and apart, 0 label collisions, 0 console errors, 0 foreign requests, 0 policy violations",
                                   not fails, "; ".join(fails) or "clean")
    finally:
        browser.close()
    return ok


# ── main ─────────────────────────────────────────────────────────────────────


def smoke(args) -> int:
    owner_before = _listener_pid(OWNER_PORT)
    run_dir = _new_run_dir()
    rec = Recorder(run_dir)
    state = None
    ok = False
    try:
        state = launch(None, warm=False, run_dir=run_dir)
        ok = doctor(rec, state)
        args.query = getattr(args, "query", None)
        ok &= _drive(rec, state, "entitas", args)
        if getattr(args, "lang", None):
            langs = ("en", "id") if args.lang == "both" else (args.lang,)
            before = _web_spend_today()
            ok &= drive_lang(rec, state, langs)
            after = _web_spend_today()
            ok &= rec.step("no LLM spend (--lang run)", before is not None and before == after,
                           f"web:% api_usage_log today before={before} after={after}")
    finally:
        cleaned = cleanup(verbose=False)
        rec.step("cleanup", cleaned, "our pid gone and our port free")
        owner_after = _listener_pid(OWNER_PORT)
        rec.step("owner's :8000 untouched", owner_before == owner_after,
                 f"listener pid before={owner_before} after={owner_after}")
        ok = rec.verdict({"base": state["base"] if state else None, "owner_8000_pid": owner_before,
                          "jaringan_probe": dict(PROBE_TOTALS)}) and ok
    print(f"evidence: {run_dir}")
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("launch")
    sp.add_argument("--port", type=int)
    sp.add_argument("--warm", action="store_true", help="load MiniLM at start (needed by `drive search`)")
    sub.add_parser("doctor")
    sp = sub.add_parser("drive")
    sp.add_argument("journey", choices=["home", "entitas", "search"])
    sp.add_argument("--query", help="entitas: the entity name to search (default: first rising card)")
    sp.add_argument("--question", default="Bagaimana kinerja Bank Indonesia pekan ini?",
                    help="search: the question typed in the search box")
    sub.add_parser("cleanup")
    sp = sub.add_parser("smoke")
    sp.add_argument("--query")
    sp.add_argument("--lang", choices=("en", "id", "both"),
                    help="SYS-344: also drive every page kind in this UI language (both = en and id) in Chrome, "
                         "light and dark, at 1440x900, 768x1024, 700x900 and 375x812")
    args = p.parse_args(argv)

    if args.cmd == "launch":
        launch(args.port, args.warm)
        return 0
    if args.cmd == "cleanup":
        return 0 if cleanup() else 1
    if args.cmd == "smoke":
        return smoke(args)
    state = _load_state()
    rec = Recorder(Path(state["run_dir"]))
    if args.cmd == "doctor":
        ok = doctor(rec, state)
    else:
        ok = doctor(rec, state) and _drive(rec, state, args.journey, args)
    return 0 if rec.verdict({"base": state["base"]}) else 1


if __name__ == "__main__":
    sys.exit(main())
