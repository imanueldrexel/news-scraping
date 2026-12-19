#!/usr/bin/env python3
"""SYS-303 (#637) AC3/AC4: cold start, private commit and retrieve() latency of the cut-over web app.

Usage (repo root):
    venv\\Scripts\\python.exe scripts\\measure_rag_footprint.py                  (AC3)
    venv\\Scripts\\python.exe scripts\\measure_rag_footprint.py --during-crawl   (AC4)
    venv\\Scripts\\python.exe scripts\\measure_rag_footprint.py --compare-cards <rev> [--repo <path>]

Starts its own uvicorn on a free port (never the owner's :8000), sends the standalone parity
questions to POST /api/query/form (no session, so no rewrite and no LLM call), reads each query's
timing from that server's log, and kills the server. Postgres is read-only here and in the server.

AC3: cold start < 30 s with no FAISS load, private commit of the server's process tree <= 3 GiB after
query 100 and at the end, warm retrieve() p95 < 500 ms (the second pass; the first warms).
AC4 (--during-crawl): while a scheduled crawl holds the run lock and saves chunks, the dense path
(query encode + Qdrant search and vectors) of >= 100 queries has p99 < 200 ms. It only reads the lock.
SYS-307 (#644) AC5 (--compare-cards <rev>): the AC3 run, then the same questions against a second server
of `git archive <rev>` (after the first has stopped); every turn's top RAG_TOP_K cards must be identical.
It is not measured when a chunk was saved between the two, or the baseline answered without Qdrant.

Exit 0 = PASS, 1 = a bar was missed, 2 = not measured (refused, or a precondition does not hold).
"""
import argparse
import html
import importlib.util
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env", override=True)

import psutil  # noqa: E402
import requests  # noqa: E402
from sqlalchemy import text  # noqa: E402

from newscrawler.core.constants import RAG_TOP_K  # noqa: E402
from newscrawler.tools import run_lock  # noqa: E402

OWNER_PORT = 8000
COLD_START_MAX_S = 30.0
COMMIT_MAX_GIB = 3
WARM_P95_MAX_MS = 500
DENSE_P99_MAX_MS = 200
COMMIT_SAMPLE_AT = 100          # the queries after which the private commit is sampled
CRAWL_QUERIES = 144             # measured queries of --during-crawl; AC4 needs at least 100
READY_TIMEOUT_S = 180
REQUEST_TIMEOUT_S = 180
GIB = 1024 ** 3
READ_ONLY = "-c default_transaction_read_only=on"
# SYS-304: nothing logs this any more and `faiss_in_memory` is gone from /api/health. Both checks stay: they are
# a guard against a build that brings the FAISS path back, and test_sys303_acceptance pins them (AC3).
INDEX_LOAD_LINE = "Loading existing FAISS index"
LOG_ROOT = ROOT / "reports" / "rag_footprint"
QUERIES_PATH = ROOT / "reports" / "rag_latency" / "queries_v1.json"    # the frozen SYS-302 query set
REPLAY_PATH = ROOT / "scripts" / "experiments" / "replay_rag_answers.py"

Gate = Tuple[str, str, bool]


class NotMeasured(RuntimeError):
    """Refused, or a precondition does not hold: exit 2, never PASS or FAIL."""


class Retrieve(NamedTuple):
    ms: int
    dense: Optional[str]
    dense_ms: Optional[int]


# ── reading the server's log and process ─────────────────────────────────────

def parse_retrieves(log_text: str) -> List[Retrieve]:
    """One entry per `rag retrieve` line, in order."""
    found = []
    for match in re.finditer(r"rag retrieve ms=(\d+)\b([^\n]*)", log_text):
        rest = match.group(2)
        dense = re.search(r" dense=(\w+)", rest)
        dense_ms = re.search(r" dense_ms=(\d+)", rest)
        found.append(Retrieve(int(match.group(1)), dense.group(1) if dense else None,
                              int(dense_ms.group(1)) if dense_ms else None))
    return found


