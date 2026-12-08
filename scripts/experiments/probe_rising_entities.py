"""SYS-265 (#557): which persons/organisations are *rising* this week, not just most-mentioned -- the research behind
replacing /entitas's "ramai dibahas" list (ADR-039).

    venv\\Scripts\\python.exe scripts/experiments/probe_rising_entities.py --snapshots 4           # AC1: write the report
    venv\\Scripts\\python.exe scripts/experiments/probe_rising_entities.py --snapshots 4 --check   # AC2-AC4 as exit code
    venv\\Scripts\\python.exe scripts/experiments/probe_rising_entities.py --sweep                 # floors, for choosing
    venv\\Scripts\\python.exe scripts/experiments/probe_rising_entities.py --snapshots 4 --check --shipped   # SYS-267 AC3

Per snapshot (as_of = today, -7, -14, -21 days; `posted_at < as_of`), the window is last7 = [as_of-7, as_of) and
the base window = the 28 days before it, [as_of-35, as_of-7). Three arms over the same eligible set (`entity_pages._eligible`: credited sources and
initials-only persons out; PERSON/ORGANIZATION only):
  - raw:   r7, what the page shows today;
  - tfidf: r7 * ln(N / df), df = r7 + base (the literal reading; ruled out in EXPERIMENTS);
  - burst: ln(((r7+1)/7) / ((base+1)/28)) * ln(1+r7) for r7 >= FLOOR, then story dedupe.
Story dedupe: two candidates are one story when their names contain one another (`comentions._contained`; name variants
of one entity share no article, each article uses one form, so containment cannot also demand shared articles) or when they
share >= SHARE of the smaller one's last-7-day articles (a story's cast); the best scored of a cluster is shown. AC3's check re-clusters the shown ten with a looser relation, so it does not just
re-assert the rule. AC4 times the chosen SQL (`rising_sql`) 20 times, a fresh session and a never-repeated as_of each.
--shipped (SYS-267): the burst arm and the timing call the shipped `entity_pages.rising` instead of the research SQL,
and the AC3 bars are checked on what the page shows. Read-only on the database (PGOPTIONS). Writes
reports/rising_eval/dev.json (shipped.json with --shipped).
"""
import argparse
import json
import math
import os
import statistics
import sys
import time
from datetime import date, timedelta
from typing import Dict, List, Sequence, Set

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"

REPORT = os.path.join(ROOT, "reports", "rising_eval", "dev.json")
SHIPPED_REPORT = os.path.join(ROOT, "reports", "rising_eval", "shipped.json")
SNAPSHOT_STEP_DAYS = 7
RECENT_DAYS = 7
BASE_DAYS = 28                  # 83 days measured 1,240 ms p95 (AC4 fail), 56 days 595 ms, 28 days 381 ms
TOP = 10
FLOOR = 20                      # chosen on this probe's sweep (EXPERIMENTS 2026-12-01, SYS-265)
CANDIDATES = 80                 # burst rows fetched before the eligibility filter and dedupe
CLUSTER_POOL = 40               # eligible candidates the dedupe looks at
SHARE = 0.7                     # this share of the smaller article set -> one story
LOOSE_SHARE = 0.5               # AC3's independent check, a looser cut than the rule's
MAX_PER_CLUSTER = 2             # AC3
MAX_SHARED_WITH_RAW = 2         # AC2
P95_MS_BAR = 500.0              # AC4
TIMING_RUNS = 20
SWEEP_FLOORS = (3, 5, 10, 15, 20, 30, 50, 100)


def _client():
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    return SQLAlchemyClient()


# One pass over the last 7 days, then the base window only for the entities that clear the floor (index-only on
# (entity_id, posted_at, sitemap_id), SYS-133); UNIQUE (entity_id, sitemap_id) makes count(*) a distinct count.
# `SET LOCAL jit = off` is part of the query: JIT compile was ~800 of its 1,380 ms.
RISING_SQL = """
WITH recent AS MATERIALIZED (
    SELECT m.entity_id, count(*) AS r7
    FROM entity_mentions m
    WHERE m.posted_at >= :s7 AND m.posted_at < :as_of
    GROUP BY m.entity_id HAVING count(*) >= :floor
), cand AS (
    SELECT e.entity_id, e.name, e.entity_type, e.ticker, r.r7
    FROM recent r JOIN entities e ON e.entity_id = r.entity_id
    WHERE e.entity_type = ANY(:types) AND e.entity_id <> ALL(:credited)
)
SELECT c.entity_id, c.name, c.entity_type, c.ticker, c.r7, b.base,
       ln(((c.r7 + 1)::float / :recent_days) / ((b.base + 1)::float / :base_days)) * ln(1 + c.r7) AS score
FROM cand c CROSS JOIN LATERAL (
    SELECT count(*) AS base FROM entity_mentions b
    WHERE b.entity_id = c.entity_id AND b.posted_at >= :s_base AND b.posted_at < :s7) b
ORDER BY score DESC, c.entity_id
LIMIT :limit
"""


