"""SYS-326 (#687, ADR-042): Price-free Conglomerate Group Radar web reader & view builders.

Reads strictly from precomputed Postgres tables (`entity_effective_ownership`,
`entity_blast_ppr`, `entity_structural_gaps`, `entity_drift_bridges`) plus
read-only `entities` / `listed_companies` metadata, always executing
`SET LOCAL jit = off` per session. Zero on-request graph solves, zero ML
imports, and zero stock prices or returns.
"""
from collections import OrderedDict
from datetime import date
import threading
import time
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from newscrawler.core import web_copy as copy

_PRECOMPUTED_TABLES = frozenset({
    "entity_effective_ownership",
    "entity_blast_ppr",
    "entity_structural_gaps",
    "entity_drift_bridges",
})

DEFAULT_GROUP_LIMIT = 50
DEFAULT_MIN_MEMBERS = 3
INDEX_GAP_LIMIT = 12
INDEX_DRIFT_LIMIT = 20
DETAIL_STAKE_LIMIT = 60
DETAIL_PPR_LIMIT = 12
DETAIL_GAP_LIMIT = 20
DETAIL_DRIFT_LIMIT = 20
ENTITY_STAKE_LIMIT = 15
ENTITY_PPR_LIMIT = 8
ENTITY_GAP_LIMIT = 12
ENTITY_DRIFT_LIMIT = 12

# SYS-326 perf: precomputed ADR-042 tables are batch-updated daily/monthly.
# Short TTL cache mirrors SiteStatsCache (newscrawler/web/site_stats.py).
CACHE_TTL_S = 300.0
FAILURE_CACHE_TTL_S = 60.0
MAX_CACHE_ENTRIES = 512


class EffectiveStakeRow(NamedTuple):
    holder_entity_id: int
    holder_name: str
    holder_ticker: Optional[str]
    target_entity_id: int
    target_name: str
    target_ticker: Optional[str]
    target_sector: str
    direct_pct: float
    effective_pct: float
    hop_count: int
    top_paths: list
    is_cycle_member: bool
    as_of: date


class BlastPprRow(NamedTuple):
    seed_entity_id: int
    neighbor_entity_id: int
    neighbor_name: str
    neighbor_ticker: Optional[str]
    ppr_ksei: float
    ppr_comention_damped: float
    rank_ksei: Optional[int]
    rank_comention: Optional[int]
    as_of: date


class StructuralGapRow(NamedTuple):
    entity_a: int
    name_a: str
    ticker_a: Optional[str]
    entity_b: int
    name_b: str
    ticker_b: Optional[str]
    gap_kind: str
    weight: float
    evidence_count: int
    as_of: date


class DriftBridgeRow(NamedTuple):
    entity_a: int
    name_a: str
    ticker_a: Optional[str]
    entity_b: int
    name_b: str
    ticker_b: Optional[str]
    pair_class: str
    articles_14d: int
    outlets_14d: int
    sample_sitemap_ids: list
    as_of: date


def _is_undefined_table(exc: Exception) -> bool:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "pgcode", None) == "42P01" or type(orig).__name__ == "UndefinedTable"


def _safe_rollback_and_jit_off(session) -> None:
    if hasattr(session, "rollback"):
        session.rollback()
    session.execute(text("SET LOCAL jit = off"))


def _latest_as_of(session, table_name: str) -> Optional[date]:
    if table_name not in _PRECOMPUTED_TABLES:
        raise ValueError(f"Unsupported precomputed table: {table_name!r}")
    try:
        return session.execute(text(f"SELECT max(as_of) FROM {table_name}")).scalar()
    except ProgrammingError as exc:
        if _is_undefined_table(exc):
            _safe_rollback_and_jit_off(session)
            return None
        raise


def _safe_sector(code: Optional[str]) -> str:
    if not code:
        return copy.ENTITY_SECTOR_NONE
    return copy.SECTOR_NAMES.get(code, copy.ENTITY_SECTOR_NONE)