def percentile(values, pct: int):
    """Nearest rank: the ceil(pct% of n)-th smallest value."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct * len(ordered) / 100) - 1)]


def card_keys(page: str) -> List[str]:
    """The top RAG_TOP_K cards of a /api/query/form page, in order: each by its article link, which is
    unique in `sitemaps`, or by its title when it shows no link."""
    keys = []
    for block in page.split('<li class="card" ')[1:RAG_TOP_K + 1]:
        link = re.search(r'<a class="card-link" href="([^"]*)"', block)
        title = re.search(r'<p class="card-title">(.*?)</p>', block, re.S)
        keys.append(html.unescape(link.group(1)) if link
                    else "title:" + html.unescape(title.group(1).strip() if title else ""))
    return keys


@contextmanager
def archived_tree(rev: str, repo=None) -> Iterator[Path]:
    """`git archive <rev>` of `repo` (this tree) unpacked in a fresh temp directory, with this tree's .env:
    what the baseline server of --compare-cards runs from. Removed on exit."""
    source = Path(repo or ROOT)
    scratch = Path(tempfile.mkdtemp(prefix="rag-baseline-"))
    try:
        archive, tree = scratch / "tree.tar", scratch / "tree"
        made = subprocess.run(["git", "-C", str(source), "archive", "--format=tar", "-o", str(archive), rev],
                              capture_output=True, text=True)
        if made.returncode != 0:
            raise NotMeasured(f"git archive {rev} failed in {source} (from a scratch copy pass --repo <repository>):"
                              f" {made.stderr.strip()}")
        with tarfile.open(archive) as tar:
            tar.extractall(tree)
        if (ROOT / ".env").exists():
            shutil.copy2(ROOT / ".env", tree / ".env")
        yield tree
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def private_commit_bytes(pid: int) -> int:
    """Private commit (RSS where psutil has none) of `pid` and its children only: the venv's python.exe is a
    launcher whose child is the server, and the owner's :8000 must not be counted."""
    try:
        root = psutil.Process(pid)
        procs = [root, *root.children(recursive=True)]
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as e:
        # without the tree the launcher alone would read as a tiny server and pass
        raise NotMeasured(f"cannot read the server's process tree: {type(e).__name__}: {e}")
    total = 0
    for proc in procs:
        try:
            info = proc.memory_info()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as e:
            print(f"private commit: pid {proc.pid} not counted ({type(e).__name__})")
            continue
        total += int(getattr(info, "private", 0) or info.rss)
    return total


def listener_pid(port: int) -> Optional[int]:
    for conn in psutil.net_connections(kind="tcp"):
        if conn.status == psutil.CONN_LISTEN and conn.laddr and conn.laddr.port == port:
            return conn.pid
    return None


def pick_port(port: Optional[int]) -> int:
    if port is None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
    if port == OWNER_PORT:
        raise NotMeasured(f"port {OWNER_PORT} is the owner's server; omit --port or pick another")
    if listener_pid(port) is not None:
        raise NotMeasured(f"port {port} is already in use")
    return port


def kill_tree(pid: int) -> None:
    try:
        root = psutil.Process(pid)
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return
    try:
        children = root.children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        children = []               # the root is still killed
    procs = [*children, root]
    for proc in procs:
        try:
            proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    try:
        psutil.wait_procs(procs, timeout=30)
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        pass


class PrivateServer:
    """The uvicorn this run started, and nothing else; `root` is the tree it runs (this one)."""

    def __init__(self, port: int, log_path, root=None):
        self.port = port
        self.root = root
        self.last_page = ""
        self.base = f"http://127.0.0.1:{port}"
        self.log_path = Path(log_path)
        self.proc = None
        self._log = None

    def start(self) -> None:
        env = dict(os.environ, RAG_WARM_AT_STARTUP="1", PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8",
                   PGOPTIONS=READ_ONLY)
        self._log = open(self.log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "newscrawler.web.app:app",
                                      "--host", "127.0.0.1", "--port", str(self.port)],
                                     cwd=self.root or ROOT, env=env, stdout=self._log, stderr=subprocess.STDOUT)

    def exited(self) -> Optional[int]:
        return self.proc.poll()

    def health(self) -> Optional[dict]:
        try:
            return requests.get(self.base + "/api/health", timeout=REQUEST_TIMEOUT_S).json()
        except (requests.RequestException, ValueError):
            return None

    def query(self, form: dict) -> int:
        try:
            response = requests.post(self.base + "/api/query/form", data=form, timeout=REQUEST_TIMEOUT_S)
        except requests.RequestException:
            return 0
        self.last_page = response.text
        return response.status_code

    def log_text(self) -> str:
        return self.log_path.read_text(encoding="utf-8", errors="replace")

    def private_commit(self) -> int:
        return private_commit_bytes(self.proc.pid)

    def stop(self) -> None:
        try:
            if self.proc is not None:
                kill_tree(self.proc.pid)
        finally:
            if self._log is not None:
                self._log.close()