def _params(as_of: date, floor: int, limit: int) -> dict:
    from newscrawler.core import comentions
    from newscrawler.web.entity_pages import PAGE_TYPES
    return {"as_of": as_of, "s7": as_of - timedelta(days=RECENT_DAYS),
            "s_base": as_of - timedelta(days=RECENT_DAYS + BASE_DAYS), "floor": floor, "limit": limit,
            "recent_days": RECENT_DAYS, "base_days": BASE_DAYS, "types": list(PAGE_TYPES),
            "credited": sorted(comentions.load_credited_source_ids())}


def rising_sql(session, as_of: date, floor: int = FLOOR, limit: int = CANDIDATES) -> list:
    from sqlalchemy import text
    session.execute(text("SET LOCAL jit = off"))
    return session.execute(text(RISING_SQL), _params(as_of, floor, limit)).fetchall()


def research_rows(session, as_of: date) -> List[dict]:
    """Every eligible-type entity with r7 >= 3, for the raw and TF-IDF arms; also N, the window's article count."""
    from sqlalchemy import text
    p = _params(as_of, 3, 0)
    rows = session.execute(text(
        "SELECT e.entity_id, e.name, e.entity_type, e.ticker, "
        "count(*) FILTER (WHERE m.posted_at >= :s7) AS r7, count(*) FILTER (WHERE m.posted_at < :s7) AS base "
        "FROM entity_mentions m JOIN entities e ON e.entity_id = m.entity_id "
        "WHERE m.posted_at >= :s_base AND m.posted_at < :as_of AND e.entity_type = ANY(:types) "
        "AND e.entity_id <> ALL(:credited) GROUP BY e.entity_id, e.name, e.entity_type, e.ticker "
        "HAVING count(*) FILTER (WHERE m.posted_at >= :s7) >= 3"), p).fetchall()
    n = session.execute(text("SELECT count(DISTINCT sitemap_id) FROM entity_mentions "
                             "WHERE posted_at >= :s_base AND posted_at < :as_of"), p).scalar()
    out = [{"entity_id": r.entity_id, "name": r.name, "entity_type": r.entity_type, "ticker": r.ticker,
            "r7": int(r.r7), "base": int(r.base)} for r in rows]
    for r in out:
        r["tfidf"] = r["r7"] * math.log(n / (r["r7"] + r["base"]))
    return out


def burst(r7: int, base: int) -> float:
    return math.log(((r7 + 1) / RECENT_DAYS) / ((base + 1) / BASE_DAYS)) * math.log(1 + r7)


def articles_of(session, entity_ids: Sequence[int], as_of: date) -> Dict[int, Set[int]]:
    from sqlalchemy import text
    rows = session.execute(text(
        "SELECT entity_id, sitemap_id FROM entity_mentions WHERE entity_id = ANY(:ids) "
        "AND posted_at >= :s7 AND posted_at < :as_of"),
        {"ids": list(entity_ids), "s7": as_of - timedelta(days=RECENT_DAYS), "as_of": as_of}).fetchall()
    out: Dict[int, Set[int]] = {i: set() for i in entity_ids}
    for eid, sid in rows:
        out[eid].add(sid)
    return out


def _related(a: dict, b: dict, arts: Dict[int, Set[int]], share_cut: float) -> bool:
    from newscrawler.core import comentions as cm
    if cm._contained(cm.norm_name(a["name"]), cm.acronyms(a["name"]), cm.norm_name(b["name"]), cm.acronyms(b["name"])):
        return True
    sa, sb = arts[a["entity_id"]], arts[b["entity_id"]]
    return bool(sa and sb) and len(sa & sb) / min(len(sa), len(sb)) >= share_cut


