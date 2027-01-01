"""SYS-305 (#639) AC1: scripts/drill_qdrant.py with Docker, the Qdrant HTTP API and Postgres mocked.

Every side effect of the drill goes through a seam this file replaces (_docker, _http, _sql, _spawn,
_run, _retrieve, _now, _monotonic, _sleep) or through index_reconciler.build_qdrant_repository. No
network, database, container or subprocess is used; a guard fails the test if the drill tries one.
"""
import copy
import importlib
import importlib.util
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from newscrawler.tools import crawl_windows, disk_space, index_reconciler, repo_rules, run_lock

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

Q = "http://127.0.0.1:6333"
WEB = "http://127.0.0.1:8000"
CONTAINER = "newsaggregator-qdrant"
SOURCE = "ANTARANEWS"
WIB = timezone(timedelta(hours=7))
THROWAWAY = re.compile(r"sys305_drill_l[12]_\d{8}t\d{6}z")
NAMES = {1: "sys305_drill_l1_20261215t060000z", 2: "sys305_drill_l2_20261215t060000z"}
GB = 1_000_000_000


def at(hour, minute=0):
    return datetime(2026, 12, 15, hour, minute, tzinfo=WIB)


def _point(chunk_id):
    return {"sitemap_id": 1000 + chunk_id, "posted_at": 20261214, "topic": "ekonomi", "source": SOURCE}


class Resp:
    def __init__(self, status=200, payload=None, chunks=()):
        self.status_code = status
        self._payload = payload if payload is not None else {"result": True, "status": "ok"}
        self._chunks = chunks
        self.headers = {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error", response=self)

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=None):
        yield from self._chunks

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeProc:
    pid = 424242

    def __init__(self, world):
        self.world = world
        self.polls = 0
        self.returncode = None

    def poll(self):
        w = self.world
        w.holders.append(("crawl", run_lock.holder()))
        if self.returncode is not None:
            return self.returncode
        self.polls += 1
        if w.crawl_hangs or self.polls < w.crawl_polls:
            return None
        w.finish_crawl()
        w.log.append(("crawl_exit", w.crawl_rc))
        self.returncode = w.crawl_rc
        return self.returncode

    def kill(self):
        raise AssertionError("the drill must not kill the crawl")

    terminate = send_signal = lambda self, *a: self.kill()


class _Result:
    def __init__(self, rows=None, scalar=None):
        self.rows = list(rows or [])
        self.value = scalar

    def fetchall(self):
        return list(self.rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def scalar(self):
        return self.value if self.value is not None else (self.rows[0][0] if self.rows else None)


class FakeSQL:
    """chunk_index_queue, the live chunk rows and crawl_log, answered by the statement's shape."""

    def __init__(self, world):
        self.w = world

    @contextmanager
    def get_session(self):
        yield self

    def commit(self):
        pass

    def execute(self, statement, params=None):
        sql, p, w = " ".join(str(statement).split()), dict(params or {}), self.w
        if "SELECT NOW()" in sql:
            return _Result(scalar=datetime(2026, 12, 15, 13, 0))
        if "MIN(enqueued_at)" in sql:
            return _Result([(len(w.queue), datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc) if w.queue else None)])
        if "chunk_id = ANY" in sql:
            return _Result([(i,) for i in p["ids"] if i in w.queue])
        if "c.chunk_level = :level AND c.chunk_id > :last_id" in sql:
            rows = [SimpleNamespace(chunk_id=cid, sitemap_id=v["sitemap_id"], posted_at=v["posted_at"],
                                    sources=v["source"], crawl_status=None, fetch_failures=0, articles_id=cid,
                                    topic=v["topic"])
                    for cid, v in sorted(w.live[p["level"]].items()) if cid > p["last_id"]]
            return _Result(rows[:p["limit"]])
        if "FROM crawl_log" in sql:
            assert p["website"] == SOURCE and p["since"] is not None
            return _Result([SimpleNamespace(**row) for row in w.crawl_rows])
        if "chunk_index_queue" in sql and "JOIN sitemaps" in sql:
            assert p["website"] == SOURCE and p["since"] is not None
            return _Result(scalar=sum(1 for source in w.queue.values() if source == p["website"]))
        raise AssertionError(f"unexpected SQL: {sql}")


class FakeRepo:
    def __init__(self, world, collections):
        self.w = world
        self.names = dict(collections or {1: "news_l1", 2: "news_l2"})

    def _read(self, level, what):
        name = self.names[level]
        self.w.holders.append((f"{what}:{name}", run_lock.holder()))
        if name in self.w.read_errors:
            raise self.w.read_errors[name]
        if not self.w.qdrant_up:
            raise AssertionError("read while Qdrant is down")
        return self.w.collections.get(name, {})

    def count(self, level):
        return len(self._read(level, "count"))

    def scroll(self, level, page=None, limit=1000):
        points = self._read(level, "scroll")
        return SimpleNamespace(points=[SimpleNamespace(chunk_id=cid, **v) for cid, v in sorted(points.items())],
                               next_page=None)