class Database:
    """The reads the gates need (PGOPTIONS makes the session read-only)."""

    def __init__(self):
        from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
        self.client = SQLAlchemyClient()

    def web_usage(self) -> Tuple[int, float]:
        """(calls, dollars) ever logged by the search page: the queries must not move it."""
        with self.client.get_session() as session:
            calls, cost = session.execute(text(
                "SELECT COALESCE(SUM(call_count), 0), COALESCE(SUM(cost_usd), 0) FROM api_usage_log "
                "WHERE api_name LIKE 'web:%'")).fetchone()
        return int(calls), float(cost)

    def max_chunk_id(self) -> int:
        with self.client.get_session() as session:
            return int(session.execute(text("SELECT COALESCE(MAX(chunk_id), 0) FROM chunks")).scalar())

    def sitemap_ids(self, links: List[str]) -> Dict[str, int]:
        with self.client.get_session() as session:
            rows = session.execute(text("SELECT link, sitemap_id FROM sitemaps WHERE link = ANY(:links)"),
                                   {"links": list(links)}).fetchall()
        return {row[0]: int(row[1]) for row in rows}


# ── the questions ────────────────────────────────────────────────────────────

class Turn(NamedTuple):
    kind: str
    label: str
    question: str
    filters: object
    history: tuple = ()


def _load_queries(path) -> List[dict]:
    import json
    with open(path, encoding="utf-8") as fh:
        queries = json.load(fh).get("queries")
    if not isinstance(queries, list) or not queries:
        raise NotMeasured(f"{path} needs a non-empty \"queries\" list")
    return queries


SYS302_REPLAY_COUNT = 14        # frozen SYS-302 parity prefix of replay_rag_answers.QUESTIONS (SYS-306 appended BNI)


