"""SYS-305 (#639, ADR-040 P2-d): the outage drill and the restore drill on the live Qdrant collections.

    venv\\Scripts\\python.exe scripts\\drill_qdrant.py --outage --website <SOURCE> [--phase both] [--question "<q>"]
                                                    [--web-url http://127.0.0.1:8000] [--max-minutes 90]
    venv\\Scripts\\python.exe scripts\\drill_qdrant.py --restore [--max-minutes 90]

--outage stops the Qdrant container, runs a one-source crawl and a search against the outage, starts
the container again and drains chunk_index_queue once. Web search is keyword-only while it runs. The
container is `restart: unless-stopped`, so a container stopped by hand stays stopped: if this process is
killed, run the recovery command it prints first.

--restore snapshots news_l1/news_l2 into backups/qdrant/ (kept: they are real backups), restores them
into two throwaway collections, checks those against Postgres and drops them. It holds
.scheduled_crawl.lock from before the snapshot until the check ends.

Both refuse (exit 2) while the run lock is held, when the next --max-minutes overlap a crawl window or a
quiet slot, or when Qdrant or chunk_index_queue is not in a clean state. --outage also refuses a source
the scheduled crawl excludes. Exit 1 is a failed step, 0 a
PASS; the last stdout line says which.
"""
import argparse
import logging
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import requests
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "scripts"
for _path in (str(REPO_ROOT), str(SCRIPTS)):
    if _path not in sys.path:
        sys.path.insert(0, _path)
load_dotenv(REPO_ROOT / ".env")

import backup_qdrant  # noqa: E402  -- after load_dotenv (repo_rules)
from sqlalchemy import text  # noqa: E402

from newscrawler.domain.entities.extraction.website_name import WebsiteName  # noqa: E402
from newscrawler.tools import crawl_windows, disk_space, index_reconciler, run_lock  # noqa: E402
from newscrawler.tools.index_consistency import gather_qdrant_counts, queue_stats  # noqa: E402

CONTAINER = backup_qdrant.CONTAINER
LIVE = backup_qdrant.DEFAULT_COLLECTIONS
LOCK_PURPOSE = "qdrant_restore_drill"
WEB_URL = "http://127.0.0.1:8000"
DEFAULT_QUESTION = "harga emas"
RECOVERY = "manual recovery if this drill dies: docker compose -f docker/docker-compose.yaml up -d qdrant"
POLL_S = 2
STOP_WAIT_S = 30
HEALTH_WAIT_S = 20
START_WAIT_S = 180
CRAWL_START_WAIT_S = 300  # the worker loads its models before the first crawl_log row
# A sitemap and a full_text run of one source, each up to the longest per-source timeout, plus the models.
CRAWL_TIMEOUT_S = 2 * max(int(os.getenv("SCHEDULE_SOURCE_TIMEOUT", "1200")), 1800) + 600
RECONCILE_TIMEOUT_S = 1800
VM_HEADROOM = 2.5   # free space in the VM, times the snapshot set, before the upload
HOST_HEADROOM = 2   # free space on C: beyond HOST_MIN_FREE_GB, times the set: docker_data.vhdx grows
VHDX_DIR = Path(os.getenv("LOCALAPPDATA") or REPO_ROOT)  # the drive Docker Desktop's disk is on

OUTAGE_STEPS = (
    "preflight_lock", "preflight_window", "preflight_qdrant", "preflight_queue", "stop_qdrant",
    "health_unavailable", "crawl_started", "retrieve_fts_only", "crawl_completed", "chunks_queued",
    "start_qdrant", "reconcile_drained")
RESTORE_STEPS = (
    "preflight_lock", "preflight_window", "preflight_qdrant", "preflight_names", "take_lock",
    "preflight_queue", "live_baseline", "snapshot", "preflight_vm_disk", "restore_l1", "restore_l2",
    "check_l1", "check_l2", "drop")

