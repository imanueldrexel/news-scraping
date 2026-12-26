"""Nightly structural-vs-media gap detector and 14-day structural drift engine (SYS-325, ADR-042)."""
import gc
import re
import time
from collections import defaultdict
from datetime import date, timedelta
from typing import (
    AbstractSet,
    Dict,
    FrozenSet,
    Iterable,
    List,
    Mapping,
    NamedTuple,
    Optional,
    Sequence,
    Set,
    Tuple,
)

import psutil

from newscrawler.core.clean_graph import (
    CLEAN_ENTITY_TYPES,
    COLLISION_TICKERS,
    GraphNode,
    is_clean_node,
    is_credited_source,
    is_idx_graph_node,
    is_verified_listed_entity,
    load_credited_source_names,
    load_verified_ticker_aliases,
)
from newscrawler.core.comentions import (
    Article,
    is_excluded_article,
    is_initials_only,
    load_credited_source_ids,
)
from newscrawler.core.conglomerate_graph import KseiEdge, solve_leontief_ownership

REGULATOR_SUBTYPES: FrozenSet[str] = frozenset({
    "regulator",
    "exchange",
    "central_bank",
    "ministry",
    "government",
})

_REGULATOR_NAME_RE = re.compile(
    r"(?:"
    r"\b(?:kpk|ojk|bei|idx|lps|kppu|ppatk|bappebti|bpom|bpk|bpkp|ksei|kpei|djp|bkpm|lkpp|bappenas|bpn)\b"
    r"|\b(?:komisi pemberantasan korupsi|otoritas jasa keuangan|bursa efek indonesia|bank indonesia"
    r"|lembaga penjamin simpanan|skk migas|bph migas|atr\s*/\s*bpn|bea cukai)\b"
    r"|\b(?:kementerian|kemenkeu|ditjen|direktorat jenderal|badan pengawas|komisi pengawas"
    r"|kejaksaan|kejagung|polri|bareskrim|polda|mahkamah agung|mahkamah konstitusi|pengadilan)\b"
    r")",
    re.IGNORECASE,
)


class KseiOwnershipLink(NamedTuple):
    holder_id: int
    target_id: int
    direct_pct: float
    effective_pct: float
    holder_kind: str = "holder"


class MediaComentionPair(NamedTuple):
    entity_a: int
    entity_b: int
    n_articles: int
    n_outlets: int
    npmi: float


class StructuralGapRow(NamedTuple):
    entity_a: int
    entity_b: int
    gap_kind: str
    weight: float
    evidence_count: int


class MentionArticle(NamedTuple):
    sitemap_id: int
    posted_at: date
    source: str
    entity_ids: Sequence[int]
    event_type: Optional[str] = None


class DriftBridgeRow(NamedTuple):
    entity_a: int
    entity_b: int
    pair_class: str
    articles_14d: int
    outlets_14d: int
    sample_sitemap_ids: Tuple[int, ...]


class DriftSummary(NamedTuple):
    as_of: date
    ksei_as_of: Optional[date]
    used_effective_ownership_table: bool
    n_ksei_links: int
    n_comention_pairs: int
    n_blind_spots: int
    n_emergent_cliques: int
    n_drift_bridges: int
    n_idx_idx: int
    n_idx_regulator: int
    n_person_org: int
    n_location_bridges: int
    n_credited_source_bridges: int
    n_initials_only_bridges: int
    n_collision_ticker_bridges: int
    runtime_s: float
    peak_rss_mb: float
    dry_run: bool


def is_collision_ticker_noise(
    node: GraphNode,
    *,
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
) -> bool:
    """True if node is an unverified 9-collision-ticker entity or bare collision name."""
    ticker = (node.ticker or "").strip().upper()
    if ticker in COLLISION_TICKERS:
        return not is_verified_listed_entity(
            node.name,
            ticker,
            entity_type=node.entity_type,
            verified_aliases=verified_aliases,
        )
    bare_name = (node.name or "").strip().upper()
    if bare_name in COLLISION_TICKERS:
        return True
    return False


