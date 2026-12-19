"""Nightly Leontief effective indirect ownership (W_eff), 4-cycle detector, and separated PPR (SYS-324, ADR-042)."""
import json
import math
import time
from collections import defaultdict
from datetime import date
from typing import Dict, FrozenSet, Iterable, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

import networkx as nx
import numpy as np
import psutil
from scipy import sparse
from scipy.sparse import csgraph
from scipy.sparse.linalg import eigs

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES, GraphNode, is_clean_node, load_credited_source_names


class KseiEdge(NamedTuple):
    holder_id: int
    target_id: int
    stake_pct: float
    holder_kind: str = "holder"


class ComentionEdge(NamedTuple):
    entity_a: int
    entity_b: int
    weight: float


class EffectiveOwnershipRow(NamedTuple):
    holder_entity_id: int
    target_entity_id: int
    direct_pct: float
    effective_pct: float
    hop_count: int
    top_paths: List[Dict]
    is_cycle_member: bool


class LeontiefResult(NamedTuple):
    rows: List[EffectiveOwnershipRow]
    spectral_radius: float
    residual: float
    iterations: int
    cycle_nodes: FrozenSet[int]
    cycles: List[Tuple[int, ...]]


class BlastPprRow(NamedTuple):
    seed_entity_id: int
    neighbor_entity_id: int
    ppr_ksei: float
    ppr_comention_damped: float
    rank_ksei: Optional[int]
    rank_comention: Optional[int]


class SolverSummary(NamedTuple):
    as_of: date
    n_ksei_nodes: int
    n_ksei_edges: int
    n_comention_edges: int
    n_seeds: int
    spectral_radius: float
    residual: float
    iterations: int
    n_cycles: int
    n_cycle_nodes: int
    n_effective_rows: int
    n_ppr_rows: int
    runtime_s: float
    peak_rss_mb: float
    dry_run: bool


def _matrix_inf_norm(mat: sparse.csr_matrix) -> float:
    if mat.nnz == 0:
        return 0.0
    row_sums = np.abs(mat).sum(axis=1)
    return float(np.max(row_sums))


def _compute_spectral_radius(w: sparse.csr_matrix) -> Tuple[float, np.ndarray, Dict[int, List[int]]]:
    n_comp, labels = csgraph.connected_components(w, directed=True, connection="strong")
    comp_members: Dict[int, List[int]] = defaultdict(list)
    for idx, label in enumerate(labels):
        comp_members[int(label)].append(idx)

    rho = 0.0
    for members in comp_members.values():
        m = len(members)
        if m < 2:
            continue
        sub = w[members, :][:, members]
        if m <= 256:
            eigvals = np.linalg.eigvals(sub.toarray())
            comp_rho = float(np.max(np.abs(eigvals)))
        else:
            eigvals = eigs(sub, k=1, which="LM", return_eigenvectors=False)
            comp_rho = float(np.max(np.abs(eigvals)))
        if comp_rho > rho:
            rho = comp_rho
    return rho, labels, comp_members


def _find_short_cycles(
    w: sparse.csr_matrix,
    idx_to_id: Sequence[int],
    comp_members: Mapping[int, List[int]],
    max_cycle_len: int,
) -> Tuple[FrozenSet[int], List[Tuple[int, ...]]]:
    nontrivial_indices: Set[int] = set()
    for members in comp_members.values():
        if len(members) >= 2:
            nontrivial_indices.update(members)

    if not nontrivial_indices:
        return frozenset(), []

    g = nx.DiGraph()
    w_coo = w.tocoo()
    for r, c in zip(w_coo.row, w_coo.col):
        if r in nontrivial_indices and c in nontrivial_indices:
            g.add_edge(idx_to_id[int(r)], idx_to_id[int(c)])

    cycles: List[Tuple[int, ...]] = []
    cycle_nodes: Set[int] = set()
    for cyc in nx.simple_cycles(g, length_bound=max_cycle_len):
        if 2 <= len(cyc) <= max_cycle_len:
            cycles.append(tuple(cyc))
            cycle_nodes.update(cyc)
    return frozenset(cycle_nodes), cycles