class GroupRadarStore:
    """Read-only Postgres store for ADR-042 precomputed Group Radar tables."""

    def __init__(
        self,
        client,
        ttl_s: float = CACHE_TTL_S,
        failure_ttl_s: float = FAILURE_CACHE_TTL_S,
        max_entries: int = MAX_CACHE_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.client = client
        self._ttl_s = float(ttl_s)
        self._failure_ttl_s = float(failure_ttl_s)
        self._max_entries = max(1, int(max_entries))
        self._clock = clock
        self._lock = threading.Lock()
        self._cache: "OrderedDict[tuple, Tuple[float, Any]]" = OrderedDict()

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _cached(self, key: tuple, loader: Callable[[], Any], is_empty_fn: Optional[Callable[[Any], bool]] = None) -> Any:
        if self._ttl_s <= 0:
            return loader()
        now = self._clock()
        with self._lock:
            entry = self._cache.get(key)
            if entry is not None:
                expires_at, value = entry
                if now < expires_at:
                    self._cache.move_to_end(key)
                    return value
                del self._cache[key]

        value = loader()
        ttl = self._failure_ttl_s if (is_empty_fn is not None and is_empty_fn(value)) else self._ttl_s
        if ttl > 0:
            store_now = self._clock()
            with self._lock:
                self._cache[key] = (store_now + ttl, value)
                self._cache.move_to_end(key)
                if len(self._cache) > self._max_entries:
                    expired_keys = [k for k, (exp, _) in self._cache.items() if exp <= store_now]
                    for k in expired_keys:
                        self._cache.pop(k, None)
                    while len(self._cache) > self._max_entries:
                        self._cache.popitem(last=False)
        return value

    def list_groups(self, limit: int = DEFAULT_GROUP_LIMIT, min_members: int = DEFAULT_MIN_MEMBERS) -> dict:
        key = ("list_groups", int(limit), int(min_members))
        return self._cached(
            key,
            lambda: self._load_list_groups(limit=limit, min_members=min_members),
            is_empty_fn=lambda v: v.get("as_of") is None,
        )

    def _load_list_groups(self, limit: int = DEFAULT_GROUP_LIMIT, min_members: int = DEFAULT_MIN_MEMBERS) -> dict:
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))

            eff_as_of = _latest_as_of(session, "entity_effective_ownership")
            groups: List[dict] = []
            if eff_as_of is not None:
                rows = session.execute(
                    text(
                        "WITH filtered AS ("
                        "  SELECT eeo.holder_entity_id, eeo.target_entity_id, "
                        "         et.name AS target_name, et.ticker AS target_ticker, "
                        "         eeo.direct_pct, eeo.effective_pct, eeo.hop_count, eeo.is_cycle_member "
                        "  FROM entity_effective_ownership eeo "
                        "  JOIN entities et ON et.entity_id = eeo.target_entity_id "
                        "  JOIN listed_companies lc ON lc.ticker = et.ticker "
                        "  WHERE eeo.as_of = :as_of AND eeo.effective_pct >= 1.0"
                        ") "
                        "SELECT th.holder_entity_id, th.holder_name, th.holder_ticker, "
                        "       f.target_entity_id, f.target_name, f.target_ticker, "
                        "       f.direct_pct, f.effective_pct, f.hop_count, f.is_cycle_member "
                        "FROM ("
                        "  SELECT rh.holder_entity_id, eh.name AS holder_name, eh.ticker AS holder_ticker "
                        "  FROM ("
                        "    SELECT holder_entity_id, count(*) AS listed_count, max(effective_pct) AS max_eff "
                        "    FROM filtered GROUP BY holder_entity_id"
                        "  ) rh "
                        "  JOIN entities eh ON eh.entity_id = rh.holder_entity_id "
                        "  WHERE rh.listed_count >= :min_members "
                        "     OR NOT EXISTS (SELECT 1 FROM filtered f2 GROUP BY f2.holder_entity_id HAVING count(*) >= :min_members) "
                        "  ORDER BY rh.listed_count DESC, rh.max_eff DESC, eh.name ASC "
                        "  LIMIT :lim"
                        ") th "
                        "JOIN filtered f ON f.holder_entity_id = th.holder_entity_id "
                        "ORDER BY th.holder_entity_id ASC, f.effective_pct DESC, f.target_ticker ASC"
                    ),
                    {"as_of": eff_as_of, "min_members": min_members, "lim": limit},
                ).fetchall()

                grouped: Dict[int, dict] = {}
                for r in rows:
                    hid = int(r.holder_entity_id)
                    entry = grouped.get(hid)
                    if entry is None:
                        entry = {
                            "holder_entity_id": hid,
                            "holder_name": r.holder_name,
                            "holder_ticker": r.holder_ticker,
                            "listed_count": 0,
                            "has_cycle": False,
                            "max_effective_pct": 0.0,
                            "members": [],
                        }
                        grouped[hid] = entry
                    eff = float(r.effective_pct)
                    is_cyc = bool(r.is_cycle_member)
                    entry["listed_count"] += 1
                    entry["has_cycle"] = entry["has_cycle"] or is_cyc
                    if eff > entry["max_effective_pct"]:
                        entry["max_effective_pct"] = eff
                    entry["members"].append({
                        "entity_id": int(r.target_entity_id),
                        "name": r.target_name,
                        "ticker": r.target_ticker,
                        "direct_pct": float(r.direct_pct),
                        "effective_pct": eff,
                        "hop_count": int(r.hop_count),
                        "is_cycle_member": is_cyc,
                    })

                all_groups = list(grouped.values())
                qualified = [g for g in all_groups if g["listed_count"] >= min_members]
                picked = qualified if qualified else all_groups
                picked.sort(key=lambda g: (-g["listed_count"], -g["max_effective_pct"], g["holder_name"]))
                groups = picked[:limit]

            gaps: List[StructuralGapRow] = []
            gap_as_of = _latest_as_of(session, "entity_structural_gaps")
            if gap_as_of is not None:
                for kind in ("ksei_blind_spot", "emergent_clique"):
                    gap_rows = session.execute(
                        text(
                            "WITH top_gaps AS ("
                            "  SELECT entity_a, entity_b, gap_kind, weight, evidence_count, as_of "
                            "  FROM entity_structural_gaps "
                            "  WHERE as_of = :as_of AND gap_kind = :kind "
                            "  ORDER BY weight DESC, evidence_count DESC, entity_a ASC "
                            "  LIMIT :lim"
                            ") "
                            "SELECT g.entity_a, ea.name AS name_a, ea.ticker AS ticker_a, "
                            "       g.entity_b, eb.name AS name_b, eb.ticker AS ticker_b, "
                            "       g.gap_kind, g.weight, g.evidence_count, g.as_of "
                            "FROM top_gaps g "
                            "JOIN entities ea ON ea.entity_id = g.entity_a "
                            "JOIN entities eb ON eb.entity_id = g.entity_b "
                            "ORDER BY g.weight DESC, g.evidence_count DESC, g.entity_a ASC"
                        ),
                        {"as_of": gap_as_of, "kind": kind, "lim": INDEX_GAP_LIMIT // 2},
                    ).fetchall()
                    for r in gap_rows:
                        gaps.append(StructuralGapRow(
                            int(r.entity_a), r.name_a, r.ticker_a,
                            int(r.entity_b), r.name_b, r.ticker_b,
                            r.gap_kind, float(r.weight), int(r.evidence_count), r.as_of,
                        ))

            drift_bridges: List[DriftBridgeRow] = []
            drift_as_of = _latest_as_of(session, "entity_drift_bridges")
            if drift_as_of is not None:
                drift_rows = session.execute(
                    text(
                        "WITH top_drift AS ("
                        "  SELECT entity_a, entity_b, pair_class, articles_14d, outlets_14d, sample_sitemap_ids, as_of "
                        "  FROM entity_drift_bridges "
                        "  WHERE as_of = :as_of "
                        "  ORDER BY articles_14d DESC, outlets_14d DESC, entity_a ASC "
                        "  LIMIT :lim"
                        ") "
                        "SELECT d.entity_a, ea.name AS name_a, ea.ticker AS ticker_a, "
                        "       d.entity_b, eb.name AS name_b, eb.ticker AS ticker_b, "
                        "       d.pair_class, d.articles_14d, d.outlets_14d, d.sample_sitemap_ids, d.as_of "
                        "FROM top_drift d "
                        "JOIN entities ea ON ea.entity_id = d.entity_a "
                        "JOIN entities eb ON eb.entity_id = d.entity_b "
                        "ORDER BY d.articles_14d DESC, d.outlets_14d DESC, d.entity_a ASC"
                    ),
                    {"as_of": drift_as_of, "lim": INDEX_DRIFT_LIMIT},
                ).fetchall()
                for r in drift_rows:
                    drift_bridges.append(DriftBridgeRow(
                        int(r.entity_a), r.name_a, r.ticker_a,
                        int(r.entity_b), r.name_b, r.ticker_b,
                        r.pair_class, int(r.articles_14d), int(r.outlets_14d),
                        list(r.sample_sitemap_ids or []), r.as_of,
                    ))

            as_of = max((d for d in (eff_as_of, gap_as_of, drift_as_of) if d is not None), default=None)
            return {
                "as_of": as_of,
                "groups": groups,
                "gaps": gaps,
                "drift_bridges": drift_bridges,
                "cycle_count": sum(1 for g in groups if g["has_cycle"]),
            }

    def group_detail(self, holder_entity_id: int) -> Optional[dict]:
        key = ("group_detail", int(holder_entity_id))
        return self._cached(
            key,
            lambda: self._load_group_detail(holder_entity_id),
            is_empty_fn=lambda v: v is None,
        )

    def _load_group_detail(self, holder_entity_id: int) -> Optional[dict]:
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))

            eff_as_of = _latest_as_of(session, "entity_effective_ownership")
            if eff_as_of is None:
                return None

            stake_rows = session.execute(
                text(
                    "SELECT eeo.holder_entity_id, eh.name AS holder_name, eh.ticker AS holder_ticker, "
                    "       eeo.target_entity_id, et.name AS target_name, et.ticker AS target_ticker, "
                    "       lc.sector AS target_sector, eeo.direct_pct, eeo.effective_pct, "
                    "       eeo.hop_count, eeo.top_paths, eeo.is_cycle_member, eeo.as_of "
                    "FROM entity_effective_ownership eeo "
                    "JOIN entities eh ON eh.entity_id = eeo.holder_entity_id "
                    "JOIN entities et ON et.entity_id = eeo.target_entity_id "
                    "LEFT JOIN listed_companies lc ON lc.ticker = et.ticker "
                    "WHERE eeo.as_of = :as_of AND eeo.holder_entity_id = :hid "
                    "ORDER BY eeo.effective_pct DESC, et.name ASC "
                    "LIMIT :lim"
                ),
                {"as_of": eff_as_of, "hid": holder_entity_id, "lim": DETAIL_STAKE_LIMIT},
            ).fetchall()
            if not stake_rows:
                return None

            stakes = [
                EffectiveStakeRow(
                    int(r.holder_entity_id), r.holder_name, r.holder_ticker,
                    int(r.target_entity_id), r.target_name, r.target_ticker,
                    _safe_sector(r.target_sector), float(r.direct_pct), float(r.effective_pct),
                    int(r.hop_count), list(r.top_paths or []), bool(r.is_cycle_member), r.as_of,
                )
                for r in stake_rows
            ]
            member_ids = sorted({holder_entity_id} | {s.target_entity_id for s in stakes})

            ppr_ksei: List[BlastPprRow] = []
            ppr_comention: List[BlastPprRow] = []
            ppr_as_of = _latest_as_of(session, "entity_blast_ppr")
            if ppr_as_of is not None:
                ppr_rows = session.execute(
                    text(
                        "WITH top_ppr AS ("
                        "  SELECT seed_entity_id, neighbor_entity_id, ppr_ksei, ppr_comention_damped, "
                        "         rank_ksei, rank_comention, as_of "
                        "  FROM entity_blast_ppr "
                        "  WHERE as_of = :as_of AND seed_entity_id = ANY(:mids) "
                        "  ORDER BY COALESCE(rank_ksei, 32767) ASC, COALESCE(rank_comention, 32767) ASC "
                        "  LIMIT :lim"
                        ") "
                        "SELECT p.seed_entity_id, p.neighbor_entity_id, en.name AS neighbor_name, "
                        "       en.ticker AS neighbor_ticker, p.ppr_ksei, p.ppr_comention_damped, "
                        "       p.rank_ksei, p.rank_comention, p.as_of "
                        "FROM top_ppr p "
                        "JOIN entities en ON en.entity_id = p.neighbor_entity_id "
                        "ORDER BY COALESCE(p.rank_ksei, 32767) ASC, COALESCE(p.rank_comention, 32767) ASC"
                    ),
                    {"as_of": ppr_as_of, "mids": member_ids, "lim": DETAIL_PPR_LIMIT * 3},
                ).fetchall()
                ppr_ksei, ppr_comention = _split_ppr_rows(ppr_rows, DETAIL_PPR_LIMIT)

            gaps = _query_gaps_for_entities(session, member_ids, DETAIL_GAP_LIMIT)
            drift_bridges = _query_drift_for_entities(session, member_ids, DETAIL_DRIFT_LIMIT)

            first = stakes[0]
            return {
                "as_of": eff_as_of,
                "holder_entity_id": first.holder_entity_id,
                "holder_name": first.holder_name,
                "holder_ticker": first.holder_ticker,
                "has_cycle": any(s.is_cycle_member for s in stakes),
                "stakes": stakes,
                "ppr_ksei": ppr_ksei,
                "ppr_comention": ppr_comention,
                "gaps": gaps,
                "drift_bridges": drift_bridges,
            }

    def entity_radar(self, entity_id: int) -> dict:
        key = ("entity_radar", int(entity_id))
        return self._cached(
            key,
            lambda: self._load_entity_radar(entity_id),
            is_empty_fn=lambda v: v.get("as_of") is None,
        )

    def _load_entity_radar(self, entity_id: int) -> dict:
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))

            incoming: List[EffectiveStakeRow] = []
            outgoing: List[EffectiveStakeRow] = []
            eff_as_of = _latest_as_of(session, "entity_effective_ownership")
            if eff_as_of is not None:
                in_rows = session.execute(
                    text(
                        "SELECT eeo.holder_entity_id, eh.name AS holder_name, eh.ticker AS holder_ticker, "
                        "       eeo.target_entity_id, et.name AS target_name, et.ticker AS target_ticker, "
                        "       lc.sector AS target_sector, eeo.direct_pct, eeo.effective_pct, "
                        "       eeo.hop_count, eeo.top_paths, eeo.is_cycle_member, eeo.as_of "
                        "FROM entity_effective_ownership eeo "
                        "JOIN entities eh ON eh.entity_id = eeo.holder_entity_id "
                        "JOIN entities et ON et.entity_id = eeo.target_entity_id "
                        "LEFT JOIN listed_companies lc ON lc.ticker = et.ticker "
                        "WHERE eeo.as_of = :as_of AND eeo.target_entity_id = :eid "
                        "ORDER BY eeo.effective_pct DESC, eh.name ASC "
                        "LIMIT :lim"
                    ),
                    {"as_of": eff_as_of, "eid": entity_id, "lim": ENTITY_STAKE_LIMIT},
                ).fetchall()
                incoming = [
                    EffectiveStakeRow(
                        int(r.holder_entity_id), r.holder_name, r.holder_ticker,
                        int(r.target_entity_id), r.target_name, r.target_ticker,
                        _safe_sector(r.target_sector), float(r.direct_pct), float(r.effective_pct),
                        int(r.hop_count), list(r.top_paths or []), bool(r.is_cycle_member), r.as_of,
                    )
                    for r in in_rows
                ]

                out_rows = session.execute(
                    text(
                        "SELECT eeo.holder_entity_id, eh.name AS holder_name, eh.ticker AS holder_ticker, "
                        "       eeo.target_entity_id, et.name AS target_name, et.ticker AS target_ticker, "
                        "       lc.sector AS target_sector, eeo.direct_pct, eeo.effective_pct, "
                        "       eeo.hop_count, eeo.top_paths, eeo.is_cycle_member, eeo.as_of "
                        "FROM entity_effective_ownership eeo "
                        "JOIN entities eh ON eh.entity_id = eeo.holder_entity_id "
                        "JOIN entities et ON et.entity_id = eeo.target_entity_id "
                        "LEFT JOIN listed_companies lc ON lc.ticker = et.ticker "
                        "WHERE eeo.as_of = :as_of AND eeo.holder_entity_id = :eid "
                        "ORDER BY eeo.effective_pct DESC, et.name ASC "
                        "LIMIT :lim"
                    ),
                    {"as_of": eff_as_of, "eid": entity_id, "lim": ENTITY_STAKE_LIMIT},
                ).fetchall()
                outgoing = [
                    EffectiveStakeRow(
                        int(r.holder_entity_id), r.holder_name, r.holder_ticker,
                        int(r.target_entity_id), r.target_name, r.target_ticker,
                        _safe_sector(r.target_sector), float(r.direct_pct), float(r.effective_pct),
                        int(r.hop_count), list(r.top_paths or []), bool(r.is_cycle_member), r.as_of,
                    )
                    for r in out_rows
                ]

            ppr_ksei: List[BlastPprRow] = []
            ppr_comention: List[BlastPprRow] = []
            ppr_as_of = _latest_as_of(session, "entity_blast_ppr")
            if ppr_as_of is not None:
                ppr_rows = session.execute(
                    text(
                        "WITH top_ppr AS ("
                        "  SELECT seed_entity_id, neighbor_entity_id, ppr_ksei, ppr_comention_damped, "
                        "         rank_ksei, rank_comention, as_of "
                        "  FROM entity_blast_ppr "
                        "  WHERE as_of = :as_of AND seed_entity_id = :eid "
                        "  ORDER BY COALESCE(rank_ksei, 32767) ASC, COALESCE(rank_comention, 32767) ASC "
                        "  LIMIT :lim"
                        ") "
                        "SELECT p.seed_entity_id, p.neighbor_entity_id, en.name AS neighbor_name, "
                        "       en.ticker AS neighbor_ticker, p.ppr_ksei, p.ppr_comention_damped, "
                        "       p.rank_ksei, p.rank_comention, p.as_of "
                        "FROM top_ppr p "
                        "JOIN entities en ON en.entity_id = p.neighbor_entity_id "
                        "ORDER BY COALESCE(p.rank_ksei, 32767) ASC, COALESCE(p.rank_comention, 32767) ASC"
                    ),
                    {"as_of": ppr_as_of, "eid": entity_id, "lim": ENTITY_PPR_LIMIT * 2},
                ).fetchall()
                ppr_ksei, ppr_comention = _split_ppr_rows(ppr_rows, ENTITY_PPR_LIMIT)

            gaps = _query_gaps_for_entities(session, [entity_id], ENTITY_GAP_LIMIT)
            drift_bridges = _query_drift_for_entities(session, [entity_id], ENTITY_DRIFT_LIMIT)

            group_links: List[dict] = []
            seen_holders = set()
            for s in incoming:
                if s.holder_entity_id not in seen_holders:
                    seen_holders.add(s.holder_entity_id)
                    group_links.append({
                        "holder_entity_id": s.holder_entity_id,
                        "holder_name": s.holder_name,
                    })
            if outgoing and entity_id not in seen_holders:
                group_links.append({
                    "holder_entity_id": entity_id,
                    "holder_name": outgoing[0].holder_name,
                })

            dates = [
                d for d in (
                    eff_as_of,
                    ppr_as_of,
                    gaps[0].as_of if gaps else None,
                    drift_bridges[0].as_of if drift_bridges else None,
                )
                if d is not None
            ]
            return {
                "as_of": max(dates) if dates else None,
                "is_cycle_member": any(s.is_cycle_member for s in incoming) or any(s.is_cycle_member for s in outgoing),
                "incoming_stakes": incoming,
                "outgoing_stakes": outgoing,
                "ppr_ksei": ppr_ksei,
                "ppr_comention": ppr_comention,
                "gaps": gaps,
                "drift_bridges": drift_bridges,
                "group_links": group_links[:4],
            }


