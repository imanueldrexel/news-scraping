#!/usr/bin/env python3
"""SYS-330 (#692, ADR-045) / OPS-90 (#714): Nightly 8-medoid semantic baseline builder from Qdrant `news_l1`.

    venv\\Scripts\\python.exe scripts/build_entity_baselines.py --dry-run
    venv\\Scripts\\python.exe scripts/build_entity_baselines.py [--as-of YYYY-MM-DD] [--days 60]

Fetches unit-normalized 384-d `news_l1` vectors via batched read-only HTTP POST on Qdrant
(`/collections/news_l1/points`), computes <= 8 medoids per active/watched entity using
scikit-learn MiniBatchKMeans (< 300 MB RSS, < 60 s, $0 LLM), and persists them to
`entity_semantic_baselines` (unless `--dry-run`).
"""
import argparse
from collections import defaultdict
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sys
import time
from typing import Dict, List, Optional, Sequence
import urllib.error
import urllib.request

import numpy as np
import psutil
import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core.ews_engine import (  # noqa: E402
    MAX_MEDOIDS,
    build_entity_medoids,
    persist_entity_baselines,
)

DEFAULT_QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
DEFAULT_MIN_MENTIONS = 100
DEFAULT_MAX_ENTITIES = 850
DEFAULT_MAX_VECTORS_PER_ENTITY = 100
DEFAULT_ENTITY_BATCH_SIZE = 50
DEFAULT_QDRANT_BATCH_SIZE = 256


def fetch_l1_vector_get(chunk_id: int, qdrant_url: str = DEFAULT_QDRANT_URL, timeout: float = 5.0) -> Optional[np.ndarray]:
    """Read-only HTTP GET of a single 384-d vector from Qdrant `news_l1`."""
    url = f"{qdrant_url.rstrip('/')}/collections/news_l1/points/{int(chunk_id)}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        vec = payload.get("result", {}).get("vector")
        if not vec:
            return None
        return np.asarray(vec, dtype=np.float32)
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError, KeyError):
        return None


def fetch_l1_vectors_batch(
    chunk_ids: Sequence[int],
    *,
    qdrant_url: str = DEFAULT_QDRANT_URL,
    batch_size: int = DEFAULT_QDRANT_BATCH_SIZE,
    timeout: float = 10.0,
    session=None,
) -> Dict[int, np.ndarray]:
    """Read-only batched HTTP POST retrieval of 384-d vectors from Qdrant `news_l1`."""
    if not chunk_ids:
        return {}
    unique_ids = list(dict.fromkeys(int(c) for c in chunk_ids))
    url = f"{qdrant_url.rstrip('/')}/collections/news_l1/points"
    step = max(1, int(batch_size))
    out: Dict[int, np.ndarray] = {}
    owns_session = session is None
    sess = requests.Session() if owns_session else session
    try:
        for i in range(0, len(unique_ids), step):
            batch = unique_ids[i : i + step]
            try:
                resp = sess.post(
                    url,
                    json={"ids": batch, "with_vector": True, "with_payload": False},
                    timeout=timeout,
                )
                resp.raise_for_status()
                payload = resp.json()
            except Exception:
                continue
            for pt in payload.get("result") or ():
                pid = pt.get("id")
                vec = pt.get("vector")
                if pid is not None and vec:
                    try:
                        out[int(pid)] = np.asarray(vec, dtype=np.float32)
                    except (TypeError, ValueError):
                        continue
    finally:
        if owns_session:
            sess.close()
    return out


def _connect(dry_run: bool):
    import psycopg2

    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )
    if dry_run:
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            cur.execute("SHOW transaction_read_only")
            if str(cur.fetchone()[0]).lower() != "on":
                raise RuntimeError("dry-run requires transaction_read_only = on")
    return conn