def _collect_top_paths(
    adj_by_holder: Mapping[int, List[Tuple[int, float]]],
    max_depth: int = 4,
    max_paths: int = 5,
) -> Dict[Tuple[int, int], List[Dict]]:
    paths_by_pair: Dict[Tuple[int, int], List[Tuple[float, List[int]]]] = defaultdict(list)

    for start in adj_by_holder:
        stack: List[Tuple[int, float, List[int]]] = [(start, 1.0, [start])]
        while stack:
            node, weight, path = stack.pop()
            if len(path) - 1 >= max_depth:
                continue
            for nxt, w in adj_by_holder.get(node, ()):
                if nxt in path:
                    continue
                new_weight = weight * w
                new_path = path + [nxt]
                paths_by_pair[(start, nxt)].append((new_weight, new_path))
                if len(new_path) - 1 < max_depth:
                    stack.append((nxt, new_weight, new_path))

    result: Dict[Tuple[int, int], List[Dict]] = {}
    for pair, plist in paths_by_pair.items():
        plist.sort(key=lambda item: (-item[0], len(item[1]), item[1]))
        result[pair] = [
            {"path": p, "pct": round(w * 100.0, 6)}
            for w, p in plist[:max_paths]
        ]
    return result


def solve_leontief_ownership(
    edges: Iterable[KseiEdge],
    *,
    tol: float = 1e-12,
    max_iter: int = 500,
    min_effective_pct: float = 1e-4,
    max_cycle_len: int = 4,
    max_paths: int = 5,
) -> LeontiefResult:
    pair_weights: Dict[Tuple[int, int], float] = defaultdict(float)
    nodes_set: Set[int] = set()
    for e in edges:
        if e.holder_kind == "custodian":
            continue
        if e.stake_pct is None or e.stake_pct <= 0.0:
            continue
        if e.holder_id == e.target_id:
            continue
        w_val = float(e.stake_pct) / 100.0
        pair_weights[(int(e.holder_id), int(e.target_id))] += w_val
        nodes_set.add(int(e.holder_id))
        nodes_set.add(int(e.target_id))

    if not pair_weights:
        return LeontiefResult([], 0.0, 0.0, 0, frozenset(), [])

    idx_to_id = sorted(nodes_set)
    id_to_idx = {eid: idx for idx, eid in enumerate(idx_to_id)}
    n = len(idx_to_id)

    rows_idx = []
    cols_idx = []
    data = []
    adj_by_holder: Dict[int, List[Tuple[int, float]]] = defaultdict(list)
    for (h_id, t_id), w_val in pair_weights.items():
        rows_idx.append(id_to_idx[h_id])
        cols_idx.append(id_to_idx[t_id])
        data.append(w_val)
        adj_by_holder[h_id].append((t_id, w_val))

    w = sparse.csr_matrix((data, (rows_idx, cols_idx)), shape=(n, n), dtype=np.float64)
    rho, labels, comp_members = _compute_spectral_radius(w)
    if rho >= 1.0:
        raise ValueError(f"KSEI ownership matrix spectral radius {rho:.6f} >= 1.0; Leontief series diverges")

    w_eff = w.copy().tocsr()
    term = w.copy().tocsr()
    hop_counts: Dict[Tuple[int, int], int] = {}
    w_coo = w.tocoo()
    for r, c in zip(w_coo.row, w_coo.col):
        hop_counts[(int(r), int(c))] = 1

    iterations = 1
    residual = _matrix_inf_norm(w_eff - w - (w_eff @ w))
    while residual >= tol and iterations < max_iter:
        term = (term @ w).tocsr()
        iterations += 1
        if term.nnz == 0:
            residual = _matrix_inf_norm(w_eff - w - (w_eff @ w))
            break
        t_coo = term.tocoo()
        for r, c in zip(t_coo.row, t_coo.col):
            key = (int(r), int(c))
            if key not in hop_counts:
                hop_counts[key] = iterations
        w_eff = (w_eff + term).tocsr()
        residual = _matrix_inf_norm(w_eff - w - (w_eff @ w))

    cycle_nodes, cycles = _find_short_cycles(w, idx_to_id, comp_members, max_cycle_len)
    top_paths_map = _collect_top_paths(adj_by_holder, max_depth=4, max_paths=max_paths)

    eff_coo = w_eff.tocoo()
    out_rows: List[EffectiveOwnershipRow] = []
    for r, c, val in zip(eff_coo.row, eff_coo.col, eff_coo.data):
        ri = int(r)
        ci = int(c)
        if ri == ci:
            continue
        eff_pct = float(val) * 100.0
        if eff_pct < min_effective_pct:
            continue
        h_id = idx_to_id[ri]
        t_id = idx_to_id[ci]
        direct_pct = pair_weights.get((h_id, t_id), 0.0) * 100.0
        hop = hop_counts.get((ri, ci), 1)
        is_cycle = bool(h_id in cycle_nodes and t_id in cycle_nodes and labels[ri] == labels[ci])
        paths = top_paths_map.get((h_id, t_id), [])
        out_rows.append(
            EffectiveOwnershipRow(
                holder_entity_id=h_id,
                target_entity_id=t_id,
                direct_pct=direct_pct,
                effective_pct=eff_pct,
                hop_count=hop,
                top_paths=paths,
                is_cycle_member=is_cycle,
            )
        )

    out_rows.sort(key=lambda row: (row.holder_entity_id, row.target_entity_id))
    return LeontiefResult(
        rows=out_rows,
        spectral_radius=rho,
        residual=residual,
        iterations=iterations,
        cycle_nodes=cycle_nodes,
        cycles=cycles,
    )


