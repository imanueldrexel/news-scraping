"""SYS-354 (#728, ADR-057): the ego graph of /jaringan, one graph grown ring by ring from one entity.

Nodes are the union of KSEI ownership rows (`ksei.npz`) and strict-proven news edges (a window built with the
SYS-351 evidence arrays: >= 2 naming articles from >= 2 outlets). An issuer that is in no window is a node of its own.
Everything here is pure numpy over arrays that are already loaded: no database, no ML, no write. The service
(`JaringanService.ego`) adds names, language and the cache.

Order is one fixed total order, so `n=300` starts with the nodes of `n=150`: ring by ring from the seed; inside a ring
ownership first (controller, affiliate, holder, then the larger stake), then news (more naming articles, then the
higher NPMI), ties by entity id. A mega-hub, a LOCATION or a holder of more than 15 issuers is never grown through;
mega-hubs and LOCATIONs appear only as the seed.
"""
import math
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from newscrawler.core import general_network as gn

EGO_DEFAULT_N = 150
EGO_MAX_N = 2000
EXPAND_MAX_IDS = 8                  # `x`: listed nodes that are grown
EXPAND_PER_ID = 24                  # nodes one listed node adds
LINKS_PER_NODE = 4
EXAMPLES = 3
ISSUER_TYPE = "issuer"
_GOLDEN = math.pi * (3.0 - math.sqrt(5.0))


class EgoGraph(NamedTuple):
    ids: List[int]                  # entity ids in emission order, the seed first
    parent: List[Optional[int]]     # entity id each node was grown from, None for the seed
    ring: List[int]
    types: List[str]                # entity type name, or "issuer" for a KSEI issuer that is in no window
    x: List[float]
    y: List[float]
    cluster: List[int]
    links: Dict[str, list]          # columns a, b (a < b), kind, holder, holder_kind, stake_pct, as_of, n, outlets, npmi


