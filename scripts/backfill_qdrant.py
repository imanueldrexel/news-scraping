#!/usr/bin/env python3
import argparse
import gc
import logging
import os
import pickle
import sys
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dotenv import load_dotenv

load_dotenv(os.path.join(REPO_ROOT, ".env"))

import faiss
from sqlalchemy import text

from newscrawler.core.constants import VECTOR_DB_NAME_L1, VECTOR_DB_NAME_L2
from newscrawler.infrastructure.datasource.dataflow.write.faiss import index_generation
from newscrawler.tools.index_reconciler import (
    HEALTH_OK,
    BackfillRow,
    ChunkSearchUnavailable,
    EncoderMismatchError,
    IndexReconciler,
    build_encoder_record,
    build_reconciler,
    is_terminal_chunk,
)
from newscrawler.tools.run_lock import RunLock, RunLockHeld

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("backfill_qdrant")

WIB = timezone(timedelta(hours=7))
CRAWL_WINDOWS = (
    (time(6, 50), time(10, 30), "07:00 crawl window (06:50-10:30 WIB)"),
    (time(18, 50), time(22, 0), "19:00 crawl window (18:50-22:00 WIB)"),
)
FAISS_DIRS = {
    1: os.path.join(REPO_ROOT, VECTOR_DB_NAME_L1),
    2: os.path.join(REPO_ROOT, VECTOR_DB_NAME_L2),
}
DEFAULT_BATCH_SIZE = 512
DEFAULT_PAGE_SIZE = 5000
DEFAULT_SAMPLE = 500

PAGE_SQL = text(
    "SELECT c.chunk_id, c.sitemap_id, c.chunk_level, c.text_content, c.embedding_id, "
    "s.posted_at, s.sources, s.crawl_status, s.fetch_failures, a.articles_id, a.topic "
    "FROM chunks c "
    "JOIN sitemaps s ON s.sitemap_id = c.sitemap_id "
    "LEFT JOIN articles a ON a.sitemap_id = c.sitemap_id "
    "WHERE c.chunk_level = :level AND c.chunk_id > :last_id "
    "ORDER BY c.chunk_id LIMIT :limit"
)


class FaissRefused(RuntimeError):
    pass


class WindowOpened(RuntimeError):
    def __init__(self, window: str):
        super().__init__(window)
        self.window = window


def crawl_window(now: datetime) -> Optional[str]:
    local = now.replace(tzinfo=WIB) if now.tzinfo is None else now.astimezone(WIB)
    t = local.time()
    return next((name for start, end, name in CRAWL_WINDOWS if start <= t < end), None)


def window_check(now_fn: Callable[[], datetime]) -> Callable[[], None]:
    def check() -> None:
        window = crawl_window(now_fn())
        if window:
            raise WindowOpened(window)
    return check


def _emit(msg: str, log: Callable[[str], None] = logger.info) -> None:
    print(msg)
    log(msg)


@dataclass(frozen=True)
class LevelCounts:
    level: int
    faiss_vectors: int
    faiss_orphans: int
    unmapped_chunks: int
    mapped_points: int
    terminal_skipped: int
    faiss_duplicate_ids: int

    @property
    def live_chunks(self) -> int:
        return self.mapped_points + self.unmapped_chunks

    def fields(self) -> str:
        return (f"level={self.level} faiss_vectors={self.faiss_vectors} faiss_orphans={self.faiss_orphans} "
                f"unmapped_chunks={self.unmapped_chunks} mapped_points={self.mapped_points} "
                f"terminal_skipped={self.terminal_skipped} faiss_duplicate_ids={self.faiss_duplicate_ids}")


@dataclass(frozen=True)
class VerifyResult:
    level: int
    counts: LevelCounts
    live_chunks: int
    qdrant_count: int
    missing_in_qdrant: int
    extra_in_qdrant: int

    @property
    def passed(self) -> bool:
        return self.qdrant_count == self.live_chunks and self.missing_in_qdrant == 0 and self.extra_in_qdrant == 0


@dataclass
class FaissLevel:
    level: int
    ntotal: int
    eid_to_pos: Dict[str, int]
    duplicate_ids: int
    index: object = None