# The database's clock, once per column type: crawl_log.started_at is timestamp, chunk_index_queue.enqueued_at
# timestamptz. NOW() is the transaction's start, so both read the same instant in one session.
DB_NOW_SQL = text("SELECT NOW()::timestamp")
DB_NOW_TZ_SQL = text("SELECT NOW()")
CRAWL_ROWS_SQL = text(
    "SELECT log_id, task, status, article_count FROM crawl_log "
    "WHERE website = :website AND started_at >= :since ORDER BY log_id")
RUN_QUEUED_SQL = text(
    "SELECT COUNT(*) FROM chunk_index_queue q JOIN chunks c ON c.chunk_id = q.chunk_id "
    "JOIN sitemaps s ON s.sitemap_id = c.sitemap_id "
    "WHERE s.sources = :website AND q.enqueued_at >= :since")


class DrillStepFailed(RuntimeError):
    def __init__(self, reason: str, step: Optional[str] = None):
        super().__init__(reason)
        self.step = step  # the step to name, when it is not the one running


# ── seams: every side effect goes through one of these ────────────────────────


def _docker(args: Sequence[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)


def _http():
    return requests.Session()


def _sql():
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient

    return SQLAlchemyClient()


def _spawn(argv: Sequence[str]) -> subprocess.Popen:
    # its own process group: Ctrl-C on the drill must not stop the crawl in the middle of a save
    return subprocess.Popen(list(argv), cwd=REPO_ROOT,
                            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def _run(argv: Sequence[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(list(argv), cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def _retrieve(question: str) -> Tuple[List[dict], Optional[str]]:
    """(cards, dense status) from a QueryProcessor built as the web server builds its own
    (app._get_processor), in this process. The status is read off its `rag retrieve` log line."""
    from newscrawler.web import app as web_app

    lines: List[str] = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())

    log = logging.getLogger("newscrawler.web.query_processor")
    handler, level = Keep(), log.level
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        cards = web_app._get_processor().retrieve(question)
    finally:
        log.removeHandler(handler)
        log.setLevel(level)
    found = [re.search(r" dense=(\w+)", line) for line in lines if line.startswith("rag retrieve ")]
    return cards, next((m.group(1) for m in reversed(found) if m), None)


def _now() -> datetime:
    return datetime.now(crawl_windows.WIB)


def _monotonic() -> float:
    return time.monotonic()


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


# ── helpers ──────────────────────────────────────────────────────────────────


def _say(line: str) -> None:
    print(line, flush=True)  # flushed: the crawl writes to the same console


def _one_line(value) -> str:
    return " ".join(str(value).split())


def _check(ok, reason: str) -> None:
    if not ok:
        raise DrillStepFailed(reason)


def _poll(done: Callable[[], bool], seconds: float) -> bool:
    deadline = _monotonic() + seconds
    while True:
        if done():
            return True
        if _monotonic() >= deadline:
            return False
        _sleep(POLL_S)


def _ready(http) -> bool:
    try:
        return http.get(f"{backup_qdrant.QDRANT_URL}/readyz", timeout=5).status_code == 200
    except requests.RequestException:
        return False


def _dense(http, web_url: str) -> Optional[str]:
    """/api/health's `dense`; None when the web server does not answer or has no such key."""
    try:
        return http.get(f"{web_url.rstrip('/')}/api/health", timeout=30).json().get("dense")
    except (requests.RequestException, ValueError, AttributeError):
        return None


def _collection_status(http, name: str) -> int:
    return http.get(f"{backup_qdrant.QDRANT_URL}/collections/{name}",
                    timeout=backup_qdrant.CONTROL_TIMEOUT_S).status_code


def _queued(sql) -> int:
    with sql.get_session() as session:
        return queue_stats(session)[0]


def _preflight_lock() -> None:
    info = run_lock.holder()
    if info is not None:
        raise DrillStepFailed(f"a {info.get('purpose', 'scheduled crawl')} holds {run_lock.LOCK_PATH}, "
                              f"pid {info.get('pid')}")


def _preflight_window(minutes: float) -> None:
    conflict = crawl_windows.next_conflict(_now(), minutes)
    _check(conflict is None, f"the next {minutes:g} min overlap the {conflict}")


def _throwaway_names(now: datetime) -> Dict[int, str]:
    stamp = now.astimezone(timezone.utc).strftime("%Y%m%dt%H%M%Sz")
    return {level: f"sys305_drill_l{level}_{stamp}" for level in (1, 2)}


def _counts(level: int, diff) -> str:
    if diff is None:
        return f"l{level}: not checked"
    return (f"l{level}: missing={diff.missing} extra={diff.extra} "
            f"payload_mismatch={sum(diff.payload_mismatch.values())} queued_diffs={diff.queued_diffs}")


def _print_stats(label: str) -> None:
    """The container's memory, for the run record. Never fails the drill."""
    try:
        out = _docker(["stats", "--no-stream", "--format",
                       "{{.Name}} mem={{.MemUsage}} ({{.MemPerc}}) cpu={{.CPUPerc}}", CONTAINER])
        _say(f"docker stats {label}: {_one_line(out.stdout) if out.returncode == 0 else 'unavailable'}")
    except Exception as e:  # noqa: BLE001
        _say(f"docker stats {label}: unavailable ({type(e).__name__})")


# ── the two drills ───────────────────────────────────────────────────────────


class _Drill:
    NAME = ""
    STEPS: Tuple[str, ...] = ()
    REFUSABLE: frozenset = frozenset()  # a failure here has changed nothing: REFUSED, exit 2

    def __init__(self):
        self.started = _monotonic()

    def cleanup(self) -> Optional[Tuple[str, str]]:
        """Undo what the steps did. Returns (step, reason) when something could not be undone."""
        raise NotImplementedError

    def summary(self) -> str:
        raise NotImplementedError

    def suffix(self) -> str:
        return ""

    def run(self) -> int:
        step, error, problem = "", None, None
        try:
            for step in self.STEPS:
                if step != "drop":  # the drop is cleanup: it runs however the steps end
                    _say(f"step {step}: {getattr(self, step)() or 'ok'}")
        except BaseException as e:  # noqa: BLE001 -- clean up, then report it (and re-raise Ctrl-C)
            error = e
        finally:
            problem = self.cleanup()
        return self._report(step, error, problem)

    def _report(self, step: str, error: Optional[BaseException], problem) -> int:
        if error is None and problem is None:
            _say(f"{self.NAME} DRILL: PASS elapsed={_monotonic() - self.started:.1f}s {self.summary()}")
            return 0
        if error is None:
            step, reason = problem
        else:
            if isinstance(error, DrillStepFailed):
                step, reason = error.step or step, _one_line(error)
            elif isinstance(error, Exception):
                reason = _one_line(f"{type(error).__name__}: {error}")[:300]
            else:
                reason = "interrupted"
            if step in self.REFUSABLE and isinstance(error, Exception):
                _say(f"{self.NAME} DRILL: REFUSED ({reason})")
                return 2
            if problem is not None:  # the cleanup failed too: the last line must not hide it
                reason += f"; cleanup {problem[0]}: {problem[1]}"
        _say(f"{self.NAME} DRILL: FAIL step={step}: {reason}{self.suffix()}")
        if error is not None and not isinstance(error, Exception):
            raise error
        return 1


class RestoreDrill(_Drill):
    NAME = "RESTORE"
    STEPS = RESTORE_STEPS
    REFUSABLE = frozenset({"preflight_lock", "preflight_window", "preflight_qdrant", "preflight_names",
                           "take_lock", "preflight_queue"})

    def __init__(self, args):
        super().__init__()
        self.max_minutes = args.max_minutes
        self.names = _throwaway_names(_now())
        self.created: List[str] = []  # the throwaways this run has sent an upload for
        self.lock = None
        self.http = self.sql = None
        self.paths: List[Path] = []
        self.diffs: dict = {}
        self.queued = 0

    def preflight_lock(self):
        _preflight_lock()

    def preflight_window(self):
        _preflight_window(self.max_minutes)

    def preflight_qdrant(self):
        self.http = _http()
        _check(_ready(self.http), f"{backup_qdrant.QDRANT_URL}/readyz does not answer 200")
        for name in LIVE:
            status = _collection_status(self.http, name)
            _check(status == 200, f"live collection {name}: GET answered {status}")

    def preflight_names(self):
        for name in self.names.values():
            backup_qdrant.assert_throwaway(name)
            status = _collection_status(self.http, name)
            _check(status == 404, f"{name} already exists (GET answered {status})")

    def take_lock(self):
        # kept before it is taken: a Ctrl-C right after still releases it (release() skips an untaken lock)
        self.lock = run_lock.RunLock(purpose=LOCK_PURPOSE)
        self.lock.__enter__()

    def preflight_queue(self):
        self.sql = _sql()
        queued = _queued(self.sql)
        _check(queued == 0, f"chunk_index_queue holds {queued} rows; run scripts/reconcile_index.py first")

    def live_baseline(self):
        diffs = self._compare(None, (1, 2))
        bad = [_counts(d.level, d) for d in diffs if d.drift or d.queued_diffs]
        _check(not bad, "the live collections already differ from Postgres: " + "; ".join(bad))

    def snapshot(self):
        begin = _monotonic()
        self.paths = backup_qdrant.snapshot(LIVE, backup_qdrant.BACKUP_DIR, http=self.http)
        for name, path in zip(LIVE, self.paths):
            shown = path.relative_to(REPO_ROOT) if REPO_ROOT in path.parents else path
            _say(f"snapshot: {name} -> {shown} ({path.stat().st_size} bytes) set {_monotonic() - begin:.1f}s")

    def preflight_vm_disk(self):
        size = sum(p.stat().st_size for p in self.paths)
        df = _docker(["exec", CONTAINER, "df", "-B1", "-P", "/qdrant/storage"])
        _check(df.returncode == 0, f"df in {CONTAINER} failed: {_one_line(df.stderr)[:200]}")
        try:
            vm_free = int(df.stdout.split()[-3])  # ... Available Capacity Mounted-on
        except (IndexError, ValueError):
            raise DrillStepFailed(f"df in {CONTAINER} printed no free-bytes figure: "
                                  f"{_one_line(df.stdout)[-200:]!r}") from None
        vm_need = math.ceil(VM_HEADROOM * size)
        _check(vm_free >= vm_need, f"/qdrant/storage has {disk_space.fmt_gb(vm_free)} GB free; "
                                   f"need {disk_space.fmt_gb(vm_need)} GB ({VM_HEADROOM} x the snapshot set)")
        host_free = disk_space.free_bytes(VHDX_DIR)
        host_need = disk_space.limit_bytes(disk_space.min_free_gb()) + HOST_HEADROOM * size
        _check(host_free >= host_need,
               f"{disk_space.drive_of(VHDX_DIR)} has {disk_space.fmt_gb(host_free)} GB free; need "
               f"{disk_space.fmt_gb(host_need)} GB (HOST_MIN_FREE_GB + {HOST_HEADROOM} x the snapshot set)")
        _print_stats("before restore")

    def restore_l1(self):
        self._restore(1)

    def restore_l2(self):
        self._restore(2)
        _print_stats("after restore")  # the throwaway pair is loaded beside the live one

    def check_l1(self):
        return self._check_restored(1)

    def check_l2(self):
        outcome = self._check_restored(2)  # both levels are reported before either fails the drill
        for level in (1, 2):
            diff = self.diffs[level]
            if diff.drift or diff.queued_diffs:
                raise DrillStepFailed(f"the restored level {level} differs from Postgres", step=f"check_l{level}")
        _check(not self.queued, f"chunk_index_queue holds {self.queued} rows: something wrote during the drill")
        return outcome

    def cleanup(self):
        try:
            if not self.created:
                return None
            left = [n for n in self.created if not backup_qdrant.drop_collection(n, http=self.http)]
            _say(f"step drop: {'LEFTOVER' if left else 'ok'}")
            _print_stats("after drop")
            return ("drop", "collection(s) left behind: " + ", ".join(left)) if left else None
        finally:
            if self.lock is not None:
                self.lock.release()

    def summary(self):
        return " | ".join(_counts(level, self.diffs.get(level)) for level in (1, 2))

    def suffix(self):
        return f" | elapsed={_monotonic() - self.started:.1f}s | {self.summary()}"

    def _compare(self, names: Optional[Dict[int, str]], levels: Sequence[int]):
        """OPS-77's check of the collections `names` (None: the live pair) against live Postgres."""
        from check_store_consistency import render_qdrant

        repo = index_reconciler.build_qdrant_repository(backup_qdrant.QDRANT_URL, collections=names)
        diffs, self.queued, oldest = gather_qdrant_counts(self.sql, repo, levels=levels)
        _say(render_qdrant(diffs, self.queued, oldest))
        return diffs

    def _restore(self, level: int) -> None:
        name = self.names[level]
        begin = _monotonic()
        try:
            backup_qdrant.restore_into(self.paths[level - 1], name, http=self.http,
                                       before_post=lambda: self.created.append(name))
        except BaseException as e:
            if name in self.created and not isinstance(e.__cause__, requests.HTTPError):  # no answer
                _say(f"restore: the upload of {name} got no answer, so Qdrant may finish it after the drop; "
                     f"check again later: curl {backup_qdrant.QDRANT_URL}/collections/{name}")
            raise
        _say(f"restore: {name} {_monotonic() - begin:.1f}s")

    def _check_restored(self, level: int) -> str:
        diff = self._compare(dict(self.names), (level,))[0]
        self.diffs[level] = diff
        return "drift" if diff.drift or diff.queued_diffs else "ok"


class OutageDrill(_Drill):
    NAME = "OUTAGE"
    STEPS = OUTAGE_STEPS
    REFUSABLE = frozenset({"preflight_lock", "preflight_window", "preflight_qdrant", "preflight_queue"})

    def __init__(self, args):
        super().__init__()
        self.args = args
        self.http = self.sql = self.proc = self.since = self.since_tz = None
        self.crawl_deadline = 0.0
        self.stop_sent = False
        # the step's `docker start`: issued, answered 0, and followed by a ready /readyz
        self.start_tried = self.start_accepted = self.start_sent = False
        self.cards: List[dict] = []
        self.log_id = None
        self.queued = self.drained = 0

    def preflight_lock(self):
        _preflight_lock()

    def preflight_window(self):
        _preflight_window(self.args.max_minutes)

    def preflight_qdrant(self):
        self.http = _http()
        _check(_ready(self.http), f"{backup_qdrant.QDRANT_URL}/readyz does not answer 200")
        dense = _dense(self.http, self.args.web_url)
        _check(dense == "ok", f"{self.args.web_url}/api/health reports dense={dense}, not ok (a missing key: "
                              "restart the web server on this code)")

    def preflight_queue(self):
        self.sql = _sql()
        queued = _queued(self.sql)
        _check(queued == 0, f"chunk_index_queue holds {queued} rows; a drain to 0 would prove nothing")

    def stop_qdrant(self):
        self.stop_sent = True
        done = _docker(["stop", CONTAINER])
        _check(done.returncode == 0, f"docker stop failed: {_one_line(done.stderr)[:200]}")
        _check(_poll(lambda: not _ready(self.http), STOP_WAIT_S), f"/readyz still answers after {STOP_WAIT_S} s")

    def health_unavailable(self):
        _check(_poll(lambda: _dense(self.http, self.args.web_url) == "unavailable", HEALTH_WAIT_S),
               f"/api/health did not report dense: unavailable within {HEALTH_WAIT_S} s")

    def crawl_started(self):
        with self.sql.get_session() as session:
            self.since = session.execute(DB_NOW_SQL).scalar()
            self.since_tz = session.execute(DB_NOW_TZ_SQL).scalar()
        self.crawl_deadline = _monotonic() + CRAWL_TIMEOUT_S
        self.proc = _spawn([sys.executable, str(SCRIPTS / "run_scheduled_crawl.py"),
                            "--website", self.args.website, "--phase", self.args.phase])

        def started() -> bool:
            if self._crawl_rows() or run_lock.holder() is not None:
                return True
            rc = self.proc.poll()
            _check(rc is None, f"the crawl exited rc={rc} before writing a crawl_log row")
            return False

        _check(_poll(started, CRAWL_START_WAIT_S),
               f"no crawl_log row and no run lock after {CRAWL_START_WAIT_S} s")

    def retrieve_fts_only(self):
        self.cards, dense = _retrieve(self.args.question)
        _check(dense == "unavailable", f"the rag retrieve line says dense={dense}, not unavailable")
        _check(self.cards, f"retrieve() returned no card for {self.args.question!r}; pick another --question")
        others = sorted({str(c.get("origin")) for c in self.cards if c.get("origin") != "keyword"})
        _check(not others, f"retrieve() returned cards with origin {', '.join(others)}, not only keyword")

    def crawl_completed(self):
        _check(self._await_crawl(), f"the crawl is still running after {CRAWL_TIMEOUT_S} s")
        rc = self.proc.poll()
        _check(rc == 0, f"run_scheduled_crawl.py exited rc={rc}")
        rows = self._crawl_rows()
        _check(rows, "the crawl wrote no crawl_log row")
        bad = [f"{r.task} log_id={r.log_id} is {r.status}" for r in rows if r.status != "completed"]
        _check(not bad, "crawl_log: " + "; ".join(bad))
        full = [r for r in rows if r.task == "full_text"]
        _check(full and (full[-1].article_count or 0) >= 1,
               f"{self.args.website} saved nothing; pick a busier --website")
        self.log_id = full[-1].log_id

    def chunks_queued(self):
        self.queued = _queued(self.sql)
        with self.sql.get_session() as session:
            mine = int(session.execute(RUN_QUEUED_SQL,
                                       {"website": self.args.website, "since": self.since_tz}).scalar() or 0)
        _check(self.queued >= 1 and mine >= 1,
               f"chunk_index_queue holds {self.queued} rows, {mine} of them this run's {self.args.website} chunks")

    def start_qdrant(self):
        deadline = _monotonic() + START_WAIT_S
        self.start_tried = True
        done = _docker(["start", CONTAINER])
        _check(done.returncode == 0, f"docker start failed: {_one_line(done.stderr)[:200]}; {RECOVERY}")
        self.start_accepted = True
        _check(_poll(lambda: _ready(self.http), START_WAIT_S),
               f"/readyz did not answer 200 within {START_WAIT_S} s; {RECOVERY}")
        self.start_sent = True
        wait = max(HEALTH_WAIT_S, deadline - _monotonic())  # a slow start must leave the web server time
        _check(_poll(lambda: _dense(self.http, self.args.web_url) == "ok", wait),
               f"/api/health did not report dense: ok within {wait:.0f} s of /readyz")

    def reconcile_drained(self):
        done = _run([sys.executable, str(SCRIPTS / "reconcile_index.py")], timeout=RECONCILE_TIMEOUT_S)
        _say(done.stdout.strip())
        _check(done.returncode == 0, f"reconcile_index.py exited rc={done.returncode}: "
                                     f"{_one_line(done.stdout.strip() or done.stderr)[-200:]}")
        summary = re.search(r"reconcile_index: .*\bdrained=(\d+)\b.*\bremaining=(\d+)\b", done.stdout)
        _check(summary, "reconcile_index.py printed no summary line")
        self.drained, remaining = int(summary.group(1)), int(summary.group(2))
        _check(remaining == 0, f"reconcile_index.py reports remaining={remaining}")
        left = _queued(self.sql)
        _check(left == 0, f"chunk_index_queue still holds {left} rows")
        _check(self.drained >= 1, "reconcile_index.py reports drained=0: something else emptied the queue")

    def cleanup(self):
        """Qdrant first (search is keyword-only until it is back), then any crawl still running."""
        problem = None
        if self.stop_sent and not self.start_sent:
            problem = self._restart()
        if self.proc is not None and self.proc.poll() is None:
            _say(f"cleanup: waiting for the crawl (pid {self.proc.pid}) to finish; it is not killed")
            if not self._await_crawl():
                _say(f"cleanup: the crawl (pid {self.proc.pid}) is still running and holds the run lock")
        return problem

    def summary(self):
        keyword = sum(1 for c in self.cards if c.get("origin") == "keyword")
        return (f"crawl_log={self.log_id} queued={self.queued} drained={self.drained} "
                f"cards={len(self.cards)} keyword_only={keyword}")

    def _crawl_rows(self) -> list:
        with self.sql.get_session() as session:
            return session.execute(CRAWL_ROWS_SQL, {"website": self.args.website, "since": self.since}).fetchall()

    def _await_crawl(self) -> bool:
        return _poll(lambda: self.proc.poll() is not None, max(0.0, self.crawl_deadline - _monotonic()))

    def _restart(self) -> Optional[Tuple[str, str]]:
        _say("cleanup: starting Qdrant again")
        try:
            # After a start of the step's own, ask first: one that timed out may have worked. Before it,
            # always send one: a `docker stop` still in flight lands after a /readyz that answers now.
            ready = self.start_tried and _ready(self.http)
            if not ready:
                rc = 0 if self.start_accepted else _docker(["start", CONTAINER]).returncode
                ready = rc == 0 and _poll(lambda: _ready(self.http), START_WAIT_S)
            if ready:
                _say("cleanup: Qdrant is ready")
                return None
        except Exception as e:  # noqa: BLE001 -- it runs in a `finally`: report, do not replace the error
            _say(f"cleanup: docker start failed: {type(e).__name__}: {_one_line(e)}")
        _say(f"cleanup: Qdrant did NOT come back. {RECOVERY}")
        return ("start_qdrant", "Qdrant did not come back")


def _follow_env_url() -> None:
    """One Qdrant for the whole run. retrieve() and reconcile_index.py read QDRANT_URL, so the drill and
    every backup_qdrant call must read it too. The CLI only: a caller of main() sets
    backup_qdrant.QDRANT_URL itself."""
    backup_qdrant.QDRANT_URL = os.getenv("QDRANT_URL") or backup_qdrant.QDRANT_URL


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--outage", action="store_true", help="stop Qdrant under a crawl and a search")
    mode.add_argument("--restore", action="store_true", help="restore a fresh snapshot pair into throwaways")
    ap.add_argument("--website", help="--outage: the one source to crawl (one that saves articles)")
    ap.add_argument("--phase", choices=("full_text", "both"), default="both", help="--outage: crawl phase")
    ap.add_argument("--question", default=DEFAULT_QUESTION, help="--outage: the search to run (%(default)s)")
    ap.add_argument("--web-url", default=WEB_URL, help="--outage: the running web server (%(default)s)")
    ap.add_argument("--max-minutes", type=float, default=90.0,
                    help="refuse when the next N minutes overlap a crawl window or quiet slot (%(default)g)")
    args = ap.parse_args(argv)
    name = "OUTAGE" if args.outage else "RESTORE"
    if args.outage:
        _say(RECOVERY)
    if not (math.isfinite(args.max_minutes) and args.max_minutes > 0):
        _say(f"{name} DRILL: REFUSED (--max-minutes must be a positive number)")
        return 2
    if not args.outage:
        return RestoreDrill(args).run()
    website = (args.website or "").strip().upper()
    if website not in {w.value for w in WebsiteName}:
        _say(f"{name} DRILL: REFUSED (--website must name one source, got {args.website!r})")
        return 2
    from run_scheduled_crawl import DEFAULT_EXCLUDED

    if website in DEFAULT_EXCLUDED:  # its crawl would exit at once, with Qdrant already stopped
        _say(f"{name} DRILL: REFUSED ({website} is excluded from scheduled crawls: {DEFAULT_EXCLUDED[website]})")
        return 2
    args.website = website
    return OutageDrill(args).run()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    _follow_env_url()
    sys.exit(main())