def _split_ppr_rows(rows: Sequence, limit: int):
    ksei_items = []
    comention_items = []
    seen_ksei = set()
    seen_com = set()
    for r in rows:
        item = BlastPprRow(
            int(r.seed_entity_id), int(r.neighbor_entity_id), r.neighbor_name, r.neighbor_ticker,
            float(r.ppr_ksei or 0.0), float(r.ppr_comention_damped or 0.0),
            int(r.rank_ksei) if r.rank_ksei is not None else None,
            int(r.rank_comention) if r.rank_comention is not None else None,
            r.as_of,
        )
        if item.rank_ksei is not None and item.ppr_ksei > 0 and item.neighbor_entity_id not in seen_ksei:
            seen_ksei.add(item.neighbor_entity_id)
            ksei_items.append(item)
        if item.rank_comention is not None and item.ppr_comention_damped > 0 and item.neighbor_entity_id not in seen_com:
            seen_com.add(item.neighbor_entity_id)
            comention_items.append(item)
    ksei_items.sort(key=lambda x: (x.rank_ksei or 999, -x.ppr_ksei))
    comention_items.sort(key=lambda x: (x.rank_comention or 999, -x.ppr_comention_damped))
    return ksei_items[:limit], comention_items[:limit]


def _query_gaps_for_entities(session, entity_ids: Sequence[int], limit: int) -> List[StructuralGapRow]:
    if not entity_ids:
        return []
    gap_as_of = _latest_as_of(session, "entity_structural_gaps")
    if gap_as_of is None:
        return []
    rows = session.execute(
        text(
            "WITH top_matched AS ("
            "  SELECT entity_a, entity_b, gap_kind, weight, evidence_count, as_of FROM ("
            "    SELECT entity_a, entity_b, gap_kind, weight, evidence_count, as_of "
            "    FROM entity_structural_gaps WHERE as_of = :as_of AND entity_a = ANY(:ids) "
            "    UNION "
            "    SELECT entity_a, entity_b, gap_kind, weight, evidence_count, as_of "
            "    FROM entity_structural_gaps WHERE as_of = :as_of AND entity_b = ANY(:ids)"
            "  ) u "
            "  ORDER BY weight DESC, evidence_count DESC, entity_a ASC, entity_b ASC "
            "  LIMIT :lim"
            ") "
            "SELECT m.entity_a, ea.name AS name_a, ea.ticker AS ticker_a, "
            "       m.entity_b, eb.name AS name_b, eb.ticker AS ticker_b, "
            "       m.gap_kind, m.weight, m.evidence_count, m.as_of "
            "FROM top_matched m "
            "JOIN entities ea ON ea.entity_id = m.entity_a "
            "JOIN entities eb ON eb.entity_id = m.entity_b "
            "ORDER BY m.weight DESC, m.evidence_count DESC, m.entity_a ASC, m.entity_b ASC"
        ),
        {"as_of": gap_as_of, "ids": list(entity_ids), "lim": limit},
    ).fetchall()
    out = [
        StructuralGapRow(
            int(r.entity_a), r.name_a, r.ticker_a,
            int(r.entity_b), r.name_b, r.ticker_b,
            r.gap_kind, float(r.weight), int(r.evidence_count), r.as_of,
        )
        for r in rows
    ]
    out.sort(key=lambda g: (-g.weight, -g.evidence_count, g.entity_a, g.entity_b))
    return out[:limit]