class EgoIndex:
    """What an ego walk needs from one (window, ownership) pair, built once and kept: the index space (the window's
    nodes, then the ownership entities that are not in it), the ownership adjacency, the provable news edges as a CSR
    with their proof counts, and which nodes may be grown through."""

    def __init__(self, net: gn.GeneralNetwork, own: Optional[gn.Ownership]):
        self.net, self.own = net, own
        n = len(net.entity_id)
        self.nnet = n
        extra = np.zeros(0, dtype=np.int64)
        if own is not None and len(own):
            at = np.minimum(np.searchsorted(net.entity_id, own.ent_id), max(n - 1, 0))
            in_net = (net.entity_id[at] == own.ent_id) if n else np.zeros(len(own.ent_id), dtype=bool)
            extra = own.ent_id[~in_net]
        self.ids = np.concatenate([net.entity_id, extra]).astype(np.int64)
        self.extra_index = {int(e): n + k for k, e in enumerate(extra.tolist())}
        size = len(self.ids)
        self.size = size
        types = np.concatenate([net.type, own.ent_type[~in_net] if extra.size else np.zeros(0, dtype=np.uint8)]
                               ).astype(np.int64) if size else np.zeros(0, dtype=np.int64)
        self.type_code = types
        mega = np.concatenate([net.mega.astype(bool), np.zeros(len(extra), dtype=bool)])
        loc = types == gn.TYPE_CODES["LOCATION"]
        self.allowed = ~(mega | loc)                                  # may be a node other than the seed
        self.expandable = self.allowed.copy()                         # may be grown through
        self.own_adj: Dict[int, List[Tuple[int, int]]] = {}
        self.issuer_idx = set()
        if own is not None and len(own):
            for row, (h, i, k) in enumerate(zip(own.holder.tolist(), own.issuer.tolist(), own.kind.tolist())):
                if k not in gn.OWN_KIND_NAMES or h == i:
                    continue
                ih, ii = self.index(h), self.index(i)
                self.own_adj.setdefault(ih, []).append((ii, row))
                self.own_adj.setdefault(ii, []).append((ih, row))
                self.issuer_idx.add(ii)
            for eid in np.unique(own.holder).tolist():
                if not own.middle_ok(eid):
                    self.expandable[self.index(eid)] = False
        self.pindptr = np.zeros(size + 1, dtype=np.int64)
        self.pdst = np.zeros(0, dtype=np.int64)
        self.ppos = np.zeros(0, dtype=np.int64)
        self.pcnt = np.zeros(0, dtype=np.int64)
        self.pout = np.zeros(0, dtype=np.int64)
        if net.has_evidence and n:
            src = np.repeat(np.arange(n, dtype=np.int64), np.diff(net.indptr))
            pos = np.nonzero(net.provable())[0]
            self.pdst, self.ppos = net.dst[pos].astype(np.int64), pos
            self.pcnt = net.ev_cnt[net.ev_edge[pos]].astype(np.int64)
            self.pout = net.ev_out[net.ev_edge[pos]].astype(np.int64)
            counts = np.bincount(src[pos], minlength=n)
            np.cumsum(counts, out=self.pindptr[1:n + 1])
            self.pindptr[n + 1:] = self.pindptr[n]
        self._ranked: Optional[List[Tuple[int, int]]] = None

    def index(self, eid: int) -> Optional[int]:
        i = self.net.index_of(int(eid))
        return i if i is not None else self.extra_index.get(int(eid))

    def news_degree(self, i: int) -> int:
        return int(self.pindptr[i + 1] - self.pindptr[i])

    def default_candidates(self) -> List[Tuple[int, int]]:
        """(entity id, strict news links) of every person or organisation with a KSEI row, most links first, ties by id."""
        if self._ranked is None:
            ok = (gn.TYPE_CODES["PERSON"], gn.TYPE_CODES["ORGANIZATION"])
            ranked = [(int(self.ids[i]), self.news_degree(i)) for i in self.own_adj
                      if self.allowed[i] and int(self.type_code[i]) in ok]
            ranked.sort(key=lambda r: (-r[1], r[0]))
            self._ranked = ranked
        return self._ranked

    # -- candidates of a frontier
    def _candidates(self, frontier: Sequence[int], taken: np.ndarray):
        """Unique new neighbours of `frontier` in the fixed order: arrays (index, parent index, ownership?)."""
        idx, par, layer, kind, stake, cnt, npmi = [], [], [], [], [], [], []
        own = self.own
        for u in frontier:
            rows = self.own_adj.get(u)
            if rows:
                v = np.fromiter((r[0] for r in rows), dtype=np.int64, count=len(rows))
                rw = np.fromiter((r[1] for r in rows), dtype=np.int64, count=len(rows))
                idx.append(v), par.append(np.full(len(v), u, dtype=np.int64)), layer.append(np.zeros(len(v), dtype=np.int64))
                kind.append(own.kind[rw].astype(np.int64)), stake.append(own.stake[rw].astype(np.float64))
                cnt.append(np.zeros(len(v), dtype=np.int64)), npmi.append(np.zeros(len(v)))
            if u < self.nnet and self.pindptr[u + 1] > self.pindptr[u]:
                lo, hi = int(self.pindptr[u]), int(self.pindptr[u + 1])
                v = self.pdst[lo:hi]
                idx.append(v), par.append(np.full(len(v), u, dtype=np.int64)), layer.append(np.ones(len(v), dtype=np.int64))
                kind.append(np.zeros(len(v), dtype=np.int64)), stake.append(np.zeros(len(v)))
                cnt.append(self.pcnt[lo:hi]), npmi.append(self.net.npmi[self.ppos[lo:hi]].astype(np.float64))
        if not idx:
            return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
        idx, par, layer, kind, stake, cnt, npmi = (np.concatenate(a) for a in (idx, par, layer, kind, stake, cnt, npmi))
        keep = ~taken[idx] & self.allowed[idx]
        idx, par, layer, kind, stake, cnt, npmi = (a[keep] for a in (idx, par, layer, kind, stake, cnt, npmi))
        if not len(idx):
            return idx, par
        order = np.lexsort((self.ids[par], self.ids[idx], -npmi, -cnt, -stake, kind, layer))
        idx, par = idx[order], par[order]
        _, first = np.unique(idx, return_index=True)
        first.sort()
        return idx[first], par[first]

    # -- the walk
    def grow(self, seed: int, n: int, expand: Sequence[int]):
        taken = np.zeros(self.size, dtype=bool)
        taken[seed] = True
        order, parent, ring = [seed], {seed: -1}, {seed: 0}
        frontier, depth = [seed], 0
        while frontier and len(order) < n:
            depth += 1
            cand, par = self._candidates(frontier, taken)
            cand, par = cand[:n - len(order)], par[:n - len(order)]
            taken[cand] = True
            for c, p in zip(cand.tolist(), par.tolist()):
                order.append(c), parent.__setitem__(c, p), ring.__setitem__(c, depth)
            frontier = [c for c in cand.tolist() if self.expandable[c]]
        for x in expand:
            if x not in ring or not (self.expandable[x] or x == seed):
                continue
            cand, par = self._candidates([x], taken)
            cand, par = cand[:EXPAND_PER_ID], par[:EXPAND_PER_ID]
            taken[cand] = True
            for c in cand.tolist():
                order.append(c), parent.__setitem__(c, x), ring.__setitem__(c, ring[x] + 1)
        return order, parent, ring

    # -- the links among the chosen nodes
    def links(self, order: List[int], parent: Dict[int, int]) -> Dict[str, list]:
        sel = np.zeros(self.size, dtype=bool)
        sel[order] = True
        own, net, ids, size = self.own, self.net, self.ids, self.size
        # ownership: the best row of each chosen pair; a pair held both ways also keeps the other holder's best row
        rows: Dict[Tuple[int, int], int] = {}
        held: Dict[Tuple[Tuple[int, int], int], int] = {}            # (pair, holder id) -> its best row
        rank = lambda r: (int(own.kind[r]), -float(own.stake[r]))   # noqa: E731
        for u in order:
            for v, row in self.own_adj.get(u, ()):
                if v != u and sel[v]:
                    key = (u, v) if u < v else (v, u)
                    for best, k in ((rows, key), (held, (key, int(own.holder[row])))):
                        old = best.get(k)
                        if old is None or rank(row) < rank(old):
                            best[k] = row
        back = {key: row for (key, holder), row in held.items() if holder != int(own.holder[rows[key]])}
        # news: every provable edge between two chosen nodes, as arrays (u < v)
        us, vs, ps = [], [], []
        for u in order:
            if u < self.nnet:
                lo, hi = int(self.pindptr[u]), int(self.pindptr[u + 1])
                if hi > lo:
                    dst = self.pdst[lo:hi]
                    k = np.nonzero(sel[dst] & (dst > u))[0]
                    if len(k):
                        us.append(np.full(len(k), u, dtype=np.int64)), vs.append(dst[k]), ps.append(k + lo)
        if us:
            nu, nv, npos = np.concatenate(us), np.concatenate(vs), np.concatenate(ps)
        else:
            nu = nv = npos = np.zeros(0, dtype=np.int64)
        ncnt, nout = self.pcnt[npos], self.pout[npos]
        nnpmi = net.npmi[self.ppos[npos]].astype(np.float64) if len(npos) else np.zeros(0)
        nkey = nu * size + nv
        pk = [(c * size + p) if c < p else (p * size + c) for c, p in parent.items() if p >= 0]
        own_keys = np.array([u * size + v for u, v in rows], dtype=np.int64)
        pair_keys = np.array(pk, dtype=np.int64)
        in_own, in_par = np.isin(nkey, own_keys), np.isin(nkey, pair_keys)
        cap = LINKS_PER_NODE * len(order)
        # mandatory: every ownership link and each node's link to its parent (a parent link is an ownership or a news edge)
        news_must = np.nonzero(in_par & ~in_own)[0]
        if len(rows) + len(news_must) > cap:                 # more than the cap: parents first, then the larger stakes
            return self._capped(rows, back, nu, nv, news_must, parent, cap, ncnt, nout, nnpmi)
        news_at = {(int(nu[j]), int(nv[j])): int(j) for j in np.nonzero(in_own)[0]}   # the news half of an ownership pair
        room = cap - len(rows) - len(news_must)
        top = np.zeros(0, dtype=np.int64)
        rest = np.nonzero(~in_own & ~in_par)[0]
        if room > 0 and len(rest):
            top = rest[np.lexsort((ids[nv[rest]], ids[nu[rest]], -ncnt[rest], -nnpmi[rest]))][:room]
        own_pairs = list(rows.items())
        ou = np.array([k[0] for k, _ in own_pairs], dtype=np.int64)
        ov = np.array([k[1] for k, _ in own_pairs], dtype=np.int64)
        orow = np.array([r for _, r in own_pairs], dtype=np.int64)
        oj = np.array([news_at.get(k, -1) for k, _ in own_pairs], dtype=np.int64)
        nj = np.concatenate([news_must, top]).astype(np.int64)
        return self._columns(np.concatenate([ou, nu[nj]]), np.concatenate([ov, nv[nj]]),
                             np.concatenate([orow, np.full(len(nj), -1, dtype=np.int64)]),
                             np.concatenate([oj, nj]), ncnt, nout, nnpmi, back)

    def _capped(self, rows, back, nu, nv, news_must, parent, cap, ncnt, nout, nnpmi):
        """The (rare) case of more mandatory links than the cap: parent links first, then the larger stakes."""
        own, ids = self.own, self.ids
        parents = {(c, p) if c < p else (p, c) for c, p in parent.items() if p >= 0}
        must = [(k, r) for k, r in rows.items()] + [((int(nu[j]), int(nv[j])), -1 - int(j)) for j in news_must]
        must.sort(key=lambda m: (m[0] not in parents, -(float(own.stake[m[1]]) if m[1] >= 0 else 0.0),
                                 int(ids[m[0][0]]), int(ids[m[0][1]])))
        must = must[:cap]
        u = np.array([k[0] for k, _ in must], dtype=np.int64)
        v = np.array([k[1] for k, _ in must], dtype=np.int64)
        row = np.array([r if r >= 0 else -1 for _, r in must], dtype=np.int64)
        j = np.array([-1 - r if r < 0 else -1 for _, r in must], dtype=np.int64)
        return self._columns(u, v, row, j, ncnt, nout, nnpmi, back)

    def _columns(self, u, v, row, j, ncnt, nout, nnpmi, back) -> Dict[str, list]:
        """Columnar links of the pairs (u, v) (node indices, u < v): `row` is the ownership row or -1, `j` the news edge or -1.
        `back` maps a pair held both ways to the other holder's row, the `back_*` columns (SYS-366)."""
        ids, own = self.ids, self.own
        order = np.lexsort((ids[v], ids[u]))
        u, v, row, j = u[order], v[order], row[order], j[order]
        ia, ib = ids[u], ids[v]
        has_own, has_news = row >= 0, j >= 0
        kind = np.array(["news", "own", "both"], dtype=object)[has_own.astype(int) + (has_own & has_news).astype(int)]

        def column(mask, values):
            out = np.full(len(u), None, dtype=object)
            out[mask] = values
            return out.tolist()

        details = [own.row_info(int(r)) for r in row[has_own]]
        other = [back.get((x, y)) for x, y in zip(u.tolist(), v.tolist())]
        has_back = np.array([r is not None for r in other], dtype=bool)
        backs = [own.row_info(int(r)) for r in other if r is not None]
        return {"a": np.minimum(ia, ib).tolist(), "b": np.maximum(ia, ib).tolist(), "kind": kind.tolist(),
                "holder": column(has_own, [d["holder"] for d in details]),
                "holder_kind": column(has_own, [d["holder_kind"] for d in details]),
                "stake_pct": column(has_own, [d["stake_pct"] for d in details]),
                "as_of": column(has_own, [d["as_of"] for d in details]),
                "back_holder_kind": column(has_back, [d["holder_kind"] for d in backs]),
                "back_stake_pct": column(has_back, [d["stake_pct"] for d in backs]),
                "back_as_of": column(has_back, [d["as_of"] for d in backs]),
                "n": column(has_news, ncnt[j[has_news]].tolist()),
                "outlets": column(has_news, nout[j[has_news]].tolist()),
                "npmi": column(has_news, np.round(nnpmi[j[has_news]], 3).tolist())}

    def position(self, i: int, parent_xy: Optional[Tuple[float, float]]) -> Tuple[float, float]:
        """x, y of node i: the window's layout, or a fixed offset from its parent for an entity that is in no window."""
        if i < self.nnet:
            return float(self.net.xy[i][0]), float(self.net.xy[i][1])
        px, py = parent_xy if parent_xy is not None else (0.0, 0.0)
        eid = int(self.ids[i])
        angle, radius = (eid * _GOLDEN) % (2 * math.pi), 0.6 + 0.05 * (eid % 7)
        return px + radius * math.cos(angle), py + radius * math.sin(angle)