def cluster(rows: List[dict], arts: Dict[int, Set[int]], share_cut: float) -> List[List[dict]]:
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if _related(rows[i], rows[j], arts, share_cut):
                parent[find(j)] = find(i)
    groups: Dict[int, List[dict]] = {}
    for i, r in enumerate(rows):
        groups.setdefault(find(i), []).append(r)
    return list(groups.values())


def _eligible_rows(rows: list) -> List[dict]:
    from newscrawler.core import comentions
    from newscrawler.web.entity_pages import EntityRow, _eligible
    credited = comentions.load_credited_source_ids()
    out = []
    for r in rows:
        d = dict(r) if isinstance(r, dict) else {"entity_id": r.entity_id, "name": r.name, "entity_type": r.entity_type,
                                                 "ticker": r.ticker, "r7": int(r.r7), "base": int(r.base),
                                                 "score": float(r.score)}
        if _eligible(EntityRow(d["entity_id"], d["name"], d["entity_type"], d["r7"], d["ticker"]), credited):
            out.append(d)
    return out


def _slim(r: dict, key: str) -> dict:
    return {"entity_id": r["entity_id"], "name": r["name"], "r7": r["r7"], "base": r["base"], key: round(r[key], 3)}


def shipped_rows(store, as_of: date) -> List[dict]:
    """What the page shows for `as_of`: `entity_pages.rising`, with r7 and base from the store's own read."""
    from newscrawler.web import entity_pages
    base_of = {r.entity_id: r.base for r in store.rising_entities(as_of)}
    return [{"entity_id": r.entity_id, "name": r.name, "r7": r.mention_count, "base": base_of[r.entity_id],
             "score": entity_pages.rising_score(r.mention_count, base_of[r.entity_id])}
            for r in entity_pages.rising(store, as_of)]


def snapshot(session, as_of: date, floor: int, store=None) -> dict:
    research = _eligible_rows(research_rows(session, as_of))
    raw = sorted(research, key=lambda r: (-r["r7"], r["name"]))[:TOP]
    tfidf = sorted(research, key=lambda r: (-r["tfidf"], r["name"]))[:TOP]
    pool = _eligible_rows(rising_sql(session, as_of, floor, CANDIDATES))[:CLUSTER_POOL]
    arts = articles_of(session, [r["entity_id"] for r in pool], as_of)
    groups = cluster(pool, arts, SHARE)
    best = sorted((max(g, key=lambda r: (r["score"], -r["entity_id"])) for g in groups),
                  key=lambda r: (-r["score"], r["entity_id"]))[:TOP]
    merged = [[r["name"] for r in sorted(g, key=lambda r: -r["score"])] for g in groups if len(g) > 1]
    if store is not None:
        best = shipped_rows(store, as_of)
        arts.update(articles_of(session, [r["entity_id"] for r in best], as_of))
    shown_arts = {r["entity_id"]: arts[r["entity_id"]] for r in best}
    loose = cluster(best, shown_arts, LOOSE_SHARE)
    raw_ids = {r["entity_id"] for r in raw}
    return {
        "as_of": as_of.isoformat(), "floor": floor,
        "raw": [_slim(r, "r7") for r in raw],
        "tfidf": [_slim(r, "tfidf") for r in tfidf],
        "burst": [_slim(r, "score") for r in best],
        "burst_before_dedupe": [_slim(r, "score") for r in pool[:TOP]],
        "merged_clusters": merged,
        "shared_with_raw": sum(r["entity_id"] in raw_ids for r in best),
        "tfidf_shared_with_raw": sum(r["entity_id"] in raw_ids for r in tfidf),
        "max_cluster_shown": max((len(g) for g in loose), default=0),
        "max_cluster_before_dedupe": max((len(g) for g in cluster(pool[:TOP], arts, LOOSE_SHARE)), default=0),
        "n_burst_candidates": len(pool),
    }