def _query_drift_for_entities(session, entity_ids: Sequence[int], limit: int) -> List[DriftBridgeRow]:
    if not entity_ids:
        return []
    drift_as_of = _latest_as_of(session, "entity_drift_bridges")
    if drift_as_of is None:
        return []
    rows = session.execute(
        text(
            "WITH top_matched AS ("
            "  SELECT entity_a, entity_b, pair_class, articles_14d, outlets_14d, sample_sitemap_ids, as_of FROM ("
            "    SELECT entity_a, entity_b, pair_class, articles_14d, outlets_14d, sample_sitemap_ids, as_of "
            "    FROM entity_drift_bridges WHERE as_of = :as_of AND entity_a = ANY(:ids) "
            "    UNION "
            "    SELECT entity_a, entity_b, pair_class, articles_14d, outlets_14d, sample_sitemap_ids, as_of "
            "    FROM entity_drift_bridges WHERE as_of = :as_of AND entity_b = ANY(:ids)"
            "  ) u "
            "  ORDER BY articles_14d DESC, outlets_14d DESC, entity_a ASC, entity_b ASC "
            "  LIMIT :lim"
            ") "
            "SELECT m.entity_a, ea.name AS name_a, ea.ticker AS ticker_a, "
            "       m.entity_b, eb.name AS name_b, eb.ticker AS ticker_b, "
            "       m.pair_class, m.articles_14d, m.outlets_14d, m.sample_sitemap_ids, m.as_of "
            "FROM top_matched m "
            "JOIN entities ea ON ea.entity_id = m.entity_a "
            "JOIN entities eb ON eb.entity_id = m.entity_b "
            "ORDER BY m.articles_14d DESC, m.outlets_14d DESC, m.entity_a ASC, m.entity_b ASC"
        ),
        {"as_of": drift_as_of, "ids": list(entity_ids), "lim": limit},
    ).fetchall()
    out = [
        DriftBridgeRow(
            int(r.entity_a), r.name_a, r.ticker_a,
            int(r.entity_b), r.name_b, r.ticker_b,
            r.pair_class, int(r.articles_14d), int(r.outlets_14d),
            list(r.sample_sitemap_ids or []), r.as_of,
        )
        for r in rows
    ]
    out.sort(key=lambda d: (-d.articles_14d, -d.outlets_14d, d.entity_a, d.entity_b))
    return out[:limit]


