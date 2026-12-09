"""SYS-294 (#607, ADR-040 P1-d) AC1-AC3 and --verify: backfill Qdrant news_l1/news_l2 from FAISS reconstruct().

A synthetic FAISS pair per level (IndexFlatL2 + index.pkl + encoder.json), a fake Postgres that pages
chunk rows by keyset, and an in-memory ChunkSearchRepository keyed on point_id = chunk_id stand in for
the real stores. The backfill runs through IndexReconciler.backfill, the one Qdrant writer.
"""
import importlib.util
import json
import os
import pickle
import zlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import faiss
import numpy as np
import pytest

from newscrawler.domain.repositories.chunk_search_repository import (
    ChunkPoint,
    ChunkSearchRepository,
    EncoderMismatchError,
    ScrollPage,
)
from newscrawler.tools import run_lock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT_REL = "scripts/backfill_qdrant.py"
SCRIPT = os.path.join(REPO, *SCRIPT_REL.split("/"))
DIM = 384
WIB = timezone(timedelta(hours=7))
OUTSIDE = datetime(2026, 12, 9, 12, 0, tzinfo=WIB)
IN_MORNING = datetime(2026, 12, 9, 7, 30, tzinfo=WIB)
IN_EVENING = datetime(2026, 12, 9, 19, 30, tzinfo=WIB)


