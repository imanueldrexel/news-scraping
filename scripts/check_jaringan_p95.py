#!/usr/bin/env python3
"""SYS-346 AC3 (#719, ADR-055): cold p95 of the /jaringan JSON APIs on a private ephemeral server, and zero ML modules.

Times, over real HTTP and the production DB read-only:
  * /api/jaringan/slice for 1m, 12m and all, N runs each. Every run asks for a different `limit`, so each one is a
    response-cache miss that rebuilds the slice (and reads names from Postgres); the window's own first touch (the
    .npz load) is timed on its own and held to FIRST_TOUCH_BUDGET_MS;
  * /api/jaringan/path for N random A-Z pairs of the 12m window (each pair asked once per language, so every
    request is a cache miss that runs Dijkstra + Yen + the Shield C proof query).
SYS-354 (#728): also the ego graph `/api/jaringan/ego?a=<seed>&n=N` at n = 150, 300, 1000 and 2000 (every run a different
seed, so each is a response-cache miss), the n=150 body as it travels (gzip, <= 15 KB), and `/api/jaringan/proof` on
20 random links of those graphs.
Pass: p95 < 200 ms for each, and none of torch / onnxruntime / sentence_transformers / sklearn / transformers /
faiss in the server process (checked through a launcher-only route; the app itself is untouched).

    venv\\Scripts\\python.exe scripts/check_jaringan_p95.py --runs 20 --lang both

It never touches 127.0.0.1:8000 (the owner's server): it binds a free port and kills only its own process tree.
Needs data/general_network/*.npz (scripts/build_general_network.py); `--dir` points the server and the sampler at another
directory (SYS-351: a rebuilt network under test).
"""
import argparse
import gzip
import json
import os
import random
import subprocess
import sys
import time
import urllib.request
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"), override=True)   # before any newscrawler import: settings read the env at import

import check_svg_surfaces_p95 as base  # noqa: E402  (its helpers: free port, health wait, p95, process-tree kill)
from newscrawler.core import general_network as gn  # noqa: E402

OWNER_PORT = 8000
BUDGET_MS = 200.0
FIRST_TOUCH_BUDGET_MS = 1000.0
DEFAULT_RUNS = 20
NETWORK_DIR = os.path.join(ROOT, "data", "general_network")
EGO_SIZES = (150, 300, 1000, 2000)
PROOF_LINKS = 20
EGO_GZIP_MAX_BYTES = 15 * 1024
ML_MODULES = ("torch", "onnxruntime", "sentence_transformers", "sklearn", "transformers", "faiss")
LAUNCHER = (
    "import sys, uvicorn\n"
    "from newscrawler.web.app import app\n"
    "ML = %r\n"
    "app.add_api_route('/__ml_modules', lambda: sorted({m.split('.')[0] for m in sys.modules} & set(ML)))\n"
    "uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[1]), log_level='warning')\n" % (ML_MODULES,)
)