def _format_gap(g: StructuralGapRow, focus_entity_id: Optional[int] = None) -> dict:
    is_blind = g.gap_kind == "ksei_blind_spot"
    kind_label = copy.GRUP_GAP_BLIND_SPOT if is_blind else copy.GRUP_GAP_EMERGENT
    evidence_label = (
        copy.GRUP_GAP_ZERO_MEDIA
        if is_blind and g.evidence_count == 0
        else copy.GRUP_GAP_EVIDENCE.format(n=copy.angka(g.evidence_count))
    )
    weight_label = copy.persen(g.weight * 100.0) if g.weight <= 1.0 else copy.persen(g.weight)
    if focus_entity_id is not None:
        if g.entity_a == focus_entity_id:
            other_id, other_name, other_ticker = g.entity_b, g.name_b, g.ticker_b
        else:
            other_id, other_name, other_ticker = g.entity_a, g.name_a, g.ticker_a
    else:
        other_id, other_name, other_ticker = None, "", None
    return {
        "entity_a": g.entity_a,
        "name_a": g.name_a,
        "ticker_a": g.ticker_a,
        "entity_b": g.entity_b,
        "name_b": g.name_b,
        "ticker_b": g.ticker_b,
        "other_id": other_id,
        "other_name": other_name,
        "other_ticker": other_ticker,
        "gap_kind": g.gap_kind,
        "kind_label": kind_label,
        "is_blind_spot": is_blind,
        "weight_label": weight_label,
        "evidence_label": evidence_label,
    }


