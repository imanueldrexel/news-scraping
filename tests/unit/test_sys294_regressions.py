"""SYS-294 (#607) regressions for the Interrogate review findings M1-M4 of scripts/backfill_qdrant.py.

M1 index.faiss is memory-mapped, never read into the heap, and opened only after the docstore is freed.
M2 the crawl-window guard runs before every FAISS open, Postgres page, Qdrant read and embed, in the
   backfill and in --verify, and stops with exit 3.
M3 --verify fails when Qdrant's recorded encoder is not this process's.
M4 --page-size/--batch-size/--sample are validated, and a level with no live chunk still creates the
   collections so --verify passes after it.
"""
import gc
import os
import pickle
from types import SimpleNamespace

import faiss
import numpy as np
import psutil
import pytest

from tests.unit import test_sys294_acceptance as acc
from newscrawler.tools import index_reconciler as ir
from newscrawler.tools import run_lock

world = acc.world


def _world_with(tmp_path, monkeypatch, rows, store=None, embed=None):
    mod = acc._script()
    acc._write_faiss(str(tmp_path / "NEWS_L1"), acc.L1_POSITIONS)
    acc._write_faiss(str(tmp_path / "NEWS_L2"), acc.L2_POSITIONS)
    db = acc.FakeDB(rows)
    store = store if store is not None else acc.FakeStore()
    embed = embed if embed is not None else acc.FakeEmbed()
    rec = ir.IndexReconciler(sql_alchemy_client=db, chunk_search=store, embed_documents=embed)
    monkeypatch.setattr(mod, "FAISS_DIRS", {1: str(tmp_path / "NEWS_L1"), 2: str(tmp_path / "NEWS_L2")})
    monkeypatch.setattr(mod, "_build_reconciler", lambda: rec)
    return SimpleNamespace(mod=mod, db=db, store=store, embed=embed, rec=rec, tmp=tmp_path)


# ── M1: mmap, and never the docstore beside the vectors ───────────────────────

def _docstores_alive():
    from langchain_community.docstore.in_memory import InMemoryDocstore
    gc.collect()
    return sum(1 for o in gc.get_objects() if isinstance(o, InMemoryDocstore))


@pytest.mark.parametrize("with_vectors", [True, False])
def test_m1_index_faiss_is_mmapped_after_the_docstore_is_freed(world, monkeypatch, with_vectors):
    from newscrawler.infrastructure.datasource.dataflow.write.faiss import index_generation

    def no_pair(*a, **k):
        raise AssertionError("read_disk_pair reads all of index.faiss into the heap")
    monkeypatch.setattr(index_generation, "read_disk_pair", no_pair)
    real_read = faiss.read_index
    opened = []
    baseline = _docstores_alive()

    def spy(path, flags=0):
        opened.append((flags, _docstores_alive()))
        return real_read(path, flags)
    monkeypatch.setattr(faiss, "read_index", spy)
    fl = world.mod.open_faiss_level(1, with_vectors=with_vectors)
    assert opened == [(faiss.IO_FLAG_MMAP_IFC | faiss.IO_FLAG_READ_ONLY, baseline)], \
        "index.faiss is opened once, memory-mapped, with no unpickled docstore alive"
    assert fl.ntotal == len(acc.L1_POSITIONS)
    assert fl.eid_to_pos == {e: i for i, e in enumerate(acc.L1_POSITIONS)}
    if with_vectors:
        for i, e in enumerate(acc.L1_POSITIONS):
            assert np.array_equal(fl.index.reconstruct(i), acc._vec(e)), "reconstruct() is bit-identical"
    else:
        assert fl.index is None