def _build_undirected_csr(
    weighted_pairs: Mapping[Tuple[int, int], float],
) -> Tuple[Optional[sparse.csr_matrix], Dict[int, int], List[int]]:
    if not weighted_pairs:
        return None, {}, []
    node_set: Set[int] = set()
    for u, v in weighted_pairs:
        node_set.add(u)
        node_set.add(v)
    idx_to_id = sorted(node_set)
    id_to_idx = {eid: idx for idx, eid in enumerate(idx_to_id)}
    n = len(idx_to_id)

    rows = []
    cols = []
    data = []
    for (u, v), w_val in weighted_pairs.items():
        ui = id_to_idx[u]
        vi = id_to_idx[v]
        rows.append(ui)
        cols.append(vi)
        data.append(w_val)
        rows.append(vi)
        cols.append(ui)
        data.append(w_val)

    adj = sparse.csr_matrix((data, (rows, cols)), shape=(n, n), dtype=np.float32)
    return adj, id_to_idx, idx_to_id


def _batched_ppr(
    adj: Optional[sparse.csr_matrix],
    id_to_idx: Mapping[int, int],
    idx_to_id: Sequence[int],
    seed_ids: Sequence[int],
    *,
    alpha: float,
    top_k: int,
    tol: float,
    max_iter: int,
    batch_size: int,
) -> Dict[int, List[Tuple[int, float]]]:
    if adj is None or not seed_ids:
        return {}

    valid_seeds = [sid for sid in seed_ids if sid in id_to_idx]
    if not valid_seeds:
        return {}

    n = adj.shape[0]
    row_sums = np.asarray(adj.sum(axis=1), dtype=np.float32).ravel()
    inv_row_sums = np.zeros_like(row_sums, dtype=np.float32)
    nz = row_sums > 0.0
    inv_row_sums[nz] = 1.0 / row_sums[nz]
    p_trans = (sparse.diags(inv_row_sums, dtype=np.float32) @ adj).T.tocsr()
    alpha_f = np.float32(alpha)

    results: Dict[int, List[Tuple[int, float]]] = {}
    for start in range(0, len(valid_seeds), batch_size):
        batch = valid_seeds[start : start + batch_size]
        b = len(batch)
        seed_rows = np.array([id_to_idx[sid] for sid in batch], dtype=np.int64)
        col_idx = np.arange(b)

        x = np.zeros((n, b), dtype=np.float32)
        x[seed_rows, col_idx] = 1.0

        for _ in range(max_iter):
            x_next = p_trans @ x
            x_next *= alpha_f
            missing = 1.0 - x_next.sum(axis=0)
            x_next[seed_rows, col_idx] += missing
            diff = float(np.max(np.abs(x_next - x).sum(axis=0)))
            x = x_next
            if diff < tol:
                break

        for col, sid in enumerate(batch):
            scores = x[:, col]
            scores[seed_rows[col]] = 0.0
            pos_idx = np.flatnonzero(scores > 0.0)
            if pos_idx.size == 0:
                continue
            if pos_idx.size > top_k:
                part = np.argpartition(scores[pos_idx], -top_k)[-top_k:]
                top_idx = pos_idx[part]
            else:
                top_idx = pos_idx
            ranked = sorted(
                ((idx_to_id[int(i)], float(scores[int(i)])) for i in top_idx),
                key=lambda item: (-item[1], item[0]),
            )
            results[sid] = ranked[:top_k]

    return results