def is_clean_bridge_node(
    node: GraphNode,
    *,
    credited_names: Optional[AbstractSet[str]] = None,
    credited_ids: Optional[AbstractSet[int]] = None,
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
) -> bool:
    """SYS-320 clean-graph filter + 9-collision-ticker noise guard."""
    if not is_clean_node(node, credited_names=credited_names):
        return False
    if credited_ids is not None and node.entity_id in credited_ids:
        return False
    if is_collision_ticker_noise(node, verified_aliases=verified_aliases):
        return False
    return True


def is_regulator_node(
    node: GraphNode,
    *,
    credited_names: Optional[AbstractSet[str]] = None,
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
) -> bool:
    if node.entity_type != "ORGANIZATION":
        return False
    if is_idx_graph_node(node, credited_names=credited_names, verified_aliases=verified_aliases):
        return False
    if (node.subtype or "").strip().lower() in REGULATOR_SUBTYPES:
        return True
    return bool(_REGULATOR_NAME_RE.search(node.name or ""))


def classify_pair(
    node_a: GraphNode,
    node_b: GraphNode,
    *,
    credited_names: Optional[AbstractSet[str]] = None,
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
) -> str:
    idx_a = is_idx_graph_node(node_a, credited_names=credited_names, verified_aliases=verified_aliases)
    idx_b = is_idx_graph_node(node_b, credited_names=credited_names, verified_aliases=verified_aliases)
    if idx_a and idx_b:
        return "idx_idx"
    if idx_a and is_regulator_node(node_b, credited_names=credited_names, verified_aliases=verified_aliases):
        return "idx_regulator"
    if idx_b and is_regulator_node(node_a, credited_names=credited_names, verified_aliases=verified_aliases):
        return "idx_regulator"
    types = {node_a.entity_type, node_b.entity_type}
    if types == {"PERSON", "ORGANIZATION"}:
        return "person_org"
    if types == {"PERSON"}:
        return "person_person"
    return "org_org"


def _pack_pair(u: int, v: int) -> int:
    return (u << 32) | v


