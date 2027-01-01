#!/usr/bin/env python3
"""SYS-339 (#705, ADR-052): Deterministic multi-hop /tanya evaluation benchmark builder.

Constructs `data/eval/multihop_40.json` directly from verified 2-hop KSEI ownership chains
(`entity_effective_ownership` / `entity_relations`) joined to `entity_events` + `event_members`
(frozen seed, reproducible, zero owner hand-labelling, $0.00 LLM spend).

Usage:
    venv\\Scripts\\python.exe scripts/build_multihop_eval.py --output data/eval/multihop_40.json
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

import psycopg2  # noqa: E402

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES, is_clean_node, load_credited_source_names  # noqa: E402

DEFAULT_EVAL_PATH = Path("data/eval/multihop_40.json")
DEFAULT_SEED = 20261220

_LEGAL_STOP = {"pt", "tbk", "persero", "bank", "indonesia", "perusahaan", "perseroan", "terbatas"}
_WORD_RE = re.compile(r"[A-Za-z0-9]+")


def _db_params(dbname: Optional[str] = None) -> dict:
    return dict(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", "5431")),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=dbname or os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )


def _connect_readonly(dbname: Optional[str] = None):
    conn = psycopg2.connect(**_db_params(dbname))
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        row = cur.fetchone()
        if not row or str(row[0]).lower() != "on":
            conn.close()
            raise RuntimeError(f"Refusing to run build_multihop_eval: transaction_read_only={row!r}")
        cur.execute("SET statement_timeout = '60s'")
        cur.execute("SET jit = off")
    return conn


def _blind_headline(headline: str, target_name: str, target_ticker: Optional[str], bridge_names: Sequence[str]) -> str:
    """Remove target/bridge entity name tokens from a headline to produce a clean event cue."""
    blocked: Set[str] = set()
    for name in [target_name, *(bridge_names or ())]:
        for tok in _WORD_RE.findall((name or "").casefold()):
            if len(tok) >= 3 and tok not in _LEGAL_STOP:
                blocked.add(tok)
    if target_ticker:
        blocked.add(target_ticker.strip().casefold())

    kept: List[str] = []
    for raw in re.split(r"\s+", (headline or "").strip()):
        cleaned = re.sub(r"^[^\w]+|[^\w]+$", "", raw)
        if not cleaned:
            continue
        low = cleaned.casefold()
        if low in blocked:
            continue
        if low in ("pt", "tbk", "(persero)", "persero"):
            continue
        kept.append(cleaned)
    cue = " ".join(kept[:12]).strip(" -:,.")
    return cue if len(cue.split()) >= 3 else "kinerja dan strategi bisnis terbaru"


def build_multihop_eval_from_db(
    conn,
    output_path: Path = DEFAULT_EVAL_PATH,
    *,
    count: int = 40,
    single_hop_count: int = 20,
    seed: int = DEFAULT_SEED,
    exclude_dataset: Optional[Path] = None,
) -> dict:
    """Deterministically build multi-hop + single-hop evaluation sets from verified DB rows."""
    credited = load_credited_source_names()
    rng = random.Random(seed)

    excluded_chains: Set[Tuple[int, int]] = set()
    excluded_targets: Set[int] = set()
    excluded_questions: Set[str] = set()
    if exclude_dataset is not None and Path(exclude_dataset).is_file():
        prev = json.loads(Path(exclude_dataset).read_text(encoding="utf-8"))
        for item in prev.get("multihop") or ():
            sids = item.get("seed_entity_ids") or []
            tid = item.get("target_entity_id")
            if sids and tid is not None:
                excluded_chains.add((int(sids[0]), int(tid)))
                excluded_targets.add(int(tid))
            if item.get("question"):
                excluded_questions.add(str(item["question"]).strip())

    with conn.cursor() as cur:
        # 1. Verified 2-hop KSEI chains joined to target entity_events + event_members + L2 chunks
        cur.execute(
            """
            SELECT w.holder_entity_id, h.name AS holder_name, h.entity_type AS holder_type,
                   w.target_entity_id, t.name AS target_name, t.entity_type AS target_type, t.ticker AS target_ticker,
                   w.effective_pct::float, w.hop_count, w.top_paths,
                   em.canonical_sitemap_id, s.headline, s.posted_at
            FROM entity_effective_ownership w
            JOIN entities h ON h.entity_id = w.holder_entity_id
            JOIN entities t ON t.entity_id = w.target_entity_id
            JOIN entity_events ee ON ee.entity_id = w.target_entity_id AND ee.shown = true
            JOIN event_members em ON em.event_id = ee.event_id
            JOIN sitemaps s ON s.sitemap_id = em.canonical_sitemap_id
            JOIN articles a ON a.sitemap_id = em.canonical_sitemap_id
            WHERE w.as_of = (SELECT MAX(as_of) FROM entity_effective_ownership)
              AND w.hop_count >= 2
              AND w.direct_pct = 0
              AND w.effective_pct >= 0.5
              AND h.entity_type = ANY(%s)
              AND t.entity_type = ANY(%s)
              AND EXISTS (
                  SELECT 1 FROM chunks c
                  WHERE c.sitemap_id = em.canonical_sitemap_id AND c.chunk_level = 2 AND c.chunk_index = 0
              )
              AND NOT EXISTS (
                  SELECT 1 FROM entity_mentions hm
                  WHERE hm.entity_id = w.holder_entity_id AND hm.sitemap_id = em.canonical_sitemap_id
              )
            ORDER BY w.effective_pct DESC, w.holder_entity_id ASC, w.target_entity_id ASC,
                     s.posted_at DESC NULLS LAST, em.canonical_sitemap_id DESC
            """,
            (list(CLEAN_ENTITY_TYPES), list(CLEAN_ENTITY_TYPES)),
        )
        raw_rows = cur.fetchall()

        # Resolve bridge entity names for all path nodes
        all_path_ids: Set[int] = set()
        parsed_rows = []
        for row in raw_rows:
            (h_id, h_name, h_type, t_id, t_name, t_type, t_ticker,
             eff_pct, hop_count, top_paths, sid, headline, posted_at) = row
            if not is_clean_node({"name": h_name, "entity_type": h_type}, credited_names=credited):
                continue
            if not is_clean_node({"name": t_name, "entity_type": t_type}, credited_names=credited):
                continue
            paths_obj = json.loads(top_paths) if isinstance(top_paths, str) else (top_paths or [])
            path_ids: List[int] = []
            if isinstance(paths_obj, list) and paths_obj and isinstance(paths_obj[0], dict):
                path_ids = [int(x) for x in (paths_obj[0].get("path") or [])]
            if len(path_ids) < 3:
                continue
            for pid in path_ids:
                all_path_ids.add(pid)
            parsed_rows.append((
                int(h_id), str(h_name), int(t_id), str(t_name), t_ticker,
                float(eff_pct), int(hop_count), path_ids, int(sid), str(headline or ""), int(posted_at or 0),
            ))

        id_to_name: Dict[int, str] = {}
        if all_path_ids:
            cur.execute(
                "SELECT entity_id, name FROM entities WHERE entity_id = ANY(%s)",
                (sorted(all_path_ids),),
            )
            id_to_name = {int(eid): str(nm) for eid, nm in cur.fetchall()}

        # Group canonical gold sitemaps by (holder_id, target_id) chain
        chains: Dict[Tuple[int, int], dict] = {}
        for (h_id, h_name, t_id, t_name, t_ticker, eff_pct, hop_count, path_ids, sid, headline, posted_at) in parsed_rows:
            key = (h_id, t_id)
            if key not in chains:
                bridge_ids = [pid for pid in path_ids[1:-1]]
                bridge_names = [id_to_name.get(bid, str(bid)) for bid in bridge_ids]
                chains[key] = {
                    "holder_id": h_id,
                    "holder_name": h_name,
                    "bridge_ids": bridge_ids,
                    "bridge_names": bridge_names,
                    "target_id": t_id,
                    "target_name": t_name,
                    "target_ticker": t_ticker,
                    "effective_pct": round(eff_pct, 2),
                    "hop_count": hop_count,
                    "path_ids": path_ids,
                    "gold_sitemaps": [],
                }
            entry = chains[key]
            if len(entry["gold_sitemaps"]) < 5 and all(g[0] != sid for g in entry["gold_sitemaps"]):
                entry["gold_sitemaps"].append((sid, headline, posted_at))

        # Prefer diverse chains (at most 3 per holder, unique target_id when possible)
        ordered_keys = sorted(
            [k for k in chains.keys() if k not in excluded_chains and k[1] not in excluded_targets],
            key=lambda k: (-chains[k]["effective_pct"], -len(chains[k]["gold_sitemaps"]), k[0], k[1]),
        )
        selected_chains: List[dict] = []
        used_targets: Set[int] = set()
        holder_counts: Dict[int, int] = {}

        # First pass: unique targets, max 3 per holder
        for key in ordered_keys:
            if len(selected_chains) >= count:
                break
            ch = chains[key]
            if ch["target_id"] in used_targets:
                continue
            if holder_counts.get(ch["holder_id"], 0) >= 3:
                continue
            selected_chains.append(ch)
            used_targets.add(ch["target_id"])
            holder_counts[ch["holder_id"]] = holder_counts.get(ch["holder_id"], 0) + 1

        # Second pass if fewer than count: allow remaining chains deterministically
        if len(selected_chains) < count:
            selected_set = {(c["holder_id"], c["target_id"]) for c in selected_chains}
            for key in ordered_keys:
                if len(selected_chains) >= count:
                    break
                if key not in selected_set:
                    selected_chains.append(chains[key])
                    selected_set.add(key)

        multihop_items: List[dict] = []
        for idx, ch in enumerate(selected_chains, 1):
            lead_sid, lead_headline, _ = ch["gold_sitemaps"][0]
            cue = _blind_headline(lead_headline, ch["target_name"], ch["target_ticker"], ch["bridge_names"])
            question = (
                f"Bagaimana perkembangan emiten afiliasi yang dikendalikan tidak langsung oleh "
                f"{ch['holder_name']} terkait {cue}?"
            )
            if question.strip() in excluded_questions:
                continue
            path_labels = [id_to_name.get(pid, str(pid)) for pid in ch["path_ids"]]
            multihop_items.append(
                {
                    "id": f"mh_{idx:02d}",
                    "question": question,
                    "seed_entity_ids": [ch["holder_id"]],
                    "bridge_entity_ids": ch["bridge_ids"],
                    "target_entity_id": ch["target_id"],
                    "target_name": ch["target_name"],
                    "target_ticker": ch["target_ticker"],
                    "effective_pct": ch["effective_pct"],
                    "hop_count": ch["hop_count"],
                    "gold_sitemap_ids": [g[0] for g in ch["gold_sitemaps"]],
                    "expected_path": " -> ".join(path_labels),
                    "source_headline": lead_headline,
                }
            )

        # 2. Deterministic single-hop regression questions (1 entity, no multi-hop relation cue)
        cur.execute(
            """
            SELECT e.entity_id, e.name, e.entity_type, e.ticker, COUNT(DISTINCT em.canonical_sitemap_id) AS n_arts
            FROM entities e
            JOIN entity_events ee ON ee.entity_id = e.entity_id AND ee.shown = true
            JOIN event_members em ON em.event_id = ee.event_id
            WHERE e.entity_type = ANY(%s)
              AND EXISTS (
                  SELECT 1 FROM chunks c
                  WHERE c.sitemap_id = em.canonical_sitemap_id AND c.chunk_level = 2 AND c.chunk_index = 0
              )
            GROUP BY e.entity_id, e.name, e.entity_type, e.ticker
            HAVING COUNT(DISTINCT em.canonical_sitemap_id) >= 1
            ORDER BY n_arts DESC, e.entity_id ASC
            LIMIT 100
            """,
            (list(CLEAN_ENTITY_TYPES),),
        )
        sh_pool = [
            (int(eid), str(name), ticker)
            for eid, name, etype, ticker, _ in cur.fetchall()
            if is_clean_node({"name": name, "entity_type": etype}, credited_names=credited)
        ]
        rng.shuffle(sh_pool)
        single_hop_items: List[dict] = []
        for idx, (eid, name, ticker) in enumerate(sh_pool[:single_hop_count], 1):
            label = ticker if (ticker and len(ticker) == 4) else name
            single_hop_items.append(
                {
                    "id": f"sh_{idx:02d}",
                    "question": f"Bagaimana kinerja terbaru {label} tahun ini?",
                    "entity_id": eid,
                    "entity_name": name,
                }
            )

    payload = {
        "schema_version": 1,
        "seed": seed,
        "generator": "scripts/build_multihop_eval.py",
        "owner_hand_labelled": False,
        "llm_cost_usd": 0.0,
        "multihop_count": len(multihop_items),
        "single_hop_count": len(single_hop_items),
        "multihop": multihop_items,
        "single_hop": single_hop_items,
    }
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build deterministic multihop_40.json benchmark (SYS-339, ADR-052).")
    parser.add_argument("--output", type=Path, default=DEFAULT_EVAL_PATH)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--single-hop-count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--exclude-dataset", type=Path, default=None,
                        help="Exclude chains/targets/questions from an earlier dataset for disjoint held-out eval")
    parser.add_argument("--db-name", type=str, default=None)
    args = parser.parse_args(argv)

    conn = _connect_readonly(args.db_name)
    try:
        payload = build_multihop_eval_from_db(
            conn,
            output_path=args.output,
            count=args.count,
            single_hop_count=args.single_hop_count,
            seed=args.seed,
            exclude_dataset=args.exclude_dataset,
        )
    finally:
        conn.close()

    print(
        json.dumps(
            {
                "output": str(args.output),
                "multihop_count": payload["multihop_count"],
                "single_hop_count": payload["single_hop_count"],
                "seed": payload["seed"],
                "llm_cost_usd": 0.0,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
