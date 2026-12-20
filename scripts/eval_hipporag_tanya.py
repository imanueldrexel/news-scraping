#!/usr/bin/env python3
"""SYS-339 (#705, ADR-052): Live read-only HippoRAG evaluation harness for /tanya.

Measures every pre-registered ADR-052 gate against production `newsaggregator` (strictly
`transaction_read_only = on`) + read-only Qdrant at $0.0000 LLM spend:
  - G52-1: Multi-hop Recall@5 lift >= +25.0 pp over baseline Qdrant+FTS
  - G52-2: Single-hop top-5 overlap >= 0.98 (<= 1 ms bypass overhead) and isolated
           HippoRAG-added warm overhead p95 < 100 ms (AC3 owner amendment, Item 88 e1743,
           2026-12-20; full end-to-end baseline vs HippoRAG p50/p95 still logged)
  - G52-3: data/hippo_graph.npz < 45 MB disk and web lazy-load RSS delta <= +60 MB

Usage:
    venv\\Scripts\\python.exe scripts/eval_hipporag_tanya.py --dataset data/eval/multihop_40.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import List, Optional, Sequence

import numpy as np
import psutil
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core.hippo_graph import HIPPO_GRAPH_PATH, HippoGraph  # noqa: E402
from newscrawler.infrastructure.repositories.chunk_search import dense_backend  # noqa: E402
from newscrawler.infrastructure.repositories.chunk_search.port_dense_client import PortDenseClient  # noqa: E402
from newscrawler.web.query_processor import QueryProcessor  # noqa: E402


class _ReadOnlySQLAlchemyClient:
    """SQLAlchemy client wrapper that enforces PostgreSQL default_transaction_read_only = on."""

    def __init__(self, dbname: Optional[str] = None):
        host = os.getenv("POSTGRES_DB_HOST", "localhost")
        port = int(os.getenv("POSTGRES_DB_PORT", "5431"))
        user = os.getenv("POSTGRES_DB_USER", "postgres")
        password = os.getenv("POSTGRES_DB_PASS", "postgres")
        db = dbname or os.getenv("POSTGRES_DB_NAME", "newsaggregator")
        url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"
        self.engine = create_engine(url, pool_pre_ping=True)

        @event.listens_for(self.engine, "connect")
        def _set_readonly(dbapi_conn, _connection_record):
            dbapi_conn.set_session(readonly=True, autocommit=False)

        self._session_factory = sessionmaker(bind=self.engine)
        # Assert transaction_read_only = on immediately
        with self.get_session() as session:
            ro = session.execute(text("SHOW transaction_read_only")).scalar()
            if str(ro).lower() != "on":
                raise RuntimeError(f"Refusing to run eval: transaction_read_only={ro!r}")

    @contextmanager
    def get_session(self):
        session = self._session_factory()
        try:
            yield session
        finally:
            session.close()


def _recall_at_k(hits: Sequence[dict], gold_sids: Sequence[int], k: int = 5) -> float:
    gold = set(int(g) for g in gold_sids)
    if not gold:
        return 0.0
    found = {int(h["sitemap_id"]) for h in hits[:k] if h.get("sitemap_id") is not None}
    return 1.0 if (found & gold) else 0.0


def _overlap_at_k(base_hits: Sequence[dict], hippo_hits: Sequence[dict], k: int = 5) -> float:
    b = [int(h["sitemap_id"]) for h in base_hits[:k] if h.get("sitemap_id") is not None]
    h = [int(x["sitemap_id"]) for x in hippo_hits[:k] if x.get("sitemap_id") is not None]
    if not b and not h:
        return 1.0
    denom = max(len(b), len(h), 1)
    return len(set(b) & set(h)) / denom


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only live AC3 eval for HippoRAG /tanya (SYS-339, ADR-052).")
    parser.add_argument("--dataset", type=Path, default=Path("data/eval/multihop_40.json"))
    parser.add_argument("--graph", type=Path, default=HIPPO_GRAPH_PATH)
    parser.add_argument("--output", type=Path, default=Path("reports/intel_eval/sys339_hipporag_eval.json"))
    parser.add_argument("--db-name", type=str, default=None)
    args = parser.parse_args(argv)

    if not args.dataset.is_file():
        print(f"ERROR: dataset not found: {args.dataset}", file=sys.stderr)
        return 2
    if not args.graph.is_file():
        print(f"ERROR: hippo_graph.npz not found: {args.graph}", file=sys.stderr)
        return 2

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    multihop_items = dataset.get("multihop") or []
    single_hop_items = dataset.get("single_hop") or []
    if not multihop_items:
        print("ERROR: dataset contains 0 multihop items", file=sys.stderr)
        return 2

    disk_mb = args.graph.stat().st_size / (1024 * 1024)

    # Measure web lazy-load RSS delta cleanly before loading encoder/Qdrant
    proc = psutil.Process(os.getpid())
    rss_before = proc.memory_info().rss
    graph = HippoGraph.load(args.graph)
    rss_after = proc.memory_info().rss
    rss_delta_mb = max(0.0, (rss_after - rss_before) / (1024 * 1024))
    if graph is None:
        print("ERROR: failed to load HippoGraph", file=sys.stderr)
        return 2

    # Connect read-only Postgres + read-only Qdrant + encoder ($0 LLM)
    db_client = _ReadOnlySQLAlchemyClient(args.db_name)
    dense_backend.backend()
    repo = dense_backend.build_read_repository()
    encoder = dense_backend.load_encoder()
    reader = PortDenseClient(repo, encoder.embed_query, encoder.embed_documents, db_client, health_ttl_s=60.0)

    qp_base = QueryProcessor(reader, db_client, summarizer=None, usage=None, rewriter=None, hippo_graph=None)
    qp_hippo = QueryProcessor(reader, db_client, summarizer=None, usage=None, rewriter=None, hippo_graph=graph)

    # Instrument _hippo_augment cleanly to measure isolated HippoRAG-added warm overhead
    hippo_delta_samples_ms: List[float] = []
    _orig_hippo_augment = qp_hippo._hippo_augment

    def _timed_hippo_augment(*a, **kw):
        t_h0 = time.perf_counter()
        try:
            return _orig_hippo_augment(*a, **kw)
        finally:
            hippo_delta_samples_ms.append((time.perf_counter() - t_h0) * 1000.0)

    qp_hippo._hippo_augment = _timed_hippo_augment

    today = date.today()

    # Warm-up (excluded from warm p95)
    reader.search_l2("pemanasan evaluasi", k=1)

    # 1. Multi-hop Recall@5 evaluation
    base_recalls: List[float] = []
    hippo_recalls: List[float] = []
    base_latencies_ms: List[float] = []
    warm_latencies_ms: List[float] = []
    mh_base_latencies_ms: List[float] = []
    mh_hippo_latencies_ms: List[float] = []
    mh_delta_ms: List[float] = []
    per_item = []

    for item in multihop_items:
        q = item["question"]
        gold = item["gold_sitemap_ids"]

        t_b0 = time.perf_counter()
        base_hits = qp_base.retrieve(q, today=today)
        base_ms = (time.perf_counter() - t_b0) * 1000.0
        base_latencies_ms.append(base_ms)
        mh_base_latencies_ms.append(base_ms)

        delta_before = len(hippo_delta_samples_ms)
        t0 = time.perf_counter()
        hippo_hits = qp_hippo.retrieve(q, today=today)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        warm_latencies_ms.append(elapsed_ms)
        mh_hippo_latencies_ms.append(elapsed_ms)
        added_ms = hippo_delta_samples_ms[-1] if len(hippo_delta_samples_ms) > delta_before else 0.0
        mh_delta_ms.append(added_ms)

        b_r5 = _recall_at_k(base_hits, gold, k=5)
        h_r5 = _recall_at_k(hippo_hits, gold, k=5)
        base_recalls.append(b_r5)
        hippo_recalls.append(h_r5)

        per_item.append(
            {
                "id": item["id"],
                "base_r5": b_r5,
                "hippo_r5": h_r5,
                "base_latency_ms": round(base_ms, 2),
                "latency_ms": round(elapsed_ms, 2),
                "hippo_added_ms": round(added_ms, 2),
                "base_top5": [h["sitemap_id"] for h in base_hits[:5]],
                "hippo_top5": [h["sitemap_id"] for h in hippo_hits[:5]],
                "gold": gold,
            }
        )

    # 2. Single-hop parity & latency evaluation
    overlaps: List[float] = []
    sh_base_latencies_ms: List[float] = []
    sh_latencies_ms: List[float] = []
    sh_delta_ms: List[float] = []
    for item in single_hop_items:
        q = item["question"]
        t_b0 = time.perf_counter()
        base_hits = qp_base.retrieve(q, today=today)
        b_ms = (time.perf_counter() - t_b0) * 1000.0
        base_latencies_ms.append(b_ms)
        sh_base_latencies_ms.append(b_ms)

        delta_before = len(hippo_delta_samples_ms)
        t0 = time.perf_counter()
        hippo_hits = qp_hippo.retrieve(q, today=today)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        sh_latencies_ms.append(elapsed_ms)
        warm_latencies_ms.append(elapsed_ms)
        sh_delta_ms.append(hippo_delta_samples_ms[-1] if len(hippo_delta_samples_ms) > delta_before else 0.0)
        overlaps.append(_overlap_at_k(base_hits, hippo_hits, k=5))

    base_r5_mean = float(np.mean(base_recalls))
    hippo_r5_mean = float(np.mean(hippo_recalls))
    lift_pp = (hippo_r5_mean - base_r5_mean) * 100.0
    sh_overlap = float(np.mean(overlaps)) if overlaps else 1.0
    p95_ms = float(np.percentile(warm_latencies_ms, 95)) if warm_latencies_ms else 0.0
    p50_ms = float(np.percentile(warm_latencies_ms, 50)) if warm_latencies_ms else 0.0
    base_p50_ms = float(np.percentile(base_latencies_ms, 50)) if base_latencies_ms else 0.0
    base_p95_ms = float(np.percentile(base_latencies_ms, 95)) if base_latencies_ms else 0.0
    all_delta_ms = mh_delta_ms + sh_delta_ms
    delta_p50_ms = float(np.percentile(all_delta_ms, 50)) if all_delta_ms else 0.0
    delta_p95_ms = float(np.percentile(all_delta_ms, 95)) if all_delta_ms else 0.0
    mh_delta_p50_ms = float(np.percentile(mh_delta_ms, 50)) if mh_delta_ms else 0.0
    mh_delta_p95_ms = float(np.percentile(mh_delta_ms, 95)) if mh_delta_ms else 0.0

    sh_added_max_ms = float(max(sh_delta_ms)) if sh_delta_ms else 0.0
    bars = {
        "multihop_recall5_lift_pp_ge_25": lift_pp >= 25.0,
        "single_hop_overlap_ge_098": sh_overlap >= 0.98,
        "hipporag_added_overhead_p95_lt_100ms": delta_p95_ms < 100.0 and sh_added_max_ms <= 1.0,
        "npz_disk_lt_45mb": disk_mb < 45.0,
        "lazy_load_rss_le_60mb": rss_delta_mb <= 60.0,
    }
    all_passed = all(bars.values())

    summary = {
        "status": "PASS" if all_passed else "FAIL",
        "dataset": str(args.dataset),
        "graph": str(args.graph),
        "multihop_n": len(multihop_items),
        "single_hop_n": len(single_hop_items),
        "baseline_recall_at_5": round(base_r5_mean, 4),
        "hipporag_recall_at_5": round(hippo_r5_mean, 4),
        "recall_at_5_lift_pp": round(lift_pp, 2),
        "single_hop_top5_overlap": round(sh_overlap, 4),
        "baseline_warm_retrieve_p50_ms": round(base_p50_ms, 2),
        "baseline_warm_retrieve_p95_ms": round(base_p95_ms, 2),
        "warm_retrieve_p50_ms": round(p50_ms, 2),
        "warm_retrieve_p95_ms": round(p95_ms, 2),
        "hipporag_added_overhead_p50_ms": round(delta_p50_ms, 2),
        "hipporag_added_overhead_p95_ms": round(delta_p95_ms, 2),
        "mh_hipporag_added_overhead_p50_ms": round(mh_delta_p50_ms, 2),
        "mh_hipporag_added_overhead_p95_ms": round(mh_delta_p95_ms, 2),
        "mh_baseline_p50_ms": round(float(np.percentile(mh_base_latencies_ms, 50)), 2),
        "mh_baseline_p95_ms": round(float(np.percentile(mh_base_latencies_ms, 95)), 2),
        "mh_hippo_p50_ms": round(float(np.percentile(mh_hippo_latencies_ms, 50)), 2),
        "mh_hippo_p95_ms": round(float(np.percentile(mh_hippo_latencies_ms, 95)), 2),
        "sh_baseline_p50_ms": round(float(np.percentile(sh_base_latencies_ms, 50)), 2) if sh_base_latencies_ms else 0.0,
        "sh_hippo_p50_ms": round(float(np.percentile(sh_latencies_ms, 50)), 2) if sh_latencies_ms else 0.0,
        "sh_hippo_p95_ms": round(float(np.percentile(sh_latencies_ms, 95)), 2) if sh_latencies_ms else 0.0,
        "sh_hippo_added_max_ms": round(float(max(sh_delta_ms)), 2) if sh_delta_ms else 0.0,
        "npz_disk_mb": round(disk_mb, 3),
        "lazy_load_rss_delta_mb": round(rss_delta_mb, 2),
        "llm_cost_usd": 0.0,
        "bars": bars,
        "misses": [x for x in per_item if x["hippo_r5"] == 0.0],
        "per_item": per_item,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(json.dumps({k: v for k, v in summary.items() if k not in ("per_item", "misses")}, indent=2))
    print(f"Report written to {args.output}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