def compute_structural_gaps(
    ksei_links: Iterable[KseiOwnershipLink],
    comention_pairs: Iterable[MediaComentionPair],
    *,
    nodes: Optional[Mapping[int, GraphNode]] = None,
    min_direct_pct: float = 20.0,
    min_effective_pct: float = 5.0,
    min_articles: int = 3,
    min_outlets: int = 2,
    min_npmi: float = 0.2,
    credited_names: Optional[AbstractSet[str]] = None,
    credited_ids: Optional[AbstractSet[int]] = None,
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
) -> List[StructuralGapRow]:
    """Compute E_KSEI symmetric difference E_media: ksei_blind_spot and emergent_clique rows."""
    ksei_pair_weights: Dict[int, float] = {}
    all_ksei_pairs: Set[int] = set()
    targets_by_holder: Dict[int, Dict[int, float]] = defaultdict(dict)

    for link in ksei_links:
        if link.holder_kind == "custodian":
            continue
        h_id = int(link.holder_id)
        t_id = int(link.target_id)
        if h_id == t_id:
            continue
        direct = float(link.direct_pct or 0.0)
        eff = float(link.effective_pct or 0.0)
        if direct <= 0.0 and eff <= 0.0:
            continue

        u, v = (h_id, t_id) if h_id < t_id else (t_id, h_id)
        key = _pack_pair(u, v)
        all_ksei_pairs.add(key)

        if direct >= min_direct_pct or eff >= min_effective_pct:
            w_pct = max(direct, eff)
            w_frac = w_pct / 100.0
            if w_frac > ksei_pair_weights.get(key, 0.0):
                ksei_pair_weights[key] = w_frac
            prev = targets_by_holder[h_id].get(t_id, 0.0)
            if w_pct > prev:
                targets_by_holder[h_id][t_id] = w_pct

    # Add KSEI sibling pairs (distinct targets sharing a qualifying non-custodian holder)
    for holder_targets in targets_by_holder.values():
        if len(holder_targets) < 2:
            continue
        sorted_targets = sorted(holder_targets.items())
        for i, (t1, w1) in enumerate(sorted_targets):
            for t2, w2 in sorted_targets[i + 1 :]:
                key = _pack_pair(t1, t2)
                all_ksei_pairs.add(key)
                w_frac = min(w1, w2) / 100.0
                if w_frac > ksei_pair_weights.get(key, 0.0):
                    ksei_pair_weights[key] = w_frac

    c_names = load_credited_source_names() if (nodes is not None and credited_names is None) else credited_names
    c_ids = load_credited_source_ids() if (nodes is not None and credited_ids is None) else credited_ids
    v_aliases = load_verified_ticker_aliases() if (nodes is not None and verified_aliases is None) else verified_aliases
    clean_cache: Dict[int, bool] = {}

    def _node_clean(eid: int) -> bool:
        if nodes is None:
            return True
        if eid in clean_cache:
            return clean_cache[eid]
        node = nodes.get(eid)
        ok = bool(
            node is not None
            and is_clean_bridge_node(
                node,
                credited_names=c_names,
                credited_ids=c_ids,
                verified_aliases=v_aliases,
            )
        )
        clean_cache[eid] = ok
        return ok

    media_present_ksei: Set[int] = set()
    emergent_best: Dict[int, Tuple[float, int]] = {}

    for cp in comention_pairs:
        u = int(cp.entity_a)
        v = int(cp.entity_b)
        if u == v:
            continue
        if u > v:
            u, v = v, u
        key = _pack_pair(u, v)
        n_art = int(cp.n_articles)
        if n_art > 0 and key in ksei_pair_weights:
            media_present_ksei.add(key)
        if (
            n_art >= min_articles
            and int(cp.n_outlets) >= min_outlets
            and float(cp.npmi) >= min_npmi
            and key not in all_ksei_pairs
            and _node_clean(u)
            and _node_clean(v)
        ):
            npmi_val = float(cp.npmi)
            prev = emergent_best.get(key)
            if prev is None or (npmi_val, n_art) > prev:
                emergent_best[key] = (npmi_val, n_art)

    rows: List[StructuralGapRow] = []
    for key, weight in ksei_pair_weights.items():
        if key not in media_present_ksei:
            rows.append(
                StructuralGapRow(
                    entity_a=key >> 32,
                    entity_b=key & 0xFFFFFFFF,
                    gap_kind="ksei_blind_spot",
                    weight=weight,
                    evidence_count=0,
                )
            )

    for key, (weight, n_art) in emergent_best.items():
        rows.append(
            StructuralGapRow(
                entity_a=key >> 32,
                entity_b=key & 0xFFFFFFFF,
                gap_kind="emergent_clique",
                weight=weight,
                evidence_count=n_art,
            )
        )

    rows.sort(key=lambda r: (r.gap_kind, r.entity_a, r.entity_b))
    return rows