def select_target_entities(
    conn,
    *,
    as_of: date,
    window_days: int = 60,
    min_mentions: int = DEFAULT_MIN_MENTIONS,
    max_entities: int = DEFAULT_MAX_ENTITIES,
    limit_entities: int = 0,
) -> List[int]:
    """Select watched, tickered, and high-activity entities in priority order."""
    start_date = as_of - timedelta(days=window_days)
    cap = int(limit_entities) if limit_entities and limit_entities > 0 else int(max_entities)
    watched_ids: List[int] = []

    with conn.cursor() as cur:
        cur.execute(
            "SELECT EXISTS ("
            "  SELECT 1 FROM information_schema.tables "
            "  WHERE table_schema = 'public' AND table_name = 'watch_specs'"
            ")"
        )
        row = cur.fetchone()
        if row and row[0]:
            cur.execute(
                "SELECT DISTINCT unnest(seed_entity_ids) AS entity_id "
                "FROM watch_specs WHERE seed_entity_ids IS NOT NULL "
                "ORDER BY entity_id"
            )
            watched_ids = [int(r[0]) for r in cur.fetchall() if r[0] is not None]

        limit_clause = "LIMIT %s" if cap > 0 else ""
        params = [start_date, as_of, int(min_mentions)]
        if cap > 0:
            params.append(cap)
        cur.execute(
            "SELECT m.entity_id "
            "FROM entity_mentions m "
            "JOIN entities e ON e.entity_id = m.entity_id "
            "WHERE m.posted_at >= %s AND m.posted_at <= %s "
            "  AND (e.ticker IS NOT NULL OR e.mention_count >= %s) "
            "GROUP BY m.entity_id, e.ticker, e.mention_count "
            "ORDER BY (e.ticker IS NOT NULL) DESC, e.mention_count DESC, m.entity_id "
            f"{limit_clause}",
            tuple(params),
        )
        active_ids = [int(r[0]) for r in cur.fetchall()]

    merged = list(dict.fromkeys(watched_ids + active_ids))
    if cap > 0:
        return merged[:cap]
    return merged


def _fetch_entity_chunk_ids_batch(
    conn,
    entity_ids: Sequence[int],
    *,
    start_date: date,
    as_of: date,
    max_vectors_per_entity: int,
) -> Dict[int, List[int]]:
    if not entity_ids:
        return {}
    by_entity: Dict[int, List[int]] = defaultdict(list)
    with conn.cursor() as cur:
        cur.execute(
            "WITH sub AS ("
            "  SELECT DISTINCT m.entity_id, c.chunk_id "
            "  FROM entity_mentions m "
            "  JOIN chunks c ON c.sitemap_id = m.sitemap_id AND c.chunk_level = 1 "
            "  WHERE m.entity_id = ANY(%s) AND m.posted_at >= %s AND m.posted_at <= %s"
            "), ranked AS ("
            "  SELECT entity_id, chunk_id, "
            "         ROW_NUMBER() OVER (PARTITION BY entity_id ORDER BY chunk_id DESC) AS rn "
            "  FROM sub"
            ") "
            "SELECT entity_id, chunk_id FROM ranked WHERE rn <= %s "
            "ORDER BY entity_id, chunk_id DESC",
            (list(entity_ids), start_date, as_of, int(max_vectors_per_entity)),
        )
        for eid, cid in cur.fetchall():
            by_entity[int(eid)].append(int(cid))
    return by_entity