def compute_separated_ppr(
    seed_ids: Iterable[int],
    ksei_edges: Iterable[KseiEdge],
    comention_edges: Iterable[ComentionEdge],
    *,
    nodes: Optional[Mapping[int, GraphNode]] = None,
    alpha: float = 0.85,
    top_k: int = 20,
    tol: float = 1e-5,
    max_iter: int = 50,
    batch_size: int = 256,
) -> List[BlastPprRow]:
    unique_seeds = sorted({int(s) for s in seed_ids})
    if not unique_seeds:
        return []

    ksei_pairs: Dict[Tuple[int, int], float] = defaultdict(float)
    for e in ksei_edges:
        if e.holder_kind == "custodian":
            continue
        if e.stake_pct is None or e.stake_pct <= 0.0:
            continue
        if e.holder_id == e.target_id:
            continue
        u, v = (int(e.holder_id), int(e.target_id))
        if u > v:
            u, v = v, u
        ksei_pairs[(u, v)] += float(e.stake_pct) / 100.0

    ksei_adj, ksei_id_to_idx, ksei_idx_to_id = _build_undirected_csr(ksei_pairs)
    ksei_top = _batched_ppr(
        ksei_adj,
        ksei_id_to_idx,
        ksei_idx_to_id,
        unique_seeds,
        alpha=alpha,
        top_k=top_k,
        tol=tol,
        max_iter=max_iter,
        batch_size=batch_size,
    )

    credited_names = load_credited_source_names() if nodes is not None else None
    clean_cache: Dict[int, bool] = {}

    def _node_allowed(eid: int) -> bool:
        if nodes is None:
            return True
        if eid in clean_cache:
            return clean_cache[eid]
        node = nodes.get(eid)
        allowed = bool(node is not None and is_clean_node(node, credited_names=credited_names))
        clean_cache[eid] = allowed
        return allowed

    raw_comention: Dict[Tuple[int, int], float] = defaultdict(float)
    degree: Dict[int, int] = defaultdict(int)
    for ce in comention_edges:
        if ce.weight is None or ce.weight <= 0.0:
            continue
        u, v = int(ce.entity_a), int(ce.entity_b)
        if u == v:
            continue
        if not (_node_allowed(u) and _node_allowed(v)):
            continue
        if u > v:
            u, v = v, u
        if (u, v) not in raw_comention:
            degree[u] += 1
            degree[v] += 1
        raw_comention[(u, v)] += float(ce.weight)

    damped_comention: Dict[Tuple[int, int], float] = {}
    for (u, v), w_val in raw_comention.items():
        d_u = degree[u]
        d_v = degree[v]
        damped_comention[(u, v)] = w_val / math.sqrt(d_u * d_v)

    com_adj, com_id_to_idx, com_idx_to_id = _build_undirected_csr(damped_comention)
    com_top = _batched_ppr(
        com_adj,
        com_id_to_idx,
        com_idx_to_id,
        unique_seeds,
        alpha=alpha,
        top_k=top_k,
        tol=tol,
        max_iter=max_iter,
        batch_size=batch_size,
    )

    rows: List[BlastPprRow] = []
    for sid in unique_seeds:
        k_map = {nid: (score, rank) for rank, (nid, score) in enumerate(ksei_top.get(sid, ()), start=1)}
        c_map = {nid: (score, rank) for rank, (nid, score) in enumerate(com_top.get(sid, ()), start=1)}
        for nid in sorted(set(k_map) | set(c_map)):
            k_score, k_rank = k_map.get(nid, (0.0, None))
            c_score, c_rank = c_map.get(nid, (0.0, None))
            rows.append(
                BlastPprRow(
                    seed_entity_id=sid,
                    neighbor_entity_id=nid,
                    ppr_ksei=k_score,
                    ppr_comention_damped=c_score,
                    rank_ksei=k_rank,
                    rank_comention=c_rank,
                )
            )
    return rows


def persist_effective_ownership(conn, as_of: date, rows: Sequence[EffectiveOwnershipRow]) -> int:
    from psycopg2.extras import execute_values

    with conn.cursor() as cur:
        cur.execute("DELETE FROM entity_effective_ownership WHERE as_of = %s", (as_of,))
        if rows:
            execute_values(
                cur,
                "INSERT INTO entity_effective_ownership "
                "(as_of, holder_entity_id, target_entity_id, direct_pct, effective_pct, "
                "hop_count, top_paths, is_cycle_member) VALUES %s",
                [
                    (
                        as_of,
                        r.holder_entity_id,
                        r.target_entity_id,
                        r.direct_pct,
                        r.effective_pct,
                        r.hop_count,
                        json.dumps(r.top_paths),
                        r.is_cycle_member,
                    )
                    for r in rows
                ],
                page_size=2000,
            )
    return len(rows)