CLUSTER_EXTRA = 0.5                 # strongest news links beyond the parent tree and ownership that Louvain sees, per node


def clusters(ids: List[int], links: Dict[str, list], parent: Dict[int, int]) -> List[int]:
    """Louvain labels (biggest community 0, ties by the smallest member) of the returned graph, in node order. The
    parent tree and every ownership link are always in; of the other links the strongest `CLUSTER_EXTRA` x nodes."""
    a, b = np.array(links["a"], dtype=np.int64), np.array(links["b"], dtype=np.int64)
    if not len(a):
        return list(range(len(ids)))                         # no link: every node alone
    stake = np.array([np.nan if s is None else s for s in links["stake_pct"]], dtype=np.float64)
    npmi = np.array([np.nan if v is None else v for v in links["npmi"]], dtype=np.float64)
    w = np.where(np.isnan(stake), 0.0, 0.5 + stake / 100.0) + np.where(np.isnan(npmi), 0.0, np.maximum(npmi, 0.05))
    tree = np.array([min(c, p) << 32 | max(c, p) for c, p in parent.items()], dtype=np.int64)
    must = ~np.isnan(stake) | np.isin((np.minimum(a, b) << 32) | np.maximum(a, b), tree)
    rest = np.nonzero(~must)[0]
    extra = rest[np.lexsort((b[rest], a[rest], -w[rest]))][:int(CLUSTER_EXTRA * len(ids))]
    keep = np.concatenate([np.nonzero(must)[0], extra])
    labels = gn.louvain_labels(ids, zip(a[keep].tolist(), b[keep].tolist(), w[keep].tolist()))
    return [int(labels[i]) for i in ids]