def build_baselines_for_entities(
    conn,
    *,
    as_of: date,
    window_days: int = 60,
    max_vectors_per_entity: int = DEFAULT_MAX_VECTORS_PER_ENTITY,
    min_vectors: int = 3,
    min_mentions: int = DEFAULT_MIN_MENTIONS,
    max_entities: int = DEFAULT_MAX_ENTITIES,
    limit_entities: int = 0,
    entity_batch_size: int = DEFAULT_ENTITY_BATCH_SIZE,
    qdrant_batch_size: int = DEFAULT_QDRANT_BATCH_SIZE,
    entity_ids: Optional[Sequence[int]] = None,
    qdrant_url: str = DEFAULT_QDRANT_URL,
    dry_run: bool = False,
) -> Dict[str, float]:
    from concurrent.futures import ThreadPoolExecutor

    t0 = time.perf_counter()
    start_date = as_of - timedelta(days=window_days)
    if entity_ids is not None:
        targets = [int(e) for e in entity_ids]
    else:
        targets = select_target_entities(
            conn,
            as_of=as_of,
            window_days=window_days,
            min_mentions=min_mentions,
            max_entities=max_entities,
            limit_entities=limit_entities,
        )

    entities_built = 0
    total_medoids = 0
    peak_rss = psutil.Process().memory_info().rss / (1024.0 * 1024.0)
    step = max(1, int(entity_batch_size))

    def _compute_one(item):
        eid, vecs = item
        return eid, len(vecs), build_entity_medoids(vecs, max_medoids=MAX_MEDOIDS, random_state=42)

    with requests.Session() as http_session, ThreadPoolExecutor(max_workers=4) as pool:
        for i in range(0, len(targets), step):
            batch_eids = targets[i : i + step]
            chunks_by_entity = _fetch_entity_chunk_ids_batch(
                conn,
                batch_eids,
                start_date=start_date,
                as_of=as_of,
                max_vectors_per_entity=max_vectors_per_entity,
            )
            needed_chunk_ids: List[int] = []
            for eid in batch_eids:
                cids = chunks_by_entity.get(eid, [])
                if len(cids) >= min_vectors:
                    needed_chunk_ids.extend(cids)

            vec_map = fetch_l1_vectors_batch(
                needed_chunk_ids,
                qdrant_url=qdrant_url,
                batch_size=qdrant_batch_size,
                session=http_session,
            )

            work_items = []
            for eid in batch_eids:
                cids = chunks_by_entity.get(eid, [])
                if len(cids) < min_vectors:
                    continue
                vecs = [vec_map[cid] for cid in cids if cid in vec_map]
                if len(vecs) < min_vectors:
                    continue
                work_items.append((eid, vecs))

            batch_persisted = False
            for eid, sample_count, medoids in pool.map(_compute_one, work_items):
                if not dry_run:
                    persist_entity_baselines(
                        conn,
                        entity_id=eid,
                        as_of=as_of,
                        medoids=medoids,
                        sample_count=sample_count,
                    )
                    batch_persisted = True
                entities_built += 1
                total_medoids += len(medoids)

            if batch_persisted and not dry_run:
                conn.commit()
            peak_rss = max(peak_rss, psutil.Process().memory_info().rss / (1024.0 * 1024.0))

    return {
        "entities_scanned": len(targets),
        "entities_built": entities_built,
        "total_medoids": total_medoids,
        "peak_rss_mb": round(peak_rss, 2),
        "runtime_s": round(time.perf_counter() - t0, 2),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build nightly 8-medoid entity semantic baselines from Qdrant news_l1.")
    parser.add_argument("--as-of", type=str, default=date.today().isoformat(), help="Snapshot date YYYY-MM-DD")
    parser.add_argument("--days", type=int, default=60, help="Trailing days of L1 vectors per entity")
    parser.add_argument(
        "--min-mentions",
        type=int,
        default=DEFAULT_MIN_MENTIONS,
        help=f"Minimum mention_count for non-ticker active entities (default: {DEFAULT_MIN_MENTIONS})",
    )
    parser.add_argument(
        "--max-entities",
        type=int,
        default=DEFAULT_MAX_ENTITIES,
        help=f"Default cap on active/watched entities per nightly run (default: {DEFAULT_MAX_ENTITIES})",
    )
    parser.add_argument("--limit-entities", type=int, default=0, help="Optional override cap on number of entities")
    parser.add_argument("--dry-run", action="store_true", help="Read-only mode; persist nothing")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    as_of = date.fromisoformat(args.as_of)
    conn = _connect(dry_run=args.dry_run)
    try:
        stats = build_baselines_for_entities(
            conn,
            as_of=as_of,
            window_days=args.days,
            min_mentions=args.min_mentions,
            max_entities=args.max_entities,
            limit_entities=args.limit_entities,
            dry_run=args.dry_run,
        )
    finally:
        conn.close()

    mode = "dry-run" if args.dry_run else "write"
    print(
        f"entity_semantic_baselines [{mode}] as_of={as_of} "
        f"entities={stats['entities_built']}/{stats['entities_scanned']} "
        f"medoids={stats['total_medoids']} peak_rss_mb={stats['peak_rss_mb']} "
        f"runtime_s={stats['runtime_s']} llm_cost=$0.00"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