def _format_drift(d: DriftBridgeRow, focus_entity_id: Optional[int] = None) -> dict:
    class_label = copy.GRUP_DRIFT_CLASSES.get(d.pair_class, d.pair_class)
    counts_label = copy.GRUP_DRIFT_COUNTS.format(
        articles=copy.angka(d.articles_14d),
        outlets=copy.angka(d.outlets_14d),
    )
    if focus_entity_id is not None:
        if d.entity_a == focus_entity_id:
            other_id, other_name, other_ticker = d.entity_b, d.name_b, d.ticker_b
        else:
            other_id, other_name, other_ticker = d.entity_a, d.name_a, d.ticker_a
    else:
        other_id, other_name, other_ticker = None, "", None
    return {
        "entity_a": d.entity_a,
        "name_a": d.name_a,
        "ticker_a": d.ticker_a,
        "entity_b": d.entity_b,
        "name_b": d.name_b,
        "ticker_b": d.ticker_b,
        "other_id": other_id,
        "other_name": other_name,
        "other_ticker": other_ticker,
        "pair_class": d.pair_class,
        "class_label": class_label,
        "counts_label": counts_label,
        "articles_14d": d.articles_14d,
        "outlets_14d": d.outlets_14d,
    }


def _format_stake(s: EffectiveStakeRow) -> dict:
    return {
        "holder_entity_id": s.holder_entity_id,
        "holder_name": s.holder_name,
        "holder_ticker": s.holder_ticker,
        "target_entity_id": s.target_entity_id,
        "target_name": s.target_name,
        "target_ticker": s.target_ticker,
        "target_sector": s.target_sector,
        "direct_label": copy.persen(s.direct_pct),
        "effective_label": copy.persen(s.effective_pct),
        "width": max(0.0, min(100.0, s.effective_pct)),
        "hop_label": copy.GRUP_WEFF_HOP.format(n=s.hop_count),
        "is_cycle_member": s.is_cycle_member,
    }