def compute_drift_bridges(
    articles: Iterable[MentionArticle],
    nodes: Mapping[int, GraphNode],
    as_of: date,
    *,
    recent_days: int = 14,
    prior_days: int = 76,
    min_articles: int = 3,
    min_outlets: int = 2,
    max_samples: int = 5,
    credited_names: Optional[AbstractSet[str]] = None,
    credited_ids: Optional[AbstractSet[int]] = None,
    verified_aliases: Optional[Mapping[str, AbstractSet[str]]] = None,
) -> List[DriftBridgeRow]:
    """Emit clean bridges with >= min_articles and >= min_outlets in recent 14d and 0 in prior 76d."""
    recent_start = as_of - timedelta(days=recent_days - 1)
    prior_start = recent_start - timedelta(days=prior_days)

    c_names = load_credited_source_names() if credited_names is None else credited_names
    c_ids = load_credited_source_ids() if credited_ids is None else credited_ids
    v_aliases = load_verified_ticker_aliases() if verified_aliases is None else verified_aliases

    clean_ids: Set[int] = {
        eid
        for eid, node in nodes.items()
        if is_clean_bridge_node(
            node,
            credited_names=c_names,
            credited_ids=c_ids,
            verified_aliases=v_aliases,
        )
    }
    entity_types: Dict[int, str] = {eid: node.entity_type for eid, node in nodes.items()}

    recent_articles: List[MentionArticle] = []
    prior_articles: List[MentionArticle] = []
    for art in articles:
        if art.posted_at > as_of or art.posted_at < prior_start:
            continue
        if is_excluded_article(
            Article(art.sitemap_id, art.source, art.entity_ids, art.event_type),
            entity_types,
        ):
            continue
        if art.posted_at >= recent_start:
            recent_articles.append(art)
        else:
            prior_articles.append(art)

    if not recent_articles:
        return []

    outlets_idx: Dict[str, int] = {}
    pair_counts: Dict[int, int] = {}
    pair_outlet_mask: Dict[int, int] = {}
    pair_samples: Dict[int, List[int]] = {}
    seen_recent_sids: Set[int] = set()

    for art in recent_articles:
        sid = int(art.sitemap_id)
        if sid in seen_recent_sids:
            continue
        seen_recent_sids.add(sid)
        ids = sorted({int(e) for e in art.entity_ids if int(e) in clean_ids})
        if len(ids) < 2:
            continue
        outlet_key = art.source or ""
        obit = 1 << outlets_idx.setdefault(outlet_key, len(outlets_idx))
        for i, x in enumerate(ids):
            x_hi = x << 32
            for y in ids[i + 1 :]:
                key = x_hi | y
                cnt = pair_counts.get(key, 0) + 1
                pair_counts[key] = cnt
                pair_outlet_mask[key] = pair_outlet_mask.get(key, 0) | obit
                if cnt <= max_samples:
                    slist = pair_samples.get(key)
                    if slist is None:
                        pair_samples[key] = [sid]
                    else:
                        slist.append(sid)

    candidates: Dict[Tuple[int, int], Tuple[int, int, Tuple[int, ...]]] = {}
    candidate_adj: Dict[int, Set[int]] = defaultdict(set)
    candidate_entities: Set[int] = set()

    for key, n_art in pair_counts.items():
        if n_art < min_articles:
            continue
        n_out = bin(pair_outlet_mask[key]).count("1")
        if n_out < min_outlets:
            continue
        a = key >> 32
        b = key & 0xFFFFFFFF
        samples = tuple(sorted(pair_samples[key])[:max_samples])
        candidates[(a, b)] = (n_art, n_out, samples)
        candidate_adj[a].add(b)
        candidate_entities.add(a)
        candidate_entities.add(b)
    del pair_counts, pair_outlet_mask, pair_samples

    if not candidates:
        return []

    # Drop any candidate pair that co-occurred at least once in prior 76d
    for art in prior_articles:
        if not candidates:
            break
        present = sorted({int(e) for e in art.entity_ids if int(e) in candidate_entities})
        if len(present) < 2:
            continue
        present_set = set(present)
        for a in present:
            targets = candidate_adj.get(a)
            if not targets:
                continue
            hits = targets & present_set
            if hits:
                for b in hits:
                    candidates.pop((a, b), None)
                targets -= hits

    rows: List[DriftBridgeRow] = []
    for (a, b), (n_art, n_out, samples) in candidates.items():
        pclass = classify_pair(
            nodes[a],
            nodes[b],
            credited_names=c_names,
            verified_aliases=v_aliases,
        )
        rows.append(
            DriftBridgeRow(
                entity_a=a,
                entity_b=b,
                pair_class=pclass,
                articles_14d=n_art,
                outlets_14d=n_out,
                sample_sitemap_ids=samples,
            )
        )

    rows.sort(key=lambda r: (-r.articles_14d, -r.outlets_14d, r.entity_a, r.entity_b))
    return rows


def persist_structural_gaps(conn, as_of: date, rows: Sequence[StructuralGapRow]) -> int:
    from psycopg2.extras import execute_values

    with conn.cursor() as cur:
        cur.execute("DELETE FROM entity_structural_gaps WHERE as_of = %s", (as_of,))
        if rows:
            execute_values(
                cur,
                "INSERT INTO entity_structural_gaps "
                "(as_of, entity_a, entity_b, gap_kind, weight, evidence_count) VALUES %s",
                [
                    (as_of, r.entity_a, r.entity_b, r.gap_kind, r.weight, r.evidence_count)
                    for r in rows
                ],
                page_size=2000,
            )
    return len(rows)