def test_m1_opening_a_level_holds_no_copy_of_the_vectors(tmp_path, monkeypatch):
    from langchain_community.docstore.in_memory import InMemoryDocstore
    from langchain_core.documents import Document

    n = 100_000
    d = tmp_path / "NEWS_L1"
    d.mkdir()
    index = faiss.IndexFlatL2(acc.DIM)
    index.add(np.random.default_rng(7).random((n, acc.DIM), dtype=np.float32))
    faiss.write_index(index, str(d / "index.faiss"))
    del index
    with open(d / "index.pkl", "wb") as f:
        pickle.dump((InMemoryDocstore({f"e{i}": Document(page_content="") for i in range(n)}),
                     {i: f"e{i}" for i in range(n)}), f)
    (d / "encoder.json").write_text(__import__("json").dumps(acc._encoder()), encoding="utf-8")
    mod = acc._script()
    monkeypatch.setattr(mod, "FAISS_DIRS", {1: str(d)})
    file_mb = os.path.getsize(d / "index.faiss") / 2 ** 20
    gc.collect()
    proc = psutil.Process()
    before = proc.memory_info().rss
    fl = mod.open_faiss_level(1, with_vectors=True)
    gc.collect()
    held_mb = (proc.memory_info().rss - before) / 2 ** 20
    assert fl.ntotal == n
    assert held_mb < 0.25 * file_mb, f"opening held {held_mb:.1f} MB for a {file_mb:.1f} MB index.faiss"


def test_m1_a_journal_left_by_an_interrupted_save_is_refused(world, capsys):
    os.makedirs(str(world.tmp / "NEWS_L1") + ".commit")
    rc, out = acc._run(world, capsys, [])
    assert rc == 1 and "commit point" in out
    assert world.store.points == {1: {}, 2: {}}


def test_m1_a_missing_index_pkl_is_refused(world, capsys):
    os.remove(world.tmp / "NEWS_L1" / "index.pkl")
    rc, out = acc._run(world, capsys, [])
    assert rc == 1 and "holds no FAISS index" in out


def test_m1_a_position_mapped_to_no_stored_document_is_refused(world, capsys):
    path = world.tmp / "NEWS_L1" / "index.pkl"
    with open(path, "rb") as f:
        docstore, mapping = pickle.load(f)
    docstore._dict.pop("e3")
    with open(path, "wb") as f:
        pickle.dump((docstore, mapping), f)
    rc, out = acc._run(world, capsys, [])
    assert rc == 1 and "1 mapped positions point at no stored document" in out
    assert world.store.points == {1: {}, 2: {}}


# ── M2: the window is checked before every stage ──────────────────────────────

class _Clock:
    """now_fn that is outside the windows until its `opens_at`-th call, inside from then on."""

    def __init__(self, log, opens_at=None):
        self.log, self.opens_at, self.calls = log, opens_at, 0

    def __call__(self):
        self.calls += 1
        self.log.append("check")
        return acc.IN_EVENING if self.opens_at and self.calls >= self.opens_at else acc.OUTSIDE


def _record_io(w, monkeypatch, log, verify):
    real_open = w.mod.open_faiss_level
    monkeypatch.setattr(w.mod, "open_faiss_level", lambda level, with_vectors: (log.append("open"),
                                                                                 real_open(level, with_vectors))[1])
    real_session = w.db.get_session
    monkeypatch.setattr(w.db, "get_session", lambda: (log.append("fetch"), real_session())[1])
    if verify:
        for name in ("scroll", "count"):
            real = getattr(w.store, name)
            monkeypatch.setattr(w.store, name, (lambda n, r: lambda *a, **k: (log.append(n), r(*a, **k))[1])(name, real))
        real_embed = w.rec.embed_documents
        monkeypatch.setattr(w.rec, "embed_documents", lambda texts: (log.append("embed"), real_embed(texts))[1])
    else:
        real_backfill = w.rec.backfill
        monkeypatch.setattr(w.rec, "backfill", lambda level, rows: (log.append("write"), real_backfill(level, rows))[1])


def _unguarded(log):
    return [(i, log[i - 1], ev) for i, ev in enumerate(log)
            if ev != "check" and not (log[i - 1] == "check" or (ev == "write" and log[i - 1] == "fetch"))]


ARGVS = {
    "backfill": ["--batch-size", "2"],
    "backfill-page-1": ["--batch-size", "2", "--page-size", "1"],
    "verify": ["--verify", "--sample", "20"],
    "verify-page-1": ["--verify", "--sample", "20", "--page-size", "1"],
}