@dataclass
class PagePlan:
    mapped: List[Tuple[int, object]] = field(default_factory=list)
    unmapped: List[object] = field(default_factory=list)
    terminal: int = 0


def plan_page(rows: Sequence, eid_to_pos: Dict[str, int], referenced: bytearray) -> PagePlan:
    plan = PagePlan()
    for r in rows:
        pos = eid_to_pos.get(r.embedding_id)
        if pos is not None:
            referenced[pos] = 1
        if is_terminal_chunk(r.articles_id, r.crawl_status, r.fetch_failures):
            plan.terminal += 1
        elif pos is None:
            plan.unmapped.append(r)
        else:
            plan.mapped.append((pos, r))
    return plan


def classify_level(faiss_level: FaissLevel, referenced: bytearray, mapped: int, unmapped: int,
                   terminal: int) -> LevelCounts:
    orphans = sum(1 for pos in faiss_level.eid_to_pos.values() if not referenced[pos])
    return LevelCounts(level=faiss_level.level, faiss_vectors=faiss_level.ntotal, faiss_orphans=orphans,
                       unmapped_chunks=unmapped, mapped_points=mapped, terminal_skipped=terminal,
                       faiss_duplicate_ids=faiss_level.duplicate_ids)


def _stored_positions(db_dir: str) -> Dict[int, str]:
    with open(os.path.join(db_dir, "index.pkl"), "rb") as f:
        docstore, index_to_docstore_id = pickle.load(f)
    unstored = sum(1 for eid in index_to_docstore_id.values() if eid not in docstore._dict)
    del docstore
    gc.collect()
    if unstored:
        raise FaissRefused(f"{db_dir}: {unstored} mapped positions point at no stored document")
    return index_to_docstore_id


def open_faiss_level(level: int, with_vectors: bool) -> FaissLevel:
    db_dir = FAISS_DIRS[level]
    expected = build_encoder_record()
    with index_generation.save_lock(db_dir):
        if os.path.isdir(index_generation.journal_dir(db_dir)):
            raise FaissRefused(f"{db_dir}: a save interrupted after its commit point was not rolled forward "
                               f"({index_generation.journal_dir(db_dir)})")
        if not all(os.path.isfile(os.path.join(db_dir, name)) for name in index_generation.INDEX_FILES):
            raise FaissRefused(f"{db_dir} holds no FAISS index")
        enc = index_generation.read_encoder(db_dir)
        if enc is None:
            raise FaissRefused(f"{db_dir} has no encoder.json: its vectors are of an unknown encoder")
        if (enc.get("model"), enc.get("revision")) != (expected.model, expected.revision):
            raise FaissRefused(f"{db_dir} encoder {enc.get('model')}@{enc.get('revision')} is not this "
                               f"process's encoder {expected.model}@{expected.revision}")
        index_to_docstore_id = _stored_positions(db_dir)
        index = faiss.read_index(os.path.join(db_dir, "index.faiss"),
                                 faiss.IO_FLAG_MMAP_IFC | faiss.IO_FLAG_READ_ONLY)
        ntotal = index.ntotal
        if set(index_to_docstore_id) != set(range(ntotal)):
            raise FaissRefused(f"{db_dir}: index.faiss holds {ntotal} vectors but index.pkl maps "
                               f"{len(index_to_docstore_id)} positions")
    if not with_vectors:
        index = None
    eid_to_pos: Dict[str, int] = {}
    duplicates = 0
    for pos in sorted(index_to_docstore_id):
        eid = index_to_docstore_id[pos]
        if eid in eid_to_pos:
            duplicates += 1
        else:
            eid_to_pos[eid] = pos
    del index_to_docstore_id
    gc.collect()
    return FaissLevel(level=level, ntotal=ntotal, eid_to_pos=eid_to_pos, duplicate_ids=duplicates, index=index)


def chunk_pages(sql_client, level: int, page_size: int, check: Callable[[], None]) -> Iterator[List]:
    last_id = 0
    while True:
        check()
        with sql_client.get_session() as session:
            rows = session.execute(PAGE_SQL, {"level": level, "last_id": last_id, "limit": page_size}).fetchall()
        if not rows:
            return
        seen = set()
        page = []
        for r in rows:
            if r.chunk_id not in seen:
                seen.add(r.chunk_id)
                page.append(r)
        yield page
        last_id = int(rows[-1].chunk_id)