class World:
    def __init__(self, backup_dir):
        self.backup_dir = backup_dir
        self.t = 1000.0
        self.now = at(13)
        self.log = []                  # side effects, in order
        self.holders = []              # (where, run_lock.holder())
        self.qdrant_up = True
        self.collections = {"news_l1": {i: _point(i) for i in (1, 2, 3)},
                            "news_l2": {i: _point(i) for i in (11, 12, 13)}}
        self.live = {1: copy.deepcopy(self.collections["news_l1"]), 2: copy.deepcopy(self.collections["news_l2"])}
        self.queue = {}                # chunk_id -> source
        self.uploads = []              # (collection, params, headers, timeout)
        self.upload_status = {}        # level -> HTTP status
        self.corrupt = {}              # level -> fn(restored points)
        self.on_upload = {}            # level -> fn(world)
        self.read_errors = {}          # collection -> exception
        self.delete_status = 200
        self.vm_free = 500 * GB
        self.df_rc = 0
        self.repos = []
        # outage
        self.stop_rc = 0
        self.stop_keeps_up = False
        self.ready_after_start = True
        self.health_stays_ok = False
        self.health_stays_down = False
        self.health_key = True
        self.web_up = True
        self.started = False
        self.crawl_rows = []
        self.crawl_rc = 0
        self.crawl_polls = 3
        self.crawl_hangs = False
        self.crawl_row = True
        self.crawl_status = "completed"
        self.article_count = 5
        self.crawl_queues = {101: SOURCE, 102: SOURCE}
        self.cards = [{"origin": "keyword", "title": "a"}, {"origin": "keyword", "title": "b"}]
        self.retrieve_status = "unavailable"
        self.retrieve_error = None
        self.reconcile_rc = 0
        self.reconcile_remaining = 0
        self.reconcile_leaves = 0
        self.proc = None

    # ── clock ────────────────────────────────────────────────────────────────
    def monotonic(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds
        assert self.t < 1_000_000, "the drill polls forever"

    def clock(self):
        return self.now

    # ── docker ───────────────────────────────────────────────────────────────
    def docker(self, args):
        args = list(args)
        self.log.append(("docker", args[0], args[1:]))
        self.holders.append((f"docker {args[0]}", run_lock.holder()))
        rc, out = 0, ""
        if args[0] == "stop":
            assert CONTAINER in args
            rc = self.stop_rc
            if rc == 0 and not self.stop_keeps_up:
                self.qdrant_up = False
        elif args[0] == "start":
            assert CONTAINER in args
            self.started = True
            self.qdrant_up = self.ready_after_start
        elif args[0] == "exec":
            assert args[1] == CONTAINER and args[2] == "df" and "-B1" in args and args[-1] == "/qdrant/storage"
            rc = self.df_rc
            out = ("Filesystem 1B-blocks Used Available Use% Mounted on\n"
                   f"/dev/sde 1081101176832 1000 {self.vm_free} 1% /qdrant/storage\n")
        else:
            assert args[0] == "stats", args
            out = f"{CONTAINER} 3GiB / 16GiB\n"
        return SimpleNamespace(returncode=rc, stdout=out, stderr="boom" if rc else "")

    # ── HTTP ─────────────────────────────────────────────────────────────────
    def http(self):
        return FakeHttp(self)

    def sql(self):
        return FakeSQL(self)

    # ── crawl, retrieval, reconcile ──────────────────────────────────────────
    def spawn(self, argv):
        self.log.append(("spawn", [str(a) for a in argv]))
        if self.crawl_row:
            self.crawl_rows = [{"log_id": 71, "task": "sitemap", "status": "started", "article_count": None},
                               {"log_id": 72, "task": "full_text", "status": "started", "article_count": None}]
        self.proc = FakeProc(self)
        return self.proc

    def finish_crawl(self):
        if self.crawl_rows:
            self.crawl_rows = [{"log_id": 71, "task": "sitemap", "status": "completed", "article_count": 9},
                               {"log_id": 72, "task": "full_text", "status": self.crawl_status,
                                "article_count": self.article_count}]
            self.queue.update(self.crawl_queues)

    def retrieve(self, question):
        self.log.append(("retrieve", question))
        self.holders.append(("retrieve", run_lock.holder()))
        assert not self.qdrant_up, "retrieve() must run while Qdrant is down"
        if self.retrieve_error is not None:
            raise self.retrieve_error
        return list(self.cards), self.retrieve_status

    def run(self, argv, timeout=None):
        self.log.append(("run", [str(a) for a in argv]))
        self.holders.append(("reconcile", run_lock.holder()))
        assert timeout and timeout > 0
        drained = len(self.queue)
        if self.reconcile_rc == 0 and not self.reconcile_leaves and not self.reconcile_remaining:
            self.queue.clear()
        if self.reconcile_leaves:
            self.queue = {i: SOURCE for i in range(self.reconcile_leaves)}
        out = (f"reconcile_index: upserted={drained} payload_updated=0 deleted=0 drained={drained} batches=1 "
               f"remaining={self.reconcile_remaining} oldest_age=none\n")
        return SimpleNamespace(returncode=self.reconcile_rc, stdout=out, stderr="")

    # ── views ────────────────────────────────────────────────────────────────
    def docker_calls(self, verb):
        return [entry for entry in self.log if entry[0] == "docker" and entry[1] == verb]

    def http_calls(self, method=None):
        return [(e[1], e[2]) for e in self.log if e[0] == "http" and (method is None or e[1] == method)]

    def snapshot_posts(self):
        return [u for _, u in self.http_calls("POST") if re.fullmatch(Q + r"/collections/[^/]+/snapshots", u)]

    def collection_deletes(self):
        found = [re.fullmatch(Q + r"/collections/([^/]+)", u) for _, u in self.http_calls("DELETE")]
        return [m.group(1) for m in found if m]


class FakeHttp:
    def __init__(self, world):
        self.w = world

    def _log(self, method, url):
        self.w.log.append(("http", method, url))
        if url.startswith(Q) and not self.w.qdrant_up:
            raise requests.ConnectionError(f"{url}: connection refused")

    def get(self, url, stream=False, timeout=None, **kw):
        w = self.w
        assert timeout, f"GET {url} has no timeout"
        self._log("GET", url)
        if url == Q + "/readyz":
            return Resp(200)
        if url == WEB + "/api/health":
            if not w.web_up:
                raise requests.ConnectionError("web down")
            dense = "ok" if (w.qdrant_up and not (w.started and w.health_stays_down)) or w.health_stays_ok \
                else "unavailable"
            body = {"status": "ok", "dense_points": {}}
            if w.health_key:
                body["dense"] = dense
            return Resp(200, body)
        if re.fullmatch(Q + r"/collections/[^/]+/snapshots", url):
            return Resp(200, {"result": []})
        m = re.fullmatch(Q + r"/collections/([^/]+)/snapshots/[^/]+", url)
        if m:
            return Resp(200, chunks=[f"SNAPSHOT:{m.group(1)}".encode() * 100])
        m = re.fullmatch(Q + r"/collections/([^/]+)", url)
        if m:
            return Resp(200 if m.group(1) in w.collections else 404)
        raise AssertionError(f"unexpected GET {url}")

    def post(self, url, params=None, data=None, json=None, headers=None, files=None, timeout=None, **kw):
        w = self.w
        self._log("POST", url)
        assert files is None, "files= loads the whole snapshot into memory"
        m = re.fullmatch(Q + r"/collections/([^/]+)/snapshots/upload", url)
        if m:
            target = m.group(1)
            level = int(re.search(r"_l([12])", target).group(1))
            body = bytearray()
            while True:
                chunk = data.read(1 << 20)
                if not chunk:
                    break
                body += chunk
            source = re.search(rb'filename="(news_l[12])_', bytes(body)).group(1).decode()
            w.uploads.append((target, dict(params or {}), dict(headers or {}), timeout))
            w.sleep(100)
            status = w.upload_status.get(level, 200)
            restored = copy.deepcopy(w.collections[source])
            if level in w.corrupt:
                w.corrupt[level](restored)
            w.collections[target] = restored       # a failed upload may still leave a collection
            if level in w.on_upload:
                w.on_upload[level](w)
            return Resp(status)
        m = re.fullmatch(Q + r"/collections/([^/]+)/snapshots", url)
        if m:
            w.holders.append((f"snapshot:{m.group(1)}", run_lock.holder()))
            w.sleep(5)
            return Resp(200, {"result": {"name": f"{m.group(1)}-1-2026.snapshot"}})
        raise AssertionError(f"unexpected POST {url}")

    def delete(self, url, timeout=None, **kw):
        w = self.w
        self._log("DELETE", url)
        if re.fullmatch(Q + r"/collections/[^/]+/snapshots/[^/]+", url):
            return Resp(200)
        m = re.fullmatch(Q + r"/collections/([^/]+)", url)
        assert m, f"unexpected DELETE {url}"
        if w.delete_status == 200:
            w.collections.pop(m.group(1), None)
        return Resp(w.delete_status)

    def put(self, url, **kw):
        raise AssertionError(f"the drill makes no PUT: {url}")


@pytest.fixture(autouse=True)
def _nothing_real(monkeypatch):
    """A drill that bypasses a seam fails here instead of stopping the live container."""
    monkeypatch.delenv("HOST_MIN_FREE_GB", raising=False)
    real_run, real_popen = subprocess.run, subprocess.Popen

    def check(cmd):
        line = str(cmd)
        if any(word in line for word in ("docker", "run_scheduled_crawl", "reconcile_index")):
            raise AssertionError(f"a real subprocess was started: {line}")

    def guarded_run(cmd, *a, **k):
        check(cmd)
        return real_run(cmd, *a, **k)

    class GuardedPopen(real_popen):      # a class: asyncio subclasses Popen on Windows
        def __init__(self, args, *a, **k):
            check(args)
            super().__init__(args, *a, **k)

    def no_network(*a, **k):
        raise AssertionError("a real HTTP request was made")

    monkeypatch.setattr(subprocess, "run", guarded_run)
    monkeypatch.setattr(subprocess, "Popen", GuardedPopen)
    monkeypatch.setattr(requests.sessions.Session, "request", no_network)


def _load_drill():
    path = SCRIPTS / "drill_qdrant.py"
    if not path.is_file():
        pytest.fail("scripts/drill_qdrant.py is not built")
    spec = importlib.util.spec_from_file_location("drill_qdrant_sys305", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _backup():
    return importlib.import_module("backup_qdrant")


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path / "backups")


@pytest.fixture
def drill(world, monkeypatch):
    def build(url=None, encoder=None, collections=None):
        world.repos.append(collections)
        return FakeRepo(world, collections)

    monkeypatch.setattr(index_reconciler, "build_qdrant_repository", build)
    mod = _load_drill()
    monkeypatch.setattr(mod.backup_qdrant, "BACKUP_DIR", world.backup_dir)
    for name, fake in (("_docker", world.docker), ("_http", world.http), ("_sql", world.sql),
                       ("_spawn", world.spawn), ("_run", world.run), ("_retrieve", world.retrieve),
                       ("_now", world.clock), ("_monotonic", world.monotonic), ("_sleep", world.sleep)):
        assert hasattr(mod, name), f"drill_qdrant.py has no {name} seam"
        monkeypatch.setattr(mod, name, fake)
    return mod


def _go(drill, capsys, *argv):
    code = drill.main(list(argv))
    return code, [line for line in capsys.readouterr().out.splitlines() if line.strip()]


def _restore(drill, capsys, *extra):
    return _go(drill, capsys, "--restore", *extra)


def _outage(drill, capsys, *extra):
    return _go(drill, capsys, "--outage", "--website", SOURCE, *extra)


def _counts(level, missing=0, extra=0, payload=0, queued=0):
    return f"l{level}: missing={missing} extra={extra} payload_mismatch={payload} queued_diffs={queued}"


# ───────────────────────────────────────────── --restore ─────────────────────────────────────────────


def test_ac1_restore_pass_prints_per_level_counts_and_elapsed(world, drill, capsys):
    code, out = _restore(drill, capsys)
    assert code == 0, out
    # elapsed is the injected clock: 2 snapshot creates of 5 s and 2 uploads of 100 s
    assert out[-1] == f"RESTORE DRILL: PASS elapsed=210.0s {_counts(1)} | {_counts(2)}"
    assert sorted(world.collections) == ["news_l1", "news_l2"], "the throwaways are dropped"
    assert len(world.uploads) == 2
    assert len(list(world.backup_dir.glob("news_l*_*.snapshot"))) == 2, "the snapshots are real backups; kept"
    text = "\n".join(out)
    assert re.search(r"(?m)^snapshot: news_l1 -> .*news_l1_\d{8}T\d{6}Z\.snapshot \(\d+ bytes\)", text), text
    assert re.search(r"(?m)^snapshot: news_l2 -> .*news_l2_\d{8}T\d{6}Z\.snapshot \(\d+ bytes\)", text), text
    for level in (1, 2):
        assert re.search(rf"(?m)^restore: {NAMES[level]} \d+\.\d+s$", text), text
        assert re.search(rf"(?m)^L{level} live_chunks=3 qdrant_count=3 missing=0 extra=0", text), text
    assert NAMES in world.repos, "the check reads the restored pair"
    assert not world.docker_calls("stop") and not world.docker_calls("start")


def test_ac1_restore_steps_run_in_order(world, drill, capsys):
    assert drill.RESTORE_STEPS == (
        "preflight_lock", "preflight_window", "preflight_qdrant", "preflight_names", "take_lock",
        "preflight_queue", "live_baseline", "snapshot", "preflight_vm_disk", "restore_l1", "restore_l2",
        "check_l1", "check_l2", "drop")
    _, out = _restore(drill, capsys)
    ran = [m.group(1) for m in (re.fullmatch(r"step (\w+): ok", line) for line in out) if m]
    assert ran == list(drill.RESTORE_STEPS)


def test_ac1_restore_targets_only_throwaway_collections(world, drill, capsys):
    code, _ = _restore(drill, capsys)
    assert code == 0
    for method, url in world.http_calls():
        if method in ("POST", "DELETE", "PUT") and "/collections/" in url:
            name = url.split("/collections/")[1].split("/")[0]
            if name.startswith("news_"):
                assert re.fullmatch(Q + rf"/collections/{name}/snapshots(/[^/]+)?", url), (method, url)
                assert not url.endswith("/snapshots/upload"), (method, url)
            else:
                assert THROWAWAY.fullmatch(name), (method, url)
    assert world.collection_deletes() == [NAMES[1], NAMES[2]]
    assert [u[0] for u in world.uploads] == [NAMES[1], NAMES[2]]
    for _, params, headers, timeout in world.uploads:
        assert params == {"priority": "snapshot", "wait": "true"}
        assert headers["Content-Type"].startswith("multipart/form-data; boundary=")
        assert timeout == 3600


@pytest.mark.parametrize("name", ["news_l1", "news_l2", " NEWS_L2 ", "news_l2_copy"])
def test_ac1_backup_module_refuses_production_and_foreign_names(world, tmp_path, name):
    bq = _backup()
    assert bq.PRODUCTION_COLLECTIONS == frozenset({"news_l1", "news_l2"})
    snap = tmp_path / "news_l1_20261215T060000Z.snapshot"
    snap.write_bytes(b"x")
    with pytest.raises(bq.QdrantBackupError):
        bq.assert_throwaway(name)
    with pytest.raises(bq.QdrantBackupError):
        bq.restore_into(snap, name, http=world.http())
    with pytest.raises(bq.QdrantBackupError):
        bq.drop_collection(name, http=world.http())
    assert world.http_calls() == []


def test_ac1_assert_throwaway_accepts_only_the_drill_names():
    bq = _backup()
    for name in NAMES.values():
        bq.assert_throwaway(name)
    for name in ("sys305_drill_l3_20261215t060000z", "sys305_drill_l1_20261215T060000Z",
                 "sys305_drill_l1_20261215t060000z ", "x_sys305_drill_l1_20261215t060000z", ""):
        with pytest.raises(bq.QdrantBackupError):
            bq.assert_throwaway(name)


def test_ac1_restore_into_refuses_an_existing_target(world, tmp_path):
    bq = _backup()
    snap = tmp_path / "news_l1_20261215T060000Z.snapshot"
    snap.write_bytes(b"x")
    world.collections[NAMES[1]] = {}
    with pytest.raises(bq.QdrantBackupError):
        bq.restore_into(snap, NAMES[1], http=world.http())
    assert not world.http_calls("POST") and not world.http_calls("DELETE")


@pytest.mark.parametrize("production", [True, False], ids=["production-names", "existing-throwaway"])
def test_ac1_restore_refuses_production_and_existing_names(world, drill, capsys, monkeypatch, production):
    if production:
        monkeypatch.setattr(drill, "_throwaway_names", lambda now: {1: "news_l1", 2: "news_l2"})
    else:
        world.collections[NAMES[2]] = {}
    before = copy.deepcopy(world.collections)
    code, out = _restore(drill, capsys)
    assert code == 2, out
    assert out[-1].startswith("RESTORE DRILL: REFUSED ("), out
    assert not world.snapshot_posts() and not world.uploads and not world.http_calls("DELETE")
    assert world.collections == before


def _boom(world, level):
    world.read_errors[NAMES[level]] = RuntimeError("check exploded")


FAILURES = {
    "restore_l1_500": (lambda w: w.upload_status.update({1: 500}), "restore_l1", [1]),
    "restore_l2_500": (lambda w: w.upload_status.update({2: 500}), "restore_l2", [1, 2]),
    "check_l1_raises": (lambda w: _boom(w, 1), "check_l1", [1, 2]),
    "check_l2_drift": (lambda w: w.corrupt.update({2: lambda pts: pts.pop(12)}), "check_l2", [1, 2]),
}


@pytest.mark.parametrize("case", list(FAILURES))
def test_ac1_restore_drops_throwaways_on_failure(world, drill, capsys, case):
    arm, step, created = FAILURES[case]
    arm(world)
    code, out = _restore(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith(f"RESTORE DRILL: FAIL step={step}: "), out
    assert world.collection_deletes() == [NAMES[level] for level in created]
    for level in created:                                   # one DELETE, then the 404 check
        calls = world.http_calls()
        delete_at = calls.index(("DELETE", f"{Q}/collections/{NAMES[level]}"))
        assert ("GET", f"{Q}/collections/{NAMES[level]}") in calls[delete_at + 1:]
    assert sorted(world.collections) == ["news_l1", "news_l2"]
    assert run_lock.holder() is None


def test_ac1_restore_drops_throwaways_on_ctrl_c_and_reraises(world, drill, capsys):
    world.read_errors[NAMES[1]] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        drill.main(["--restore"])
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1].startswith("RESTORE DRILL: FAIL step=check_l1: "), out
    assert world.collection_deletes() == [NAMES[1], NAMES[2]]
    assert sorted(world.collections) == ["news_l1", "news_l2"]
    assert run_lock.holder() is None


def test_ac1_restore_never_drops_a_collection_it_did_not_create(world, drill, capsys):
    world.on_upload[1] = lambda w: w.collections.setdefault(NAMES[2], {99: _point(99)})
    code, out = _restore(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith("RESTORE DRILL: FAIL step=restore_l2: "), out
    assert world.collection_deletes() == [NAMES[1]]
    assert world.collections[NAMES[2]] == {99: _point(99)}
    assert [u[0] for u in world.uploads] == [NAMES[1]]


def test_ac1_restore_fails_and_names_a_leftover_when_the_drop_fails(world, drill, capsys):
    world.delete_status = 500
    code, out = _restore(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith("RESTORE DRILL: FAIL step=drop: "), out
    for name in NAMES.values():
        assert f"LEFTOVER: curl -X DELETE {Q}/collections/{name}" in out, out


def test_ac1_restore_fail_on_mismatch_counts(world, drill, capsys):
    def drift(points):
        first, second = sorted(points)[:2]
        del points[first]                                           # missing
        points[second] = {**points[second], "topic": "olahraga"}    # payload mismatch
        points[500] = _point(500)                                   # extra

    world.corrupt = {1: drift, 2: drift}
    code, out = _restore(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith("RESTORE DRILL: FAIL step=check_l1: "), out
    assert out[-1].endswith(f"| {_counts(1, 1, 1, 1)} | {_counts(2, 1, 1, 1)}"), out[-1]
    assert sorted(world.collections) == ["news_l1", "news_l2"]


def test_ac1_restore_queued_diff_is_not_a_pass(world, drill, capsys):
    world.corrupt[1] = lambda points: points.pop(2)
    world.on_upload[1] = lambda w: w.queue.update({2: SOURCE})      # a write lands during the drill
    code, out = _restore(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith("RESTORE DRILL: FAIL step=check_l1: "), out
    assert _counts(1, queued=1) in out[-1], out[-1]


def test_ac1_restore_queue_grown_during_the_drill_is_not_a_pass(world, drill, capsys):
    world.on_upload[2] = lambda w: w.queue.update({999: SOURCE})    # no diff, but the queue is not empty
    code, out = _restore(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith("RESTORE DRILL: FAIL step=check_"), out
    assert "queue" in out[-1]


def _hold_lock(world):
    run_lock.RunLock(purpose="scheduled crawl").__enter__()


RESTORE_REFUSALS = {
    "lock_held": (_hold_lock, "scheduled crawl"),
    "crawl_0655": (lambda w: setattr(w, "now", at(6, 55)), "06:50"),
    "crawl_1855": (lambda w: setattr(w, "now", at(18, 55)), "18:50"),
    "newsletter_1200": (lambda w: setattr(w, "now", at(12, 0)), "11:50"),
    "upkeep_0135": (lambda w: setattr(w, "now", at(1, 35)), "01:20"),
    "queue_3": (lambda w: w.queue.update({1: SOURCE, 2: SOURCE, 3: SOURCE}), "queue"),
    "qdrant_down": (lambda w: setattr(w, "qdrant_up", False), ""),
    "live_missing": (lambda w: w.collections.pop("news_l2"), "news_l2"),
}


@pytest.mark.parametrize("case", list(RESTORE_REFUSALS))
def test_ac1_restore_refuses_lock_window_queue(world, drill, capsys, case):
    arm, needle = RESTORE_REFUSALS[case]
    arm(world)
    code, out = _restore(drill, capsys)
    assert code == 2, out
    assert out[-1].startswith("RESTORE DRILL: REFUSED (") and out[-1].endswith(")"), out
    assert needle in out[-1], out[-1]
    assert not world.snapshot_posts() and not world.uploads and not world.http_calls("DELETE")


def test_ac1_restore_live_baseline_drift_fails_before_snapshot(world, drill, capsys):
    del world.collections["news_l2"][12]
    code, out = _restore(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith("RESTORE DRILL: FAIL step=live_baseline: "), out
    assert not world.snapshot_posts() and not world.uploads and not world.collection_deletes()
    assert run_lock.holder() is None


def test_ac1_restore_disk_floor_fails_before_the_snapshot(world, drill, capsys, monkeypatch):
    monkeypatch.setattr(disk_space, "disk_usage", lambda path: SimpleNamespace(total=GB, used=0, free=GB))
    code, out = _restore(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith("RESTORE DRILL: FAIL step=snapshot: "), out
    assert not world.snapshot_posts() and not world.uploads and not world.collection_deletes()


@pytest.mark.parametrize("case", ["vm_below_2.5x", "df_fails", "host_below_floor_plus_2x"])
def test_ac1_restore_disk_preflight_before_upload(world, drill, capsys, monkeypatch, case):
    set_bytes = 2 * len(b"SNAPSHOT:news_l1" * 100)
    if case == "vm_below_2.5x":
        world.vm_free = int(2.5 * set_bytes) - 1
    elif case == "df_fails":
        world.df_rc = 1
    else:       # above OPS-78's 20 GB floor, below 20 GB + 2x the set
        free = 20 * GB + 2 * set_bytes - 1
        monkeypatch.setattr(disk_space, "disk_usage", lambda path: SimpleNamespace(total=free, used=0, free=free))
    code, out = _restore(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith("RESTORE DRILL: FAIL step=preflight_vm_disk: "), out
    assert len(world.snapshot_posts()) == 2
    assert not world.uploads and not world.collection_deletes()


def test_ac1_restore_disk_preflight_passes_at_the_limit(world, drill, capsys, monkeypatch):
    set_bytes = 2 * len(b"SNAPSHOT:news_l1" * 100)
    world.vm_free = int(2.5 * set_bytes)
    free = 20 * GB + 2 * set_bytes
    monkeypatch.setattr(disk_space, "disk_usage", lambda path: SimpleNamespace(total=free, used=0, free=free))
    code, out = _restore(drill, capsys)
    assert code == 0, out


def test_ac1_restore_streams_upload(world, tmp_path, monkeypatch):
    from requests_toolbelt import MultipartEncoder

    bq = _backup()
    size = 20 * 1024 * 1024
    snap = tmp_path / "news_l1_20261215T060000Z.snapshot"
    snap.write_bytes(b"\0" * size)
    reads, seen = [], {}
    real_open = open

    class Spy:
        def __init__(self, f):
            self.f = f

        def read(self, n=-1):
            reads.append(n)
            return self.f.read(n)

        def __getattr__(self, name):
            return getattr(self.f, name)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.f.close()
            return False

    class Http(FakeHttp):
        def post(self, url, params=None, data=None, headers=None, files=None, timeout=None, **kw):
            assert files is None
            seen.update(data=data, headers=headers, params=params, timeout=timeout, before=list(reads))
            total = 0
            while True:
                chunk = data.read(1 << 20)
                if not chunk:
                    break
                total += len(chunk)
            seen["total"] = total
            return Resp(200)

    monkeypatch.setattr(bq, "open", lambda *a, **k: Spy(real_open(*a, **k)), raising=False)
    assert bq.restore_into(snap, NAMES[1], http=Http(world)) == NAMES[1]
    assert isinstance(seen["data"], MultipartEncoder)
    assert seen["before"] == [], "the file is read only as the request is sent"
    assert reads and all(0 <= n <= 8 * 1024 * 1024 for n in reads), max(reads)
    assert seen["total"] > size
    assert seen["headers"]["Content-Type"] == seen["data"].content_type
    assert seen["params"] == {"priority": "snapshot", "wait": "true"} and seen["timeout"] == 3600


def test_ac1_drop_collection_never_raises_on_http_failure(world, capsys):
    bq = _backup()
    world.collections[NAMES[1]] = {}
    assert bq.drop_collection(NAMES[1], http=world.http()) is True
    assert world.http_calls() == [("DELETE", f"{Q}/collections/{NAMES[1]}"), ("GET", f"{Q}/collections/{NAMES[1]}")]
    capsys.readouterr()
    for arm in (lambda: setattr(world, "delete_status", 500), lambda: setattr(world, "qdrant_up", False)):
        world.collections[NAMES[2]] = {}
        arm()
        assert bq.drop_collection(NAMES[2], http=world.http()) is False
        assert f"LEFTOVER: curl -X DELETE {Q}/collections/{NAMES[2]}" in capsys.readouterr().out


def test_ac1_restore_holds_run_lock_through_check(world, drill, capsys):
    code, _ = _restore(drill, capsys)
    assert code == 0
    watched = {f"snapshot:news_l{i}" for i in (1, 2)} | {f"scroll:{NAMES[i]}" for i in (1, 2)}
    seen = {where: info for where, info in world.holders if where in watched}
    assert set(seen) == watched
    for where, info in seen.items():
        assert info and info["pid"] == os.getpid() and info["purpose"] == "qdrant_restore_drill", (where, info)
    assert run_lock.holder() is None


def test_ac1_build_qdrant_repository_forwards_collections(monkeypatch):
    import qdrant_client

    from newscrawler.domain.repositories.chunk_search_repository import EncoderRecord

    monkeypatch.setattr(qdrant_client, "QdrantClient", lambda **kw: SimpleNamespace(**kw))
    encoder = EncoderRecord(model="m", revision="r", runtime="pytorch", precision="fp32")
    default = index_reconciler.build_qdrant_repository("http://127.0.0.1:1", encoder)
    assert default.collections == {1: "news_l1", 2: "news_l2"}
    named = index_reconciler.build_qdrant_repository("http://127.0.0.1:1", encoder, collections=dict(NAMES))
    assert named.collections == NAMES


# ───────────────────────────────────────────── --outage ──────────────────────────────────────────────


def test_ac1_outage_pass_when_all_conditions_hold(world, drill, capsys):
    assert drill.OUTAGE_STEPS == (
        "preflight_lock", "preflight_window", "preflight_qdrant", "preflight_queue", "stop_qdrant",
        "health_unavailable", "crawl_started", "retrieve_fts_only", "crawl_completed", "chunks_queued",
        "start_qdrant", "reconcile_drained")
    code, out = _outage(drill, capsys)
    assert code == 0, out
    assert "docker compose -f docker/docker-compose.yaml up -d qdrant" in out[0], out[0]
    assert re.fullmatch(r"OUTAGE DRILL: PASS elapsed=\d+\.\d+s crawl_log=72 queued=2 drained=2 cards=2 "
                        r"keyword_only=2", out[-1]), out[-1]
    ran = [m.group(1) for m in (re.fullmatch(r"step (\w+): ok", line) for line in out) if m]
    assert ran == list(drill.OUTAGE_STEPS)
    effects = [e[1] if e[0] == "docker" else e[0] for e in world.log if e[0] != "http" and e[1] != "stats"]
    assert effects == ["stop", "spawn", "retrieve", "crawl_exit", "start", "run"]
    log = world.log
    stop_at = next(i for i, e in enumerate(log) if e[:2] == ("docker", "stop"))
    spawn_at = next(i for i, e in enumerate(log) if e[0] == "spawn")
    assert ("http", "GET", WEB + "/api/health") in log[stop_at:spawn_at]
    crawl, reconcile = log[spawn_at][1], next(e for e in log if e[0] == "run")[1]
    assert crawl[0] == sys.executable and reconcile[0] == sys.executable
    assert Path(crawl[1]) == SCRIPTS / "run_scheduled_crawl.py"
    assert crawl[2:] == ["--website", SOURCE, "--phase", "both"]
    assert [Path(a) for a in reconcile[1:]] == [SCRIPTS / "reconcile_index.py"], "no --max-minutes budget"
    assert world.qdrant_up and len(world.docker_calls("start")) == 1


OUTAGE_FAILURES = {
    "stop_rc": (lambda w: setattr(w, "stop_rc", 1), "stop_qdrant"),
    "still_answers": (lambda w: setattr(w, "stop_keeps_up", True), "stop_qdrant"),
    "health_stays_ok": (lambda w: setattr(w, "health_stays_ok", True), "health_unavailable"),
    "crawl_dies_first": (lambda w: (setattr(w, "crawl_row", False), setattr(w, "crawl_polls", 1),
                                    setattr(w, "crawl_rc", 2)), "crawl_started"),
    "retrieve_raises": (lambda w: setattr(w, "retrieve_error", RuntimeError("no db")), "retrieve_fts_only"),
    "semantic_card": (lambda w: w.cards.append({"origin": "semantic"}), "retrieve_fts_only"),
    "no_cards": (lambda w: setattr(w, "cards", []), "retrieve_fts_only"),
    "retrieve_dense_ok": (lambda w: setattr(w, "retrieve_status", "ok"), "retrieve_fts_only"),
    "crawl_rc_1": (lambda w: setattr(w, "crawl_rc", 1), "crawl_completed"),
    "crawl_log_failed": (lambda w: setattr(w, "crawl_status", "failed"), "crawl_completed"),
    "nothing_saved": (lambda w: setattr(w, "article_count", 0), "crawl_completed"),
    "crawl_hangs": (lambda w: setattr(w, "crawl_hangs", True), "crawl_completed"),
    "queue_empty": (lambda w: setattr(w, "crawl_queues", {}), "chunks_queued"),
    "queue_other_source": (lambda w: setattr(w, "crawl_queues", {7: "DETIK"}), "chunks_queued"),
    "never_ready": (lambda w: setattr(w, "ready_after_start", False), "start_qdrant"),
    "health_stays_down": (lambda w: setattr(w, "health_stays_down", True), "start_qdrant"),
    "reconcile_rc_1": (lambda w: setattr(w, "reconcile_rc", 1), "reconcile_drained"),
    "remaining_4": (lambda w: setattr(w, "reconcile_remaining", 4), "reconcile_drained"),
    "sql_queue_4": (lambda w: setattr(w, "reconcile_leaves", 4), "reconcile_drained"),
}


@pytest.mark.parametrize("case", list(OUTAGE_FAILURES))
def test_ac1_outage_fail_names_step_and_restarts_qdrant(world, drill, capsys, case):
    arm, step = OUTAGE_FAILURES[case]
    arm(world)
    code, out = _outage(drill, capsys)
    assert code == 1, out
    assert out[-1].startswith(f"OUTAGE DRILL: FAIL step={step}: "), out
    assert len(world.docker_calls("start")) == 1, "Qdrant is started exactly once after a stop"
    start_at = next(i for i, e in enumerate(world.log) if e[:2] == ("docker", "start"))
    assert ("http", "GET", Q + "/readyz") in world.log[start_at:], "readiness is polled"
    if world.proc is not None and not world.crawl_hangs:
        assert world.proc.returncode is not None, "the in-flight crawl is waited for"


@pytest.mark.parametrize("step", ["stop_qdrant", "retrieve_fts_only", "chunks_queued"])
def test_ac1_outage_restarts_qdrant_on_ctrl_c(world, drill, capsys, monkeypatch, step):
    if step == "stop_qdrant":
        def docker(args):
            done = world.docker(args)
            if args[0] == "stop":
                raise KeyboardInterrupt
            return done

        monkeypatch.setattr(drill, "_docker", docker)
    elif step == "retrieve_fts_only":
        world.retrieve_error = KeyboardInterrupt()
    else:
        class Interrupted(FakeSQL):
            def execute(self, statement, params=None):
                if "JOIN sitemaps" in str(statement) and "chunk_index_queue" in str(statement):
                    raise KeyboardInterrupt
                return super().execute(statement, params)

        monkeypatch.setattr(drill, "_sql", lambda: Interrupted(world))
    with pytest.raises(KeyboardInterrupt):
        drill.main(["--outage", "--website", SOURCE])
    out = capsys.readouterr().out.strip().splitlines()
    assert out[-1].startswith(f"OUTAGE DRILL: FAIL step={step}: "), out
    assert len(world.docker_calls("start")) == 1
    assert world.qdrant_up


OUTAGE_REFUSALS = {
    "lock_held": _hold_lock,
    "window": lambda w: setattr(w, "now", at(6, 0)),
    "window_budget": lambda w: setattr(w, "now", at(17, 30)),
    "qdrant_down": lambda w: setattr(w, "qdrant_up", False),
    "web_down": lambda w: setattr(w, "web_up", False),
    "dense_key_missing": lambda w: setattr(w, "health_key", False),
    "dense_not_ok": lambda w: setattr(w, "health_stays_down", True) or setattr(w, "started", True),
    "queue_not_empty": lambda w: w.queue.update({5: SOURCE}),
}


@pytest.mark.parametrize("case", list(OUTAGE_REFUSALS))
def test_ac1_outage_refuses_before_stopping(world, drill, capsys, case):
    OUTAGE_REFUSALS[case](world)
    code, out = _outage(drill, capsys)
    assert code == 2, out
    assert out[-1].startswith("OUTAGE DRILL: REFUSED (") and out[-1].endswith(")"), out
    assert "docker compose -f docker/docker-compose.yaml up -d qdrant" in out[0]
    assert not world.docker_calls("stop") and not world.docker_calls("start")
    assert not [e for e in world.log if e[0] in ("spawn", "run", "retrieve")]


@pytest.mark.parametrize("argv", [
    ["--outage"],
    ["--outage", "--website", "NOPE"],
    ["--outage", "--website", "ANTARANEWS,DETIK"],
    ["--outage", "--website", SOURCE, "--max-minutes", "0"],
    ["--restore", "--max-minutes", "nan"],
])
def test_ac1_bad_arguments_are_refused(world, drill, capsys, argv):
    code, out = _go(drill, capsys, *argv)
    assert code == 2, out
    assert "DRILL: REFUSED (" in out[-1], out
    assert not world.log, "nothing is called"


@pytest.mark.parametrize("argv", [[], ["--outage", "--restore"],
                                  ["--outage", "--website", SOURCE, "--phase", "sitemap"]])
def test_ac1_argparse_refuses_with_exit_2(world, drill, capsys, argv):
    with pytest.raises(SystemExit) as e:
        drill.main(argv)
    assert e.value.code == 2
    assert not world.log


def test_ac1_outage_passes_phase_and_question_through(world, drill, capsys):
    code, out = _outage(drill, capsys, "--phase", "full_text", "--question", "harga beras")
    assert code == 0, out
    assert ("retrieve", "harga beras") in world.log
    assert next(e for e in world.log if e[0] == "spawn")[1][-2:] == ["--phase", "full_text"]


def test_ac1_outage_does_not_hold_run_lock(world, drill, capsys):
    code, _ = _outage(drill, capsys)
    assert code == 0
    seen = dict(world.holders)
    for where in ("crawl", "retrieve", "reconcile", "docker stop", "docker start"):
        assert where in seen
    assert all(info is None for _, info in world.holders), world.holders


# ───────────────────────────────────────── static rules, windows ─────────────────────────────────────


def test_ac1_drill_passes_writer_guard_and_repo_rules():
    path = SCRIPTS / "drill_qdrant.py"
    assert path.is_file(), "scripts/drill_qdrant.py is not built"
    source = path.read_text(encoding="utf-8")
    spec = importlib.util.spec_from_file_location("writer_guard", ROOT / "tests" / "unit" /
                                                  "test_vector_writer_guard.py")
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    assert guard.violations("scripts/drill_qdrant.py", source) == []
    assert repo_rules.check_all(ROOT) == []
    imports = [n.lower() for n in guard._imports(__import__("ast").parse(source))]
    assert not [n for n in imports if "chunk_search" in n or n.split(".")[0] == "qdrant_client"], imports


@pytest.mark.parametrize("hour,minute,minutes,conflict", [
    (6, 49, 1, False), (6, 49, 2, True), (6, 50, 1, True), (10, 29, 1, True), (10, 30, 80, False),
    (10, 30, 81, True), (18, 50, 1, True), (21, 59, 1, True), (22, 0, 90, False), (12, 0, 1, True),
    (1, 30, 1, True), (5, 30, 1, True), (0, 0, 80, False), (0, 0, 90, True), (23, 30, 150, True),
    (13, 0, 90, False), (15, 0, 240, True),
])
def test_ac1_crawl_windows_quiet_slots(hour, minute, minutes, conflict):
    found = crawl_windows.next_conflict(at(hour, minute), minutes)
    assert (found is not None) is conflict, found
    if conflict:
        assert re.search(r"\d\d:\d\d-\d\d:\d\d WIB", found), found


def test_ac1_next_conflict_reads_wib_and_leaves_crawl_window_alone():
    assert crawl_windows.next_conflict(datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc), 1)   # 07:00 WIB
    assert crawl_windows.next_conflict(datetime(2026, 12, 15, 7, 0), 1)                        # naive is WIB
    assert not crawl_windows.next_conflict(datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc), 1)  # 13:00 WIB
    assert crawl_windows.crawl_window(at(6, 50)) and crawl_windows.crawl_window(at(21, 59))
    for quiet in (at(1, 30), at(5, 30), at(12, 0)):     # a quiet slot is not a crawl window
        assert crawl_windows.crawl_window(quiet) is None, quiet
    assert len(crawl_windows.CRAWL_WINDOWS) == 2