def _load_replay_questions() -> List[dict]:
    spec = importlib.util.spec_from_file_location("replay_rag_answers", REPLAY_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return [dict(q) for q in mod.QUESTIONS[:SYS302_REPLAY_COUNT]]


def standalone_turns() -> list:
    """The SYS-302 parity set (frozen queries, filtered and unfiltered, plus the replay questions) without
    a history: the follow-ups would call the rewriter. SYS-304 moved this here from the retired parity script."""
    from newscrawler.web.filters import Filters

    queries = _load_queries(QUERIES_PATH)
    turns = [Turn("unfiltered", f"q{i:02d}", q["query"], Filters()) for i, q in enumerate(queries, 1)]
    turns += [Turn("filtered", f"q{i:02d}+f", q["query"], Filters(topic=q.get("topic"), days=q.get("days")))
              for i, q in enumerate(queries, 1) if q.get("topic") or q.get("days")]
    for i, q in enumerate(_load_replay_questions(), 1):
        filters = Filters(topic=q.get("topic"), days=int(q["rentang"]) if q.get("rentang") else None)
        turns.append(Turn("replay", f"r{i:02d}", q["query"], filters))
    return turns


def form_of(turn) -> dict:
    return {"query": turn.question, "topic": turn.filters.topic or "", "rentang": str(turn.filters.days or "")}


# ── the gates ────────────────────────────────────────────────────────────────

def footprint_gates(cold_s: float, commit_100: int, commit_end: int, warm_p95_ms: int) -> List[Gate]:
    def commit(name: str, value: int) -> Gate:
        return name, f"{value / GIB:.2f} GiB (bar <= {COMMIT_MAX_GIB} GiB)", value <= COMMIT_MAX_GIB * GIB

    return [("cold start", f"{cold_s:.1f} s (bar < {COLD_START_MAX_S:.0f} s)", cold_s < COLD_START_MAX_S),
            commit(f"private commit after query {COMMIT_SAMPLE_AT}", commit_100),
            commit("private commit at the end", commit_end),
            ("warm retrieve() p95", f"{warm_p95_ms} ms (bar < {WARM_P95_MAX_MS} ms)", warm_p95_ms < WARM_P95_MAX_MS)]


def crawl_gates(dense_p99_ms: int) -> List[Gate]:
    return [("dense path p99", f"{dense_p99_ms} ms (bar < {DENSE_P99_MAX_MS} ms)", dense_p99_ms < DENSE_P99_MAX_MS)]


# ── the run ──────────────────────────────────────────────────────────────────

def _alive(server, what: str, deadline: float) -> None:
    if server.exited() is not None:
        raise NotMeasured(f"uvicorn exited {server.exited()} before {what}")
    if time.monotonic() > deadline:
        raise NotMeasured(f"no {what} within {READY_TIMEOUT_S} s")
    time.sleep(0.5)


def _cold_start(server, turn, started: float) -> float:
    """Seconds from the launch to the first answered question, which waits for the warm-up. Nothing else is
    asked first: /api/health's corpus counts would be timed with it."""
    deadline = started + READY_TIMEOUT_S
    while server.query(form_of(turn)) != 200:
        _alive(server, "first answered question", deadline)
    return time.monotonic() - started


def _require_cutover(server) -> None:
    body = server.health() or {}
    if "faiss_in_memory" in body:
        raise NotMeasured("the server runs the FAISS backend (is RAG_DENSE_BACKEND=faiss in .env?)")
    if body.get("dense") != "ok":
        raise NotMeasured(f"/api/health reports dense={body.get('dense')}: the dense path would not be measured")
    _require_no_index_load(server)


def _require_no_index_load(server) -> None:
    if INDEX_LOAD_LINE in server.log_text():
        raise NotMeasured(f"the server's log holds {INDEX_LOAD_LINE!r}")


def _ask(server, turn) -> Retrieve:
    before = len(parse_retrieves(server.log_text()))
    status = server.query(form_of(turn))
    if status != 200:
        raise NotMeasured(f"HTTP {status} for {turn.question!r}")
    lines = parse_retrieves(server.log_text())
    if len(lines) != before + 1:
        raise NotMeasured(f"expected one new `rag retrieve` log line for {turn.question!r}, got {len(lines) - before}")
    return lines[-1]


def _dense_answered(rows: List[Retrieve]) -> Gate:
    """A query that fell back to keyword search would pass the latency bars without doing the work."""
    good = sum(1 for r in rows if r.dense == "ok" and r.dense_ms is not None)
    return "dense=ok on every measured query", f"{good}/{len(rows)}", good == len(rows)


def _measure_footprint(server, turns, cold_s: float, cards: Optional[list] = None) -> List[Gate]:
    """`cards`, when given, receives the measured pass's cards, turn by turn."""
    asked, commit_100, measured = 0, None, []
    for gated in (False, True):
        for turn in turns:
            row = _ask(server, turn)
            asked += 1
            if asked == COMMIT_SAMPLE_AT:
                commit_100 = server.private_commit()
            if gated:
                measured.append(row)
                if cards is not None:
                    cards.append(card_keys(server.last_page))
    if commit_100 is None:
        raise NotMeasured(f"only {asked} queries; the memory sample needs {COMMIT_SAMPLE_AT}")
    commit_end = server.private_commit()
    print(f"queries: {asked} ({len(turns)} warm-up, {len(measured)} measured)")
    return footprint_gates(cold_s, commit_100, commit_end, percentile([r.ms for r in measured], 95)) \
        + [_dense_answered(measured)]


def _measure_crawl(server, turns, database, lock: dict) -> List[Gate]:
    for turn in turns:
        _ask(server, turn)
    first, began = database.max_chunk_id(), datetime.now()
    measured = [_ask(server, turns[i % len(turns)]) for i in range(CRAWL_QUERIES)]
    last, ended = database.max_chunk_id(), datetime.now()
    print(f"run lock: pid {lock.get('pid')} ({lock.get('purpose', 'unknown purpose')}, "
          f"since {lock.get('started_at')})")
    print(f"window: {began:%Y-%m-%d %H:%M:%S} -> {ended:%H:%M:%S} local, max(chunk_id) {first} -> {last} "
          f"(+{last - first})")
    still = run_lock.holder()
    if still is None or still.get("pid") != lock.get("pid"):
        raise NotMeasured("the crawl that held the run lock ended during the query window; run again while "
                          "it is saving")
    if last <= first:
        raise NotMeasured("the crawl saved no chunk during the query window; run again while it is saving")
    print(f"queries: {len(measured)} measured after {len(turns)} warm-up")
    p99 = percentile([r.dense_ms or 0 for r in measured], 99)
    return crawl_gates(p99) + [_dense_answered(measured)]


def _baseline_cards(tree: Path, turns, log_path) -> List[List[str]]:
    """The same turns against a server of the baseline tree; this tree's server has stopped."""
    server = PrivateServer(pick_port(None), log_path, root=tree)
    print(f"baseline server: port {server.port}, tree {tree}, log {log_path}")
    rows, cards = [], []
    try:
        started = time.monotonic()
        server.start()
        _cold_start(server, turns[0], started)
        _require_cutover(server)
        for turn in turns:
            rows.append(_ask(server, turn))
            cards.append(card_keys(server.last_page))
    finally:
        server.stop()
    _, answered, ok = _dense_answered(rows)
    if not ok:
        raise NotMeasured(f"the baseline server answered dense=ok on {answered} turns: its cards are not comparable")
    return cards


def compare_cards(rev: str, turns, current: list, baseline: list, database) -> Gate:
    links = sorted({key for cards in current + baseline for key in cards})
    if not links:
        raise NotMeasured("no card was read from either server's pages")
    ids = database.sitemap_ids(links)
    same = 0
    for turn, new, old in zip(turns, current, baseline):
        if new == old:
            same += 1
            continue
        print(f"cards differ for {turn.question!r}: {[ids.get(k, k) for k in new]} "
              f"({rev}: {[ids.get(k, k) for k in old]})")
    print(f"cards identical {same}/{len(turns)} (top {RAG_TOP_K} sitemap ids against {rev})")
    return f"cards identical to {rev}", f"{same}/{len(turns)}", same == len(turns)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="SYS-303 AC3/AC4 gates of the cut-over web app")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--during-crawl", action="store_true", help="AC4: the dense path while a crawl saves")
    mode.add_argument("--compare-cards", metavar="REV", help="SYS-307 AC5: also compare every turn's cards with "
                                                           "a server of `git archive REV`")
    parser.add_argument("--repo", help="the git repository REV is archived from (default: this tree)")
    parser.add_argument("--port", type=int, help="port of the private server (default: a free one; never 8000)")
    args = parser.parse_args(argv)
    os.environ["PGOPTIONS"] = READ_ONLY
    server = None
    try:
        port = pick_port(args.port)
        lock = None
        if args.during_crawl:
            lock = run_lock.holder()
            if lock is None:
                raise NotMeasured("no live scheduled crawl holds the run lock")
        turns = standalone_turns()
        database = Database()
        owner_before, usage_before = listener_pid(OWNER_PORT), database.web_usage()
        run_dir = LOG_ROOT / datetime.now().strftime("%Y%m%d-%H%M%S")
        run_dir.mkdir(parents=True, exist_ok=True)
        log_path = run_dir / "server.log"
        compared = bool(args.compare_cards)
        cards = [] if compared else None
        # unpacked before anything is measured: a bad revision fails at once
        with (archived_tree(args.compare_cards, args.repo) if compared else nullcontext()) as tree:
            first_chunk = database.max_chunk_id() if compared else None
            server = PrivateServer(port, log_path)
            print(f"private server: port {port}, log {log_path}")
            try:
                started = time.monotonic()
                server.start()
                cold_s = _cold_start(server, turns[0], started)
                _require_cutover(server)
                warm_up = re.search(r"RAG warm-up [^\n]*", server.log_text())
                print(f"first answer after {cold_s:.1f} s; {warm_up.group(0) if warm_up else 'no warm-up line'}")
                if args.during_crawl:
                    gates = _measure_crawl(server, turns, database, lock)
                else:
                    gates = _measure_footprint(server, turns, cold_s, cards)
                _require_no_index_load(server)
            finally:
                server.stop()
            if compared:
                baseline = _baseline_cards(tree, turns, run_dir / "baseline.log")
                last_chunk = database.max_chunk_id()
                if last_chunk != first_chunk:
                    raise NotMeasured(f"chunks were saved between the two runs (max chunk_id {first_chunk} -> "
                                      f"{last_chunk}): the cards are not comparable")
                gates.append(compare_cards(args.compare_cards, turns, cards, baseline, database))
        owner_after, usage_after = listener_pid(OWNER_PORT), database.web_usage()
    except NotMeasured as e:
        print(f"NOT MEASURED: {e}")
        return 2
    except Exception as e:  # noqa: BLE001 -- a crash (Postgres down, a bad queries file) is not a missed bar
        traceback.print_exc()
        print(f"NOT MEASURED: {type(e).__name__}: {e}")
        return 2
    calls, cost = usage_after[0] - usage_before[0], usage_after[1] - usage_before[1]
    gates.append(("api_usage_log web:* delta", f"{calls} calls, ${cost:.6f}", calls == 0 and abs(cost) < 1e-9))
    gates.append((f":{OWNER_PORT} listener untouched", f"pid {owner_before} -> {owner_after}",
                  owner_before == owner_after))
    for name, value, ok in gates:
        print(f"[{'ok' if ok else 'FAIL'}] {name}: {value}")
    passed = all(ok for _, _, ok in gates)
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