def _get_json(url: str, lang: str, timeout: float = 20.0):
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers={"Cookie": "ns2_lang=" + lang, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        status = resp.status
    return status, body, (time.perf_counter() - t0) * 1000.0


def _get_gzip(url: str, lang: str, timeout: float = 30.0):
    """(status, body, ms, bytes on the wire, content-encoding): the request a browser makes, `Accept-Encoding: gzip`."""
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers={"Cookie": "ns2_lang=" + lang, "Accept": "application/json",
                                               "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        encoding = resp.headers.get("Content-Encoding", "")
        status = resp.status
    text = gzip.decompress(raw) if encoding == "gzip" else raw
    body = json.loads(text.decode("utf-8"))
    return status, body, (time.perf_counter() - t0) * 1000.0, len(raw), encoding


def random_seeds(net: gn.GeneralNetwork, n: int, seed: int = 354):
    """n distinct non-mega entities with at least 5 neighbours, so every ego graph has something to grow."""
    rng = random.Random(seed)
    usable = [int(net.entity_id[i]) for i in range(len(net.entity_id))
              if not net.mega[i] and net.degree[i] >= 5 and net.type[i] != gn.TYPE_CODES["LOCATION"]]
    rng.shuffle(usable)
    return usable[:n]


def start_server(port: int):
    if port == OWNER_PORT:
        raise SystemExit("REFUSED: never bind the owner port :%d" % OWNER_PORT)
    env = dict(os.environ, RAG_WARM_AT_STARTUP="0", JARINGAN_NETWORK_DIR=NETWORK_DIR)
    py = os.path.join(ROOT, "venv", "Scripts", "python.exe")
    proc = subprocess.Popen([py if os.path.exists(py) else sys.executable, "-c", LAUNCHER, str(port)], cwd=ROOT,
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = "http://127.0.0.1:%d" % port
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("launcher exited early with code %s" % proc.returncode)
        try:
            if base._fetch(url + "/api/health", timeout=3.0)[0] == 200:
                return proc, url
        except Exception:
            time.sleep(0.3)
    base._stop_process_tree(proc)
    raise RuntimeError("server on %s was not ready within 60 s" % url)


def random_pairs(net: gn.GeneralNetwork, n: int, seed: int = 346):
    """n distinct (a, z) entity pairs 3-5 hops apart through non-mega nodes, so most need a hidden path."""
    rng = random.Random(seed)
    usable = [i for i in range(len(net.entity_id)) if not net.mega[i] and net.degree[i] >= 2]
    pairs, seen = [], set()
    attempts = 0
    while len(pairs) < n and attempts < 20000 and usable:
        attempts += 1
        src = rng.choice(usable)
        depth, queue = {src: 0}, deque([src])
        far = []
        while queue and len(depth) < 4000:
            u = queue.popleft()
            if depth[u] >= 5:
                continue
            for p in range(int(net.indptr[u]), int(net.indptr[u + 1])):
                v = int(net.dst[p])
                if v not in depth and not net.mega[v]:
                    depth[v] = depth[u] + 1
                    queue.append(v)
                    if depth[v] >= 3:
                        far.append(v)
        if far:
            z = rng.choice(far)
            key = (int(net.entity_id[src]), int(net.entity_id[z]))
            if key not in seen:
                seen.add(key)
                pairs.append(key)
    return pairs


def _ego_and_proof(url: str, langs, seeds, args, rows) -> bool:
    """Times `ego` at each size and `/proof` on random links; appends (name, lang, times) rows; False on any failure."""
    ok = True
    links = []
    for size in EGO_SIZES:
        for lang in langs:
            times = []
            for k, seed in enumerate(seeds):
                st, body, ms, wire, enc = _get_gzip("%s/api/jaringan/ego?a=%d&n=%d&w=12m" % (url, seed, size), lang)
                if st != 200 or not body.get("available") or not body["nodes"]["id"]:
                    print("FAIL ego a=%d n=%d [%s]: HTTP %s available=%s nodes=%d" % (
                        seed, size, lang, st, body.get("available"), len(body["nodes"]["id"])))
                    return False
                times.append(ms)
                if size == EGO_SIZES[0] and lang == langs[0]:
                    links += [(body["links"]["a"][i], body["links"]["b"][i]) for i in range(len(body["links"]["a"]))]
                    if k == 0:
                        ok &= enc == "gzip"
            rows.append(("ego n=%d" % size, lang, times))
    sizes = []
    for seed in seeds:
        st, body, ms, wire, enc = _get_gzip("%s/api/jaringan/ego?a=%d&n=150&w=12m" % (url, seed), langs[0])
        sizes.append((wire, len(body["nodes"]["id"]), enc))
    biggest = max(sizes)
    print("ego n=150 body on the wire (gzip): max %d bytes (%.1f KB) over %d seeds, content-encoding=%s; budget <= %d KB" % (
        biggest[0], biggest[0] / 1024.0, len(sizes), biggest[2] or "none", EGO_GZIP_MAX_BYTES // 1024))
    ok &= biggest[0] <= EGO_GZIP_MAX_BYTES and biggest[2] == "gzip"
    rng = random.Random(354)
    picked = rng.sample(sorted(set(links)), min(PROOF_LINKS, len(set(links))))
    for lang in langs:
        times, statuses = [], {}
        for a, b in picked:
            st, body, ms, _, _ = _get_gzip("%s/api/jaringan/proof?a=%d&b=%d&w=12m" % (url, a, b), lang)
            if st != 200:
                print("FAIL proof %d-%d [%s]: HTTP %s" % (a, b, lang, st))
                return False
            statuses[body["status"]] = statuses.get(body["status"], 0) + 1
            times.append(ms)
        print("proof statuses [%s]: %s" % (lang, dict(sorted(statuses.items()))))
        rows.append(("proof %d random links" % len(picked), lang, times))
    return ok and len(picked) == PROOF_LINKS


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="SYS-346 AC3: /jaringan cold p95 and zero ML modules")
    ap.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="timed requests per slice window and path pairs")
    ap.add_argument("--lang", choices=("en", "id", "both"), default="both", help="UI language of the requests")
    ap.add_argument("--budget-ms", type=float, default=BUDGET_MS)
    ap.add_argument("--dir", default=None, help="network directory to serve and sample (SYS-351; default data/general_network)")
    args = ap.parse_args(argv)
    global NETWORK_DIR
    if args.dir:
        NETWORK_DIR = os.path.abspath(args.dir)
    langs = ("en", "id") if args.lang == "both" else (args.lang,)

    net = gn.load_window(NETWORK_DIR, "12m")
    if net is None:
        print("FAIL: %s has no 12m.npz; run scripts/build_general_network.py first" % NETWORK_DIR)
        return 2
    pairs = random_pairs(net, args.runs)
    if len(pairs) < args.runs:
        print("FAIL: only %d of %d random A-Z pairs found" % (len(pairs), args.runs))
        return 2

    proc = None
    try:
        proc, url = start_server(base._free_port())
        print("ephemeral server ready: %s (pid=%d; :%d untouched)" % (url, proc.pid, OWNER_PORT))
        ok = True
        rows = []

        for window in ("1m", "12m", "all"):
            st, body, ms = _get_json("%s/api/jaringan/slice?w=%s&limit=299" % (url, window), langs[0])
            print("first touch slice %-3s: %.1f ms (npz load + query; budget < %.0f ms)" % (window, ms, FIRST_TOUCH_BUDGET_MS))
            ok &= st == 200 and ms < FIRST_TOUCH_BUDGET_MS
            for lang in langs:
                times = []
                for i in range(args.runs):
                    st, body, ms = _get_json("%s/api/jaringan/slice?w=%s&limit=%d" % (
                        url, window, 300 + i), lang)
                    if st != 200 or not body.get("available") or not body.get("nodes"):
                        print("FAIL slice %s [%s]: HTTP %s available=%s nodes=%d" % (
                            window, lang, st, body.get("available"), len(body.get("nodes", []))))
                        return 1
                    times.append(ms)
                rows.append(("slice %s" % window, lang, times))

        statuses = {}
        for lang in langs:
            times = []
            for a, z in pairs:
                st, body, ms = _get_json("%s/api/jaringan/path?a=%d&z=%d&w=12m" % (url, a, z), lang)
                if st != 200:
                    print("FAIL path %d->%d [%s]: HTTP %s" % (a, z, lang, st))
                    return 1
                statuses[body["status"]] = statuses.get(body["status"], 0) + 1
                times.append(ms)
            rows.append(("path %d random A-Z" % len(pairs), lang, times))
        print("path statuses over %d requests: %s" % (len(pairs) * len(langs), dict(sorted(statuses.items()))))

        for name, lang, times in rows:
            p = base.p95(times)
            print("%-22s [%s] (%d runs): p50=%.1f ms p95=%.1f ms max=%.1f ms" % (
                name, lang, len(times), base.p50(times), p, max(times)))
            ok &= p < args.budget_ms

        ok &= _ego_and_proof(url, langs, random_seeds(net, args.runs), args, rows)
        for name, lang, times in rows[-(len(EGO_SIZES) + 1) * len(langs):]:
            p = base.p95(times)
            print("%-22s [%s] (%d runs): p50=%.1f ms p95=%.1f ms max=%.1f ms" % (
                name, lang, len(times), base.p50(times), p, max(times)))
            ok &= p < args.budget_ms

        mods = json.loads(urllib.request.urlopen(url + "/__ml_modules", timeout=10).read().decode())
        print("ML modules loaded in the server process: %s" % (", ".join(mods) if mods else "0 (none)"))
        ok &= not mods
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        base._stop_process_tree(proc)


if __name__ == "__main__":
    sys.exit(main())