def persist_blast_ppr(conn, as_of: date, rows: Sequence[BlastPprRow]) -> int:
    from psycopg2.extras import execute_values

    with conn.cursor() as cur:
        cur.execute("DELETE FROM entity_blast_ppr WHERE as_of = %s", (as_of,))
        if rows:
            execute_values(
                cur,
                "INSERT INTO entity_blast_ppr "
                "(as_of, seed_entity_id, neighbor_entity_id, ppr_ksei, ppr_comention_damped, "
                "rank_ksei, rank_comention) VALUES %s",
                [
                    (
                        as_of,
                        r.seed_entity_id,
                        r.neighbor_entity_id,
                        r.ppr_ksei,
                        r.ppr_comention_damped,
                        r.rank_ksei,
                        r.rank_comention,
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


def run_solver(
    conn,
    *,
    as_of: Optional[date] = None,
    dry_run: bool = False,
    alpha: float = 0.85,
    top_k: int = 20,
    seed_ids: Optional[Sequence[int]] = None,
) -> SolverSummary:
    t0 = time.perf_counter()
    peak_rss = _rss_mb()

    if dry_run:
        _assert_read_only(conn)

    with conn.cursor() as cur:
        if as_of is None:
            cur.execute("SELECT MAX(as_of) FROM entity_relations WHERE source = 'ksei'")
            row = cur.fetchone()
            if not row or row[0] is None:
                raise RuntimeError("No KSEI entity_relations rows found")
            as_of = row[0]

        cur.execute(
            "SELECT subject_id, object_id, stake_pct::float8, COALESCE(holder_kind, 'holder') "
            "FROM entity_relations "
            "WHERE source = 'ksei' AND as_of = %s "
            "  AND COALESCE(holder_kind, 'holder') <> 'custodian' "
            "  AND stake_pct IS NOT NULL AND stake_pct > 0 "
            "  AND subject_id <> object_id",
            (as_of,),
        )
        ksei_edges = [KseiEdge(int(s), int(o), float(p), str(k)) for s, o, p, k in cur.fetchall()]

        cur.execute(
            "SELECT c.entity_a, c.entity_b, c.npmi::float8 "
            "FROM entity_comentions c "
            "JOIN entities a ON a.entity_id = c.entity_a "
            "JOIN entities b ON b.entity_id = c.entity_b "
            "WHERE a.entity_type = ANY(%s) "
            "  AND b.entity_type = ANY(%s) "
            "  AND c.npmi > 0",
            (list(CLEAN_ENTITY_TYPES), list(CLEAN_ENTITY_TYPES)),
        )
        comention_edges = [ComentionEdge(int(a), int(b), float(w)) for a, b, w in cur.fetchall()]

        comention_node_ids = sorted({e.entity_a for e in comention_edges} | {e.entity_b for e in comention_edges})
        nodes_map: Dict[int, GraphNode] = {}
        if comention_node_ids:
            cur.execute(
                "SELECT entity_id, name, entity_type, ticker, subtype "
                "FROM entities WHERE entity_id = ANY(%s)",
                (comention_node_ids,),
            )
            for eid, name, etype, ticker, subtype in cur.fetchall():
                nodes_map[int(eid)] = GraphNode(int(eid), name or "", etype or "", ticker, subtype)

        if seed_ids is None:
            cur.execute("SELECT entity_id FROM entities WHERE ticker IS NOT NULL ORDER BY entity_id")
            seeds = [int(r[0]) for r in cur.fetchall()]
        else:
            seeds = [int(s) for s in seed_ids]

    peak_rss = max(peak_rss, _rss_mb())
    leontief = solve_leontief_ownership(ksei_edges)
    peak_rss = max(peak_rss, _rss_mb())

    ppr_rows = compute_separated_ppr(
        seeds,
        ksei_edges,
        comention_edges,
        nodes=nodes_map,
        alpha=alpha,
        top_k=top_k,
    )
    peak_rss = max(peak_rss, _rss_mb())

    if not dry_run:
        persist_effective_ownership(conn, as_of, leontief.rows)
        persist_blast_ppr(conn, as_of, ppr_rows)
        conn.commit()

    runtime_s = time.perf_counter() - t0
    peak_rss = max(peak_rss, _rss_mb())
    ksei_nodes = {e.holder_id for e in ksei_edges} | {e.target_id for e in ksei_edges}

    return SolverSummary(
        as_of=as_of,
        n_ksei_nodes=len(ksei_nodes),
        n_ksei_edges=len(ksei_edges),
        n_comention_edges=len(comention_edges),
        n_seeds=len(seeds),
        spectral_radius=leontief.spectral_radius,
        residual=leontief.residual,
        iterations=leontief.iterations,
        n_cycles=len(leontief.cycles),
        n_cycle_nodes=len(leontief.cycle_nodes),
        n_effective_rows=len(leontief.rows),
        n_ppr_rows=len(ppr_rows),
        runtime_s=runtime_s,
        peak_rss_mb=peak_rss,
        dry_run=dry_run,
    )