def backfill_rows(index, batch: Sequence[Tuple[Optional[int], object]]) -> List[BackfillRow]:
    out = []
    for pos, r in sorted(batch, key=lambda item: (item[0] is None, item[0] or 0)):
        out.append(BackfillRow(
            chunk_id=int(r.chunk_id), sitemap_id=int(r.sitemap_id), posted_at=r.posted_at, topic=r.topic,
            source=r.sources,
            vector=None if pos is None else index.reconstruct(int(pos)).tolist(),
            text=r.text_content if pos is None else None,
        ))
    return out


def _rate(count: int, seconds: float) -> float:
    return count / seconds if seconds > 0 else 0.0


def backfill_level(reconciler: IndexReconciler, level: int, page_size: int, batch_size: int,
                   check: Callable[[], None]) -> None:
    fl = open_faiss_level(level, with_vectors=True)
    reconciler.ensure_collections()
    referenced = bytearray(fl.ntotal)
    mapped = unmapped = terminal = upserted = reembedded = 0
    embed_seconds = 0.0
    try:
        for rows in chunk_pages(reconciler.sql_alchemy_client, level, page_size, check):
            plan = plan_page(rows, fl.eid_to_pos, referenced)
            terminal += plan.terminal
            live = sorted(plan.mapped + [(None, r) for r in plan.unmapped], key=lambda item: item[1].chunk_id)
            for start in range(0, len(live), batch_size):
                if start:
                    check()
                batch = live[start:start + batch_size]
                write = reconciler.backfill(level, backfill_rows(fl.index, batch))
                upserted += write.upserted
                reembedded += write.reembedded
                embed_seconds += write.embed_seconds
                mapped += write.upserted - write.reembedded
                unmapped += write.reembedded
        counts = classify_level(fl, referenced, mapped, unmapped, terminal)
        _emit(f"{counts.fields()} upserted={upserted} reembedded={reembedded} "
              f"reembed_chunks_per_s={_rate(reembedded, embed_seconds):.1f}")
    except WindowOpened:
        _emit(f"level={level} stopped upserted={upserted} reembedded={reembedded} "
              f"mapped_points={mapped} unmapped_chunks={unmapped} terminal_skipped={terminal}", logger.warning)
        raise
    finally:
        del fl, referenced
        gc.collect()


def verify_level(reconciler: IndexReconciler, level: int, page_size: int, sample: int,
                 check: Callable[[], None]) -> Tuple[VerifyResult, List[str]]:
    fl = open_faiss_level(level, with_vectors=False)
    referenced = bytearray(fl.ntotal)
    live_ids = set()
    mapped = unmapped = terminal = 0
    texts: List[str] = []
    for rows in chunk_pages(reconciler.sql_alchemy_client, level, page_size, check):
        plan = plan_page(rows, fl.eid_to_pos, referenced)
        terminal += plan.terminal
        mapped += len(plan.mapped)
        unmapped += len(plan.unmapped)
        for r in [r for _, r in plan.mapped] + plan.unmapped:
            live_ids.add(int(r.chunk_id))
            if len(texts) < sample:
                texts.append(r.text_content or "")
    counts = classify_level(fl, referenced, mapped, unmapped, terminal)
    del fl, referenced
    gc.collect()
    check()
    qdrant_count = reconciler.collection_count(level)
    qdrant_ids = reconciler.collection_point_ids(level, check)
    result = VerifyResult(level=level, counts=counts, live_chunks=len(live_ids), qdrant_count=qdrant_count,
                          missing_in_qdrant=len(live_ids - qdrant_ids), extra_in_qdrant=len(qdrant_ids - live_ids))
    return result, texts


