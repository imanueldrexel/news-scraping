#!/usr/bin/env python3
"""SYS-330 (#692, ADR-045 / ADR-035): evaluate Composite EWS Precision@Top-3 via calibrated judge panel.

    venv\\Scripts\\python.exe scripts/eval_ews_precision.py --dry-run --seed 20261219 --sample 150 --days 60
    venv\\Scripts\\python.exe scripts/eval_ews_precision.py --seed 20261219 --sample 150 --days 60

Hard read-only Postgres (`readonly=True`, `autocommit=True`, asserting `SHOW transaction_read_only = on`)
and read-only HTTP GET on Qdrant `news_l1`. Computes KSEI ownership, 8-medoid baselines, and EWS alerts
strictly in-memory with ZERO writes to production Postgres or Qdrant.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import statistics
import sys
from typing import Dict, List, Optional, Sequence, Set, Tuple
import urllib.error
import urllib.request

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.conglomerate_graph import (  # noqa: E402
    KseiEdge as GraphKseiEdge,
    solve_leontief_ownership,
)
from newscrawler.core.ews_engine import (  # noqa: E402
    MATERIAL_EVENT_TYPES,
    MAX_MEDOIDS,
    TELEGRAM_MAX_CHARS,
    TelegramFlashCard,
    build_entity_medoids,
    compute_novelty_distance,
    compute_novelty_z,
    format_telegram_flash_card,
    has_material_ews_signal,
    is_routine_recap_headline,
    is_soft_pr_or_nonmaterial_headline,
    score_ews,
)
from newscrawler.core.media_reach import (  # noqa: E402
    StoryMember,
    classify_event_origin,
    load_media_groups,
    media_group_of,
)
from newscrawler.core.watch_expander import KseiEdge as WatchKseiEdge, expand_watch  # noqa: E402

MAX_SPEND_USD = 1.50
PRECISION_WILSON_LB_BAR = 0.85
MEDIAN_ALERTS_MIN = 1.0
MEDIAN_ALERTS_MAX = 5.0
TOP_K_PER_WATCHLIST_DAY = 3
LEAD_CHARS = 500
DEFAULT_QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
DEFAULT_REPORT_PATH = ROOT / "reports" / "intel_eval" / "ews_precision_report.json"
TICKER_COLLISIONS_PATH = ROOT / "newscrawler" / "core" / "reference" / "ticker_collisions.txt"
WIB = timezone(timedelta(hours=7))

# KSEI-grounded Indonesian conglomerate watchlists for 60-day replay
CONGLOMERATE_WATCHLISTS: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("danantara_bumn", "Danantara / BUMN Banks & Infra", ("BBRI", "BMRI", "BBNI", "BBTN", "BRIS", "TLKM", "JSMR", "PGAS", "GIAA")),
    ("mind_id_mining", "MIND ID & Metals", ("ANTM", "INCO", "TINS", "PTBA", "MDKA", "MBMA", "ADRO", "ITMG")),
    ("astra_group", "Astra Group", ("ASII", "UNTR", "AALI", "AUTO", "ACST")),
    ("djarum_bca", "Djarum / BCA", ("BBCA", "TOWR", "BELI", "SUPR")),
    ("barito_prajogo", "Barito / Prajogo", ("BRPT", "TPIA", "BREN", "CUAN", "PTRO")),
    ("salim_bakrie", "Salim & Bakrie", ("INDF", "ICBP", "BUMI", "BRMS", "DEWA", "BNBR", "AMMN")),
    ("sinarmas_lippo", "Sinar Mas & Lippo", ("SMMA", "INKP", "TKIM", "DSSA", "MLPL", "LPKR", "SILO", "BSDE")),
    ("tech_telecom", "Tech & Telecom", ("GOTO", "BUKA", "EXCL", "ISAT", "EMTK", "SCMA", "ARTO")),
    ("energy_infra", "Energy & Cement", ("MEDC", "AKRA", "ELSA", "BYAN", "HRUM", "SMGR", "INTP")),
    ("property_consumer", "Property & Consumer", ("SMRA", "CTRA", "PWON", "PANI", "UNVR", "KLBF", "AMRT", "MAPI", "CPIN")),
    ("private_banks_media", "Private Banks & Media", ("BNGA", "NISP", "BDMN", "PNBN", "MEGA", "MNCN", "BMTR", "KPIG")),
)


def _load_judge_panel_script():
    script_path = ROOT / "scripts" / "judge_panel.py"
    spec = importlib.util.spec_from_file_location("judge_panel_script", script_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wilson_lower(correct: int, n: int, z: float = jp.Z_ONE_SIDED_95) -> float:
    """One-sided 95% Wilson lower bound of precision (correct / n)."""
    if n <= 0:
        return 0.0
    wrong = n - correct
    return max(0.0, 1.0 - jp.wilson_upper(wrong, n, z=z))


def enforce_readonly_connection(conn) -> None:
    """Configure a psycopg2 connection as read-only autocommit and verify transaction_read_only=on."""
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        row = cur.fetchone()
    if not row or str(row[0]).strip().lower() != "on":
        raise RuntimeError(f"expected transaction_read_only=on, got {row!r}")


def open_readonly_connection():
    import psycopg2

    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_DB_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_DB_PORT", 5431)),
        user=os.getenv("POSTGRES_DB_USER", "postgres"),
        password=os.getenv("POSTGRES_DB_PASS", "postgres"),
        dbname=os.getenv("POSTGRES_DB_NAME", "newsaggregator"),
    )
    enforce_readonly_connection(conn)
    return conn


def _load_collision_tickers() -> Set[str]:
    if not TICKER_COLLISIONS_PATH.exists():
        return set()
    out: Set[str] = set()
    for line in TICKER_COLLISIONS_PATH.read_text(encoding="utf-8").splitlines():
        tok = line.split("#", 1)[0].strip().upper()
        if tok:
            out.add(tok)
    return out


def fetch_l1_vectors_get(
    chunk_ids: Sequence[int],
    *,
    qdrant_url: str = DEFAULT_QDRANT_URL,
    max_workers: int = 16,
    timeout: float = 5.0,
) -> Dict[int, np.ndarray]:
    """Strictly read-only HTTP GET retrieval of `news_l1` vectors from Qdrant."""
    base = qdrant_url.rstrip("/")
    unique_ids = sorted({int(c) for c in chunk_ids})
    if not unique_ids:
        return {}

    def _get_one(cid: int) -> Tuple[int, Optional[np.ndarray]]:
        url = f"{base}/collections/news_l1/points/{cid}"
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            vec = data.get("result", {}).get("vector")
            if vec:
                return cid, np.asarray(vec, dtype=np.float32)
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError, KeyError, OSError):
            pass
        return cid, None

    out: Dict[int, np.ndarray] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for cid, vec in pool.map(_get_one, unique_ids):
            if vec is not None:
                out[cid] = vec
    return out


def _entity_in_text(name: str, ticker: Optional[str], headline: str, lead: str) -> bool:
    hay = f"{headline} {lead[:300]}".lower()
    if ticker and len(ticker) == 4 and ticker.lower() in hay:
        return True
    tokens = [
        t for t in name.lower().replace("(persero)", "").replace("tbk", "").replace("pt ", "").split()
        if len(t) >= 4
    ]
    if not tokens:
        return False
    # At least one distinctive multi-char token (or full short name) in headline/lead
    return any(t in hay for t in tokens[:2])


def replay_ews_alerts_readonly(
    conn,
    *,
    days: int = 60,
    qdrant_url: str = DEFAULT_QDRANT_URL,
) -> Tuple[List[dict], Dict[str, object]]:
    """Run a strictly read-only in-memory 60-day EWS replay over KSEI conglomerate watchlists."""
    group_map = load_media_groups()
    collisions = _load_collision_tickers()

    with conn.cursor() as cur:
        # 1. Determine available replay window from events
        cur.execute("SELECT MIN(last_date), MAX(last_date) FROM events WHERE status IN ('active', 'frozen')")
        min_ev_date, max_ev_date = cur.fetchone()
        if max_ev_date is None:
            return [], {"error": "no_events"}
        replay_start = max(min_ev_date, max_ev_date - timedelta(days=max(1, days) - 1))
        replay_start_int = int(replay_start.strftime("%Y%m%d"))
        baseline_start_int = int((replay_start - timedelta(days=60)).strftime("%Y%m%d"))

        # 2. Load KSEI ownership edges in memory and solve Leontief W_eff
        cur.execute("SELECT MAX(as_of) FROM entity_relations WHERE source = 'ksei'")
        ksei_as_of = cur.fetchone()[0]
        graph_ksei_edges: List[GraphKseiEdge] = []
        watch_ksei_edges: List[WatchKseiEdge] = []
        if ksei_as_of is not None:
            cur.execute(
                "SELECT subject_id, object_id, stake_pct::float8, COALESCE(holder_kind, 'holder') "
                "FROM entity_relations "
                "WHERE source = 'ksei' AND as_of = %s "
                "  AND COALESCE(holder_kind, 'holder') <> 'custodian' "
                "  AND stake_pct IS NOT NULL AND stake_pct > 0 "
                "  AND subject_id <> object_id",
                (ksei_as_of,),
            )
            for s_id, o_id, pct, kind in cur.fetchall():
                graph_ksei_edges.append(GraphKseiEdge(int(s_id), int(o_id), float(pct), str(kind)))
                watch_ksei_edges.append(WatchKseiEdge(int(s_id), int(o_id), float(pct), str(kind)))

        leontief = solve_leontief_ownership(graph_ksei_edges)
        max_weff_by_entity: Dict[int, float] = defaultdict(float)
        for row in leontief.rows:
            eff_frac = row.effective_pct / 100.0
            if eff_frac > max_weff_by_entity[row.target_entity_id]:
                max_weff_by_entity[row.target_entity_id] = eff_frac
            if eff_frac > max_weff_by_entity[row.holder_entity_id]:
                max_weff_by_entity[row.holder_entity_id] = eff_frac

        # 3. Resolve KSEI conglomerate watchlists + sector watchlists across all non-collision listed issuers
        all_seed_tickers = {t for _, _, ts in CONGLOMERATE_WATCHLISTS for t in ts if t not in collisions}
        cur.execute(
            "SELECT e.entity_id, e.name, e.entity_type, e.ticker, e.subtype, COALESCE(lc.sector, 'IDX General') "
            "FROM entities e "
            "LEFT JOIN listed_companies lc ON lc.ticker = e.ticker "
            "WHERE e.ticker IS NOT NULL AND length(trim(e.ticker)) > 0"
        )
        ticker_to_entity: Dict[str, Tuple[int, str, str, str, Optional[str]]] = {}
        entities_meta: Dict[int, dict] = {}
        sector_seeds: Dict[str, List[int]] = defaultdict(list)
        for eid, name, etype, ticker, subtype, sector in cur.fetchall():
            t_up = (ticker or "").strip().upper()
            if not t_up or t_up in collisions:
                continue
            eid_i = int(eid)
            ticker_to_entity[t_up] = (eid_i, name or "", etype or "ORGANIZATION", t_up, subtype)
            entities_meta[eid_i] = {
                "entity_id": eid_i,
                "name": name or "",
                "entity_type": etype or "ORGANIZATION",
                "ticker": t_up,
                "subtype": subtype,
            }
            if t_up not in all_seed_tickers:
                sec_key = (sector or "IDX General").strip() or "IDX General"
                sector_seeds[sec_key].append(eid_i)

        watch_members: Dict[str, Dict[int, Tuple[str, float]]] = {}
        watch_names: Dict[str, str] = {}
        all_watched_eids: Set[int] = set()
        watch_specs_list: List[Tuple[str, str, List[int]]] = []
        for slug, wname, tickers in CONGLOMERATE_WATCHLISTS:
            sids = [ticker_to_entity[t][0] for t in tickers if t in ticker_to_entity]
            if sids:
                watch_specs_list.append((slug, wname, sids))
        for sec_name, sids in sorted(sector_seeds.items()):
            slug = "idx_" + "".join(ch if ch.isalnum() else "_" for ch in sec_name.lower()).strip("_")
            watch_specs_list.append((slug, f"IDX {sec_name}", sids))

        for slug, wname, seed_ids in watch_specs_list:
            watch_names[slug] = wname
            exp = expand_watch(
                seed_entity_ids=seed_ids,
                expansion_rule="ksei_20pct",
                entities=entities_meta,
                ksei_edges=watch_ksei_edges,
            )
            watch_members[slug] = {}
            for item in exp.entities:
                watch_members[slug][item.entity_id] = (item.provenance, float(item.score or 0.0) / 100.0)
                all_watched_eids.add(item.entity_id)

        # Fetch metadata for any KSEI-expanded entities not in seed set
        missing_meta = sorted(all_watched_eids - set(entities_meta))
        if missing_meta:
            cur.execute(
                "SELECT entity_id, name, entity_type, ticker, subtype FROM entities WHERE entity_id = ANY(%s)",
                (missing_meta,),
            )
            for eid, name, etype, ticker, subtype in cur.fetchall():
                entities_meta[int(eid)] = {
                    "entity_id": int(eid),
                    "name": name or "",
                    "entity_type": etype or "ORGANIZATION",
                    "ticker": (ticker or "").strip().upper() or None,
                    "subtype": subtype,
                }

        watched_list = sorted(all_watched_eids)

        # 4. Fetch candidate replay events hitting watched entities with salience / centrality
        cur.execute(
            """
            SELECT ev.event_id,
                   ev.last_date,
                   ee.entity_id,
                   ee.salience,
                   ee.central_count
            FROM events ev
            JOIN entity_events ee ON ee.event_id = ev.event_id
            WHERE ev.status IN ('active', 'frozen')
              AND ev.last_date >= %s
              AND ev.last_date <= %s
              AND ev.n_outlets >= 2
              AND ee.entity_id = ANY(%s)
              AND (ee.central_count >= 1 OR ee.salience >= 0.45)
            ORDER BY ev.last_date DESC, ev.event_id DESC
            """,
            (replay_start, max_ev_date, watched_list),
        )
        event_entity_hits: Dict[int, List[Tuple[int, float, int]]] = defaultdict(list)
        event_dates: Dict[int, date] = {}
        active_hit_eids: Set[int] = set()
        for eid_ev, ldate, ent_id, sal, ccnt in cur.fetchall():
            ev_i = int(eid_ev)
            ent_i = int(ent_id)
            event_dates[ev_i] = ldate
            event_entity_hits[ev_i].append((ent_i, float(sal or 0.0), int(ccnt or 0)))
            active_hit_eids.add(ent_i)

        cand_event_ids = sorted(event_entity_hits)
        if not cand_event_ids:
            return [], {"replay_start": str(replay_start), "replay_end": str(max_ev_date), "candidate_events": 0}

        # 5. Collect pre-replay causal baseline L1 chunk IDs ONLY for entities appearing in candidate events
        cur.execute(
            """
            SELECT sub.entity_id, sub.chunk_id
            FROM (
                SELECT m.entity_id,
                       c.chunk_id,
                       ROW_NUMBER() OVER (PARTITION BY m.entity_id ORDER BY c.chunk_id DESC) AS rn
                FROM entity_mentions m
                JOIN sitemaps s ON s.sitemap_id = m.sitemap_id
                JOIN chunks c ON c.sitemap_id = m.sitemap_id AND c.chunk_level = 1
                WHERE m.entity_id = ANY(%s)
                  AND s.posted_at >= %s
                  AND s.posted_at < %s
            ) sub
            WHERE sub.rn <= 40
            """,
            (sorted(active_hit_eids), baseline_start_int, replay_start_int),
        )
        baseline_chunks_by_entity: Dict[int, List[int]] = defaultdict(list)
        all_needed_chunks: Set[int] = set()
        for eid, cid in cur.fetchall():
            baseline_chunks_by_entity[int(eid)].append(int(cid))
            all_needed_chunks.add(int(cid))

        # 6. Load event members, sitemaps, articles lead, and L1 chunk_id for candidate events
        cur.execute(
            """
            SELECT em.event_id,
                   em.sitemap_id,
                   em.canonical_sitemap_id,
                   s.sources,
                   s.published_at,
                   s.posted_at,
                   COALESCE(s.headline, ''),
                   COALESCE(s.link, ''),
                   COALESCE(left(a.extracted_text, 4000), ''),
                   c.chunk_id
            FROM event_members em
            JOIN sitemaps s ON s.sitemap_id = em.sitemap_id
            LEFT JOIN articles a ON a.sitemap_id = em.sitemap_id
            LEFT JOIN chunks c ON c.sitemap_id = em.sitemap_id AND c.chunk_level = 1
            WHERE em.event_id = ANY(%s)
            ORDER BY em.event_id, s.published_at NULLS LAST, em.sitemap_id
            """,
            (cand_event_ids,),
        )
        members_by_event: Dict[int, List[dict]] = defaultdict(list)
        for ev_i, sid, canon_sid, src, pub_at, posted_at, head, link, body, cid in cur.fetchall():
            if cid is not None:
                all_needed_chunks.add(int(cid))
            members_by_event[int(ev_i)].append(
                {
                    "sitemap_id": int(sid),
                    "canonical_sitemap_id": int(canon_sid) if canon_sid is not None else int(sid),
                    "source": (src or "").strip().upper(),
                    "published_at": pub_at,
                    "posted_at": int(posted_at or 0),
                    "headline": (head or "").strip(),
                    "link": (link or "").strip(),
                    "body": body or "",
                    "lead": " ".join((body or "").split())[:LEAD_CHARS],
                    "chunk_id": int(cid) if cid is not None else None,
                }
            )

    # 7. Fetch all needed news_l1 vectors via strictly read-only Qdrant HTTP GET
    vec_map = fetch_l1_vectors_get(sorted(all_needed_chunks), qdrant_url=qdrant_url)

    # 8. Build causal 8-medoid baselines per watched entity
    medoids_by_entity: Dict[int, List[np.ndarray]] = {}
    novelty_stats_by_entity: Dict[int, Tuple[float, float]] = {}
    for eid in watched_list:
        b_vecs = [vec_map[cid] for cid in baseline_chunks_by_entity.get(eid, ()) if cid in vec_map]
        if not b_vecs:
            continue
        meds = build_entity_medoids(b_vecs, max_medoids=MAX_MEDOIDS, random_state=42)
        medoids_by_entity[eid] = meds
        if len(b_vecs) >= 4:
            dists = [compute_novelty_distance(v, meds) for v in b_vecs]
            mu = float(np.mean(dists))
            sd = max(float(np.std(dists)), 0.08)
            novelty_stats_by_entity[eid] = (mu, sd)

    # 9. Score each (watchlist, event) pair, suppress PR blasts & soft PR, filter routine recaps, emit alerts
    alerts_by_watch_day: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    skipped_recap = 0
    skipped_pr_blast = 0
    skipped_soft_pr = 0
    skipped_nonmaterial = 0
    skipped_single_group = 0
    skipped_low_score = 0
    card_checks = 0

    for ev_id in cand_event_ids:
        members = members_by_event.get(ev_id) or []
        if not members:
            continue
        primary = members[0]
        headline = primary["headline"]
        if not headline or is_routine_recap_headline(headline):
            skipped_recap += 1
            continue

        # Also reject if majority of member headlines look like routine recaps
        if sum(1 for m in members if is_routine_recap_headline(m["headline"])) >= max(1, len(members) // 2 + 1):
            skipped_recap += 1
            continue

        # Suppress non-material soft PR / awards / CSR / UMKM / promo / seasonal-traffic announcements
        if is_soft_pr_or_nonmaterial_headline(headline):
            skipped_soft_pr += 1
            continue

        # Suppress ADR-043 coordinated PR blasts via landed classify_event_origin
        story_members = [
            StoryMember(
                sitemap_id=m["sitemap_id"],
                source=m["source"],
                canonical_sitemap_id=m["canonical_sitemap_id"],
                published_at=m["published_at"],
                body=m["body"],
                headline=m["headline"],
            )
            for m in members
        ]
        origin = classify_event_origin(story_members, media_groups=group_map)
        if origin.origin_kind == "pr_blast":
            skipped_pr_blast += 1
            continue

        # Require a headline-level material corporate/financial/regulatory/legal/governance/operational-shock signal
        # across the story's covering headlines (or primary lead)
        if not any(has_material_ews_signal(m["headline"]) for m in members):
            skipped_nonmaterial += 1
            continue

        outlets_ts = [(m["source"], m["published_at"]) for m in members if m["source"]]
        all_sources = tuple(dict.fromkeys(m["source"] for m in members if m["source"]))
        all_groups = tuple(sorted({media_group_of(s, group_map) for s in all_sources if media_group_of(s, group_map)}))
        if len(all_groups) < 2:
            skipped_single_group += 1
            continue

        ev_vec = None
        for m in members:
            if m["chunk_id"] is not None and m["chunk_id"] in vec_map:
                ev_vec = vec_map[m["chunk_id"]]
                break

        ev_date = event_dates[ev_id]
        ev_date_str = ev_date.isoformat()
        pub_dt = primary["published_at"] or datetime(ev_date.year, ev_date.month, ev_date.day, 9, 0, tzinfo=WIB)

        hits = event_entity_hits[ev_id]
        for slug, member_map in watch_members.items():
            # Pick the strongest matching watched entity in this event for this watchlist
            best_hit = None
            for ent_id, sal, ccnt in hits:
                if ent_id not in member_map:
                    continue
                meta = entities_meta.get(ent_id, {})
                if not _entity_in_text(meta.get("name", ""), meta.get("ticker"), headline, primary["lead"]):
                    continue
                prov, ksei_frac = member_map[ent_id]
                cand_rank = (1 if prov == "seed" else 0, ccnt, sal, -ent_id)
                if best_hit is None or cand_rank > best_hit[0]:
                    best_hit = (cand_rank, ent_id, prov, ksei_frac, meta)
            if best_hit is None:
                continue

            _, ent_id, prov, ksei_frac, meta = best_hit
            meds = medoids_by_entity.get(ent_id, ())
            if ev_vec is not None and meds:
                ndist = compute_novelty_distance(ev_vec, meds)
                mu, sd = novelty_stats_by_entity.get(ent_id, (0.25, 0.12))
                nz = compute_novelty_z(ndist, baseline_mean=mu, baseline_std=sd)
            else:
                nz = 0.4

            res = score_ews(
                novelty_z=nz,
                ppr_ksei=ksei_frac,
                w_eff=max_weff_by_entity.get(ent_id, 0.0),
                ppr_comention_damped=0.0,
                outlets=outlets_ts,
                is_direct_seed=(prov == "seed"),
                media_groups=group_map,
            )
            if res.velocity_groups < 2 or res.tier is None:
                skipped_low_score += 1
                continue

            # Validate G45-4 copyright-safe Telegram flash card on every emitted alert
            card = TelegramFlashCard(
                tier=res.tier,
                headline=headline,
                primary_outlet=primary["source"],
                published_at=pub_dt,
                url=primary["link"] or f"https://example.invalid/event/{ev_id}",
                entity_name=meta.get("name", str(ent_id)),
                entity_ticker=meta.get("ticker"),
                watch_name=watch_names[slug],
                provenance=prov,
                outlets=all_sources,
            )
            rendered = format_telegram_flash_card(card)
            assert len(rendered) < TELEGRAM_MAX_CHARS
            card_checks += 1

            alerts_by_watch_day[(slug, ev_date_str)].append(
                {
                    "alert_key": f"{slug}|ev_{ev_id}",
                    "event_id": ev_id,
                    "watch_slug": slug,
                    "watch_name": watch_names[slug],
                    "entity_id": ent_id,
                    "entity_name": meta.get("name", str(ent_id)),
                    "entity_ticker": meta.get("ticker") or "",
                    "provenance": prov,
                    "date": ev_date_str,
                    "tier": res.tier,
                    "ews_score": round(res.ews_score, 3),
                    "novelty_z": round(res.novelty_z, 3),
                    "blast_score": round(res.blast_z, 3),
                    "velocity_groups": res.velocity_groups,
                    "media_groups": list(res.media_groups),
                    "sources": list(all_sources[:6]),
                    "headline": headline,
                    "lead": primary["lead"],
                    "card_chars": len(rendered),
                }
            )

    # 10. Compute daily alert volume stats and Top-3 per watchlist per day pool
    daily_counts: List[int] = []
    top3_pool: List[dict] = []
    seen_story_keys: Set[str] = set()
    for (slug, d_str), rows in sorted(alerts_by_watch_day.items()):
        rows.sort(key=lambda r: (-r["ews_score"], r["event_id"]))
        daily_counts.append(len(rows))
        for r in rows[:TOP_K_PER_WATCHLIST_DAY]:
            if r["alert_key"] not in seen_story_keys:
                seen_story_keys.add(r["alert_key"])
                top3_pool.append(r)

    median_daily = float(statistics.median(daily_counts)) if daily_counts else 0.0
    counts = {
        "replay_start": str(replay_start),
        "replay_end": str(max_ev_date),
        "replay_days": (max_ev_date - replay_start).days + 1,
        "watchlists": len(watch_members),
        "watched_entities": len(all_watched_eids),
        "entities_with_medoids": len(medoids_by_entity),
        "qdrant_vectors_fetched": len(vec_map),
        "candidate_events": len(cand_event_ids),
        "skipped_recap": skipped_recap,
        "skipped_pr_blast": skipped_pr_blast,
        "skipped_soft_pr": skipped_soft_pr,
        "skipped_nonmaterial": skipped_nonmaterial,
        "skipped_single_group": skipped_single_group,
        "skipped_low_score": skipped_low_score,
        "cards_verified_g45_4": card_checks,
        "active_watchlist_days": len(daily_counts),
        "total_emitted_alerts": sum(daily_counts),
        "top3_pool_size": len(top3_pool),
        "median_daily_alerts_per_watchlist": round(median_daily, 3),
        "max_daily_alerts_per_watchlist": max(daily_counts) if daily_counts else 0,
    }
    return top3_pool, counts


def deterministic_sample(rows: Sequence[dict], sample_size: int, seed: int) -> List[dict]:
    """Deterministically draw up to sample_size alerts keyed by alert_key, shuffled by seed."""
    ordered = sorted(rows, key=lambda r: r["alert_key"])
    rng = random.Random(seed)
    rng.shuffle(ordered)
    chosen = ordered[: max(0, sample_size)]
    return sorted(chosen, key=lambda r: r["alert_key"])


def _load_guide(task: jp.Task) -> Tuple[str, str]:
    guide_bytes = (ROOT / task.guide).read_bytes()
    return guide_bytes.decode("utf-8"), hashlib.sha256(guide_bytes).hexdigest()


def _open_cache(task: jp.Task, guide_sha256: str) -> Tuple[dict, object, Path]:
    cache_path = ROOT / "reports" / "judge_panel" / f"{task.name}_cache.jsonl"
    cache = {}
    if cache_path.exists():
        with open(cache_path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("guide_sha256") != guide_sha256:
                    continue
                cache[(row["judge"], row["key"])] = row["reply"]
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    def remember(judge, key, reply):
        rec = {"judge": judge, "key": key, "reply": reply, "guide_sha256": guide_sha256}
        with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return cache, remember, cache_path


def _validate_dry_run(jp_script, task: jp.Task, sampled: Sequence[dict], seed: int, sample_size: int, counts: Dict[str, object]) -> int:
    anchor_items, anchors = jp_script.ews_alert_anchors()
    failing_n = sum(a.label == task.failing for a in anchors)
    if len(anchors) < jp.MIN_ANCHORS:
        print(f"DRY-RUN FAIL: need >= {jp.MIN_ANCHORS} anchors, got {len(anchors)}", file=sys.stderr)
        return 1
    if failing_n < jp.MIN_FAILING_ANCHORS:
        print(f"DRY-RUN FAIL: need >= {jp.MIN_FAILING_ANCHORS} failing anchors, got {failing_n}", file=sys.stderr)
        return 1

    perfect = {a.item_id: jp.Verdict(a.label, "dry-run") for a in anchors}
    cal_ok = jp.calibrate(task, perfect, anchors)
    rubber = {a.item_id: jp.Verdict("correct", "rubber") for a in anchors}
    cal_bad = jp.calibrate(task, rubber, anchors)
    if not jp.calibrated(cal_ok, task) or jp.calibrated(cal_bad, task):
        print("DRY-RUN FAIL: ADR-035 calibration gate self-check failed", file=sys.stderr)
        return 1

    guide_text, guide_sha256 = _load_guide(task)
    for row in sampled:
        _ = task.prompt(guide_text, row)

    print(
        f"DRY-RUN OK: seed={seed} sampled={len(sampled)}/{sample_size} "
        f"top3_pool={counts.get('top3_pool_size', len(sampled))} "
        f"median_daily={counts.get('median_daily_alerts_per_watchlist', 0)} "
        f"anchors={len(anchors)} (failing={failing_n}) guide_sha256={guide_sha256[:12]} spend=$0.0000"
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Composite EWS Precision@Top-3 via ADR-035 judge panel.")
    parser.add_argument("--seed", type=int, default=20261219, help="Deterministic seed for sampling")
    parser.add_argument("--sample", type=int, default=150, help="Target sample size of Top-3 daily EWS alerts")
    parser.add_argument("--days", type=int, default=60, help="Replay window in days (up to available events window)")
    parser.add_argument("--dry-run", action="store_true", help="Validate schema, anchors, and replay at $0 LLM spend")
    parser.add_argument("--max-usd", type=float, default=MAX_SPEND_USD, help="Hard eval: USD spend cap (<= $1.50)")
    parser.add_argument("--fixtures", type=str, default="", help="Optional JSON fixtures path for offline --dry-run")
    parser.add_argument("--exclude-report", type=str, default="", help="Optional prior eval report JSON whose judged event_ids/alert_keys are excluded for disjoint held-out eval")
    parser.add_argument("--report-out", type=str, default=str(DEFAULT_REPORT_PATH), help="Output path for detailed run report")
    args = parser.parse_args(argv)

    if args.max_usd <= 0 or args.max_usd > MAX_SPEND_USD:
        print(f"ERROR: --max-usd must be in (0, {MAX_SPEND_USD:.2f}], got {args.max_usd:.2f}", file=sys.stderr)
        return 2

    jp_script = _load_judge_panel_script()
    task = jp.TASKS["ews_alert"]

    if args.fixtures:
        with open(args.fixtures, encoding="utf-8") as f:
            pool = json.load(f)
        counts: Dict[str, object] = {
            "top3_pool_size": len(pool),
            "median_daily_alerts_per_watchlist": 2.0,
        }
    else:
        conn = open_readonly_connection()
        try:
            pool, counts = replay_ews_alerts_readonly(conn, days=args.days)
        finally:
            conn.close()

    if args.exclude_report:
        with open(args.exclude_report, encoding="utf-8") as f:
            prior = json.load(f)
        excluded_events = {int(it["event_id"]) for it in prior.get("items", []) if it.get("event_id") is not None}
        excluded_keys = {str(it.get("alert_key", "")) for it in prior.get("items", [])}
        pool = [
            r for r in pool
            if int(r["event_id"]) not in excluded_events and r["alert_key"] not in excluded_keys
        ]
        counts["excluded_prior_events"] = len(excluded_events)
        counts["disjoint_pool_size"] = len(pool)

    sampled = deterministic_sample(pool, sample_size=args.sample, seed=args.seed)
    if args.dry_run:
        return _validate_dry_run(jp_script, task, sampled, args.seed, args.sample, counts)

    print(
        f"replay: window={counts.get('replay_start')}..{counts.get('replay_end')} ({counts.get('replay_days')}d) "
        f"watchlists={counts.get('watchlists')} entities_with_medoids={counts.get('entities_with_medoids')} "
        f"top3_pool={counts.get('top3_pool_size')} median_daily={counts.get('median_daily_alerts_per_watchlist')} "
        f"cards_verified_g45_4={counts.get('cards_verified_g45_4')}"
    )

    guide_text, guide_sha256 = _load_guide(task)
    cache, remember, cache_path = _open_cache(task, guide_sha256)

    # Strictly read-only: log API usage locally in memory (ZERO writes to production Postgres!)
    usage_log: List[dict] = []

    def _record_usage_local(api_name, count=1, input_tokens=0, output_tokens=0, cost_usd=0.0):
        usage_log.append(
            {
                "api_name": api_name,
                "count": count,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost_usd": float(cost_usd),
            }
        )

    panel = jp.Panel(task, jp_script.judges(), _record_usage_local, guide_text, cache, remember)

    anchor_items, anchors = jp_script.ews_alert_anchors()
    anchor_verdicts, anchor_unjudged, anchor_stopped = jp_script.judge_all(panel, anchor_items, args.max_usd)
    cal = jp.calibrate(task, anchor_verdicts, anchors)
    cal_ok = jp.calibrated(cal, task)
    print(
        f"calibration: {jp.calibration_text(task, cal)} -> "
        f"{'CALIBRATED' if cal_ok else 'UNCALIBRATED'} (spend=${panel.spent:.4f}){jp.anchor_tag(cal)}"
    )
    jp.report_calibration(task, anchor_verdicts, anchors)
    if anchor_stopped or anchor_unjudged:
        print(
            f"ERROR: calibration incomplete ({len(anchor_unjudged)} unjudged, stopped={anchor_stopped}); "
            f"spend=${panel.spent:.4f}; cache={cache_path}",
            file=sys.stderr,
        )
        return 2
    if not cal_ok:
        print(f"ERROR: panel failed calibration ({jp.GATE_TEXT}{jp.missing_text(task, cal)}); aborting", file=sys.stderr)
        return 1

    sample_items = {r["alert_key"]: r for r in sampled}
    verdicts, unjudged, stopped = jp_script.judge_all(panel, sample_items, args.max_usd)
    if stopped or unjudged:
        print(
            f"ERROR: evaluation incomplete ({len(verdicts)}/{len(sample_items)} judged, "
            f"{len(unjudged)} unjudged, stopped={stopped}); spend=${panel.spent:.4f}; cache={cache_path}",
            file=sys.stderr,
        )
        return 2

    correct = 0
    item_rows = []
    tier_counts: Counter = Counter()
    for row in sampled:
        key = row["alert_key"]
        verdict = verdicts[key]
        is_ok = verdict.label == "correct"
        if is_ok:
            correct += 1
        tier_counts[row["tier"]] += 1
        item_rows.append(
            {
                "alert_key": key,
                "event_id": row["event_id"],
                "watch_slug": row["watch_slug"],
                "entity_name": row["entity_name"],
                "entity_ticker": row["entity_ticker"],
                "date": row["date"],
                "tier": row["tier"],
                "ews_score": row["ews_score"],
                "novelty_z": row["novelty_z"],
                "blast_score": row["blast_score"],
                "velocity_groups": row["velocity_groups"],
                "sources": row["sources"],
                "headline": row["headline"],
                "verdict": verdict.label,
                "reason": verdict.reason,
            }
        )

    n = len(sampled)
    precision = (correct / n) if n else 0.0
    lb = wilson_lower(correct, n)
    median_daily = float(counts.get("median_daily_alerts_per_watchlist", 0.0))
    volume_ok = MEDIAN_ALERTS_MIN <= median_daily <= MEDIAN_ALERTS_MAX
    bar_passed = (n >= args.sample) and (lb >= PRECISION_WILSON_LB_BAR) and volume_ok

    cal_summary = {
        "calibrated": cal_ok,
        "agreement": round(cal.agreement, 4),
        "kappa": round(cal.kappa, 4) if cal.kappa is not None else None,
        "recall": round(cal.recall, 4),
        "n": cal.n,
        "failing_n": cal.failing_n,
        "failing_found": cal.failing_found,
        "constructed_only": cal.constructed_only,
    }

    report = {
        "schema_version": 1,
        "ticket": "SYS-330",
        "issue": 692,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": args.seed,
        "days": args.days,
        "target_sample_size": args.sample,
        "sample_size": n,
        "guide": task.guide,
        "guide_sha256": guide_sha256,
        "spend_usd": round(panel.spent, 6),
        "api_calls_logged_locally": len(usage_log),
        "replay_counts": counts,
        "tier_distribution": dict(tier_counts),
        "calibration": cal_summary,
        "result": {
            "correct": correct,
            "wrong": n - correct,
            "n": n,
            "precision": round(precision, 4),
            "wilson_lb_95": round(lb, 4),
            "bar": PRECISION_WILSON_LB_BAR,
            "median_daily_alerts_per_watchlist": median_daily,
            "volume_band": [MEDIAN_ALERTS_MIN, MEDIAN_ALERTS_MAX],
            "volume_ok": volume_ok,
            "passed": bar_passed,
        },
        "items": item_rows,
    }

    report_path = Path(args.report_out)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"ews_alert Precision@Top-3: {correct}/{n} correct ({precision:.4f}), "
        f"one-sided 95% Wilson LB={lb:.4f} (bar >= {PRECISION_WILSON_LB_BAR:.2f}), "
        f"median_daily={median_daily:.2f} (band {MEDIAN_ALERTS_MIN:.0f}-{MEDIAN_ALERTS_MAX:.0f}): "
        f"{'PASS' if bar_passed else 'FAIL'}; spend=${panel.spent:.4f}"
    )
    print(f"report written: {report_path}")
    return 0 if bar_passed else 1


if __name__ == "__main__":
    sys.exit(main())