def persist_drift_bridges(conn, as_of: date, rows: Sequence[DriftBridgeRow]) -> int:
    from psycopg2.extras import execute_values

    with conn.cursor() as cur:
        cur.execute("DELETE FROM entity_drift_bridges WHERE as_of = %s", (as_of,))
        if rows:
            execute_values(
                cur,
                "INSERT INTO entity_drift_bridges "
                "(as_of, entity_a, entity_b, pair_class, articles_14d, outlets_14d, sample_sitemap_ids) "
                "VALUES %s",
                [
                    (
                        as_of,
                        r.entity_a,
                        r.entity_b,
                        r.pair_class,
                        r.articles_14d,
                        r.outlets_14d,
                        list(r.sample_sitemap_ids),
                    )
                    for r in rows
                ],
                page_size=2000,
            )
    return len(rows)


def _assert_read_only(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("SHOW transaction_read_only")
        val = cur.fetchone()
    if not val or str(val[0]).lower() != "on":
        raise RuntimeError(
            f"dry_run requires transaction_read_only = on (got {val[0] if val else None!r})"
        )


def _rss_mb() -> float:
    return psutil.Process().memory_info().rss / (1024.0 * 1024.0)


def _audit_bridge_hygiene(
    bridges: Sequence[DriftBridgeRow],
    nodes: Mapping[int, GraphNode],
    *,
    credited_names: AbstractSet[str],
    credited_ids: AbstractSet[int],
    verified_aliases: Mapping[str, AbstractSet[str]],
) -> Tuple[int, int, int, int]:
    n_loc = 0
    n_cred = 0
    n_init = 0
    n_coll = 0
    for b in bridges:
        na = nodes.get(b.entity_a)
        nb = nodes.get(b.entity_b)
        pair_nodes = [n for n in (na, nb) if n is not None]
        if any(n.entity_type == "LOCATION" for n in pair_nodes):
            n_loc += 1
        if any(
            is_credited_source(n.name, credited_names=credited_names) or n.entity_id in credited_ids
            for n in pair_nodes
        ):
            n_cred += 1
        if any(n.entity_type == "PERSON" and is_initials_only(n.name) for n in pair_nodes):
            n_init += 1
        if any(is_collision_ticker_noise(n, verified_aliases=verified_aliases) for n in pair_nodes):
            n_coll += 1
    return n_loc, n_cred, n_init, n_coll


def run_structural_drift(
    conn,
    *,
    as_of: Optional[date] = None,
    dry_run: bool = False,
    min_direct_pct: float = 20.0,
    min_effective_pct: float = 5.0,
    min_articles: int = 3,
    min_outlets: int = 2,
    min_npmi: float = 0.2,
    recent_days: int = 14,
    prior_days: int = 76,
) -> DriftSummary:
    t0 = time.perf_counter()
    peak_rss = _rss_mb()

    if dry_run:
        _assert_read_only(conn)

    with conn.cursor() as cur:
        if as_of is None:
            cur.execute("SELECT MAX(posted_at) FROM entity_mentions")
            row = cur.fetchone()
            as_of = row[0] if (row and row[0] is not None) else date.today()

        cur.execute(
            "SELECT MAX(as_of) FROM entity_relations WHERE source = 'ksei' AND as_of <= %s",
            (as_of,),
        )
        row = cur.fetchone()
        ksei_as_of = row[0] if (row and row[0] is not None) else None
        if ksei_as_of is None:
            cur.execute("SELECT MAX(as_of) FROM entity_relations WHERE source = 'ksei'")
            row = cur.fetchone()
            ksei_as_of = row[0] if (row and row[0] is not None) else None

        # Check whether entity_effective_ownership table exists (may be absent on prod during --dry-run)
        cur.execute("SELECT to_regclass('public.entity_effective_ownership')")
        reg_row = cur.fetchone()
        has_eff_table = bool(reg_row and reg_row[0] is not None)

        ksei_links: List[KseiOwnershipLink] = []
        used_eff_table = False
        if has_eff_table and ksei_as_of is not None:
            cur.execute(
                "SELECT holder_entity_id, target_entity_id, direct_pct::float8, effective_pct::float8 "
                "FROM entity_effective_ownership WHERE as_of = %s",
                (ksei_as_of,),
            )
            eff_rows = cur.fetchall()
            if eff_rows:
                used_eff_table = True
                ksei_links = [
                    KseiOwnershipLink(int(h), int(t), float(d), float(e), "holder")
                    for h, t, d, e in eff_rows
                ]

        if not used_eff_table and ksei_as_of is not None:
            cur.execute(
                "SELECT subject_id, object_id, stake_pct::float8, COALESCE(holder_kind, 'holder') "
                "FROM entity_relations "
                "WHERE source = 'ksei' AND as_of = %s "
                "  AND COALESCE(holder_kind, 'holder') <> 'custodian' "
                "  AND stake_pct IS NOT NULL AND stake_pct > 0 "
                "  AND subject_id <> object_id",
                (ksei_as_of,),
            )
            ksei_edges = [KseiEdge(int(s), int(o), float(p), str(k)) for s, o, p, k in cur.fetchall()]
            if ksei_edges:
                leontief = solve_leontief_ownership(ksei_edges)
                ksei_links = [
                    KseiOwnershipLink(
                        holder_id=r.holder_entity_id,
                        target_id=r.target_entity_id,
                        direct_pct=r.direct_pct,
                        effective_pct=r.effective_pct,
                        holder_kind="holder",
                    )
                    for r in leontief.rows
                ]

        ksei_node_ids: Set[int] = set()
        for lk in ksei_links:
            ksei_node_ids.add(lk.holder_id)
            ksei_node_ids.add(lk.target_id)

        ksei_node_ids_sorted = sorted(ksei_node_ids)
        cur.execute(
            "SELECT c.entity_a, c.entity_b, c.n_articles, c.n_outlets, c.npmi::float8 "
            "FROM entity_comentions c "
            "JOIN entities a ON a.entity_id = c.entity_a "
            "JOIN entities b ON b.entity_id = c.entity_b "
            "WHERE (c.n_articles >= %s AND c.n_outlets >= %s AND c.npmi >= %s "
            "       AND a.entity_type = ANY(%s) AND b.entity_type = ANY(%s)) "
            "   OR (c.n_articles > 0 AND c.entity_a = ANY(%s) AND c.entity_b = ANY(%s))",
            (
                min_articles,
                min_outlets,
                min_npmi,
                list(CLEAN_ENTITY_TYPES),
                list(CLEAN_ENTITY_TYPES),
                ksei_node_ids_sorted,
                ksei_node_ids_sorted,
            ),
        )
        raw_comentions = cur.fetchall()
        n_comention_pairs = len(raw_comentions)
        comention_pairs: List[MediaComentionPair] = []
        gap_entity_ids: Set[int] = set()
        for a, b, na, no, np_ in raw_comentions:
            ia, ib, ina, ino, fnp = int(a), int(b), int(na), int(no), float(np_)
            comention_pairs.append(MediaComentionPair(ia, ib, ina, ino, fnp))
            if ina >= min_articles and ino >= min_outlets and fnp >= min_npmi:
                gap_entity_ids.add(ia)
                gap_entity_ids.add(ib)
        del raw_comentions, ksei_node_ids, ksei_node_ids_sorted

        nodes_map: Dict[int, GraphNode] = {}
        if gap_entity_ids:
            cur.execute(
                "SELECT entity_id, name, entity_type, ticker, subtype "
                "FROM entities WHERE entity_id = ANY(%s)",
                (sorted(gap_entity_ids),),
            )
            for eid, name, etype, ticker, subtype in cur.fetchall():
                nodes_map[int(eid)] = GraphNode(int(eid), name or "", etype or "", ticker, subtype)

        credited_names = load_credited_source_names()
        credited_ids = load_credited_source_ids()
        verified_aliases = load_verified_ticker_aliases()

        n_ksei_links = len(ksei_links)
        gap_rows = compute_structural_gaps(
            ksei_links,
            comention_pairs,
            nodes=nodes_map,
            min_direct_pct=min_direct_pct,
            min_effective_pct=min_effective_pct,
            min_articles=min_articles,
            min_outlets=min_outlets,
            min_npmi=min_npmi,
            credited_names=credited_names,
            credited_ids=credited_ids,
            verified_aliases=verified_aliases,
        )
        n_blind = sum(1 for r in gap_rows if r.gap_kind == "ksei_blind_spot")
        n_emergent = sum(1 for r in gap_rows if r.gap_kind == "emergent_clique")
        del comention_pairs, ksei_links, gap_entity_ids
        peak_rss = max(peak_rss, _rss_mb())

        if not dry_run:
            persist_structural_gaps(conn, as_of, gap_rows)
        del gap_rows
        nodes_map.clear()
        gc.collect()

        window_start = as_of - timedelta(days=(recent_days + prior_days) - 1)
        cur.execute(
            "SELECT m.sitemap_id, MIN(m.posted_at) AS posted_at, MIN(m.source) AS source, "
            "       array_agg(DISTINCT m.entity_id) AS ids, MIN(m.event_type) AS event_type "
            "FROM entity_mentions m "
            "JOIN entities e ON e.entity_id = m.entity_id "
            "WHERE m.posted_at >= %s AND m.posted_at <= %s "
            "  AND e.entity_type = ANY(%s) "
            "GROUP BY m.sitemap_id",
            (window_start, as_of, list(CLEAN_ENTITY_TYPES)),
        )
        articles: List[MentionArticle] = []
        missing_ids: Set[int] = set()
        recent_start = as_of - timedelta(days=recent_days - 1)
        for sid, pdate, src, ids, etype in cur.fetchall():
            id_tuple = tuple(int(x) for x in (ids or ()))
            articles.append(MentionArticle(int(sid), pdate, src or "", id_tuple, etype))
            if pdate >= recent_start:
                for ieid in id_tuple:
                    if ieid not in nodes_map:
                        missing_ids.add(ieid)

        if missing_ids:
            cur.execute(
                "SELECT entity_id, name, entity_type, ticker, subtype "
                "FROM entities WHERE entity_id = ANY(%s)",
                (sorted(missing_ids),),
            )
            for eid, name, etype, ticker, subtype in cur.fetchall():
                nodes_map[int(eid)] = GraphNode(int(eid), name or "", etype or "", ticker, subtype)
        del missing_ids

    peak_rss = max(peak_rss, _rss_mb())
    bridge_rows = compute_drift_bridges(
        articles,
        nodes_map,
        as_of=as_of,
        recent_days=recent_days,
        prior_days=prior_days,
        min_articles=min_articles,
        min_outlets=min_outlets,
        credited_names=credited_names,
        credited_ids=credited_ids,
        verified_aliases=verified_aliases,
    )
    del articles
    peak_rss = max(peak_rss, _rss_mb())

    n_loc, n_cred, n_init, n_coll = _audit_bridge_hygiene(
        bridge_rows,
        nodes_map,
        credited_names=credited_names,
        credited_ids=credited_ids,
        verified_aliases=verified_aliases,
    )

    if not dry_run:
        persist_drift_bridges(conn, as_of, bridge_rows)
        conn.commit()

    runtime_s = time.perf_counter() - t0
    peak_rss = max(peak_rss, _rss_mb())

    n_idx_idx = sum(1 for r in bridge_rows if r.pair_class == "idx_idx")
    n_idx_reg = sum(1 for r in bridge_rows if r.pair_class == "idx_regulator")
    n_person_org = sum(1 for r in bridge_rows if r.pair_class == "person_org")

    return DriftSummary(
        as_of=as_of,
        ksei_as_of=ksei_as_of,
        used_effective_ownership_table=used_eff_table,
        n_ksei_links=n_ksei_links,
        n_comention_pairs=n_comention_pairs,
        n_blind_spots=n_blind,
        n_emergent_cliques=n_emergent,
        n_drift_bridges=len(bridge_rows),
        n_idx_idx=n_idx_idx,
        n_idx_regulator=n_idx_reg,
        n_person_org=n_person_org,
        n_location_bridges=n_loc,
        n_credited_source_bridges=n_cred,
        n_initials_only_bridges=n_init,
        n_collision_ticker_bridges=n_coll,
        runtime_s=runtime_s,
        peak_rss_mb=peak_rss,
        dry_run=dry_run,
    )