def _format_ppr(p: BlastPprRow, channel: str) -> dict:
    score = p.ppr_ksei if channel == "ksei" else p.ppr_comention_damped
    rank = p.rank_ksei if channel == "ksei" else p.rank_comention
    return {
        "entity_id": p.neighbor_entity_id,
        "name": p.neighbor_name,
        "ticker": p.neighbor_ticker,
        "rank": rank,
        "score_label": copy.persen(score * 100.0),
    }


def index_view(store) -> dict:
    """Build template context for GET /grup."""
    raw = store.list_groups()
    groups = []
    for g in raw.get("groups", []):
        members = [
            {
                "entity_id": m["entity_id"],
                "name": m["name"],
                "ticker": m["ticker"],
                "effective_label": copy.persen(m["effective_pct"]),
                "is_cycle_member": bool(m["is_cycle_member"]),
            }
            for m in g.get("members", [])[:8]
        ]
        groups.append({
            "group_key": str(g["holder_entity_id"]),
            "holder_entity_id": g["holder_entity_id"],
            "holder_name": g["holder_name"],
            "holder_ticker": g.get("holder_ticker"),
            "listed_count": g["listed_count"],
            "members_label": copy.GRUP_MEMBERS_COUNT.format(n=copy.angka(g["listed_count"])),
            "max_effective_label": copy.persen(g["max_effective_pct"]),
            "has_cycle": bool(g.get("has_cycle")),
            "members": members,
        })
    gaps = [_format_gap(g) for g in raw.get("gaps", [])]
    drift_bridges = [_format_drift(d) for d in raw.get("drift_bridges", [])]
    as_of = raw.get("as_of")
    return {
        "as_of_label": copy.GRUP_AS_OF.format(tanggal=copy.tanggal_singkat(as_of)) if as_of else "",
        "groups": groups,
        "gaps": gaps,
        "drift_bridges": drift_bridges,
        "group_count": copy.angka(len(groups)),
        "cycle_count": copy.angka(int(raw.get("cycle_count", 0))),
        "gap_count": copy.angka(len(gaps)),
        "drift_count": copy.angka(len(drift_bridges)),
        "is_empty": not (groups or gaps or drift_bridges),
    }


