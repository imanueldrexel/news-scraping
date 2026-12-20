#!/usr/bin/env python3
"""SYS-339 (#705, ADR-052): Nightly compact sparse HippoRAG graph builder (`data/hippo_graph.npz`).

Usage:
    venv\\Scripts\\python.exe scripts/build_hippo_graph.py --output data/hippo_graph.npz

Strictly read-only against PostgreSQL (`transaction_read_only = on`), zero Neo4j,
zero Qdrant re-indexing, and $0.00/day LLM cost.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import psutil

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

import psycopg2  # noqa: E402

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES, GraphNode  # noqa: E402
from newscrawler.core.hippo_graph import (  # noqa: E402
    HIPPO_GRAPH_PATH,
    HIPPORAG_MIN_COMENTION_ARTICLES,
    HIPPORAG_MIN_COMENTION_NPMI,
    ComentionEdge,
    HippoGraph,
    KseiEdge,
    WeffEdge,
)


def _db_params(dbname: Optional[str] = None) -> dict:
    return dict(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", "5431")),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=dbname or os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


def _connect_readonly(dbname: Optional[str] = None):
    """Open a strictly read-only PostgreSQL connection and assert transaction_read_only = on."""
    conn = psycopg2.connect(**_db_params(dbname))
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        row = cur.fetchone()
        if not row or str(row[0]).lower() != "on":
            conn.close()
            raise RuntimeError(f"Refusing to run build_hippo_graph: transaction_read_only={row!r}")
        cur.execute("SET statement_timeout = '60s'")
        cur.execute("SET jit = off")
    return conn


def build_hippo_graph_from_db(
    conn,
    output_path: Path = HIPPO_GRAPH_PATH,
    *,
    min_npmi: float = HIPPORAG_MIN_COMENTION_NPMI,
    min_articles: int = HIPPORAG_MIN_COMENTION_ARTICLES,
) -> dict:
    """Read clean entities, KSEI/W_eff edges, and filtered co-mentions from `conn` and save `.npz`."""
    t0 = time.perf_counter()
    proc = psutil.Process(os.getpid())

    with conn.cursor() as cur:
        # 1. Load latest non-custodian KSEI edges
        cur.execute(
            """
            SELECT r.subject_id, r.object_id, r.stake_pct::float, COALESCE(r.holder_kind, 'holder')
            FROM entity_relations r
            WHERE r.source = 'ksei'
              AND r.as_of = (SELECT MAX(as_of) FROM entity_relations WHERE source = 'ksei')
              AND (r.holder_kind IS NULL OR LOWER(r.holder_kind) != 'custodian')
              AND r.stake_pct IS NOT NULL AND r.stake_pct > 0
            """
        )
        ksei_edges: List[KseiEdge] = [
            KseiEdge(int(s), int(o), float(pct), str(hk))
            for s, o, pct, hk in cur.fetchall()
        ]

        # 2. Load latest W_eff indirect ownership edges (if table exists and has rows)
        weff_edges: List[WeffEdge] = []
        cur.execute("SELECT to_regclass('public.entity_effective_ownership')")
        if cur.fetchone()[0] is not None:
            cur.execute(
                """
                SELECT holder_entity_id, target_entity_id, direct_pct::float,
                       effective_pct::float, hop_count, top_paths
                FROM entity_effective_ownership
                WHERE as_of = (SELECT MAX(as_of) FROM entity_effective_ownership)
                  AND effective_pct > 0
                """
            )
            for h_id, t_id, d_pct, e_pct, hop, top_paths in cur.fetchall():
                path_tuple: Tuple[int, ...] = ()
                if top_paths:
                    parsed = json.loads(top_paths) if isinstance(top_paths, str) else top_paths
                    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
                        raw_path = parsed[0].get("path") or ()
                        path_tuple = tuple(int(x) for x in raw_path)
                weff_edges.append(
                    WeffEdge(int(h_id), int(t_id), float(d_pct), float(e_pct), int(hop), path_tuple)
                )

        # 3. Load filtered co-mentions (npmi >= 0.2, n_articles >= 3)
        cur.execute(
            """
            SELECT entity_a, entity_b, npmi::float, n_articles
            FROM entity_comentions
            WHERE npmi >= %s AND n_articles >= %s
            """,
            (float(min_npmi), int(min_articles)),
        )
        comention_edges: List[ComentionEdge] = [
            ComentionEdge(int(a), int(b), float(npmi), int(n_art))
            for a, b, npmi, n_art in cur.fetchall()
        ]

        # 4. Load only CLEAN_ENTITY_TYPES entities participating in at least one edge
        active_ids = set()
        for e in ksei_edges:
            active_ids.add(e.holder_id)
            active_ids.add(e.target_id)
        for e in weff_edges:
            active_ids.add(e.holder_id)
            active_ids.add(e.target_id)
        for e in comention_edges:
            active_ids.add(e.entity_a)
            active_ids.add(e.entity_b)

        nodes: List[GraphNode] = []
        if active_ids:
            cur.execute(
                """
                SELECT entity_id, name, entity_type, ticker, subtype
                FROM entities
                WHERE entity_id = ANY(%s)
                  AND entity_type = ANY(%s)
                """,
                (sorted(active_ids), list(CLEAN_ENTITY_TYPES)),
            )
            nodes = [
                GraphNode(int(eid), str(name), str(etype), ticker, subtype)
                for eid, name, etype, ticker, subtype in cur.fetchall()
            ]

    graph = HippoGraph.build(
        nodes,
        ksei_edges,
        comention_edges,
        weff_edges=weff_edges,
        min_npmi=min_npmi,
        min_articles=min_articles,
    )
    saved_path = graph.save(Path(output_path))
    size_mb = saved_path.stat().st_size / (1024 * 1024)
    elapsed_s = time.perf_counter() - t0
    rss_mb = proc.memory_info().rss / (1024 * 1024)

    return {
        "output_path": str(saved_path),
        "n_nodes": graph.n_nodes,
        "n_nnz": int(graph.transition_t.nnz),
        "n_ksei_edges": int(len(graph.ksei_src)),
        "n_weff_edges": int(len(graph.weff_src)),
        "n_comention_input": len(comention_edges),
        "size_mb": round(size_mb, 3),
        "elapsed_s": round(elapsed_s, 3),
        "rss_mb": round(rss_mb, 2),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build compact sparse data/hippo_graph.npz (SYS-339, ADR-052).")
    parser.add_argument("--output", type=Path, default=HIPPO_GRAPH_PATH, help="Output .npz path")
    parser.add_argument("--min-npmi", type=float, default=HIPPORAG_MIN_COMENTION_NPMI)
    parser.add_argument("--min-articles", type=int, default=HIPPORAG_MIN_COMENTION_ARTICLES)
    parser.add_argument("--db-name", type=str, default=None, help="Optional database name override")
    args = parser.parse_args(argv)

    conn = _connect_readonly(args.db_name)
    try:
        stats = build_hippo_graph_from_db(
            conn,
            output_path=args.output,
            min_npmi=args.min_npmi,
            min_articles=args.min_articles,
        )
    finally:
        conn.close()

    print(json.dumps(stats, indent=2))
    if stats["size_mb"] >= 45.0:
        print(f"ERROR: {stats['output_path']} is {stats['size_mb']:.2f} MB >= 45 MB budget", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