@pytest.mark.parametrize("name", sorted(ARGVS))
def test_m2_every_faiss_open_page_qdrant_read_and_embed_follows_a_window_check(world, capsys, monkeypatch, name):
    verify = name.startswith("verify")
    if verify:
        assert acc._run(world, capsys, [])[0] == 0
    log = []
    _record_io(world, monkeypatch, log, verify)
    assert world.mod.main(ARGVS[name], now_fn=_Clock(log)) == 0, capsys.readouterr().out
    assert log[0] == "check" and log.count("open") == 2
    assert {"fetch", "scroll", "count", "embed"} <= set(log) if verify else "write" in log
    assert _unguarded(log) == [], f"I/O with no window check before it: {log}"


@pytest.mark.parametrize("name", sorted(ARGVS))
def test_m2_a_window_opening_at_any_check_stops_with_exit_3_and_releases_the_lock(world, capsys, name):
    verify = name.startswith("verify")
    if verify:
        assert acc._run(world, capsys, [])[0] == 0
    clean = _Clock([])
    assert world.mod.main(ARGVS[name], now_fn=clean) == 0
    capsys.readouterr()
    assert clean.calls > 6
    for k in range(2, clean.calls + 1):
        log = []
        clock = _Clock(log, opens_at=k)
        rc = world.mod.main(ARGVS[name], now_fn=clock)
        out = capsys.readouterr().out
        assert rc == 3, f"window at check {k}: rc={rc}\n{out}"
        assert clock.calls == k, "nothing more is checked or done once the window is seen"
        assert "stopped: the 19:00 crawl window" in out
        assert run_lock.holder() is None and not os.path.exists(run_lock.LOCK_PATH)


def test_m2_terminal_only_pages_stop_at_the_window(tmp_path, capsys, monkeypatch):
    rows = [acc._row(1, 1, "e1")] + [acc._row(c, 1, None, articles_id=None, crawl_status="rejected_filter")
                                      for c in (2, 3, 4)]
    w = _world_with(tmp_path, monkeypatch, rows)
    writes = []
    real = w.rec.backfill
    w.rec.backfill = lambda level, batch: (writes.append(level), real(level, batch))[1]
    rc = w.mod.main(["--level", "1", "--page-size", "1"], now_fn=lambda: acc.IN_EVENING if writes else acc.OUTSIDE)
    assert rc == 3
    assert [p["last_id"] for _, p in w.db.sql] == [0], "no page is read once the window opened"


# ── M3: --verify gates on Qdrant's recorded encoder ──────────────────────────

@pytest.mark.parametrize("health", ["encoder_mismatch", "unavailable"])
def test_m3_verify_fails_before_faiss_when_qdrant_is_not_healthy(world, capsys, monkeypatch, health):
    assert acc._run(world, capsys, [])[0] == 0
    sql_before = len(world.db.sql)
    monkeypatch.setattr(world.store, "health", lambda: health)

    def no_open(*a, **k):
        raise AssertionError("opened FAISS after an unhealthy Qdrant")
    monkeypatch.setattr(world.mod, "open_faiss_level", no_open)
    rc, out = acc._run(world, capsys, ["--verify"])
    assert rc == 1
    assert f"Qdrant health is {health}" in out and "PASS" not in out
    assert len(world.db.sql) == sql_before
    assert run_lock.holder() is None


def test_m3_verify_fails_on_a_real_qdrant_holding_another_encoder(tmp_path, capsys, monkeypatch):
    from qdrant_client import QdrantClient
    from newscrawler.domain.repositories.chunk_search_repository import EncoderRecord
    from newscrawler.infrastructure.repositories.chunk_search.qdrant_chunk_search_repository import (
        QdrantChunkSearchRepository,
    )

    client = QdrantClient(":memory:")
    other = EncoderRecord(model="sentence-transformers/OTHER", revision="deadbeef", runtime="onnx", precision="int8")
    w = _world_with(tmp_path, monkeypatch, acc._rows(), store=QdrantChunkSearchRepository(client, other))
    assert w.mod.main([], now_fn=lambda: acc.OUTSIDE) == 0
    real = ir.IndexReconciler(w.db, QdrantChunkSearchRepository(client, ir.build_encoder_record()), acc.FakeEmbed())
    monkeypatch.setattr(w.mod, "_build_reconciler", lambda: real)
    capsys.readouterr()
    rc = w.mod.main(["--verify", "--sample", "1"], now_fn=lambda: acc.OUTSIDE)
    out = capsys.readouterr().out
    assert rc == 1 and "encoder_mismatch" in out and "PASS" not in out