def run_verify(reconciler: IndexReconciler, levels: Sequence[int], page_size: int, sample: int,
               check: Callable[[], None]) -> int:
    health = reconciler.qdrant_health()
    if health != HEALTH_OK:
        _emit(f"failed: Qdrant health is {health}: news_l1/news_l2 must exist and record this process's "
              f"encoder {build_encoder_record().as_dict()}", logger.error)
        return 1
    results = []
    est_seconds = 0.0
    sampled = timed = 0
    timed_seconds = 0.0
    for i, level in enumerate(levels):
        if i:
            check()
        res, texts = verify_level(reconciler, level, page_size, sample, check)
        count, seconds = reconciler.measure_embed_throughput(texts, check=check) if texts else (0, 0.0)
        rate = _rate(count, seconds)
        if rate > 0:
            est_seconds += res.live_chunks / rate
        sampled += len(texts)
        timed += count
        timed_seconds += seconds
        c = res.counts
        line = (f"level={level} faiss_orphans={c.faiss_orphans} unmapped_chunks={c.unmapped_chunks} "
                f"mapped_points={c.mapped_points} terminal_skipped={c.terminal_skipped} "
                f"qdrant_count={res.qdrant_count} live_chunks={res.live_chunks} "
                f"missing_in_qdrant={res.missing_in_qdrant} extra_in_qdrant={res.extra_in_qdrant} "
                f"reembed_chunks_per_s={rate:.1f} {'PASS' if res.passed else 'FAIL'}")
        _emit(line)
        results.append(res)
    total_live = sum(r.live_chunks for r in results)
    hours = f"{est_seconds / 3600:.2f}" if est_seconds > 0 else "n/a"
    _emit(f"throughput sample={sampled} timed={timed} reembed_chunks_per_s={_rate(timed, timed_seconds):.1f} "
          f"live_chunks={total_live} est_full_rebuild_hours={hours}")
    return 0 if all(r.passed for r in results) else 1


def run_backfill(reconciler: IndexReconciler, levels: Sequence[int], page_size: int, batch_size: int,
                 check: Callable[[], None]) -> int:
    for i, level in enumerate(levels):
        if i:
            check()
        backfill_level(reconciler, level, page_size, batch_size, check)
    return 0


def _build_reconciler() -> IndexReconciler:
    return build_reconciler()


def main(argv=None, now_fn: Optional[Callable[[], datetime]] = None) -> int:
    ap = argparse.ArgumentParser(description="Backfill Qdrant news_l1/news_l2 from FAISS (SYS-294).")
    ap.add_argument("--level", type=int, choices=(1, 2), help="only this chunk level (default: 1 then 2)")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="points per Qdrant upsert")
    ap.add_argument("--page-size", type=int, default=DEFAULT_PAGE_SIZE, help="chunk rows per Postgres page")
    ap.add_argument("--verify", action="store_true", help="compare Qdrant with live chunks; write nothing")
    ap.add_argument("--sample", type=int, default=DEFAULT_SAMPLE, help="--verify: texts per level to time")
    args = ap.parse_args(argv)
    for flag, value, least in (("--batch-size", args.batch_size, 1), ("--page-size", args.page_size, 1),
                               ("--sample", args.sample, 0)):
        if value < least:
            _emit(f"refusing: {flag} must be >= {least}, got {value}", logger.error)
            return 2
    now_fn = now_fn or (lambda: datetime.now(WIB))
    levels = [args.level] if args.level else [1, 2]

    window = crawl_window(now_fn())
    if window:
        _emit(f"refusing: inside the {window}; run outside the crawl windows", logger.error)
        return 2
    check = window_check(now_fn)
    try:
        with RunLock(purpose="backfill_qdrant"):
            reconciler = _build_reconciler()
            if args.verify:
                return run_verify(reconciler, levels, args.page_size, args.sample, check)
            return run_backfill(reconciler, levels, args.page_size, args.batch_size, check)
    except RunLockHeld as exc:
        _emit(f"refusing: .scheduled_crawl.lock is held: {exc}", logger.error)
        return 2
    except WindowOpened as exc:
        _emit(f"stopped: the {exc.window} opened; re-run after it (backfill upserts are idempotent)",
              logger.warning)
        return 3
    except FaissRefused as exc:
        _emit(f"refusing: {exc}", logger.error)
        return 1
    except (ChunkSearchUnavailable, EncoderMismatchError) as exc:
        _emit(f"failed: {type(exc).__name__}: {exc}", logger.error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
