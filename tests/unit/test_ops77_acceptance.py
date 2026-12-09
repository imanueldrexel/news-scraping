"""OPS-77 (#635) AC1-AC4: bounded sweep, streaming Qdrant consistency check, dense health line, nightly upkeep job."""
import importlib
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psutil
import pytest

from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkPoint,
    ChunkSearchRepository,
    ChunkSearchUnavailable,
    ScrollPage,
)
from newscrawler.tools import run_lock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

NOW = datetime.now(timezone.utc)
FIELDS = ("sitemap_id", "posted_at", "topic", "source")


def _load_script(name):
    path = os.path.join(SCRIPTS, name + ".py")
    assert os.path.isfile(path), f"Missing {path}"
    spec = importlib.util.spec_from_file_location(name + "_ops77", path)
    mod = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = [name + ".py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


def _module(name):
    try:
        return importlib.import_module(name)
    except ImportError:
        pytest.fail(f"{name} does not exist")


def _rc(fn, *a):
    try:
        return fn(*a)
    except SystemExit as e:
        return e.code


class _Result:
    def __init__(self, rows=None, scalar=None):
        self._rows = list(rows or [])
        self._scalar = scalar

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._scalar

    def __iter__(self):
        return iter(self._rows)


class _FakeDB:
    """chunk_index_queue, chunks/sitemaps/articles rows, and crawl_log, answered by SQL shape."""

    def __init__(self, queue=(), chunks=(), crawl_log=()):
        self.queue = {q.chunk_id: q for q in queue}
        self.chunks = {c.chunk_id: c for c in chunks}
        self.crawl_log = list(crawl_log)
        self.sql = []
        self.acks = 0
        self.next_log_id = 41

    def get_session(self):
        db = self

        class _Session:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def commit(self):
                pass

            def execute(self, sql, params=None):
                q = " ".join(str(sql).split())
                db.sql.append((q, params))
                return db.answer(q, params)

        return _Session()

    def answer(self, q, params):
        p = params or {}
        if "to_regclass" in q:
            return _Result(scalar="IS NOT NULL" in q)
        if q.startswith("DELETE FROM chunk_index_queue"):
            for item in (params if isinstance(params, list) else [params]):
                cur = self.queue.get(item["chunk_id"])
                if cur is not None and cur.enqueued_at == item["enqueued_at"]:
                    del self.queue[item["chunk_id"]]
            self.acks += 1
            return _Result()
        if "COUNT(*)" in q and "chunk_index_queue" in q:
            oldest = min((r.enqueued_at for r in self.queue.values()), default=None)
            return _Result([(len(self.queue), oldest)], scalar=len(self.queue))
        if "FROM chunk_index_queue" in q and "ANY(:ids)" in q and "enqueued_at" not in q.split("FROM")[0]:
            ids = set(p["ids"])
            return _Result([(cid,) for cid in sorted(self.queue) if cid in ids])
        if "FROM chunk_index_queue" in q:
            rows = sorted(self.queue.values(), key=lambda r: (r.enqueued_at, r.chunk_id))
            if "ids" in p:
                rows = [r for r in rows if r.chunk_id in set(p["ids"])]
            return _Result(rows[: int(p.get("limit", len(rows) or 1))])
        if "FROM chunks" in q and "ANY(:ids)" in q:
            ids = set(p["ids"])
            return _Result([c for cid, c in self.chunks.items() if cid in ids])
        if "FROM chunks" in q:
            level = p["level"]
            after = next(v for k, v in p.items() if k not in ("level", "limit"))
            rows = sorted((c for c in self.chunks.values() if c.chunk_level == level and c.chunk_id > after),
                          key=lambda c: c.chunk_id)
            return _Result(rows[: int(p["limit"])])
        if q.startswith("INSERT INTO crawl_log"):
            self.next_log_id += 1
            self.crawl_log.append({"log_id": self.next_log_id, "insert": q, "params": p, "status": "started"})
            return _Result(scalar=self.next_log_id)
        if q.startswith("UPDATE crawl_log"):
            self.crawl_log.append({"update": q, "params": p})
            return _Result()
        if "FROM crawl_log" in q:
            rows = [r for r in self.crawl_log if isinstance(r, SimpleNamespace)]
            return _Result(rows[-1:], scalar=rows[-1].error_msg if rows else None)
        raise AssertionError(f"unexpected SQL: {q}")


def _chunk(cid, level=2, sitemap_id=None, posted_at=20261208, source="KOMPAS", topic="ekonomi",
           articles_id=1, crawl_status="saved", fetch_failures=0, text_content="teks"):
    return SimpleNamespace(chunk_id=cid, chunk_level=level, sitemap_id=sitemap_id or 1000 + cid,
                           posted_at=posted_at, sources=source, topic=topic, articles_id=articles_id,
                           crawl_status=crawl_status, fetch_failures=fetch_failures, text_content=text_content)


class _ReadOnlyQdrant(ChunkSearchRepository):
    """A Qdrant port that holds points and refuses every write."""

    def __init__(self, points_by_level=None, health="ok", vectors_for_all=False):
        self.points = {lvl: sorted(pts, key=lambda p: p.chunk_id) for lvl, pts in (points_by_level or {}).items()}
        self._health = health
        self.vectors_for_all = vectors_for_all
        self.payload_writes = 0

    def ensure_collections(self):
        pass

    def search(self, level, vector, k, filters=None):
        return []

    def vectors(self, level, chunk_ids):
        return {cid: [0.1] * 384 for cid in chunk_ids} if self.vectors_for_all else {}

    def lead_vectors(self, sitemap_ids):
        return {}

    def upsert(self, level, points):
        raise AssertionError("upsert called")

    def delete(self, level, chunk_ids):
        raise AssertionError("delete called")

    def set_payload(self, level, points):
        if not self.vectors_for_all:
            raise AssertionError("set_payload called")
        self.payload_writes += len(points)

    def scroll(self, level, page=None, limit=1000):
        pts = self.points.get(level, [])
        start = page or 0
        chunk = pts[start:start + limit]
        nxt = start + limit if start + limit < len(pts) else None
        return ScrollPage(points=[ChunkPoint(p.chunk_id, p.sitemap_id, p.posted_at, p.topic, p.source) for p in chunk],
                          next_page=nxt)

    def count(self, level):
        return len(self.points.get(level, []))

    def health(self):
        return self._health


# ---------------------------------------------------------------- AC1


def _backlog(n=1000, age_h=30.0):
    t0 = datetime.now(timezone.utc) - timedelta(hours=age_h)
    queue = [SimpleNamespace(chunk_id=i, chunk_level=2, enqueued_at=t0 + timedelta(seconds=i)) for i in range(1, n + 1)]
    chunks = [_chunk(i) for i in range(1, n + 1)]
    return _FakeDB(queue, chunks)


def _acks_clock(db, seconds_per_batch=60.0):
    return lambda: db.acks * seconds_per_batch


def test_ac1_reconcile_stops_at_the_budget_between_batches():
    mod = _module("newscrawler.tools.index_reconciler")
    db = _backlog()
    repo = _ReadOnlyQdrant(vectors_for_all=True)
    rec = mod.IndexReconciler(db, repo, embed_documents=lambda t: pytest.fail("no embedding needed"), batch_size=256)

    res = rec.reconcile(max_seconds=120.0, clock=_acks_clock(db))

    assert res.error is None
    assert res.batches == 2 and res.budget_exhausted is True
    assert res.drained == 512 and repo.payload_writes == 512
    assert res.remaining == 488 and len(db.queue) == 488
    assert min(db.queue) == 513
    assert res.oldest_enqueued_at == db.queue[513].enqueued_at


def test_ac1_reconcile_without_budget_drains_everything():
    mod = _module("newscrawler.tools.index_reconciler")
    db = _backlog(600)
    rec = mod.IndexReconciler(db, _ReadOnlyQdrant(vectors_for_all=True), embed_documents=lambda t: [], batch_size=256)

    res = rec.reconcile()

    assert res.remaining == 0 and res.drained == 600 and res.batches == 3 and res.budget_exhausted is False


def test_ac1_reconcile_index_max_minutes_acks_two_batches_prints_remaining_and_age_exits_0(capsys):
    mod = _module("newscrawler.tools.index_reconciler")
    script = _load_script("reconcile_index")
    db = _backlog()
    seen = {}

    class _Clocked:
        def reconcile(self, **kw):
            seen.update(kw)
            seen["holder"] = run_lock.holder()
            real = mod.IndexReconciler(db, _ReadOnlyQdrant(vectors_for_all=True), lambda t: [], batch_size=256)
            return real.reconcile(clock=_acks_clock(db), **kw)

    script._build_reconciler = lambda **kw: _Clocked()
    rc = script.main(["--max-minutes", "2", "--batch-size", "256"])
    out = capsys.readouterr().out

    assert rc == 0
    assert seen["max_seconds"] == 120.0 and seen["batch_size"] == 256
    assert seen["holder"]["pid"] == os.getpid()
    assert len(db.queue) == 488
    assert "drained=512" in out and "remaining=488" in out and "stopped=budget" in out
    age = re.search(r"oldest_age=\S+ \((\d+\.\d+)h\)", out)
    assert age and 29.5 < float(age.group(1)) < 30.2, out


@pytest.mark.parametrize("bad", ["0", "-5"])
def test_ac1_reconcile_index_rejects_a_non_positive_budget(bad):
    script = _load_script("reconcile_index")
    script._build_reconciler = lambda **kw: pytest.fail("reconciler built for a bad budget")
    assert _rc(script.main, ["--max-minutes", bad]) == 2


def test_ac1_reconcile_index_without_max_minutes_keeps_the_old_call():
    script = _load_script("reconcile_index")
    seen = {}
    mod = _module("newscrawler.tools.index_reconciler")

    class _Old:
        def reconcile(self, chunk_ids=None, batch_size=None):
            seen["batch_size"] = batch_size
            return mod.ReconcileResult(drained=1)

    script._build_reconciler = lambda **kw: _Old()
    assert script.main([]) == 0
    assert "batch_size" in seen


def _crawl():
    return _load_script("run_scheduled_crawl")


def test_ac1_crawl_drain_is_bounded_and_notes_remaining_and_oldest_age(monkeypatch):
    mod = _module("newscrawler.tools.index_reconciler")
    crawl = _crawl()
    db = _backlog()
    seen = {}

    class _Clocked:
        def reconcile(self, **kw):
            seen.update(kw)
            real = mod.IndexReconciler(db, _ReadOnlyQdrant(vectors_for_all=True), lambda t: [], batch_size=256)
            return real.reconcile(clock=_acks_clock(db), **kw)

    monkeypatch.setattr(mod, "build_reconciler", lambda client, **kw: _Clocked())
    monkeypatch.setattr(crawl, "INDEX_DRAIN_MAX_MINUTES", 2.0)

    note = crawl._drain_index_queue(db)

    assert seen["max_seconds"] == 120.0
    assert len(db.queue) == 488
    assert "488" in note and "remaining" in note, note
    assert re.search(r"oldest\D{0,10}(29\.[89]|30\.0)\d*\s?h", note), note


def test_ac1_crawl_drain_default_budget_is_15_minutes_and_silent_when_drained(monkeypatch):
    mod = _module("newscrawler.tools.index_reconciler")
    crawl = _crawl()
    assert crawl.INDEX_DRAIN_MAX_MINUTES == float(os.getenv("INDEX_DRAIN_MAX_MINUTES", "15"))
    db = _backlog(300)
    seen = {}

    class _Clocked:
        def reconcile(self, **kw):
            seen.update(kw)
            real = mod.IndexReconciler(db, _ReadOnlyQdrant(vectors_for_all=True), lambda t: [], batch_size=256)
            return real.reconcile(clock=_acks_clock(db), **kw)

    monkeypatch.setattr(mod, "build_reconciler", lambda client, **kw: _Clocked())
    monkeypatch.setattr(crawl, "INDEX_DRAIN_MAX_MINUTES", 15.0)

    assert crawl._drain_index_queue(db) == ""
    assert seen["max_seconds"] == 900.0 and not db.queue


# ---------------------------------------------------------------- AC2


def _drift_world(queued_ids=()):
    """Per level: one live chunk missing in Qdrant, one extra point, one payload mismatch."""
    chunks = []
    points = {1: [], 2: []}
    for level, base, field in ((1, 100, "topic"), (2, 200, "source")):
        for cid in range(base + 1, base + 6):
            c = _chunk(cid, level=level)
            chunks.append(c)
            if cid == base + 5:
                continue
            p = SimpleNamespace(chunk_id=cid, sitemap_id=c.sitemap_id, posted_at=c.posted_at, topic=c.topic, source=c.sources)
            if cid == base + 2:
                setattr(p, field, "STALE")
            points[level].append(p)
        chunks.append(_chunk(base + 6, level=level, articles_id=None, topic=None, crawl_status="rejected_filter"))
        chunks.append(_chunk(base + 7, level=level, articles_id=None, topic=None, crawl_status="queued"))
        points[level].append(SimpleNamespace(chunk_id=base + 7, sitemap_id=1000 + base + 7, posted_at=20261208,
                                             topic=None, source="KOMPAS"))
        points[level].append(SimpleNamespace(chunk_id=base + 9, sitemap_id=1, posted_at=20261208, topic=None, source="X"))
    t0 = NOW - timedelta(hours=3)
    queue = [SimpleNamespace(chunk_id=c, chunk_level=1, enqueued_at=t0) for c in queued_ids]
    return _FakeDB(queue, chunks), _ReadOnlyQdrant(points)


def _csc():
    return _load_script("check_store_consistency")


def _run_qdrant_check(monkeypatch, db, qdrant, argv=("--qdrant",)):
    csc = _csc()
    monkeypatch.setattr(csc, "_qdrant_sources", lambda: (db, qdrant))
    monkeypatch.setattr(csc, "gather_counts", lambda: pytest.fail("the FAISS section ran under --qdrant"))
    return csc, csc.main(list(argv))


def _level_line(out, level):
    m = re.search(rf"^L{level}\b.*$", out, re.M)
    assert m, out
    return m.group(0)


def test_ac2_qdrant_section_prints_every_count_and_exits_1_on_drift(monkeypatch, capsys):
    db, qdrant = _drift_world()
    _, rc = _run_qdrant_check(monkeypatch, db, qdrant)
    out = capsys.readouterr().out

    assert rc == 1
    for level, field in ((1, "topic"), (2, "source")):
        line = _level_line(out, level)
        for key, val in (("live_chunks", 6), ("qdrant_count", 6), ("missing", 1), ("extra", 1), ("payload_mismatch", 1)):
            assert re.search(rf"\b{key}={val}\b", line), (key, line)
        for f in FIELDS:
            assert re.search(rf"\b{f}={1 if f == field else 0}\b", line), (f, line)
    assert re.search(r"\bqueue=0\b", out) and "oldest" in out
    assert not any("text_content" in q for q, _ in db.sql), "the keyset scan must not read chunk text"


def test_ac2_qdrant_section_exits_0_when_every_count_is_0(monkeypatch, capsys):
    db, _ = _drift_world()
    live = [c for c in db.chunks.values() if c.crawl_status != "rejected_filter"]
    points = {lvl: [SimpleNamespace(chunk_id=c.chunk_id, sitemap_id=c.sitemap_id, posted_at=c.posted_at, topic=c.topic,
                                    source=c.sources) for c in live if c.chunk_level == lvl] for lvl in (1, 2)}
    _, rc = _run_qdrant_check(monkeypatch, db, _ReadOnlyQdrant(points))
    out = capsys.readouterr().out

    assert rc == 0, out
    for level in (1, 2):
        line = _level_line(out, level)
        assert re.search(r"\bmissing=0\b", line) and re.search(r"\bextra=0\b", line)
        assert re.search(r"\bpayload_mismatch=0\b", line)


def test_ac2_queued_diffs_are_reported_not_counted_and_qdrant_is_untouched(monkeypatch, capsys):
    db, qdrant = _drift_world(queued_ids=(102, 105, 109, 202, 205, 209))
    before = {lvl: list(pts) for lvl, pts in qdrant.points.items()}
    _, rc = _run_qdrant_check(monkeypatch, db, qdrant)
    out = capsys.readouterr().out

    assert rc == 0, out
    for level in (1, 2):
        line = _level_line(out, level)
        assert re.search(r"\bmissing=0\b", line) and re.search(r"\bextra=0\b", line)
        assert re.search(r"\bpayload_mismatch=0\b", line) and re.search(r"\bqueued\w*=3\b", line), line
    assert re.search(r"\bqueue=6\b", out)
    assert qdrant.points == before


def test_ac2_compare_level_streams_pages_and_counts_each_field():
    ic = _module("newscrawler.tools.index_consistency")
    pg = [SimpleNamespace(chunk_id=i, sitemap_id=i, posted_at=20261208, topic="t", source="S") for i in range(1, 11)]
    qd = [ChunkPoint(i, i, 20261208, "t", "S") for i in range(2, 13)]
    qd[0] = ChunkPoint(2, 99, 20261201, "t", "S")
    qd[3] = ChunkPoint(5, 5, 20261208, "u", "Z")
    pages = lambda rows, n: (rows[i:i + n] for i in range(0, len(rows), n))

    d = ic.compare_level(2, pages(pg, 3), pages(qd, 4), qdrant_count=len(qd), is_queued=lambda ids: {11} & set(ids))

    assert (d.level, d.live_chunks, d.qdrant_count) == (2, 10, 11)
    assert d.missing == 1 and d.extra == 1 and d.queued_diffs == 1
    assert d.payload_mismatch == {"sitemap_id": 1, "posted_at": 1, "topic": 1, "source": 1}
    assert d.samples["missing"] == [1]


def test_ac2_qdrant_unavailable_is_an_error_exit(monkeypatch, capsys):
    db, qdrant = _drift_world()

    def down(*a, **k):
        raise ChunkSearchUnavailable("connection refused")

    qdrant.count = down
    _, rc = _run_qdrant_check(monkeypatch, db, qdrant)
    assert rc == 1
    assert "connection refused" in capsys.readouterr().err


def test_ac2_qdrant_json_report(monkeypatch, tmp_path, capsys):
    db, qdrant = _drift_world()
    _, rc = _run_qdrant_check(monkeypatch, db, qdrant, argv=("--qdrant", "--json", "--report-dir", str(tmp_path)))
    assert rc == 1
    files = list(tmp_path.glob("qdrant-consistency-*.json"))
    assert len(files) == 1
    report = json.loads(files[0].read_text(encoding="utf-8"))
    assert [lv["missing"] for lv in report["levels"]] == [1, 1]


NEW_FILES = (
    "newscrawler/tools/index_consistency.py",
    "newscrawler/tools/index_upkeep.py",
    "scripts/check_store_consistency.py",
    "scripts/run_scheduled_health_check.py",
    "scripts/run_scheduled_index_upkeep.py",
)


def test_ac2_no_port_write_in_the_new_read_paths():
    spec = importlib.util.spec_from_file_location("guard_ops77", os.path.join(REPO_ROOT, "tests", "unit",
                                                                             "test_vector_writer_guard.py"))
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    for rel in NEW_FILES:
        path = os.path.join(REPO_ROOT, rel)
        assert os.path.isfile(path), rel
        with open(path, encoding="utf-8") as fh:
            assert guard.violations(rel, fh.read()) == [], rel


# ---------------------------------------------------------------- AC3


def _upkeep_row(status="completed", note=None):
    return SimpleNamespace(log_id=7, status=status, article_count=12, started_at=NOW - timedelta(hours=4),
                           finished_at=NOW - timedelta(hours=3), error_msg=note)


def _clean_note():
    up = _module("newscrawler.tools.index_upkeep")
    ic = _module("newscrawler.tools.index_consistency")
    rec = _module("newscrawler.tools.index_reconciler")
    diffs = [ic.LevelDiff(level=lvl, live_chunks=10, qdrant_count=10, missing=0, extra=0,
                          payload_mismatch={f: 0 for f in FIELDS}, queued_diffs=0, samples={}) for lvl in (1, 2)]
    return up.format_note(rec.ReconcileResult(drained=12, batches=1), diffs, True)


def _health_run(monkeypatch, *, queue_age_h=None, queue_n=0, health="ok", backup_rc=0, upkeep="clean",
                crawler_moved=False):
    hc = _load_script("run_scheduled_health_check")
    queue = []
    if queue_age_h is not None:
        queue = [SimpleNamespace(chunk_id=i, chunk_level=2, enqueued_at=NOW - timedelta(hours=queue_age_h))
                 for i in range(1, queue_n + 1)]
    rows = [] if upkeep is None else [_upkeep_row(note=_clean_note()) if upkeep == "clean" else upkeep]
    db = _FakeDB(queue=queue, crawl_log=rows)
    repo = MagicMock()
    repo.health.return_value = health
    monkeypatch.setattr(hc, "FILTER_AUDIT_WEEKDAY", -1)
    monkeypatch.setattr(hc, "_hours_since_last_health_check", lambda: None)
    monkeypatch.setattr(hc, "_stale_backup_message", lambda: None)
    monkeypatch.setattr(hc, "_orphaned_crawl_log_message", lambda: None)
    monkeypatch.setattr(hc, "_adr040_trigger_line", lambda: "adr040_trigger=below")
    report = {"summary": "crawlers ok", "delta": {"recovered": [{"website": "VIVA"}] if crawler_moved else []}}
    import backup_qdrant
    with patch("newscrawler.infrastructure.network.clients.sqlalchemy_client.SQLAlchemyClient", lambda *a, **k: db), \
         patch("newscrawler.tools.index_reconciler.build_qdrant_repository", lambda *a, **k: repo), \
         patch.object(backup_qdrant, "check", return_value=backup_rc) as check, \
         patch.object(hc.subprocess, "run", return_value=MagicMock(returncode=0, stdout=json.dumps(report), stderr="")), \
         patch("notify_telegram.send") as send:
        rc = hc.main()
    return rc, send, check


def _only_message(send):
    assert send.call_count == 1, send.call_args_list
    return send.call_args[0][0]


@pytest.mark.parametrize("case,kwargs,needle", [
    ("queue older than 26 h", dict(queue_age_h=30, queue_n=4), "enqueued_at"),
    ("health() not ok", dict(health="unavailable"), "health()"),
    ("snapshot check fails", dict(backup_rc=1), "backup_qdrant"),
    ("no index_upkeep row", dict(upkeep=None), "index_upkeep"),
    ("index_upkeep failed", dict(upkeep=_upkeep_row(status="failed", note="sweep=ok")), "index_upkeep"),
    ("index_upkeep drift", dict(upkeep=_upkeep_row(note=(
        "sweep=ok swept=0 batches=0 remaining=0 oldest_h=0.0 stopped=drained check=done "
        "l1_live=10 l1_qdrant=10 l1_missing=0 l1_extra=0 l1_payload=0 l1_queued=0 "
        "l2_live=10 l2_qdrant=11 l2_missing=0 l2_extra=1 l2_payload=0 l2_queued=0 backup=ok"))), "index_upkeep"),
    ("index_upkeep unparseable", dict(upkeep=_upkeep_row(note="garbled")), "index_upkeep"),
])
def test_ac3_each_cause_alone_sends_a_message_naming_it(monkeypatch, case, kwargs, needle):
    rc, send, _ = _health_run(monkeypatch, **kwargs)
    msg = _only_message(send)
    assert rc == 0
    assert needle in msg, (case, msg)
    assert "dense=ok" not in msg
    others = {"enqueued_at", "health()", "backup_qdrant", "index_upkeep"} - {needle}
    assert not any(o in msg for o in others), (case, msg)


def test_ac3_all_four_causes_name_every_cause_in_one_message(monkeypatch):
    _, send, _ = _health_run(monkeypatch, queue_age_h=40, queue_n=2, health="encoder_mismatch", backup_rc=1,
                             upkeep=_upkeep_row(status="failed", note="sweep=error"))
    msg = _only_message(send)
    for needle in ("enqueued_at", "health()", "encoder_mismatch", "backup_qdrant", "index_upkeep"):
        assert needle in msg, (needle, msg)


def test_ac3_a_young_queue_is_not_a_cause(monkeypatch, capsys):
    _, send, _ = _health_run(monkeypatch, queue_age_h=2.2, queue_n=5)
    send.assert_not_called()
    assert "dense=ok queue=5 oldest=2h" in capsys.readouterr().out


def test_ac3_all_clean_prints_logs_and_appends_the_dense_line(monkeypatch, capsys, caplog):
    import logging
    caplog.set_level(logging.INFO)
    rc, send, check = _health_run(monkeypatch, crawler_moved=True)
    assert rc == 0
    import backup_qdrant
    check.assert_called_once_with(backup_qdrant.DEFAULT_COLLECTIONS, backup_qdrant.BACKUP_DIR, backup_qdrant.MAX_AGE_HOURS)
    assert "dense=ok queue=0 oldest=0h" in capsys.readouterr().out
    assert any("dense=ok queue=0 oldest=0h" in r.getMessage() for r in caplog.records)
    msg = _only_message(send)
    lines = msg.splitlines()
    assert "adr040_trigger=below" in lines and "dense=ok queue=0 oldest=0h" in lines
    assert abs(lines.index("adr040_trigger=below") - lines.index("dense=ok queue=0 oldest=0h")) == 1


def test_ac3_dense_check_never_raises(monkeypatch):
    hc = _load_script("run_scheduled_health_check")
    up = _module("newscrawler.tools.index_upkeep")
    monkeypatch.setattr(up, "dense_status", MagicMock(side_effect=RuntimeError("boom")))
    causes, line = hc._dense_status()
    assert causes and "boom" in " ".join(causes) and line == ""


def test_ac3_note_and_dense_line_helpers():
    up = _module("newscrawler.tools.index_upkeep")
    assert up.UPKEEP_TASK == "index_upkeep"
    parsed = up.parse_note(_clean_note())
    for lvl in (1, 2):
        for k in ("missing", "extra", "payload"):
            assert parsed[f"l{lvl}_{k}"] == 0
    assert parsed["backup"] == "ok"
    assert up.parse_note(None) == {}
    assert up.dense_line(0, None) == "dense=ok queue=0 oldest=0h"
    assert up.dense_line(3, NOW - timedelta(hours=5, minutes=10), now=NOW) == "dense=ok queue=3 oldest=5h"


# ---------------------------------------------------------------- AC4


def _foreign_pid():
    mine = {os.getpid(), os.getppid()}
    for p in psutil.process_iter(["pid"]):
        if p.info["pid"] not in mine and p.info["pid"] > 4:
            return p.info["pid"]
    raise RuntimeError("no foreign process")


def _hold(pid):
    with open(run_lock.LOCK_PATH, "w", encoding="utf-8") as f:
        json.dump({"pid": pid, "create_time": psutil.Process(pid).create_time(), "purpose": "scheduled crawl",
                   "started_at": "2026-12-09T19:00:00+07:00"}, f)


def _diffs(missing=0):
    ic = _module("newscrawler.tools.index_consistency")
    return [ic.LevelDiff(level=lvl, live_chunks=10, qdrant_count=10 - (missing if lvl == 2 else 0),
                         missing=missing if lvl == 2 else 0, extra=0, payload_mismatch={f: 0 for f in FIELDS},
                         queued_diffs=0, samples={}) for lvl in (1, 2)]


def _upkeep(monkeypatch, sweep=None, check=None, backup=None, sleeps=None):
    job = _load_script("run_scheduled_index_upkeep")
    rec = _module("newscrawler.tools.index_reconciler")
    db = _FakeDB()
    calls = []
    reconciler = SimpleNamespace(sql_alchemy_client=db, chunk_search=_ReadOnlyQdrant())

    def step(name, result):
        def run(*a, **kw):
            calls.append((name, run_lock.holder(), a, kw))
            if isinstance(result, Exception):
                raise result
            return result
        return run

    monkeypatch.setattr(job, "_build_reconciler", lambda *a, **kw: reconciler)
    monkeypatch.setattr(job, "_sweep", step("sweep", sweep if sweep is not None else rec.ReconcileResult(
        drained=512, batches=2, remaining=0)))
    monkeypatch.setattr(job, "_check", step("check", check if check is not None else _diffs()))
    monkeypatch.setattr(job, "_backup", step("backup", backup if backup is not None else 0))
    if sleeps is not None:
        monkeypatch.setattr(job.time, "sleep", sleeps)
    return job, db, calls


def _rows(db):
    inserts = [r for r in db.crawl_log if "insert" in r]
    updates = [r for r in db.crawl_log if "update" in r]
    return inserts, updates


def test_ac4_waits_for_the_crawl_then_runs_sweep_check_backup_under_its_own_lock(monkeypatch):
    waited = []

    def sleep(s):
        waited.append(s)
        os.remove(run_lock.LOCK_PATH)

    job, db, calls = _upkeep(monkeypatch, sleeps=sleep)
    _hold(_foreign_pid())

    rc = job.main(["--wait-for-crawl", "90", "--max-minutes", "5"])

    assert rc == 0
    assert waited, "did not wait for the held lock"
    assert [c[0] for c in calls] == ["sweep", "check", "backup"]
    for name, holder, _, _ in calls:
        assert holder is not None and holder["pid"] == os.getpid(), name
    sweep_args = calls[0][2] + tuple(calls[0][3].values())
    assert 300.0 in sweep_args
    assert run_lock.holder() is None
    inserts, updates = _rows(db)
    assert len(inserts) == 1 and len(updates) == 1
    row_sql = inserts[0]["insert"] + json.dumps(inserts[0]["params"])
    assert "index_upkeep" in row_sql and "ALL" in row_sql and "started" in row_sql
    up = updates[0]["params"]
    vals = list(up.values())
    assert inserts[0]["log_id"] in vals and "completed" in vals and 512 in vals
    note = next(v for v in vals if isinstance(v, str) and "l1_missing" in v)
    assert "l1_missing=0" in note and "l2_missing=0" in note and "backup=ok" in note and "swept=512" in note


@pytest.mark.parametrize("check", [RuntimeError("scroll failed"), "drift"])
def test_ac4_backup_still_runs_when_the_check_fails_or_finds_drift(monkeypatch, check):
    job, db, calls = _upkeep(monkeypatch, check=_diffs(missing=1) if check == "drift" else check)

    rc = job.main(["--wait-for-crawl", "1"])

    assert rc == 1
    assert [c[0] for c in calls] == ["sweep", "check", "backup"]
    _, updates = _rows(db)
    assert len(updates) == 1 and "failed" in updates[0]["params"].values()


def test_ac4_failed_sweep_or_backup_exits_nonzero_and_still_writes_one_row(monkeypatch):
    rec = _module("newscrawler.tools.index_reconciler")
    for kw in (dict(sweep=rec.ReconcileResult(error="ChunkSearchUnavailable: down")), dict(sweep=RuntimeError("x")),
               dict(backup=1), dict(backup=RuntimeError("snapshot timeout"))):
        job, db, calls = _upkeep(monkeypatch, **kw)
        assert job.main(["--wait-for-crawl", "1"]) == 1, kw
        assert [c[0] for c in calls] == ["sweep", "check", "backup"], kw
        inserts, updates = _rows(db)
        assert len(inserts) == 1 and len(updates) == 1 and "failed" in updates[0]["params"].values(), kw


def test_ac4_lock_still_held_after_the_wait_exits_2_and_runs_nothing(monkeypatch):
    job, db, calls = _upkeep(monkeypatch, sleeps=lambda s: None)
    _hold(_foreign_pid())

    assert job.main(["--wait-for-crawl", "1"]) == 2
    assert calls == [] and db.crawl_log == []


def test_ac4_lock_taken_between_wait_and_take_exits_2(monkeypatch):
    job, db, calls = _upkeep(monkeypatch)
    monkeypatch.setattr(job, "wait_for_lock", lambda *a, **k: True)
    _hold(_foreign_pid())

    assert job.main(["--wait-for-crawl", "1"]) == 2
    assert calls == [] and db.crawl_log == []


@pytest.mark.parametrize("argv", [["--wait-for-crawl", "0"], ["--max-minutes", "0"], ["--max-minutes", "-1"],
                                  ["--batch-size", "0"]])
def test_ac4_non_positive_arguments_exit_2(monkeypatch, argv):
    job, db, calls = _upkeep(monkeypatch)
    assert _rc(job.main, argv) == 2
    assert calls == [] and db.crawl_log == []


def test_ac4_job_defaults_and_hygiene():
    job = _load_script("run_scheduled_index_upkeep")
    src = open(os.path.join(SCRIPTS, "run_scheduled_index_upkeep.py"), encoding="utf-8").read()
    for marker in ("_atomic_save_local", "ChunkFAISSDatasource", "DataFlowRepositoryImpl", "load_index", "init_crawler",
                   "process_event", "delete_vectors(", "rechunk(", "rechunk_articles(", "build_newsletter_service("):
        assert marker not in src, marker
    assert "01:30" in src and "not registered yet" in src
    ap_defaults = re.findall(r"--(wait-for-crawl|max-minutes)", src)
    assert {"wait-for-crawl", "max-minutes"} <= set(ap_defaults)
    from newscrawler.tools import repo_rules
    from pathlib import Path
    assert not [v for v in repo_rules.dotenv_violations(Path(REPO_ROOT)) if "run_scheduled_index_upkeep" in v[0]]
    assert callable(job._sweep) and callable(job._check) and callable(job._backup)