def detail_view(store, group_key: str) -> Optional[dict]:
    """Build template context for GET /grup/{group_key}; None if invalid or missing."""
    cleaned = (group_key or "").strip()
    if not cleaned.isdigit():
        return None
    raw = store.group_detail(int(cleaned))
    if raw is None:
        return None
    as_of = raw.get("as_of")
    return {
        "group_key": cleaned,
        "as_of_label": copy.GRUP_AS_OF.format(tanggal=copy.tanggal_singkat(as_of)) if as_of else "",
        "holder_entity_id": raw["holder_entity_id"],
        "holder_name": raw["holder_name"],
        "holder_ticker": raw.get("holder_ticker"),
        "has_cycle": bool(raw.get("has_cycle")),
        "stakes": [_format_stake(s) for s in raw.get("stakes", [])],
        "ppr_ksei": [_format_ppr(p, "ksei") for p in raw.get("ppr_ksei", [])],
        "ppr_comention": [_format_ppr(p, "comention") for p in raw.get("ppr_comention", [])],
        "gaps": [_format_gap(g) for g in raw.get("gaps", [])],
        "drift_bridges": [_format_drift(d) for d in raw.get("drift_bridges", [])],
    }


def entity_view(store, entity_id: int) -> Optional[dict]:
    """Build Group Radar context for GET /entitas/{id}; None when no precomputed data exists."""
    raw = store.entity_radar(entity_id)
    incoming = [_format_stake(s) for s in raw.get("incoming_stakes", [])]
    outgoing = [_format_stake(s) for s in raw.get("outgoing_stakes", [])]
    ppr_ksei = [_format_ppr(p, "ksei") for p in raw.get("ppr_ksei", [])]
    ppr_comention = [_format_ppr(p, "comention") for p in raw.get("ppr_comention", [])]
    gaps = [_format_gap(g, focus_entity_id=entity_id) for g in raw.get("gaps", [])]
    drift_bridges = [_format_drift(d, focus_entity_id=entity_id) for d in raw.get("drift_bridges", [])]
    if not (incoming or outgoing or ppr_ksei or ppr_comention or gaps or drift_bridges):
        return None
    as_of = raw.get("as_of")
    return {
        "as_of_label": copy.GRUP_AS_OF.format(tanggal=copy.tanggal_singkat(as_of)) if as_of else "",
        "is_cycle_member": bool(raw.get("is_cycle_member")),
        "incoming_stakes": incoming,
        "outgoing_stakes": outgoing,
        "ppr_ksei": ppr_ksei,
        "ppr_comention": ppr_comention,
        "gaps": gaps,
        "drift_bridges": drift_bridges,
        "group_links": [
            {
                "href": f"/grup/{g['holder_entity_id']}",
                "label": copy.ENTITY_RADAR_OPEN_GROUP.format(name=g["holder_name"]),
            }
            for g in raw.get("group_links", [])
        ],
    }
