#!/usr/bin/env python3
"""SYS-330 (#692, ADR-045): Nightly 8-medoid semantic baseline builder from Qdrant `news_l1`.

    venv\\Scripts\\python.exe scripts/build_entity_baselines.py --dry-run
    venv\\Scripts\\python.exe scripts/build_entity_baselines.py [--as-of YYYY-MM-DD] [--days 60]

Fetches unit-normalized 384-d `news_l1` vectors via read-only HTTP GET on Qdrant,
computes <= 8 medoids per active entity using scikit-learn MiniBatchKMeans (< 200 MB RSS, $0 LLM),
and persists them to `entity_semantic_baselines` (unless `--dry-run`).
"""
import argparse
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


def build_baselines_for_entities(
    conn,
    *,
    as_of: date,
    window_days: int = 60,
    max_vectors_per_entity: int = 200,
    min_vectors: int = 3,
    entity_ids: Optional[Sequence[int]] = None,
    qdrant_url: str = DEFAULT_QDRANT_URL,
    dry_run: bool = False,
) -> Dict[str, float]:
    t0 = time.perf_counter()
    start_date = as_of - timedelta(days=window_days)
    with conn.cursor() as cur:
        if entity_ids is not None:
            targets = [int(e) for e in entity_ids]
        else:
            cur.execute(
                "SELECT DISTINCT m.entity_id "
                "FROM entity_mentions m "
                "JOIN entities e ON e.entity_id = m.entity_id "
                "WHERE m.posted_at >= %s AND m.posted_at <= %s "
                "  AND (e.ticker IS NOT NULL OR e.mention_count >= 10) "
                "ORDER BY m.entity_id",
                (start_date, as_of),
            )
            targets = [int(r[0]) for r in cur.fetchall()]

    entities_built = 0
    total_medoids = 0
    peak_rss = psutil.Process().memory_info().rss / (1024.0 * 1024.0)

    for eid in targets:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT c.chunk_id "
                "FROM entity_mentions m "
                "JOIN chunks c ON c.sitemap_id = m.sitemap_id AND c.chunk_level = 1 "
                "WHERE m.entity_id = %s AND m.posted_at >= %s AND m.posted_at <= %s "
                "ORDER BY c.chunk_id DESC "
                "LIMIT %s",
                (eid, start_date, as_of, max_vectors_per_entity),
            )
            chunk_ids = [int(r[0]) for r in cur.fetchall()]

        if len(chunk_ids) < min_vectors:
            continue

        vecs: List[np.ndarray] = []
        for cid in chunk_ids:
            v = fetch_l1_vector_get(cid, qdrant_url=qdrant_url)
            if v is not None:
                vecs.append(v)

        if len(vecs) < min_vectors:
            continue

        medoids = build_entity_medoids(vecs, max_medoids=MAX_MEDOIDS, random_state=42)
        if not dry_run:
            persist_entity_baselines(conn, entity_id=eid, as_of=as_of, medoids=medoids, sample_count=len(vecs))
            conn.commit()
        entities_built += 1
        total_medoids += len(medoids)
        peak_rss = max(peak_rss, psutil.Process().memory_info().rss / (1024.0 * 1024.0))

    return {
        "entities_scanned": len(targets),
        "entities_built": entities_built,
        "total_medoids": total_medoids,
        "peak_rss_mb": round(peak_rss, 2),
        "runtime_s": round(time.perf_counter() - t0, 2),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build nightly 8-medoid entity semantic baselines from Qdrant news_l1.")
    parser.add_argument("--as-of", type=str, default=date.today().isoformat(), help="Snapshot date YYYY-MM-DD")
    parser.add_argument("--days", type=int, default=60, help="Trailing days of L1 vectors per entity")
    parser.add_argument("--limit-entities", type=int, default=0, help="Optional cap on number of entities")
    parser.add_argument("--dry-run", action="store_true", help="Read-only mode; persist nothing")
    args = parser.parse_args(argv)

    as_of = date.fromisoformat(args.as_of)
    conn = _connect(dry_run=args.dry_run)
    try:
        entity_ids = None
        if args.limit_entities > 0:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT entity_id FROM entities WHERE ticker IS NOT NULL ORDER BY mention_count DESC LIMIT %s",
                    (args.limit_entities,),
                )
                entity_ids = [int(r[0]) for r in cur.fetchall()]
        stats = build_baselines_for_entities(
            conn,
            as_of=as_of,
            window_days=args.days,
            entity_ids=entity_ids,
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