def test_m3_qdrant_health_reads_the_port():
    store = acc.FakeStore()
    assert ir.IndexReconciler(None, store, acc.FakeEmbed()).qdrant_health() == "ok"
    store.health = lambda: "encoder_mismatch"
    assert ir.IndexReconciler(None, store, acc.FakeEmbed()).qdrant_health() == "encoder_mismatch"


# ── M4: argument floors and an empty level ───────────────────────────────────

@pytest.mark.parametrize("argv", [
    ["--page-size", "0"], ["--page-size", "-1"], ["--batch-size", "0"], ["--batch-size", "-5"],
    ["--verify", "--page-size", "0"], ["--verify", "--sample", "-1"], ["--verify", "--batch-size", "0"],
])
def test_m4_a_page_batch_or_sample_below_its_floor_is_refused_with_exit_2(world, capsys, monkeypatch, argv):
    acc._forbid_io(world, monkeypatch)

    def no_lock(*a, **k):
        raise AssertionError("took the run lock with an invalid argument")
    monkeypatch.setattr(world.mod, "RunLock", no_lock)
    rc, out = acc._run(world, capsys, argv)
    assert rc == 2
    assert "must be >= " in out and argv[-2] in out


def test_m4_sample_zero_is_allowed_and_times_nothing(world, capsys):
    assert acc._run(world, capsys, [])[0] == 0
    world.embed.calls.clear()
    rc, out = acc._run(world, capsys, ["--verify", "--sample", "0"])
    assert rc == 0 and world.embed.calls == []
    assert "throughput sample=0" in out


def _all_terminal_rows():
    return [acc._row(1, 1, "e1", articles_id=None, crawl_status="rejected_filter"),
            acc._row(2, 2, "f1", articles_id=None, crawl_status="rejected_filter")]


def test_m4_a_level_with_no_live_chunk_still_ensures_the_collections(tmp_path, capsys, monkeypatch):
    w = _world_with(tmp_path, monkeypatch, _all_terminal_rows())
    assert w.mod.main(["--level", "1"], now_fn=lambda: acc.OUTSIDE) == 0
    assert w.store.ensured == 1 and w.store.upsert_calls == []


def test_m4_verify_passes_on_a_real_qdrant_after_a_backfill_with_no_live_chunk(tmp_path, capsys, monkeypatch):
    from qdrant_client import QdrantClient
    from newscrawler.infrastructure.repositories.chunk_search.qdrant_chunk_search_repository import (
        QdrantChunkSearchRepository,
    )

    client = QdrantClient(":memory:")
    w = _world_with(tmp_path, monkeypatch, _all_terminal_rows(),
                    store=QdrantChunkSearchRepository(client, ir.build_encoder_record()))
    assert w.mod.main(["--level", "1"], now_fn=lambda: acc.OUTSIDE) == 0
    assert client.collection_exists("news_l1") and client.collection_exists("news_l2")
    rc = w.mod.main(["--level", "1", "--verify"], now_fn=lambda: acc.OUTSIDE)
    assert rc == 0, capsys.readouterr().out


def test_the_lazy_embedder_stays_unloaded_without_unmapped_chunks_or_a_sample(tmp_path, capsys, monkeypatch):
    lazy = ir._LazyEmbedder()
    w = _world_with(tmp_path, monkeypatch, [acc._row(101, 1, "e1"), acc._row(201, 2, "f1")], embed=lazy)
    assert w.mod.main([], now_fn=lambda: acc.OUTSIDE) == 0
    assert w.mod.main(["--verify", "--sample", "0"], now_fn=lambda: acc.OUTSIDE) == 0
    assert lazy._fn is None, "MiniLM was loaded with nothing to embed"
