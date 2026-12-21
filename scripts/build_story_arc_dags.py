#!/usr/bin/env python3
"""SYS-340 (#706, ADR-053): Nightly 180-day Story Arc DAG builder.

Computes unit-normalized EVENT_VEC event centroids, chains temporally ordered events
(1 <= delta_days <= min(180, available_window_days)) via faiss.IndexFlatIP + anti-hub
IDF-Jaccard + recurring-series guards + cached borderline LLM judge (<= $0.15/day cap),
applies networkx.transitive_reduction, and persists event_centroids, story_arcs,
story_arc_edges, and story_arc_pair_cache idempotently.

Usage:
    venv\\Scripts\\python.exe scripts/build_story_arc_dags.py [--dry-run] [--no-judge] [--daily-cap-usd 0.15]
"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
import psycopg2

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core import event_vectors  # noqa: E402
from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES, is_clean_node  # noqa: E402
from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL  # noqa: E402
from newscrawler.core.extraction_provider import OpenAICompatProvider  # noqa: E402
from newscrawler.core.peak_hours import cost_usd, is_peak  # noqa: E402
from newscrawler.core.story_arc_dag import (  # noqa: E402
    BORDERLINE_COSINE_MIN,
    DAILY_JUDGE_CAP_USD,
    MAX_WINDOW_DAYS,
    PROD_BORDERLINE_COSINE_MIN,
    PROMPT_VERSION,
    EventNode,
    build_story_arc_dags,
    encode_vector_fp16,
)

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

DEFAULT_CALL_CEILING_USD = 0.0005
BORDERLINE_MAX_OUTPUT_TOKENS = 120
DEFAULT_JUDGE_WORKERS = 8


def resolve_event_vec_dir(vec_dir: Optional[str] = None) -> str:
    """Resolve EVENT_VEC directory, falling back to git common repo root for worktrees."""
    if vec_dir:
        return vec_dir
    local = ROOT / "EVENT_VEC"
    if local.is_dir():
        return str(local)
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        common = Path(os.path.abspath(os.path.join(str(ROOT), out)))
        repo_root = common.parent if common.name == ".git" else common
        alt = repo_root / "EVENT_VEC"
        if alt.is_dir():
            return str(alt)
    except Exception:
        pass
    return str(local)


def _connect_db():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


def _load_event_vec_map(vec_dir: str, needed_sids: Set[int], min_day: date, max_day: date) -> Dict[int, np.ndarray]:
    """Load only needed sitemap_id vectors from EVENT_VEC/*.npz in float16 to keep RSS < 350 MB."""
    if not needed_sids or not os.path.isdir(vec_dir):
        return {}
    encoder_path = os.path.join(vec_dir, event_vectors.ENCODER_FILE)
    if not os.path.exists(encoder_path):
        return {}
    with open(encoder_path, encoding="utf-8") as f:
        encoder = json.load(f)

    lo = min_day - timedelta(days=7)
    hi = max_day + timedelta(days=1)
    vec_map: Dict[int, np.ndarray] = {}
    for day in event_vectors.list_days(vec_dir):
        if day < lo or day > hi:
            continue
        ids, vecs = event_vectors.read_day(vec_dir, day, encoder)
        for sid, vec in zip(ids.tolist(), vecs):
            if sid in needed_sids:
                vec_map[int(sid)] = vec.astype(np.float16)
    return vec_map


def load_event_nodes(
    conn,
    *,
    vec_dir: str,
    max_window_days: int = MAX_WINDOW_DAYS,
    event_ids_filter: Optional[Set[int]] = None,
) -> Tuple[List[EventNode], Dict[str, object]]:
    """Load non-retired events with EVENT_VEC centroids and SYS-320-cleaned entities."""
    with conn.cursor() as cur:
        if event_ids_filter is not None:
            if not event_ids_filter:
                return [], {"min_date": None, "max_date": None, "available_span_days": 0}
            cur.execute(
                "SELECT event_id, event_date, COALESCE(label, ''), COALESCE(n_outlets, 1) "
                "FROM events "
                "WHERE status <> 'retired' AND event_date IS NOT NULL AND event_id = ANY(%s) "
                "ORDER BY event_date ASC, event_id ASC",
                (sorted(event_ids_filter),),
            )
            ev_rows = cur.fetchall()
        else:
            cur.execute("SELECT MAX(event_date) FROM events WHERE status <> 'retired' AND event_date IS NOT NULL")
            max_dt = cur.fetchone()[0]
            if max_dt is None:
                return [], {"min_date": None, "max_date": None, "available_span_days": 0}
            min_cutoff = max_dt - timedelta(days=max_window_days)
            cur.execute(
                "SELECT event_id, event_date, COALESCE(label, ''), COALESCE(n_outlets, 1) "
                "FROM events "
                "WHERE status <> 'retired' AND event_date IS NOT NULL AND event_date >= %s "
                "ORDER BY event_date ASC, event_id ASC",
                (min_cutoff,),
            )
            ev_rows = cur.fetchall()

        if not ev_rows:
            return [], {"min_date": None, "max_date": None, "available_span_days": 0}

        event_ids = [int(r[0]) for r in ev_rows]
        min_date = min(r[1] for r in ev_rows)
        max_date = max(r[1] for r in ev_rows)
        available_span = (max_date - min_date).days + 1

        # Load event_members + representative headline/lead fallback
        cur.execute(
            "SELECT em.event_id, em.sitemap_id, em.canonical_sitemap_id, s.headline, left(COALESCE(a.extracted_text, ''), 300) "
            "FROM event_members em "
            "JOIN sitemaps s ON s.sitemap_id = em.sitemap_id "
            "LEFT JOIN articles a ON a.sitemap_id = em.sitemap_id "
            "WHERE em.event_id = ANY(%s)",
            (event_ids,),
        )
        ev_sids: Dict[int, Set[int]] = defaultdict(set)
        ev_canon_sids: Dict[int, Set[int]] = defaultdict(set)
        ev_fallback_title: Dict[int, str] = {}
        ev_lead: Dict[int, str] = {}
        needed_sids: Set[int] = set()
        for ev_id, sid, canon_sid, headline, lead in cur.fetchall():
            eid = int(ev_id)
            s = int(sid)
            cs = int(canon_sid)
            ev_sids[eid].add(s)
            ev_canon_sids[eid].add(cs)
            needed_sids.add(s)
            needed_sids.add(cs)
            if eid not in ev_fallback_title and headline:
                ev_fallback_title[eid] = str(headline)
            if eid not in ev_lead and lead:
                ev_lead[eid] = " ".join(str(lead).split())[:300]

        # Load SYS-320-cleaned entities (PERSON / ORGANIZATION) mentioned in event articles
        cur.execute(
            "SELECT DISTINCT em.event_id, e.entity_id, e.name, e.entity_type "
            "FROM event_members em "
            "JOIN entity_mentions m ON m.sitemap_id = em.sitemap_id "
            "JOIN entities e ON e.entity_id = m.entity_id "
            "WHERE em.event_id = ANY(%s) AND e.entity_type = ANY(%s)",
            (event_ids, list(CLEAN_ENTITY_TYPES)),
        )
        ev_entities: Dict[int, List[int]] = defaultdict(list)
        entity_names: Dict[int, str] = {}
        for ev_id, ent_id, name, etype in cur.fetchall():
            if not is_clean_node({"entity_id": ent_id, "name": name, "entity_type": etype}):
                continue
            eid_int = int(ent_id)
            ev_entities[int(ev_id)].append(eid_int)
            entity_names[eid_int] = str(name)

    vec_map = _load_event_vec_map(vec_dir, needed_sids, min_date, max_date)

    nodes: List[EventNode] = []
    for ev_id, ev_date, label, n_outlets in ev_rows:
        eid = int(ev_id)
        sids = ev_canon_sids.get(eid) or ev_sids.get(eid) or set()
        vecs = [vec_map[s].astype(np.float32) for s in sids if s in vec_map]
        if not vecs:
            vecs = [vec_map[s].astype(np.float32) for s in ev_sids.get(eid, set()) if s in vec_map]
        if not vecs:
            continue
        centroid = np.mean(vecs, axis=0).astype(np.float32)
        norm = float(np.linalg.norm(centroid))
        if norm <= 0.0:
            continue
        centroid /= norm
        eids = tuple(sorted(set(ev_entities.get(eid, ()))))
        if not eids:
            continue
        title = (label or "").strip() or ev_fallback_title.get(eid, f"Event #{eid}")
        nodes.append(
            EventNode(
                event_id=eid,
                event_date=ev_date,
                title=title,
                vector=centroid,
                entity_ids=eids,
                entity_names=entity_names,
                canonical_outlet_count=max(1, int(n_outlets or 1)),
                lead=ev_lead.get(eid, ""),
            )
        )

    meta = {
        "min_date": min_date,
        "max_date": max_date,
        "available_span_days": available_span,
        "total_events_scanned": len(ev_rows),
        "events_with_centroids_and_entities": len(nodes),
    }
    return nodes, meta


class SQLPairCache:
    """Persistent verdict cache backed by story_arc_pair_cache."""

    def __init__(self, conn, model_name: str = OPENAI_MODEL):
        self.conn = conn
        self.model_name = model_name
        self._mem: Dict[Tuple[int, int, str], str] = {}
        self._loaded = False
        self._lock = threading.Lock()

    def load_all(self, prompt_version: str = PROMPT_VERSION) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT parent_event_id, child_event_id, prompt_version, verdict "
                "FROM story_arc_pair_cache WHERE prompt_version = %s",
                (prompt_version,),
            )
            for p, c, pv, v in cur.fetchall():
                self._mem[(int(p), int(c), str(pv))] = str(v)
        self._loaded = True

    def today_spend_usd(self) -> float:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(SUM(cost_usd), 0.0) FROM story_arc_pair_cache "
                "WHERE created_at >= date_trunc('day', now() AT TIME ZONE 'Asia/Jakarta') AT TIME ZONE 'Asia/Jakarta'"
            )
            return float(cur.fetchone()[0] or 0.0)

    def get(self, key: Tuple[int, int, str]) -> Optional[str]:
        if not self._loaded:
            self.load_all(key[2])
        return self._mem.get(key)

    def put(self, key: Tuple[int, int, str], verdict: str, cost_usd_val: float) -> None:
        """Insert one verdict and commit it at once (OPS-91), so a later judge failure or killed run keeps it."""
        with self._lock:
            self._mem[key] = verdict
            with self.conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO story_arc_pair_cache "
                    "(parent_event_id, child_event_id, prompt_version, verdict, model, cost_usd) "
                    "VALUES (%s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (parent_event_id, child_event_id, prompt_version) DO NOTHING",
                    (key[0], key[1], key[2], verdict, self.model_name, float(cost_usd_val)),
                )
            self.conn.commit()


def make_live_borderline_judge():
    """Lightweight single-call borderline pair judge using configured OpenAI-compatible provider."""
    if not OPENAI_API_KEY:
        return None
    provider = OpenAICompatProvider(
        OPENAI_MODEL,
        OPENAI_API_KEY,
        OPENAI_BASE_URL,
        max_tokens=BORDERLINE_MAX_OUTPUT_TOKENS,
    )

    def _judge(parent: EventNode, child: EventNode, cos_sim: float, jaccard: float) -> Tuple[str, float]:
        shared_names = sorted(
            {parent.entity_names.get(e, str(e)) for e in (set(parent.entity_ids) & set(child.entity_ids))}
        )[:8]
        prompt = (
            "Determine if Event B (later) is a direct chronological continuation or follow-up of the SAME "
            "specific real-world saga, case, policy process, or corporate event as Event A (earlier).\n"
            "Answer `different` for separate corruption/legal cases sharing only KPK/Kejagung/Polri, "
            "recurring daily price/IHSG/rupiah/weather recaps, or unrelated news about the same entity.\n\n"
            f"Shared entities: {', '.join(shared_names) or '(none)'}\n"
            f"Event A [{parent.event_date}]: {parent.title}\n  {parent.lead[:220]}\n"
            f"Event B [{child.event_date}]: {child.title}\n  {child.lead[:220]}\n\n"
            'Answer JSON only: {"label": "same_arc" | "different" | "unsure", "why": "<= 12 words"}'
        )
        res = provider.complete(prompt)
        call_cost = cost_usd(
            res.input_tokens or 0,
            res.output_tokens or 0,
            peak=is_peak(datetime.now(timezone.utc)),
            model=provider.name,
        )
        try:
            label = str(json.loads(res.text or "").get("label", "")).strip().lower()
        except Exception:
            label = "unsure"
        if label not in ("same_arc", "different", "unsure"):
            label = "unsure"
        return label, float(call_cost)

    return _judge


def build_and_persist(
    conn,
    *,
    vec_dir: Optional[str] = None,
    max_window_days: int = MAX_WINDOW_DAYS,
    daily_cap_usd: float = DAILY_JUDGE_CAP_USD,
    borderline_judge=None,
    call_ceiling_usd: float = DEFAULT_CALL_CEILING_USD,
    event_ids_filter: Optional[Set[int]] = None,
    dry_run: bool = False,
    judge_workers: int = DEFAULT_JUDGE_WORKERS,
    max_wall_seconds: Optional[float] = None,
) -> Dict[str, object]:
    """Build Story Arc DAGs and persist event_centroids, story_arcs, story_arc_edges idempotently."""
    resolved_vec_dir = resolve_event_vec_dir(vec_dir)
    nodes, meta = load_event_nodes(
        conn,
        vec_dir=resolved_vec_dir,
        max_window_days=max_window_days,
        event_ids_filter=event_ids_filter,
    )

    pair_cache = SQLPairCache(conn)
    pair_cache.load_all(PROMPT_VERSION)
    prior_spend = pair_cache.today_spend_usd()
    deadline = (time.monotonic() + max_wall_seconds) if max_wall_seconds is not None else None

    result = build_story_arc_dags(
        nodes,
        max_window_days=max_window_days,
        borderline_cosine_min=BORDERLINE_COSINE_MIN if event_ids_filter is not None else PROD_BORDERLINE_COSINE_MIN,
        borderline_judge=borderline_judge,
        pair_cache=pair_cache,
        daily_cap_usd=daily_cap_usd,
        prior_spend_usd=prior_spend,
        call_ceiling_usd=call_ceiling_usd,
        prompt_version=PROMPT_VERSION,
        judge_workers=judge_workers,
        deadline_monotonic=deadline,
    )

    if not dry_run:
        with conn.cursor() as cur:
            # 1. Upsert event_centroids
            for ev in nodes:
                cur.execute(
                    "INSERT INTO event_centroids "
                    "(event_id, event_date, vector_fp16, idf_entity_ids, canonical_outlet_count, updated_at) "
                    "VALUES (%s, %s, %s, %s, %s, now()) "
                    "ON CONFLICT (event_id) DO UPDATE SET "
                    "event_date = EXCLUDED.event_date, "
                    "vector_fp16 = EXCLUDED.vector_fp16, "
                    "idf_entity_ids = EXCLUDED.idf_entity_ids, "
                    "canonical_outlet_count = EXCLUDED.canonical_outlet_count, "
                    "updated_at = now()",
                    (
                        ev.event_id,
                        ev.event_date,
                        psycopg2.Binary(encode_vector_fp16(ev.vector)),
                        list(ev.entity_ids),
                        ev.canonical_outlet_count,
                    ),
                )

            # 2. Replace edges & arcs cleanly within scope (scoped to event_ids_filter if set, else full window)
            if event_ids_filter is not None:
                scoped_ids = sorted(event_ids_filter)
                cur.execute(
                    "DELETE FROM story_arc_edges WHERE parent_event_id = ANY(%s) OR child_event_id = ANY(%s)",
                    (scoped_ids, scoped_ids),
                )
                active_roots = [a.root_event_id for a in result.arcs]
                if active_roots:
                    cur.execute(
                        "DELETE FROM story_arcs WHERE root_event_id = ANY(%s) AND NOT (root_event_id = ANY(%s))",
                        (scoped_ids, active_roots),
                    )
                else:
                    cur.execute("DELETE FROM story_arcs WHERE root_event_id = ANY(%s)", (scoped_ids,))
            else:
                cur.execute("DELETE FROM story_arc_edges")
                active_roots = [a.root_event_id for a in result.arcs]
                if active_roots:
                    cur.execute("DELETE FROM story_arcs WHERE NOT (root_event_id = ANY(%s))", (active_roots,))
                else:
                    cur.execute("DELETE FROM story_arcs")

            # 3. Upsert story_arcs and insert reduced edges
            for arc in result.arcs:
                cur.execute(
                    "INSERT INTO story_arcs "
                    "(root_event_id, title, anchor_entity_ids, start_date, last_date, event_count, updated_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, now()) "
                    "ON CONFLICT (root_event_id) DO UPDATE SET "
                    "title = EXCLUDED.title, "
                    "anchor_entity_ids = EXCLUDED.anchor_entity_ids, "
                    "start_date = EXCLUDED.start_date, "
                    "last_date = EXCLUDED.last_date, "
                    "event_count = EXCLUDED.event_count, "
                    "updated_at = now() "
                    "RETURNING arc_id",
                    (
                        arc.root_event_id,
                        arc.title,
                        list(arc.anchor_entity_ids),
                        arc.start_date,
                        arc.last_date,
                        arc.event_count,
                    ),
                )
                arc_id = int(cur.fetchone()[0])
                for edge in arc.edges:
                    cur.execute(
                        "INSERT INTO story_arc_edges "
                        "(arc_id, parent_event_id, child_event_id, cosine_sim, idf_jaccard, link_method) "
                        "VALUES (%s, %s, %s, %s, %s, %s) "
                        "ON CONFLICT (parent_event_id, child_event_id) DO UPDATE SET "
                        "arc_id = EXCLUDED.arc_id, "
                        "cosine_sim = EXCLUDED.cosine_sim, "
                        "idf_jaccard = EXCLUDED.idf_jaccard, "
                        "link_method = EXCLUDED.link_method",
                        (
                            arc_id,
                            edge.parent_event_id,
                            edge.child_event_id,
                            edge.cosine_sim,
                            edge.idf_jaccard,
                            edge.link_method,
                        ),
                    )
        conn.commit()
    else:
        conn.rollback()

    return {
        "window_days": result.window_days,
        "centroids_count": len(nodes),
        "arcs_count": len(result.arcs),
        "edges_count": len(result.edges),
        "suppressed_count": len(result.suppressed_event_ids),
        "judge_calls": result.judge_calls,
        "cache_hits": result.cache_hits,
        "judge_spend_usd": result.judge_spend_usd,
        "prior_spend_usd": prior_spend,
        "cap_reached": result.cap_reached,
        "wall_limit_reached": result.wall_limit_reached,
        "dry_run": dry_run,
        **meta,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Nightly 180-day Story Arc DAG builder (SYS-340, ADR-053)")
    parser.add_argument("--vec-dir", type=str, default=None, help="Path to EVENT_VEC directory")
    parser.add_argument("--max-window-days", type=int, default=MAX_WINDOW_DAYS)
    parser.add_argument("--daily-cap-usd", type=float, default=DAILY_JUDGE_CAP_USD)
    parser.add_argument(
        "--max-wall-seconds",
        type=float,
        default=None,
        help="Stop judging after this many seconds (keeps cached verdicts, exits 0)",
    )
    parser.add_argument("--judge-workers", type=int, default=DEFAULT_JUDGE_WORKERS, help="Concurrent borderline judge calls")
    parser.add_argument("--dry-run", action="store_true", help="Compute DAGs without writing to DB")
    parser.add_argument("--no-judge", action="store_true", help="Deterministic-high band only ($0 judge)")
    args = parser.parse_args(argv)

    if args.daily_cap_usd > DAILY_JUDGE_CAP_USD:
        raise SystemExit(f"daily-cap-usd {args.daily_cap_usd} exceeds ADR-053 hard cap ${DAILY_JUDGE_CAP_USD:.2f}")

    conn = _connect_db()
    conn.autocommit = False
    try:
        judge = None if (args.dry_run or args.no_judge or args.daily_cap_usd <= 0.0) else make_live_borderline_judge()
        summary = build_and_persist(
            conn,
            vec_dir=args.vec_dir,
            max_window_days=args.max_window_days,
            daily_cap_usd=args.daily_cap_usd,
            borderline_judge=judge,
            dry_run=args.dry_run,
            judge_workers=args.judge_workers,
            max_wall_seconds=args.max_wall_seconds,
        )
        logger.info("story_arc_dags summary: %s", json.dumps(summary, default=str))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