def _script():
    assert os.path.isfile(SCRIPT), f"missing {SCRIPT_REL}"
    spec = importlib.util.spec_from_file_location("backfill_qdrant", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _reconciler_module():
    from newscrawler.tools import index_reconciler
    return index_reconciler


def _vec(seed: str) -> np.ndarray:
    v = np.random.default_rng(zlib.crc32(seed.encode())).random(DIM).astype("float32")
    return v / np.linalg.norm(v)


class FakeEmbed:
    def __init__(self, dim=DIM):
        self.calls = []
        self.dim = dim

    def __call__(self, texts):
        self.calls.append(list(texts))
        return [list(map(float, _vec("embed:" + t)))[: self.dim] for t in texts]

    @property
    def texts(self):
        return [t for call in self.calls for t in call]


class FakeStore(ChunkSearchRepository):
    """Qdrant stand-in: a point per (level, chunk_id); an upsert of an existing id replaces it."""

    def __init__(self, mismatch=False):
        self.points = {1: {}, 2: {}}
        self.upsert_calls = []
        self.ensured = 0
        self.mismatch = mismatch

    def ensure_collections(self):
        self.ensured += 1

    def search(self, level, vector, k, filters=None):
        return []

    def vectors(self, level, chunk_ids):
        return {c: list(self.points[level][c].vector) for c in chunk_ids if c in self.points[level]}

    def lead_vectors(self, sitemap_ids):
        return {}

    def upsert(self, level, points):
        if self.mismatch:
            raise EncoderMismatchError("news_l%d holds vectors of another encoder" % level)
        points = list(points)
        self.upsert_calls.append((level, [p.chunk_id for p in points]))
        for p in points:
            assert p.vector is not None and len(p.vector) == DIM
            self.points[level][int(p.chunk_id)] = p

    def delete(self, level, chunk_ids):
        raise AssertionError("the backfill only upserts")

    def set_payload(self, level, points):
        raise AssertionError("the backfill only upserts")

    def scroll(self, level, page=None, limit=1000):
        ids = sorted(i for i in self.points[level] if page is None or i >= page)
        sel, rest = ids[:limit], ids[limit:]
        pts = [ChunkPoint(chunk_id=i, sitemap_id=self.points[level][i].sitemap_id,
                          posted_at=self.points[level][i].posted_at, topic=self.points[level][i].topic,
                          source=self.points[level][i].source) for i in sel]
        return ScrollPage(pts, rest[0] if rest else None)

    def count(self, level):
        return len(self.points[level])

    def health(self):
        return "ok"


class _Result:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchall(self):
        return list(self._rows)


class FakeDB:
    """Pages chunk rows by (chunk_level, chunk_id > last_id, LIMIT); any queue SQL fails the test."""

    def __init__(self, rows):
        self.rows = rows
        self.sql = []

    def get_session(self):
        db = self

        class _Session:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                q = " ".join(str(sql).split())
                db.sql.append((q, params))
                assert "chunk_index_queue" not in q, "the backfill must not read or write chunk_index_queue"
                assert q.lstrip().upper().startswith("SELECT"), f"the backfill only reads Postgres: {q}"
                assert "FROM chunks" in q, f"unexpected SQL: {q}"
                p = params or {}
                sel = sorted((r for r in db.rows if r.chunk_level == p["level"] and r.chunk_id > p["last_id"]),
                             key=lambda r: r.chunk_id)
                return _Result(sel[: p["limit"]])

            def commit(self):
                raise AssertionError("the backfill must not commit to Postgres")

        return _Session()


def _row(chunk_id, level, eid, *, sitemap_id=None, articles_id=1, topic="ekonomi", crawl_status="crawled",
         fetch_failures=0, posted_at=20261201, sources="KOMPAS"):
    return SimpleNamespace(chunk_id=chunk_id, sitemap_id=sitemap_id or chunk_id * 10, chunk_level=level,
                           text_content=f"teks {chunk_id}", embedding_id=eid, posted_at=posted_at,
                           sources=sources, crawl_status=crawl_status, fetch_failures=fetch_failures,
                           articles_id=articles_id, topic=topic)


def _encoder():
    rec = _reconciler_module().build_encoder_record()
    return {"model": rec.model, "revision": rec.revision}


def _write_faiss(directory, positions, encoder="default", drop_position=None):
    """positions: docstore id of each FAISS position, in order (a repeated id is a duplicate)."""
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_core.documents import Document

    os.makedirs(directory)
    index = faiss.IndexFlatL2(DIM)
    index.add(np.stack([_vec(e) for e in positions]))
    faiss.write_index(index, os.path.join(directory, "index.faiss"))
    docstore = InMemoryDocstore({e: Document(page_content=e, metadata={}) for e in positions})
    mapping = {i: e for i, e in enumerate(positions) if i != drop_position}
    with open(os.path.join(directory, "index.pkl"), "wb") as f:
        pickle.dump((docstore, mapping), f)
    if encoder is not None:
        with open(os.path.join(directory, "encoder.json"), "w", encoding="utf-8") as f:
            json.dump(_encoder() if encoder == "default" else encoder, f)


L1_POSITIONS = ["e1", "e2", "e3", "e4", "e5"]
L2_POSITIONS = ["f1", "f2", "f1"]


def _rows():
    return [
        _row(101, 1, "e1"),
        _row(102, 1, "e2", topic="politik"),
        _row(102, 1, "e2", topic="politik"),
        _row(103, 1, "e3", articles_id=None, topic=None),
        _row(104, 1, None, sources="DETIK"),
        _row(105, 1, "e5", articles_id=None, topic=None, crawl_status="rejected_filter"),
        _row(106, 1, "gone-uuid", posted_at=None),
        _row(107, 1, None, articles_id=None, topic=None, fetch_failures=99),
        _row(201, 2, "f1"),
        _row(202, 2, None, topic="hukum"),
    ]


LIVE = {1: {101, 102, 103, 104, 106}, 2: {201, 202}}
MAPPED_EID = {101: "e1", 102: "e2", 103: "e3", 201: "f1"}
UNMAPPED = {104, 106, 202}
EXPECTED_COUNTS = {
    1: dict(faiss_vectors=5, faiss_orphans=1, unmapped_chunks=2, mapped_points=3, terminal_skipped=2,
            faiss_duplicate_ids=0),
    2: dict(faiss_vectors=3, faiss_orphans=1, unmapped_chunks=1, mapped_points=1, terminal_skipped=0,
            faiss_duplicate_ids=1),
}


@pytest.fixture
def world(tmp_path, monkeypatch):
    mod = _script()
    _write_faiss(str(tmp_path / "NEWS_L1"), L1_POSITIONS)
    _write_faiss(str(tmp_path / "NEWS_L2"), L2_POSITIONS)
    db, store, embed = FakeDB(_rows()), FakeStore(), FakeEmbed()
    rec = _reconciler_module().IndexReconciler(sql_alchemy_client=db, chunk_search=store, embed_documents=embed)
    built = []

    def build():
        built.append(rec)
        return rec
    monkeypatch.setattr(mod, "FAISS_DIRS", {1: str(tmp_path / "NEWS_L1"), 2: str(tmp_path / "NEWS_L2")})
    monkeypatch.setattr(mod, "_build_reconciler", build)
    return SimpleNamespace(mod=mod, db=db, store=store, embed=embed, rec=rec, built=built, tmp=tmp_path)


def _fields(out, level, key="faiss_orphans"):
    lines = [ln for ln in out.splitlines() if f"level={level}" in ln.split() and f"{key}=" in ln]
    assert lines, f"no level={level} line with {key}= in:\n{out}"
    return dict(t.split("=", 1) for t in lines[-1].split() if "=" in t)


def _ints(fields, keys):
    return {k: int(fields[k]) for k in keys}


def _run(world, capsys, argv, now=OUTSIDE):
    rc = world.mod.main(argv, now_fn=lambda: now)
    return rc, capsys.readouterr().out


# ── AC1: lock and crawl-window guard ─────────────────────────────────────────

def _hold_foreign_lock():
    import psutil
    mine = {os.getpid(), os.getppid()}
    pid = next(p.info["pid"] for p in psutil.process_iter(["pid"]) if p.info["pid"] not in mine and p.info["pid"] > 4)
    with open(run_lock.LOCK_PATH, "w", encoding="utf-8") as f:
        json.dump({"pid": pid, "create_time": psutil.Process(pid).create_time(),
                   "started_at": "2026-12-09T00:00:00+00:00", "purpose": "scheduled crawl"}, f)


def _forbid_io(world, monkeypatch):
    from newscrawler.infrastructure.datasource.dataflow.write.faiss import index_generation

    def boom(what):
        def _f(*a, **k):
            raise AssertionError(f"touched {what} before the guard refused")
        return _f
    monkeypatch.setattr(index_generation, "read_disk_pair", boom("the FAISS pair"))
    monkeypatch.setattr(faiss, "read_index", boom("FAISS vectors"))
    monkeypatch.setattr(world.mod, "_build_reconciler", boom("the reconciler/Qdrant/Postgres"))


@pytest.mark.parametrize("argv", [[], ["--verify"]])
def test_ac1_a_held_lock_refuses_with_exit_2_before_faiss_or_qdrant(world, capsys, monkeypatch, argv):
    _hold_foreign_lock()
    _forbid_io(world, monkeypatch)
    rc, out = _run(world, capsys, argv)
    assert rc == 2
    assert "scheduled_crawl.lock" in out
    assert world.store.points == {1: {}, 2: {}}


@pytest.mark.parametrize("argv", [[], ["--verify"]])
@pytest.mark.parametrize("now,name", [(IN_MORNING, "07:00 crawl window"), (IN_EVENING, "19:00 crawl window")])
def test_ac1_inside_a_crawl_window_refuses_with_exit_2_before_taking_the_lock(world, capsys, monkeypatch,
                                                                              argv, now, name):
    _forbid_io(world, monkeypatch)

    def no_lock(*a, **k):
        raise AssertionError("took the run lock inside a crawl window")
    monkeypatch.setattr(world.mod, "RunLock", no_lock)
    rc, out = _run(world, capsys, argv, now=now)
    assert rc == 2
    assert name in out
    assert not os.path.exists(run_lock.LOCK_PATH)


@pytest.mark.parametrize("hms,inside", [
    ("06:49:59", None), ("06:50:00", "07:00"), ("10:29:59", "07:00"), ("10:30:00", None),
    ("18:49:59", None), ("18:50:00", "19:00"), ("21:59:59", "19:00"), ("22:00:00", None),
])
def test_ac1_crawl_window_boundaries_are_half_open_in_wib(hms, inside):
    mod = _script()
    h, m, s = map(int, hms.split(":"))
    got = mod.crawl_window(datetime(2026, 12, 9, h, m, s, tzinfo=WIB))
    if inside is None:
        assert got is None
    else:
        assert got is not None and got.startswith(inside)
    assert mod.crawl_window(datetime(2026, 12, 9, h, m, s)) == got, "a naive time is read as WIB"
    utc = datetime(2026, 12, 9, h, m, s, tzinfo=WIB).astimezone(timezone.utc)
    assert mod.crawl_window(utc) == got, "an aware time is converted to WIB"


def test_ac1_a_window_opening_mid_run_stops_before_the_next_batch_with_exit_3(world, capsys):
    calls = []

    def now():
        calls.append(1)
        return OUTSIDE if len(calls) <= 2 else IN_EVENING
    rc = world.mod.main(["--batch-size", "2"], now_fn=now)
    out = capsys.readouterr().out
    assert rc == 3
    assert "19:00 crawl window" in out
    written = len(world.store.points[1]) + len(world.store.points[2])
    assert 0 < written < len(LIVE[1]) + len(LIVE[2]), "it must stop between batches, after the first"
    assert "upserted=" in out, "it prints its progress so far"
    assert run_lock.holder() is None and not os.path.exists(run_lock.LOCK_PATH), "the run lock is released"


def test_ac1_the_lock_is_held_for_the_whole_run(world, capsys):
    seen = []
    real = world.store.upsert

    def spy(level, points):
        seen.append((run_lock.holder() or {}).get("purpose"))
        return real(level, points)
    world.store.upsert = spy
    rc, _ = _run(world, capsys, ["--batch-size", "2"])
    assert rc == 0
    assert seen and all(p == "backfill_qdrant" for p in seen)
    assert run_lock.holder() is None


# ── AC2: three counts, reconstruct() copies, re-embed only unmapped live rows ──

def test_ac2_prints_the_three_counts_per_level(world, capsys):
    rc, out = _run(world, capsys, [])
    assert rc == 0
    for level, expected in EXPECTED_COUNTS.items():
        f = _fields(out, level)
        assert _ints(f, expected) == expected, out
        assert int(f["upserted"]) == len(LIVE[level])
        assert int(f["reembedded"]) == expected["unmapped_chunks"]
        assert "reembed_chunks_per_s" in f


def test_ac2_mapped_vectors_are_faiss_reconstruct_and_never_re_embedded(world, capsys):
    rc, _ = _run(world, capsys, [])
    assert rc == 0
    for level, live in LIVE.items():
        assert set(world.store.points[level]) == live
    l1 = faiss.read_index(str(world.tmp / "NEWS_L1" / "index.faiss"))
    l2 = faiss.read_index(str(world.tmp / "NEWS_L2" / "index.faiss"))
    for cid, eid in MAPPED_EID.items():
        level, index, positions = (1, l1, L1_POSITIONS) if cid < 200 else (2, l2, L2_POSITIONS)
        stored = np.asarray(world.store.points[level][cid].vector, dtype="float32")
        assert np.allclose(stored, index.reconstruct(positions.index(eid)), atol=1e-6)
    texts = world.embed.texts
    assert sorted(texts) == sorted(f"teks {c}" for c in UNMAPPED), "only unmapped live chunks are re-embedded"
    for cid in UNMAPPED:
        level = 1 if cid < 200 else 2
        assert np.allclose(world.store.points[level][cid].vector, _vec(f"embed:teks {cid}"), atol=1e-6)


def test_ac2_payload_is_sitemap_posted_at_topic_source(world, capsys):
    rc, _ = _run(world, capsys, [])
    assert rc == 0
    by_id = {r.chunk_id: r for r in _rows()}
    for level, live in LIVE.items():
        for cid in live:
            p, r = world.store.points[level][cid], by_id[cid]
            assert (p.chunk_id, p.sitemap_id, p.posted_at, p.topic, p.source) == (
                cid, r.sitemap_id, r.posted_at, r.topic, r.sources)


def test_ac2_terminal_rows_and_faiss_orphans_are_not_written(world, capsys):
    rc, _ = _run(world, capsys, [])
    assert rc == 0
    assert 105 not in world.store.points[1] and 107 not in world.store.points[1]
    assert "teks 105" not in world.embed.texts and "teks 107" not in world.embed.texts


def test_ac2_the_queue_is_untouched_and_collections_are_ensured_once(world, capsys):
    rc, _ = _run(world, capsys, [])
    assert rc == 0
    assert world.db.sql, "it reads chunk rows from Postgres"
    assert all("chunk_index_queue" not in q for q, _ in world.db.sql)
    assert all("c.chunk_id > :last_id" in q and "ORDER BY c.chunk_id" in q for q, _ in world.db.sql), \
        "keyset pagination by chunk_id"
    assert world.store.ensured == 1


def test_ac2_level_flag_backfills_only_that_level(world, capsys):
    rc, out = _run(world, capsys, ["--level", "2"])
    assert rc == 0
    assert world.store.points[1] == {} and set(world.store.points[2]) == LIVE[2]


@pytest.mark.parametrize("encoder", [None, {"model": "sentence-transformers/other", "revision": "x"},
                                     "wrong-revision"])
def test_ac2_a_faiss_encoder_other_than_this_process_is_refused(tmp_path, capsys, monkeypatch, encoder):
    mod = _script()
    if encoder == "wrong-revision":
        encoder = dict(_encoder(), revision="0000000000000000000000000000000000000000")
    _write_faiss(str(tmp_path / "NEWS_L1"), L1_POSITIONS, encoder=encoder)
    _write_faiss(str(tmp_path / "NEWS_L2"), L2_POSITIONS)
    store = FakeStore()
    rec = _reconciler_module().IndexReconciler(FakeDB(_rows()), store, FakeEmbed())
    monkeypatch.setattr(mod, "FAISS_DIRS", {1: str(tmp_path / "NEWS_L1"), 2: str(tmp_path / "NEWS_L2")})
    monkeypatch.setattr(mod, "_build_reconciler", lambda: rec)
    rc = mod.main([], now_fn=lambda: OUTSIDE)
    out = capsys.readouterr().out
    assert rc not in (0, 2, 3)
    assert "encoder" in out.lower()
    assert store.points[1] == {}


def test_ac2_a_qdrant_encoder_mismatch_is_refused(world, capsys):
    world.store.mismatch = True
    rc, out = _run(world, capsys, [])
    assert rc not in (0, 2, 3)
    assert "EncoderMismatchError" in out
    assert run_lock.holder() is None


def test_ac2_a_torn_faiss_pair_is_refused(tmp_path, capsys, monkeypatch):
    mod = _script()
    _write_faiss(str(tmp_path / "NEWS_L1"), L1_POSITIONS, drop_position=2)
    _write_faiss(str(tmp_path / "NEWS_L2"), L2_POSITIONS)
    store = FakeStore()
    rec = _reconciler_module().IndexReconciler(FakeDB(_rows()), store, FakeEmbed())
    monkeypatch.setattr(mod, "FAISS_DIRS", {1: str(tmp_path / "NEWS_L1"), 2: str(tmp_path / "NEWS_L2")})
    monkeypatch.setattr(mod, "_build_reconciler", lambda: rec)
    rc = mod.main([], now_fn=lambda: OUTSIDE)
    assert rc not in (0, 2, 3)
    assert store.points[1] == {}


def test_ac2_reconciler_backfill_copies_given_vectors_and_embeds_only_the_rest():
    ir = _reconciler_module()
    store, embed = FakeStore(), FakeEmbed()

    class NoDB:
        def get_session(self):
            raise AssertionError("IndexReconciler.backfill must not touch Postgres")
    rec = ir.IndexReconciler(NoDB(), store, embed)
    given = list(map(float, _vec("given")))
    rows = [
        ir.BackfillRow(chunk_id=1, sitemap_id=10, posted_at=20261201, topic="ekonomi", source="KOMPAS", vector=given),
        ir.BackfillRow(chunk_id=2, sitemap_id=20, posted_at=None, topic=None, source="DETIK", text="teks 2"),
    ]
    res = rec.backfill(2, rows)
    assert res.upserted == 2 and res.reembedded == 1 and res.embed_seconds >= 0
    assert embed.calls == [["teks 2"]]
    assert np.allclose(store.points[2][1].vector, given)
    assert (store.points[2][2].sitemap_id, store.points[2][2].posted_at, store.points[2][2].topic,
            store.points[2][2].source) == (20, None, None, "DETIK")
    embed.calls.clear()
    res = rec.backfill(2, rows[:1])
    assert res.reembedded == 0 and embed.calls == []
    assert store.ensured == 1, "collections are ensured once per reconciler"


def test_ac2_live_has_one_definition_shared_with_the_reconciler():
    ir = _reconciler_module()
    assert ir.is_terminal_chunk(None, "rejected_filter", 0)
    assert ir.is_terminal_chunk(None, "crawled", 10 ** 6)
    assert not ir.is_terminal_chunk(7, "rejected_filter", 10 ** 6), "a chunk with an article is live"
    assert not ir.is_terminal_chunk(None, "crawled", 0)
    src = open(SCRIPT, encoding="utf-8").read()
    assert "is_terminal_chunk" in src


def test_ac2_the_re_embedder_is_pytorch_minilm_fp32(monkeypatch):
    ir = _reconciler_module()
    rec = ir.build_encoder_record()
    assert (rec.runtime, rec.precision) == ("pytorch", "fp32")
    import newscrawler.infrastructure.network.clients.sqlalchemy_client as sac
    monkeypatch.setattr(sac, "SQLAlchemyClient", lambda: FakeDB([]))
    monkeypatch.setattr(ir, "build_qdrant_repository", lambda **k: FakeStore())
    built = _script()._build_reconciler()
    assert isinstance(built.embed_documents, ir._LazyEmbedder)


def test_ac2_the_script_passes_the_vector_writer_guard_and_static_gates():
    import importlib
    import sys as _sys
    _sys.path.insert(0, os.path.join(REPO, "tests", "unit"))
    try:
        guard = importlib.import_module("test_vector_writer_guard")
    finally:
        _sys.path.pop(0)
    src = open(SCRIPT, encoding="utf-8").read()
    assert guard.violations(SCRIPT_REL, src) == []
    for banned in ("load_index", "ChunkFAISSDatasource", "DataFlowRepositoryImpl", "_atomic_save_local",
                   ".load_local(", "chunk_search", "qdrant_client", ".upsert(", ".delete(", ".set_payload("):
        assert banned not in src, f"{SCRIPT_REL} contains {banned!r}"
    from pathlib import Path
    from newscrawler.tools import repo_rules
    assert [v for v in repo_rules.dotenv_violations(Path(REPO)) if v[0] == SCRIPT_REL] == []


# ── AC3: idempotent re-runs ──────────────────────────────────────────────────

COUNT_KEYS = ("faiss_vectors", "faiss_orphans", "unmapped_chunks", "mapped_points", "terminal_skipped",
              "faiss_duplicate_ids", "upserted", "reembedded")


def test_ac3_two_runs_are_idempotent_on_point_id_chunk_id(world, capsys):
    rc1, out1 = _run(world, capsys, ["--batch-size", "2"])
    first = {lvl: dict(world.store.points[lvl]) for lvl in (1, 2)}
    calls1 = len(world.store.upsert_calls)
    rc2, out2 = _run(world, capsys, ["--batch-size", "2"])
    assert rc1 == rc2 == 0
    for level in (1, 2):
        assert _ints(_fields(out1, level), COUNT_KEYS) == _ints(_fields(out2, level), COUNT_KEYS)
        assert world.store.count(level) == len(LIVE[level])
        assert set(world.store.points[level]) == set(first[level]) == LIVE[level]
        for cid, p in world.store.points[level].items():
            assert np.allclose(p.vector, first[level][cid].vector)
    for _, ids in world.store.upsert_calls:
        assert len(ids) == len(set(ids)), "no duplicate point in one upsert"
    second = [cid for _, ids in world.store.upsert_calls[calls1:] for cid in ids]
    assert sorted(second) == sorted(LIVE[1] | LIVE[2]), "the re-run rewrites each live chunk once"


# ── --verify ─────────────────────────────────────────────────────────────────

VERIFY_KEYS = ("faiss_orphans", "unmapped_chunks", "mapped_points", "terminal_skipped", "qdrant_count",
               "live_chunks", "missing_in_qdrant", "extra_in_qdrant")


def test_verify_passes_after_a_backfill_and_prints_counts_and_throughput(world, capsys):
    assert _run(world, capsys, [])[0] == 0
    calls = len(world.store.upsert_calls)
    world.embed.calls.clear()
    rc, out = _run(world, capsys, ["--verify", "--sample", "3"])
    assert rc == 0, out
    for level, expected in EXPECTED_COUNTS.items():
        f = _ints(_fields(out, level, "qdrant_count"), VERIFY_KEYS)
        assert f["qdrant_count"] == f["live_chunks"] == len(LIVE[level])
        assert f["missing_in_qdrant"] == 0 and f["extra_in_qdrant"] == 0
        for k in ("faiss_orphans", "unmapped_chunks", "mapped_points", "terminal_skipped"):
            assert f[k] == expected[k]
    assert "reembed_chunks_per_s=" in out and "est_full_rebuild_hours=" in out
    assert len(world.store.upsert_calls) == calls, "--verify writes nothing"
    live_texts = {f"teks {c}" for lvl in LIVE.values() for c in lvl}
    assert world.embed.texts and set(world.embed.texts) <= live_texts, "the timed sample is live chunk text"


@pytest.mark.parametrize("drift", ["missing", "extra"])
def test_verify_fails_with_exit_1_on_drift(world, capsys, drift):
    assert _run(world, capsys, [])[0] == 0
    if drift == "missing":
        world.store.points[1].pop(104)
    else:
        world.store.points[1][999] = ChunkPoint(chunk_id=999, sitemap_id=1, posted_at=None, topic=None,
                                                source="X", vector=[0.0] * DIM)
    rc, out = _run(world, capsys, ["--verify", "--sample", "3"])
    assert rc == 1
    f = _ints(_fields(out, 1, "qdrant_count"), VERIFY_KEYS)
    assert f["missing_in_qdrant" if drift == "missing" else "extra_in_qdrant"] == 1


def test_verify_result_passes_only_when_qdrant_equals_live():
    mod = _script()
    counts = mod.LevelCounts(level=1, faiss_vectors=5, faiss_orphans=1, unmapped_chunks=2, mapped_points=3,
                             terminal_skipped=2, faiss_duplicate_ids=0)
    assert counts.live_chunks == 5
    ok = mod.VerifyResult(level=1, counts=counts, live_chunks=5, qdrant_count=5, missing_in_qdrant=0,
                          extra_in_qdrant=0)
    assert ok.passed
    assert not mod.VerifyResult(1, counts, 5, 4, 1, 0).passed
    assert not mod.VerifyResult(1, counts, 5, 6, 0, 1).passed
    assert not mod.VerifyResult(1, counts, 5, 5, 1, 1).passed


def test_measure_embed_throughput_warms_up_outside_the_timer():
    ir = _reconciler_module()
    embed = FakeEmbed()
    rec = ir.IndexReconciler(None, FakeStore(), embed)
    texts = [f"t{i}" for i in range(20)]
    count, seconds = rec.measure_embed_throughput(texts, warmup=16)
    assert count == 4 and seconds >= 0
    assert [len(c) for c in embed.calls] == [16, 4]
    embed.calls.clear()
    assert rec.measure_embed_throughput(texts[:5], warmup=16)[0] == 5
    assert [len(c) for c in embed.calls] == [5]
    bad = ir.IndexReconciler(None, FakeStore(), FakeEmbed(dim=10))
    with pytest.raises(Exception):
        bad.measure_embed_throughput(texts[:3])


def test_collection_helpers_read_counts_and_ids():
    ir = _reconciler_module()
    store = FakeStore()
    for cid in range(1, 2501):
        store.points[2][cid] = ChunkPoint(chunk_id=cid, sitemap_id=cid, posted_at=None, topic=None, source="X",
                                          vector=[0.0] * DIM)
    rec = ir.IndexReconciler(None, store, FakeEmbed())
    assert rec.collection_count(2) == 2500
    assert rec.collection_point_ids(2) == set(range(1, 2501))
    assert rec.collection_point_ids(1) == set()