def time_sql(client, as_of: date, runs: int = TIMING_RUNS, store=None) -> dict:
    """A fresh session and a never-repeated as_of per run: no result or plan reuse. Shared buffers stay warm (they
    cannot be flushed without a server restart), so this is the cost of an unseen window, not of a cold disk."""
    ms = []
    for k in range(runs):
        t0 = time.perf_counter()
        if store is not None:       # the whole shipped read: candidates, then the story merge's article sets
            from newscrawler.web import entity_pages
            entity_pages.rising(store, as_of - timedelta(days=k))
        else:
            with client.get_session() as session:
                rising_sql(session, as_of - timedelta(days=k), FLOOR, CANDIDATES)
        ms.append((time.perf_counter() - t0) * 1000)
    ordered = sorted(ms)
    return {"runs": runs, "p50_ms": round(statistics.median(ms), 1), "p95_ms": round(ordered[math.ceil(0.95 * runs) - 1], 1),
            "max_ms": round(max(ms), 1), "as_of_first": as_of.isoformat(),
            "as_of_last": (as_of - timedelta(days=runs - 1)).isoformat()}


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-265: rising-entities ranking research.")
    parser.add_argument("--snapshots", type=int, default=4)
    parser.add_argument("--floor", type=int, default=FLOOR)
    parser.add_argument("--check", action="store_true", help="exit 1 unless AC2-AC4 hold")
    parser.add_argument("--shipped", action="store_true", help="SYS-267: measure entity_pages.rising, not the research SQL")
    parser.add_argument("--sweep", action="store_true", help="print AC2/AC3 numbers for each candidate floor")
    parser.add_argument("--today", help="YYYY-MM-DD, as_of of the first snapshot (default: today)")
    args = parser.parse_args()
    today = date.fromisoformat(args.today) if args.today else date.today()
    client = _client()
    as_ofs = [today - timedelta(days=SNAPSHOT_STEP_DAYS * k) for k in range(args.snapshots)]

    if args.sweep:
        for floor in SWEEP_FLOORS:
            with client.get_session() as session:
                snaps = [snapshot(session, d, floor) for d in as_ofs]
            print(f"floor {floor:>3}: shared_with_raw {[s['shared_with_raw'] for s in snaps]} "
                  f"max_cluster_before {[s['max_cluster_before_dedupe'] for s in snaps]} "
                  f"after {[s['max_cluster_shown'] for s in snaps]} merged {[len(s['merged_clusters']) for s in snaps]}")
        return 0

    store = None
    if args.shipped:
        from newscrawler.web.entity_pages import EntityStore
        store = EntityStore(client)
    with client.get_session() as session:
        snaps = [snapshot(session, d, args.floor, store) for d in as_ofs]
    timing = time_sql(client, today, store=store)
    report = {"ticket": "SYS-267" if args.shipped else "SYS-265", "floor": args.floor,
              "score": "ln(((r7+1)/7)/((base+1)/28)) * ln(1+r7), r7 >= floor",
              "dedupe": {"edge": "contained names OR shared-article share >= share", "share": SHARE, "check_share": LOOSE_SHARE},
              "snapshots": snaps, "timing": timing}
    report_path = SHIPPED_REPORT if args.shipped else REPORT
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    for s in snaps:
        print(f"{s['as_of']}: shared_with_raw={s['shared_with_raw']} (tfidf {s['tfidf_shared_with_raw']}) "
              f"max_cluster={s['max_cluster_shown']} (before dedupe {s['max_cluster_before_dedupe']}) "
              f"merged={len(s['merged_clusters'])}")
    print(f"sql p50={timing['p50_ms']} ms p95={timing['p95_ms']} ms max={timing['max_ms']} ms; report {report_path}")
    if not args.check:
        return 0
    failures = []
    for s in snaps:
        if s["shared_with_raw"] > MAX_SHARED_WITH_RAW:
            failures.append(f"AC2 {s['as_of']}: {s['shared_with_raw']} names shared with raw top 10 (max {MAX_SHARED_WITH_RAW})")
        if s["max_cluster_shown"] > MAX_PER_CLUSTER:
            failures.append(f"AC3 {s['as_of']}: a cluster holds {s['max_cluster_shown']} shown names (max {MAX_PER_CLUSTER})")
        if len(s["burst"]) < TOP:
            failures.append(f"AC1 {s['as_of']}: only {len(s['burst'])} burst names")
    if timing["p95_ms"] >= P95_MS_BAR:
        failures.append(f"AC4: p95 {timing['p95_ms']} ms >= {P95_MS_BAR} ms")
    for line in failures:
        print("FAIL " + line)
    print("CHECK " + ("FAILED" if failures else "passed"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
