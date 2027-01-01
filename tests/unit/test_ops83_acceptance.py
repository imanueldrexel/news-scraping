"""OPS-83 (#647) AC1-AC2: scripts/requeue_qdrant_mismatches.py queues every mismatch the Qdrant check reports."""
import importlib.util
import os
import sys

import pytest

from newscrawler.domain.repositories.chunk_search_repository import ChunkPoint, ScrollPage

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(REPO_ROOT, "scripts", "requeue_qdrant_mismatches.py")


def _script():
    assert os.path.isfile(SCRIPT), f"Missing {SCRIPT}"
    spec = importlib.util.spec_from_file_location("requeue_qdrant_mismatches_ops83", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = ["requeue_qdrant_mismatches.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


class _Result:
    def __init__(self, rows=(), scalar=None):
        self._rows, self._scalar = list(rows), scalar

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._scalar


class _Row:
    def __init__(self, chunk_id, topic="ekonomi", posted_at=20261201, source="KOMPAS"):
        self.chunk_id, self.sitemap_id, self.posted_at, self.sources = chunk_id, chunk_id + 1000, posted_at, source
        self.crawl_status, self.fetch_failures, self.articles_id, self.topic = "done", 0, 1, topic


class FakeDB:
    """Postgres answered by SQL shape: live chunks, chunk_index_queue, and the queue INSERT."""

    def __init__(self, live=(), queued=()):
        self.live = {1: [], 2: []}
        for level, row in live:
            self.live[level].append(row)
        self.queue = {int(c): None for c in queued}
        self.sql = []

    def get_session(self):
        db = self

        class S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def commit(self):
                pass

            def execute(self, sql, params=None):
                q = " ".join(str(sql).split())
                db.sql.append((q, params))
                if "to_regclass" in q:
                    return _Result(scalar=False)
                if q.startswith("INSERT INTO chunk_index_queue"):
                    for item in (params if isinstance(params, list) else [params]):
                        db.queue[item["chunk_id"]] = item["chunk_level"]
                    return _Result()
                if "FROM chunk_index_queue" in q and "ANY(:ids)" in q:
                    return _Result([(c,) for c in sorted(db.queue) if c in set(params["ids"])])
                if "COUNT(*)" in q and "chunk_index_queue" in q:
                    return _Result([(len(db.queue), None)])
                if "FROM chunks c" in q:
                    rows = [r for r in db.live[params["level"]] if r.chunk_id > params["last_id"]]
                    return _Result(sorted(rows, key=lambda r: r.chunk_id)[: params["limit"]])
                raise AssertionError(f"unexpected SQL: {q}")

        return S()


class FakeQdrant:
    def __init__(self, points=()):
        self.points = {1: [], 2: []}
        for level, p in points:
            self.points[level].append(p)
        self.writes = []

    def count(self, level):
        return len(self.points[level])

    def scroll(self, level, page=None, limit=1000):
        pts = sorted(self.points[level], key=lambda p: p.chunk_id)
        start = page or 0
        nxt = start + limit
        return ScrollPage(points=pts[start:nxt], next_page=nxt if nxt < len(pts) else None)

    def upsert(self, *a, **k):
        self.writes.append("upsert")

    def set_payload(self, *a, **k):
        self.writes.append("set_payload")

    def delete(self, *a, **k):
        self.writes.append("delete")


def _point(row, **override):
    f = dict(chunk_id=row.chunk_id, sitemap_id=row.sitemap_id, posted_at=row.posted_at, topic=row.topic, source=row.sources)
    f.update(override)
    return ChunkPoint(**f)


def _run(mod, db, qd, argv, monkeypatch):
    monkeypatch.setattr(mod, "_sources", lambda: (db, qd))
    return mod.main(argv)


def test_ac1_dry_run_reports_three_ids_and_writes_nothing(monkeypatch, capsys):
    mod = _script()
    ok, missing, mismatch, queued = _Row(10), _Row(11), _Row(12), _Row(13)
    db = FakeDB(live=[(2, r) for r in (ok, missing, mismatch, queued)], queued=[13, 99])
    qd = FakeQdrant(points=[
        (2, _point(ok)),
        (2, _point(mismatch, topic="politik")),
        (2, ChunkPoint(chunk_id=50, sitemap_id=1, posted_at=1, topic="x", source="S")),    # extra
        # chunk 13 is missing from Qdrant but already queued
    ])
    before = dict(db.queue)

    rc = _run(mod, db, qd, [], monkeypatch)

    out = capsys.readouterr().out
    assert rc == 0
    assert db.queue == before, "a dry run changed chunk_index_queue"
    assert not any(q.startswith("INSERT") for q, _ in db.sql)
    assert qd.writes == []
    l2 = [ln for ln in out.splitlines() if ln.startswith("L2")]
    assert l2 and "unqueued=3" in l2[0], out
    id_lines = " ".join(ln for ln in out.splitlines() if ln.startswith("  "))
    for cid in ("11", "12", "50"):
        assert cid in id_lines.replace("[", " ").replace("]", " ").replace(",", " ").split(), out
    assert "13" not in id_lines.replace("[", " ").replace("]", " ").replace(",", " ").split(), out


def test_ac2_apply_queues_exactly_the_25_extra_pairs_and_writes_no_qdrant(monkeypatch):
    mod = _script()
    extras = list(range(500, 525))
    db = FakeDB()
    qd = FakeQdrant(points=[(1, ChunkPoint(chunk_id=c, sitemap_id=1, posted_at=1, topic="x", source="S")) for c in extras])

    rc = _run(mod, db, qd, ["--apply"], monkeypatch)

    assert rc == 0
    assert db.queue == {c: 1 for c in extras}
    assert qd.writes == []


def test_apply_is_the_only_mode_that_inserts(monkeypatch):
    mod = _script()
    db = FakeDB()
    qd = FakeQdrant(points=[(1, ChunkPoint(chunk_id=7, sitemap_id=1, posted_at=1, topic="x", source="S"))])
    assert _run(mod, db, qd, [], monkeypatch) == 0
    assert db.queue == {}