def build(ix: EgoIndex, seed_id: int, n: int, expand_ids: Sequence[int], on_grown=None) -> EgoGraph:
    """Grow the graph; `on_grown(ids)` is called once the nodes are known, before the links and clusters are worked
    out, so the caller can start its (slow, I/O-bound) name lookup in parallel."""
    seed = ix.index(seed_id)
    expand = []
    for e in expand_ids:
        i = ix.index(e)
        if i is not None and i not in expand:
            expand.append(i)
    order, parent, ring = ix.grow(seed, n, expand[:EXPAND_MAX_IDS])
    ids = [int(ix.ids[i]) for i in order]
    if on_grown is not None:
        on_grown(ids)
    links = ix.links(order, parent)
    xy: Dict[int, Tuple[float, float]] = {}
    for i in order:
        p = parent[i]
        xy[i] = ix.position(i, xy.get(p) if p >= 0 else None)
    names = {v: k for k, v in gn.TYPE_CODES.items()}
    types = [ISSUER_TYPE if (i >= ix.nnet and i in ix.issuer_idx) else names.get(int(ix.type_code[i]), "OTHER")
             for i in order]
    parent_ids = [int(ix.ids[parent[i]]) if parent[i] >= 0 else None for i in order]
    tree = {c: p for c, p in zip(ids, parent_ids) if p is not None}
    return EgoGraph(ids, parent_ids, [ring[i] for i in order], types, [round(xy[i][0], 3) for i in order],
                    [round(xy[i][1], 3) for i in order], clusters(ids, links, tree), links)
