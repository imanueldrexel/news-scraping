"""SYS-345 (#718, ADR-055): the general entity network and its hidden-path engine.

Pure and ML-free (numpy, networkx). `scripts/build_general_network.py` streams the mentions and writes one
`data/general_network/<window>.npz` per window with `GeneralNetwork.save`; this module holds what both the builder
and the readers share:

* shields: `classify_article` names the reason an article is noise (weather / traffic / flood list / schedule /
  recap / mega list / location list / roll-call / v1 event_type / v1 ORG list) or returns None;
* `npmi_values`, `louvain_labels`, `layout_xy`, `GeneralNetwork` (CSR + node arrays, deterministic npz);
* `find_path`: bidirectional Dijkstra that never crosses a mega-hub, Yen k=3 candidates and Shield C (every hop
  needs >= 2 proof articles that no other hop shares);
* `open_readonly`: the only place a DB connection is opened (read-only session, jit off).

SYS-351 (#725, ADR-056): a window built with entity names also stores, per edge, the articles whose headline or one
stored snippet names both ends (`ev_*` arrays), and `find_strict_path` walks only provable edges: >= 2 non-shared
naming articles from >= 2 outlets, or a KSEI ownership row (`Ownership`, ksei.npz). A window without the arrays is
read by the SYS-345 `find_path` exactly as before."""
import heapq
import io
import json
import math
import re
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

RULE_VERSION = "adr055-softplus-1"

# ----------------------------------------------------------------------------------------- windows / params
WINDOWS: List[Tuple[str, int]] = (
    [("%dm" % k, 30 * k) for k in range(1, 13)]
    + [("%dy" % y, 365 * y) for y in range(2, 17)]
    + [("all", 0)]
)
HOP_COST = 0.1
HUB_COST = 0.01
MIN_NPMI_COST = 0.05
YEN_K = 3
MIN_PROOFS = 2
CACHE_WINDOWS = 3
TYPE_CODES = {"PERSON": 0, "ORGANIZATION": 1, "LOCATION": 2, "EVENT": 3, "PRODUCT": 4}
OTHER_TYPE = 15


@dataclass(frozen=True)
class GraphParams:
    min_articles: int = 3
    min_outlets: int = 2
    npmi_min: float = 0.20
    hub_share: float = 0.05         # a LOCATION in >= this share of a window's articles is in no edge (v1 rule)
    mega_share: float = 0.01        # mega-hub: share >= 1% ...
    mega_degree_pct: float = 99.9   # ... or degree >= this percentile
    mega_min_nodes: int = 1000      # the percentile rule needs a graph large enough to have a P99.9
    seed: int = 42


class Article(NamedTuple):
    sitemap_id: int
    source: str
    entity_ids: Sequence[int]
    event_type: Optional[str] = None
    headline: str = ""
    posted_at: Optional[date] = None
    snippets: Sequence[str] = ()     # SYS-351: the stored context_snippet texts of the article's mentions


# ----------------------------------------------------------------------------------------------- shields
_WEATHER = re.compile(
    r"prakiraan cuaca|cuaca hari ini|peringatan dini cuaca|cuaca ekstrem|info gempa|gempa terkini"
    r"|bmkg.{0,40}(prakiraan|cuaca|peringatan dini)|(prakiraan|cuaca|peringatan dini).{0,40}bmkg"
    r"|kondisi perairan|cek tinggi gelombang|waspada gelombang tinggi|(prakiraan|potensi|peringatan) gelombang"
    r"|gelombang (setinggi|hingga) \d")
_TRAFFIC = re.compile(
    r"traffic update|arus lalu lintas|update lalin|info lalin|kondisi lalu lintas|ganjil genap"
    r"|rekayasa lalu lintas|contraflow|\bone way\b")
_FLOOD = re.compile(r"\brt terendam|titik banjir|genangan air|tinggi muka air|pintu air")
_SCHEDULE = re.compile(
    r"jadwal sholat|jadwal imsak|sim keliling|samsat keliling|jadwal kapal|jadwal krl|jadwal kereta"
    r"|jadwal penerbangan")
_RECAP = re.compile(
    r"kaleidoskop|rangkuman berita|kilas berita|berita populer|berita terpopuler|terpopuler|\btop \d+ berita"
    r"|^\d+ berita|daftar lengkap")
_ROLL_CALL = re.compile(
    r"^\d+\s+(lokasi|wilayah|daerah|titik|kota|kabupaten|kecamatan|provinsi|ruas|jalur|desa|kelurahan)\b")

_SHIELD_A = (("weather", _WEATHER), ("traffic", _TRAFFIC), ("flood_list", _FLOOD), ("schedule", _SCHEDULE),
             ("recap", _RECAP))
MEGA_LIST_MIN_ENTITIES = 20
LOC_LIST_MIN_LOCS = 8
LOC_LIST_MIN_SHARE = 0.5
ROLL_CALL_MIN_LOCS = 5
EXCLUDED_EVENT_TYPES = frozenset({"market_movement", "commodity_price", "economic_data"})   # v1 (comentions.py)
ORG_LIST_MIN_ORGS = 6
ORG_LIST_MIN_SHARE = 0.6


def classify_article(headline: Optional[str], entity_types: Sequence[str],
                     event_type: Optional[str] = None) -> Optional[str]:
    """The reason an article is shielded from the network, or None when it is kept.

    `entity_types` is the entity type of each distinct entity in the article."""
    if event_type in EXCLUDED_EVENT_TYPES:
        return "event_type"
    h = (headline or "").lower().strip()
    for reason, pattern in _SHIELD_A:
        if pattern.search(h):
            return reason
    total = len(entity_types)
    n_loc = sum(t == "LOCATION" for t in entity_types)
    if total >= MEGA_LIST_MIN_ENTITIES:
        return "mega_list"
    if n_loc >= LOC_LIST_MIN_LOCS and n_loc >= LOC_LIST_MIN_SHARE * total:
        return "loc_list"
    if n_loc >= ROLL_CALL_MIN_LOCS and _ROLL_CALL.search(h):
        return "roll_call"
    n_org = sum(t == "ORGANIZATION" for t in entity_types)
    if n_org >= ORG_LIST_MIN_ORGS and n_org >= ORG_LIST_MIN_SHARE * total:
        return "org_list"
    return None


# ------------------------------------------------------------------------------- naming evidence (SYS-351)
_FOLD = re.compile(r"[\W_]+")
MIN_ALIAS_CHARS = 3
# Headlines whose "naming" is a list, not a story: rich lists, stock lists, roundups and recaps.
_LISTICLE = re.compile(
    r"orang terkaya|\bterkaya\b.{0,30}\b(indonesia|ri|dunia|versi)\b|\bforbes\b|\bcrazy rich\b"
    r"|saham pilihan|rekomendasi saham|saham (teratas|unggulan|rekomendasi|jagoan)|top (gainers?|losers?)"
    r"|\bdaftar saham|\bringkasan\b|\brangkuman\b|\brekap\b|\bkaleidoskop\b|\bflashback\b"
    r"|round[- ]?up|wrap[- ]?up|\bkilas\b|\bterpopuler\b|\bpaling banyak dibaca\b")


def fold_text(text: Optional[str]) -> str:
    """Lower-cased words separated by single spaces, padded with one space on each side: whole-word search is `in`."""
    return " " + _FOLD.sub(" ", (text or "").lower()).strip() + " "


def names_in(folded_text: str, folded_aliases: Iterable[str]) -> bool:
    """True when any alias (a `fold_text` string) occurs in `folded_text` as whole words."""
    return any(len(a.strip()) >= MIN_ALIAS_CHARS and a in folded_text for a in folded_aliases)


def is_listicle_headline(headline: Optional[str]) -> bool:
    """A rich-list, stock-list, roundup or recap headline: its articles are never proof of a hop."""
    return bool(_LISTICLE.search(fold_text(headline).strip()))


# ------------------------------------------------------------------------------------------- statistics
def npmi_values(n_xy, n_x, n_y, n) -> np.ndarray:
    """Normalised PMI, vectorised; 1.0 where the pair shares every article."""
    n_xy = np.asarray(n_xy, dtype=np.float64)
    p_xy = n_xy / float(n)
    p_x = np.asarray(n_x, dtype=np.float64) / float(n)
    p_y = np.asarray(n_y, dtype=np.float64) / float(n)
    with np.errstate(divide="ignore", invalid="ignore"):
        val = np.log(p_xy / (p_x * p_y)) / -np.log(p_xy)
    return np.where(p_xy >= 1.0, 1.0, val)


def _local_moving(indptr, indices, weights, k, m2, order, resolution=1.0):
    """One Louvain level: greedy node moves until a full sweep moves nobody. Returns (community array, moved)."""
    n = len(k)
    comm = list(range(n))
    tot = k.tolist()
    kl = k.tolist()
    ip = indptr.tolist()
    moved_any = False
    for _ in range(100):
        moved = False
        for node in order:
            lo, hi = ip[node], ip[node + 1]
            if lo == hi:
                continue
            c0 = comm[node]
            links: Dict[int, float] = {}
            for j, wt in zip(indices[lo:hi].tolist(), weights[lo:hi].tolist()):
                if j != node:
                    cj = comm[j]
                    links[cj] = links.get(cj, 0.0) + wt
            kn = kl[node]
            tot[c0] -= kn
            best, best_gain = c0, links.get(c0, 0.0) - resolution * tot[c0] * kn / m2
            for cc in sorted(links):
                gain = links[cc] - resolution * tot[cc] * kn / m2
                if gain > best_gain + 1e-12:
                    best, best_gain = cc, gain
            tot[best] += kn
            if best != c0:
                comm[node] = best
                moved = moved_any = True
        if not moved:
            break
    return np.array(comm, dtype=np.int64), moved_any


def louvain_csr(n_nodes: int, rows, cols, vals, seed: int = 42) -> Tuple[np.ndarray, float]:
    """Louvain over an undirected graph given once per edge as (rows, cols, vals), nodes 0..n_nodes-1.

    Returns canonical labels (biggest community first, ties by smallest node) and the modularity."""
    from scipy import sparse
    if n_nodes == 0:
        return np.zeros(0, dtype=np.int32), 0.0
    r = np.asarray(rows, dtype=np.int64)
    c = np.asarray(cols, dtype=np.int64)
    v = np.asarray(vals, dtype=np.float64)
    full = sparse.coo_matrix((np.concatenate([v, v]), (np.concatenate([r, c]), np.concatenate([c, r]))),
                             shape=(n_nodes, n_nodes)).tocsr()
    full.sum_duplicates()
    base = full.copy()
    m2 = float(full.sum())
    if m2 <= 0.0:
        return np.arange(n_nodes, dtype=np.int32), 0.0
    rng = np.random.RandomState(seed)
    membership = np.arange(n_nodes, dtype=np.int64)
    graph = full
    while True:
        k = np.asarray(graph.sum(axis=1)).ravel()
        order = rng.permutation(graph.shape[0]).tolist()
        comm, moved = _local_moving(graph.indptr, graph.indices, graph.data, k, m2, order)
        if not moved:
            break
        _, comm = np.unique(comm, return_inverse=True)
        membership = comm[membership]
        size = int(comm.max()) + 1
        agg = sparse.coo_matrix((graph.data, (comm[np.repeat(np.arange(graph.shape[0]), np.diff(graph.indptr))],
                                              comm[graph.indices])), shape=(size, size)).tocsr()
        agg.sum_duplicates()
        graph = agg
        if size == 1:
            break
    sizes = np.bincount(membership)
    first = np.full(len(sizes), n_nodes, dtype=np.int64)
    np.minimum.at(first, membership, np.arange(n_nodes))
    rank = np.lexsort((first, -sizes))
    relabel = np.empty(len(sizes), dtype=np.int64)
    relabel[rank] = np.arange(len(sizes))
    labels = relabel[membership]
    coo = base.tocoo()
    inside = labels[coo.row] == labels[coo.col]
    tot = np.bincount(labels, weights=np.asarray(base.sum(axis=1)).ravel(), minlength=len(sizes))
    inner = np.bincount(labels[coo.row[inside]], weights=coo.data[inside], minlength=len(sizes))
    q = float(np.sum(inner / m2 - (tot / m2) ** 2))
    return labels.astype(np.int32), q


def louvain(nodes: Sequence[int], edges: Iterable[Tuple[int, int, float]], seed: int = 42
            ) -> Tuple[Dict[int, int], float]:
    """Louvain communities of the graph on `nodes` (labels: biggest first, ties by smallest member) and Q."""
    nodes = sorted(nodes)
    index = {n: i for i, n in enumerate(nodes)}
    es = list(edges)
    labels, q = louvain_csr(len(nodes), [index[e[0]] for e in es], [index[e[1]] for e in es], [e[2] for e in es], seed)
    return {n: int(labels[index[n]]) for n in nodes}, q


def louvain_labels(nodes: Sequence[int], edges: Iterable[Tuple[int, int, float]], seed: int = 42) -> Dict[int, int]:
    return louvain(nodes, edges, seed)[0]


def layout_xy(cluster: np.ndarray, degree: np.ndarray, mega: np.ndarray) -> np.ndarray:
    """A deterministic layout: clusters on a golden-angle spiral (biggest in the middle), members on a phyllotaxis
    disc ordered by degree; mega-hubs on a small disc at the origin."""
    n = len(cluster)
    xy = np.zeros((n, 2), dtype=np.float64)
    if n == 0:
        return xy.astype(np.float32)
    golden = math.pi * (3.0 - math.sqrt(5.0))
    group = np.where(mega.astype(bool), -1, cluster).astype(np.int64)
    ids, counts = np.unique(group, return_counts=True)
    order = sorted(range(len(ids)), key=lambda i: (ids[i] != -1, -counts[i], ids[i]))
    unit = 1.0
    centers = {}
    rank, before = 0, 0
    for i in order:
        if ids[i] == -1:
            centers[-1] = (0.0, 0.0)
            continue
        ring = 2.2 * unit * math.sqrt(before + counts[i] / 2.0)
        centers[int(ids[i])] = (ring * math.cos(rank * golden), ring * math.sin(rank * golden))
        rank += 1
        before += int(counts[i])
    idx = np.lexsort((np.arange(n), -degree.astype(np.int64), group))
    pos_in_group: Dict[int, int] = {}
    for node in idx:
        g = int(group[node])
        j = pos_in_group.get(g, 0)
        pos_in_group[g] = j + 1
        cx, cy = centers[g]
        r = unit * math.sqrt(j + 0.5)
        xy[node, 0] = cx + r * math.cos(j * golden)
        xy[node, 1] = cy + r * math.sin(j * golden)
    return xy.astype(np.float32)


# ------------------------------------------------------------------------------------------- the network
_ARRAYS = ("entity_id", "type", "cluster", "mega", "degree", "xy", "indptr", "dst", "w", "npmi", "n", "outlets")
# SYS-351: per undirected edge e: ev_cnt[e] naming articles, ev_out[e] distinct outlets, ev_sid/ev_src[ev_ptr[e]:ev_ptr[e+1]]
# the newest of them (sitemap ids, outlet codes); ev_edge[p] is the undirected edge of CSR position p.
_EVIDENCE = ("ev_edge", "ev_cnt", "ev_out", "ev_ptr", "ev_sid", "ev_src")
EVIDENCE_SLOTS = 6                  # naming articles stored per edge
EVIDENCE_OUTLET_CAP = 3             # ... at most this many from one outlet, so a second outlet is never crowded out
MIN_OUTLETS = 2


def _write_npz(path: Path, arrays: Dict[str, np.ndarray]) -> None:
    """np.savez with a fixed member timestamp and sorted member names, so equal arrays give equal bytes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as zf:
        for name in sorted(arrays):
            buf = io.BytesIO()
            np.lib.format.write_array(buf, np.ascontiguousarray(arrays[name]), allow_pickle=False)
            info = zipfile.ZipInfo(name + ".npy", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o600 << 16
            zf.writestr(info, buf.getvalue())
    tmp.replace(path)


def write_arrays(path: Path, arrays: Dict[str, np.ndarray]) -> None:
    _write_npz(path, arrays)


@dataclass
class GeneralNetwork:
    entity_id: np.ndarray      # int64, sorted: node i is entity entity_id[i]
    type: np.ndarray           # uint8 TYPE_CODES
    cluster: np.ndarray        # int32 Louvain label, -1 for a mega-hub
    mega: np.ndarray           # uint8
    degree: np.ndarray         # int32
    xy: np.ndarray             # float32 (n, 2)
    indptr: np.ndarray         # int64 CSR, both directions
    dst: np.ndarray            # int32 node index
    w: np.ndarray              # float32 edge weight (the NPMI)
    npmi: np.ndarray           # float16
    n: np.ndarray              # int32 shared articles
    outlets: np.ndarray        # uint8 distinct outlets
    shielded: Set[int] = field(default_factory=set)
    ev_edge: Optional[np.ndarray] = None      # int32, per CSR position: its undirected edge (SYS-351)
    ev_cnt: Optional[np.ndarray] = None       # uint16, per undirected edge
    ev_out: Optional[np.ndarray] = None       # uint8
    ev_ptr: Optional[np.ndarray] = None       # int64, len edges + 1
    ev_sid: Optional[np.ndarray] = None       # int32
    ev_src: Optional[np.ndarray] = None       # uint8
    _prov: Optional[np.ndarray] = field(default=None, repr=False, compare=False)
    _strict: Optional[tuple] = field(default=None, repr=False, compare=False)

    @property
    def has_evidence(self) -> bool:
        return self.ev_edge is not None

    def provable(self) -> np.ndarray:
        """bool per CSR position: the edge has >= MIN_PROOFS naming articles from >= MIN_OUTLETS outlets."""
        if self._prov is None:
            if not self.has_evidence:
                raise ValueError("this window has no evidence arrays")
            e = self.ev_edge
            self._prov = (self.ev_cnt[e] >= MIN_PROOFS) & (self.ev_out[e] >= MIN_OUTLETS)
        return self._prov

    def forward_edge_keys(self) -> np.ndarray:
        """int64 (entity_a << 32 | entity_b), a < b, of every undirected edge in CSR order (the order `ev_*` follow)."""
        src = np.repeat(np.arange(len(self.entity_id), dtype=np.int64), np.diff(self.indptr))
        fwd = src < self.dst
        return (self.entity_id[src[fwd]] << 32) | self.entity_id[self.dst[fwd]].astype(np.int64)

    def with_evidence(self, ev: Dict[str, np.ndarray]) -> "GeneralNetwork":
        """This window with the evidence arrays of `forward_edge_keys` order: cnt, out, ptr, sid, src."""
        src = np.repeat(np.arange(len(self.entity_id), dtype=np.int64), np.diff(self.indptr))
        dst = self.dst.astype(np.int64)
        fwd = src < dst
        fkey = src[fwd] * len(self.entity_id) + dst[fwd]
        mirror = np.where(fwd, src * len(self.entity_id) + dst, dst * len(self.entity_id) + src)
        edge = np.searchsorted(fkey, mirror).astype(np.int32)
        return replace(self, ev_edge=edge, ev_cnt=np.asarray(ev["cnt"], dtype=np.uint16),
                       ev_out=np.asarray(ev["out"], dtype=np.uint8), ev_ptr=np.asarray(ev["ptr"], dtype=np.int64),
                       ev_sid=np.asarray(ev["sid"], dtype=np.int32), ev_src=np.asarray(ev["src"], dtype=np.uint8),
                       _prov=None, _strict=None)

    def pool_at(self, p: int) -> List[Tuple[int, int]]:
        """The stored naming articles (sitemap_id, outlet code), newest first, of the edge at CSR position p."""
        e = int(self.ev_edge[p])
        lo, hi = int(self.ev_ptr[e]), int(self.ev_ptr[e + 1])
        return [(int(s), int(o)) for s, o in zip(self.ev_sid[lo:hi], self.ev_src[lo:hi])]

    def position(self, i: int, j: int) -> Optional[int]:
        """CSR position of the edge i -> j (node indices), or None."""
        lo, hi = int(self.indptr[i]), int(self.indptr[i + 1])
        k = lo + int(np.searchsorted(self.dst[lo:hi], j))
        return k if k < hi and int(self.dst[k]) == j else None

    @classmethod
    def from_edges(cls, entity_ids: Sequence[int], types: Dict[int, str], edges: Iterable[Sequence],
                   mega: Iterable[int] = (), cluster: Optional[Dict[int, int]] = None,
                   evidence: Optional[Dict[Tuple[int, int], Sequence[Tuple[int, int]]]] = None) -> "GeneralNetwork":
        """edges: (entity_a, entity_b, npmi, n[, outlets]); each undirected edge once.
        evidence: {(entity_a, entity_b): [(sitemap_id, outlet code), ...]} newest first; given, the window is strict."""
        ids = np.array(sorted(set(int(e) for e in entity_ids)), dtype=np.int64)
        es = list(edges)
        a = np.searchsorted(ids, np.array([int(e[0]) for e in es], dtype=np.int64))
        b = np.searchsorted(ids, np.array([int(e[1]) for e in es], dtype=np.int64))
        npmi = np.array([float(e[2]) for e in es], dtype=np.float16)
        n = np.array([int(e[3]) for e in es], dtype=np.int32)
        outlets = np.array([int(e[4]) if len(e) > 4 else 0 for e in es], dtype=np.uint8)
        mega_set = {int(m) for m in mega}
        mega_arr = np.array([1 if int(e) in mega_set else 0 for e in ids], dtype=np.uint8)
        cl = np.array([-1 if int(e) in mega_set else (cluster or {}).get(int(e), 0) for e in ids], dtype=np.int32)
        type_arr = np.array([TYPE_CODES.get(types.get(int(e), ""), OTHER_TYPE) for e in ids], dtype=np.uint8)
        ev = None
        if evidence is not None:
            keyed = {(min(int(x), int(y)), max(int(x), int(y))): v for (x, y), v in evidence.items()}
            lists = [list(keyed.get((min(int(e[0]), int(e[1])), max(int(e[0]), int(e[1]))), ())) for e in es]
            ev = {"cnt": np.array([len(x) for x in lists], dtype=np.uint16),
                  "out": np.array([len({o for _, o in x}) for x in lists], dtype=np.uint8),
                  "ptr": np.concatenate([[0], np.cumsum([len(x) for x in lists])]).astype(np.int64),
                  "sid": np.array([s for x in lists for s, _ in x], dtype=np.int32),
                  "src": np.array([o for x in lists for _, o in x], dtype=np.uint8)}
        return cls.from_arrays(ids, type_arr, a, b, npmi, n, outlets, mega_arr, cl, ev)

    @classmethod
    def from_arrays(cls, ids, type_arr, a, b, npmi, n, outlets, mega_arr, cluster, evidence=None) -> "GeneralNetwork":
        """a, b: node indices of each undirected edge (once); builds the symmetric CSR.
        evidence: per undirected edge (aligned with a, b) the arrays cnt, out, ptr, sid, src."""
        src = np.concatenate([a, b]).astype(np.int64)
        dst = np.concatenate([b, a]).astype(np.int64)
        order = np.lexsort((dst, src))
        src, dst = src[order], dst[order]
        npmi2 = np.concatenate([npmi, npmi])[order]
        size = len(ids)
        indptr = np.zeros(size + 1, dtype=np.int64)
        np.cumsum(np.bincount(src, minlength=size), out=indptr[1:])
        degree = np.diff(indptr).astype(np.int32)
        cl = np.asarray(cluster, dtype=np.int32)
        mg = np.asarray(mega_arr, dtype=np.uint8)
        ev = {}
        if evidence is not None:
            half = np.arange(len(a), dtype=np.int32)
            ev = {"ev_edge": np.concatenate([half, half])[order].astype(np.int32),
                  "ev_cnt": np.asarray(evidence["cnt"], dtype=np.uint16),
                  "ev_out": np.asarray(evidence["out"], dtype=np.uint8),
                  "ev_ptr": np.asarray(evidence["ptr"], dtype=np.int64),
                  "ev_sid": np.asarray(evidence["sid"], dtype=np.int32),
                  "ev_src": np.asarray(evidence["src"], dtype=np.uint8)}
        return cls(
            entity_id=np.asarray(ids, dtype=np.int64), type=np.asarray(type_arr, dtype=np.uint8), cluster=cl,
            mega=mg, degree=degree, xy=layout_xy(cl, degree, mg), indptr=indptr, dst=dst.astype(np.int32),
            w=npmi2.astype(np.float32), npmi=npmi2.astype(np.float16),
            n=np.concatenate([n, n])[order].astype(np.int32),
            outlets=np.concatenate([outlets, outlets])[order].astype(np.uint8), **ev)

    def arrays(self) -> Dict[str, np.ndarray]:
        out = {k: getattr(self, k) for k in _ARRAYS}
        if self.has_evidence:
            out.update({k: getattr(self, k) for k in _EVIDENCE})
        return out

    def save(self, path) -> None:
        _write_npz(Path(path), self.arrays())

    @classmethod
    def load(cls, path) -> "GeneralNetwork":
        with np.load(path, allow_pickle=False) as z:
            extra = {k: z[k] for k in _EVIDENCE} if "ev_edge" in z.files else {}
            return cls(**{k: z[k] for k in _ARRAYS}, **extra)

    def index_of(self, entity_id: int) -> Optional[int]:
        i = int(np.searchsorted(self.entity_id, entity_id))
        return i if i < len(self.entity_id) and int(self.entity_id[i]) == entity_id else None

    def edge_list(self) -> Dict[Tuple[int, int], Tuple[int, np.float16, int]]:
        """{(entity_a, entity_b): (shared articles, npmi, outlets)} with entity_a < entity_b."""
        out = {}
        for i in range(len(self.entity_id)):
            for p in range(int(self.indptr[i]), int(self.indptr[i + 1])):
                j = int(self.dst[p])
                if i < j:
                    out[(int(self.entity_id[i]), int(self.entity_id[j]))] = (
                        int(self.n[p]), self.npmi[p], int(self.outlets[p]))
        return out


def load_window(directory, name: str) -> Optional[GeneralNetwork]:
    """The window's network, or None when its npz has not been built yet."""
    path = Path(directory) / ("%s.npz" % name)
    if not path.exists():
        return None
    net = GeneralNetwork.load(path)
    shielded = Path(directory) / "shielded.npz"
    if shielded.exists():
        with np.load(shielded, allow_pickle=False) as z:
            net.shielded = set(int(s) for s in z["sitemap_id"])
    return net


class WindowCache:
    """The last CACHE_WINDOWS windows read, least recently used out first."""

    def __init__(self, directory, capacity: int = CACHE_WINDOWS):
        self.directory, self.capacity = Path(directory), capacity
        self._cache: "OrderedDict[str, GeneralNetwork]" = OrderedDict()

    def get(self, name: str) -> Optional[GeneralNetwork]:
        if name in self._cache:
            self._cache.move_to_end(name)
            return self._cache[name]
        net = load_window(self.directory, name)
        if net is None:
            return None
        self._cache[name] = net
        while len(self._cache) > self.capacity:
            self._cache.popitem(last=False)
        return net

    def cached(self) -> List[str]:
        return list(self._cache)


# ----------------------------------------------------------------------------------------- hidden paths
class PathResult(NamedTuple):
    status: str                       # "direct" | "path" | "no_clean_path"
    nodes: List[int]                  # entity ids from A to Z
    hop_proofs: List[List[int]]       # per hop, its proof sitemap_ids that no other hop shares
    tried: int = 0                    # candidate paths whose proofs were fetched
    cost: float = 0.0


def _edge_cost(net: GeneralNetwork, u: int, v: int, npmi: float) -> float:
    return (-math.log(max(float(npmi), MIN_NPMI_COST)) + HOP_COST
            + HUB_COST * (math.log1p(int(net.degree[u])) + math.log1p(int(net.degree[v]))))


def _shortest(net: GeneralNetwork, src: int, dst: int, banned_nodes: frozenset = frozenset(),
              banned_edges: frozenset = frozenset()) -> Optional[Tuple[float, List[int]]]:
    """Bidirectional Dijkstra over node indices. A mega-hub is only ever the first or the last node."""
    if src == dst:
        return None
    mega = net.mega
    dist = ({src: 0.0}, {dst: 0.0})
    prev: Tuple[Dict[int, int], Dict[int, int]] = ({}, {})
    done: Tuple[Set[int], Set[int]] = (set(), set())
    heaps = ([(0.0, src)], [(0.0, dst)])
    ends = (dst, src)               # the far end of each direction, the only mega-hub it may enter
    best, meet = math.inf, None
    while heaps[0] and heaps[1]:
        if heaps[0][0][0] + heaps[1][0][0] >= best:
            break
        side = 0 if heaps[0][0][0] <= heaps[1][0][0] else 1
        d, u = heapq.heappop(heaps[side])
        if u in done[side]:
            continue
        done[side].add(u)
        for p in range(int(net.indptr[u]), int(net.indptr[u + 1])):
            v = int(net.dst[p])
            if v in banned_nodes or (u, v) in banned_edges or (v, u) in banned_edges:
                continue
            if mega[v] and v != ends[side]:
                continue
            nd = d + _edge_cost(net, u, v, net.npmi[p])
            if nd < dist[side].get(v, math.inf):
                dist[side][v] = nd
                prev[side][v] = u
                heapq.heappush(heaps[side], (nd, v))
            if v in dist[1 - side] and nd + dist[1 - side][v] < best:
                best, meet = nd + dist[1 - side][v], v
    if meet is None:
        return None
    left = [meet]
    while left[-1] != src:
        left.append(prev[0][left[-1]])
    left.reverse()
    right = []
    node = meet
    while node != dst:
        node = prev[1][node]
        right.append(node)
    return best, left + right


def _path_cost(net: GeneralNetwork, path: List[int]) -> float:
    total = 0.0
    for u, v in zip(path, path[1:]):
        for q in range(int(net.indptr[u]), int(net.indptr[u + 1])):
            if int(net.dst[q]) == v:
                total += _edge_cost(net, u, v, net.npmi[q])
                break
    return total


def iter_candidate_paths(net: GeneralNetwork, src: int, dst: int, k: int = YEN_K):
    """Yen's k shortest loop-free paths src -> dst over node indices, best first, one at a time: the spur searches
    for path n+1 only run when the caller asks for it (SYS-346: the first path is usually the clean one)."""
    first = _shortest(net, src, dst)
    if first is None:
        return
    accepted = [first]
    pool: List[Tuple[float, List[int]]] = []
    yield first
    while len(accepted) < k:
        last = accepted[-1][1]
        for i in range(len(last) - 1):
            root = last[:i + 1]
            banned_edges = frozenset((p[i], p[i + 1]) for _, p in accepted if p[:i + 1] == root and len(p) > i + 1)
            spur = _shortest(net, last[i], dst, frozenset(root[:-1]), banned_edges)
            if spur is None:
                continue
            total = root[:-1] + spur[1]
            cand = (_path_cost(net, total), total)
            if all(cand[1] != c[1] for c in pool) and all(cand[1] != a[1] for a in accepted):
                pool.append(cand)
        if not pool:
            break
        pool.sort(key=lambda c: (c[0], c[1]))
        accepted.append(pool.pop(0))
        yield accepted[-1]


def candidate_paths(net: GeneralNetwork, src: int, dst: int, k: int = YEN_K) -> List[Tuple[float, List[int]]]:
    """Yen's k shortest loop-free paths src -> dst over node indices (best first)."""
    return list(iter_candidate_paths(net, src, dst, k))


def exclusive_proofs(hop_sets: Sequence[Set[int]]) -> List[Set[int]]:
    """Per hop, its proof articles that no other hop also cites."""
    out = []
    for i, s in enumerate(hop_sets):
        others: Set[int] = set()
        for j, t in enumerate(hop_sets):
            if j != i:
                others |= t
        out.append(set(s) - others)
    return out


def find_path(net: GeneralNetwork, a: int, z: int, proofs: Callable[[List[int]], List[Set[int]]],
              k: int = YEN_K, min_proofs: int = MIN_PROOFS) -> PathResult:
    """The cheapest route a -> z whose every hop is proven (Shield C), or "no_clean_path".

    A direct a-z edge returns "direct". A mega-hub may be a or z, never a middle node. `proofs(entity_path)` returns,
    per hop, the non-shielded articles that mention both ends; it is called once per candidate path."""
    ia, iz = net.index_of(int(a)), net.index_of(int(z))
    if ia is None or iz is None or ia == iz:
        return PathResult("no_clean_path", [], [])
    if iz in set(int(x) for x in net.dst[net.indptr[ia]:net.indptr[ia + 1]]):
        return PathResult("direct", [int(a), int(z)], [], 0, 0.0)
    tried = 0
    for cost, path in iter_candidate_paths(net, ia, iz, k):
        nodes = [int(net.entity_id[i]) for i in path]
        tried += 1
        owned = exclusive_proofs(proofs(nodes))
        if len(owned) == len(nodes) - 1 and all(len(o) >= min_proofs for o in owned):
            return PathResult("path", nodes, [sorted(o) for o in owned], tried, cost)
    return PathResult("no_clean_path", [], [], tried)


# ------------------------------------------------------------------------------- KSEI ownership (SYS-351)
OWN_KIND_CODES = {"controller": 1, "affiliate": 2, "holder": 3}      # custodian is never stored
OWN_KIND_NAMES = {v: k for k, v in OWN_KIND_CODES.items()}
OWN_COST = 0.05                    # below HOP_COST, so an ownership hop is cheaper than any news hop
OWN_MAX_ISSUERS = 15               # a holder of more issuers is never a middle node


def date_to_int(d) -> int:
    return d.year * 10000 + d.month * 100 + d.day


def int_to_iso(v: int) -> str:
    v = int(v)
    return "%04d-%02d-%02d" % (v // 10000, v // 100 % 100, v % 100)


class Ownership:
    """The latest KSEI snapshot as a graph: rows holder -> issuer with stake, kind (controller / affiliate / holder)
    and as_of; `ent_id` / `ent_type` give the type of every entity the rows name (ksei.npz)."""
    ARRAYS = ("holder", "issuer", "stake", "kind", "as_of", "ent_id", "ent_type")

    def __init__(self, holder, issuer, stake, kind, as_of, ent_id, ent_type):
        self.holder = np.asarray(holder, dtype=np.int64)
        self.issuer = np.asarray(issuer, dtype=np.int64)
        self.stake = np.asarray(stake, dtype=np.float32)
        self.kind = np.asarray(kind, dtype=np.uint8)
        self.as_of = np.asarray(as_of, dtype=np.int32)
        self.ent_id = np.asarray(ent_id, dtype=np.int64)
        self.ent_type = np.asarray(ent_type, dtype=np.uint8)
        self._adj: Optional[Dict[int, List[Tuple[int, int]]]] = None
        self._issuers: Dict[int, int] = {}

    def __len__(self) -> int:
        return len(self.holder)

    def _graph(self) -> Dict[int, List[Tuple[int, int]]]:
        if self._adj is None:
            adj: Dict[int, List[Tuple[int, int]]] = {}
            for row, (h, i, k) in enumerate(zip(self.holder.tolist(), self.issuer.tolist(), self.kind.tolist())):
                if k not in OWN_KIND_NAMES or h == i:
                    continue
                adj.setdefault(h, []).append((i, row))
                adj.setdefault(i, []).append((h, row))
                self._issuers[h] = self._issuers.get(h, 0) + 1
            self._adj = adj
        return self._adj

    def neighbors(self, entity_id: int) -> List[Tuple[int, int]]:
        """(other entity, row) for every ownership row the entity is in."""
        return self._graph().get(int(entity_id), [])

    def middle_ok(self, entity_id: int) -> bool:
        """False for a holder of more than OWN_MAX_ISSUERS issuers."""
        self._graph()
        return self._issuers.get(int(entity_id), 0) <= OWN_MAX_ISSUERS

    def type_code(self, entity_id: int) -> Optional[int]:
        i = int(np.searchsorted(self.ent_id, entity_id))
        return int(self.ent_type[i]) if i < len(self.ent_id) and int(self.ent_id[i]) == entity_id else None

    def row_info(self, row: int) -> dict:
        return {"holder": int(self.holder[row]), "issuer": int(self.issuer[row]),
                "stake_pct": round(float(self.stake[row]), 4), "holder_kind": OWN_KIND_NAMES[int(self.kind[row])],
                "as_of": int_to_iso(self.as_of[row])}

    def arrays(self) -> Dict[str, np.ndarray]:
        return {k: getattr(self, k) for k in self.ARRAYS}

    def save(self, path) -> None:
        _write_npz(Path(path), self.arrays())

    @classmethod
    def load(cls, path) -> "Ownership":
        with np.load(path, allow_pickle=False) as z:
            return cls(*[z[k] for k in cls.ARRAYS])


def load_ownership(path) -> Optional[Ownership]:
    return Ownership.load(path) if Path(path).exists() else None


# ------------------------------------------------------------------------------------ strict hidden paths (SYS-351)
class StrictHop(NamedTuple):
    kind: str                         # "news" | "ownership"
    proofs: List[Tuple[int, int]]     # news: the hop's exclusive naming articles (sitemap_id, outlet code), newest first
    own_row: int = -1                 # ownership: the row in `Ownership`


class StrictPath(NamedTuple):
    status: str                       # "direct" | "path" | "no_clean_path"
    nodes: List[int]                  # entity ids from A to Z
    hops: List[StrictHop]
    tried: int = 0
    cost: float = 0.0


_NEWS, _OWN = 0, 1


class _StrictIndex:
    """What a strict search needs from a window, built once per (window, ownership): the provable news edges as a CSR
    over node indices with their costs, the ownership rows over the same index space (a KSEI entity that is not a node
    of the window gets an extra index after the window's nodes), and which nodes may be a middle stepping stone."""

    def __init__(self, net: GeneralNetwork, own: Optional[Ownership]):
        n = len(net.entity_id)
        self.n = n
        src = np.repeat(np.arange(n, dtype=np.int64), np.diff(net.indptr))
        pos = np.nonzero(net.provable())[0]
        dst = net.dst[pos].astype(np.int64)
        self.pdst, self.ppos = dst, pos
        self.pcost = (-np.log(np.maximum(net.npmi[pos].astype(np.float64), MIN_NPMI_COST)) + HOP_COST
                      + HUB_COST * (np.log1p(net.degree[src[pos]].astype(np.float64))
                                    + np.log1p(net.degree[dst].astype(np.float64))))
        self.pindptr = np.zeros(n + 1, dtype=np.int64)
        np.cumsum(np.bincount(src[pos], minlength=n), out=self.pindptr[1:])
        extra = np.zeros(0, dtype=np.int64)
        self.own_adj: Dict[int, List[Tuple[int, int]]] = {}
        types = list(net.type.tolist())
        mid = [not m for m in net.mega.tolist()]
        self.extra_index: Dict[int, int] = {}
        if own is not None and len(own):
            ents = own.ent_id
            at = np.minimum(np.searchsorted(net.entity_id, ents), max(n - 1, 0))
            in_net = (net.entity_id[at] == ents) if n else np.zeros(len(ents), dtype=bool)
            extra = ents[~in_net]
            self.extra_index = {int(e): n + k for k, e in enumerate(extra.tolist())}
            types += [int(t) for t in own.ent_type[~in_net].tolist()]
            mid += [True] * len(extra)

            def index(eid: int) -> int:
                i = net.index_of(eid)
                return i if i is not None else self.extra_index[eid]

            for row, (h, i, k) in enumerate(zip(own.holder.tolist(), own.issuer.tolist(), own.kind.tolist())):
                if k in OWN_KIND_NAMES and h != i:
                    ih, ii = index(h), index(i)
                    self.own_adj.setdefault(ih, []).append((ii, row))
                    self.own_adj.setdefault(ii, []).append((ih, row))
            for eid in own.holder.tolist():
                if not own.middle_ok(eid):
                    mid[index(eid)] = False
        self.ids = np.concatenate([net.entity_id, extra]).astype(np.int64)
        loc = TYPE_CODES["LOCATION"]
        self.mid = [ok and t != loc for ok, t in zip(mid, types)]
        self._mid_csr: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]] = None

    def mid_csr(self) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(indptr, indices, costs) of the links between two middle-capable nodes, built on the first use (SYS-357)."""
        if self._mid_csr is None:
            size, mid = len(self.ids), np.array(self.mid, dtype=bool)
            own = [(u, v) for u, links in self.own_adj.items() for v, _row in links]
            src = np.concatenate([np.repeat(np.arange(self.n, dtype=np.int64), np.diff(self.pindptr)),
                                  np.array([u for u, _ in own], dtype=np.int64)])
            dst = np.concatenate([self.pdst, np.array([v for _, v in own], dtype=np.int64)])
            cost = np.concatenate([self.pcost, np.full(len(own), OWN_COST)])
            keep = mid[src] & mid[dst]
            src, dst, cost = src[keep], dst[keep], cost[keep]
            order = np.lexsort((cost, dst, src))
            src, dst, cost = src[order], dst[order], cost[order]
            first = np.ones(len(src), dtype=bool)        # an ownership row and a news link of one pair: the cheaper
            first[1:] = (src[1:] != src[:-1]) | (dst[1:] != dst[:-1])
            indptr = np.zeros(size + 1, dtype=np.int64)
            np.cumsum(np.bincount(src[first], minlength=size), out=indptr[1:])
            self._mid_csr = (indptr, dst[first], cost[first])
        return self._mid_csr


class _StrictGraph:
    """One search over a `_StrictIndex`: neighbour lists are built lazily and kept for the Yen spur searches."""

    def __init__(self, net: GeneralNetwork, own: Optional[Ownership]):
        self.net, self.own = net, own
        cached = net._strict
        if cached is None or cached[0] is not own:
            cached = net._strict = (own, _StrictIndex(net, own))
        self.ix: _StrictIndex = cached[1]
        self._nb: Dict[int, Tuple[List[int], List[float], List[int]]] = {}
        self._togo: Dict[int, np.ndarray] = {}

    def index(self, eid: int) -> Optional[int]:
        i = self.net.index_of(eid)
        return i if i is not None else self.ix.extra_index.get(int(eid))

    def neighbors(self, u: int) -> Tuple[List[int], List[float], List[int]]:
        """(neighbour indices ascending, costs, refs) of node u; a ref >= 0 is a CSR position (news), < 0 is
        -(ownership row + 1). An ownership row replaces a news edge to the same node."""
        hit = self._nb.get(u)
        if hit is not None:
            return hit
        ix = self.ix
        if u < ix.n:
            lo, hi = int(ix.pindptr[u]), int(ix.pindptr[u + 1])
            vs, cs, rs = ix.pdst[lo:hi].tolist(), ix.pcost[lo:hi].tolist(), ix.ppos[lo:hi].tolist()
        else:
            vs, cs, rs = [], [], []
        extra = ix.own_adj.get(u)
        if extra:
            best = {v: (c, r) for v, c, r in zip(vs, cs, rs)}
            for v, row in extra:
                if v not in best or OWN_COST < best[v][0]:
                    best[v] = (OWN_COST, -(row + 1))
            vs = sorted(best)
            cs, rs = [best[v][0] for v in vs], [best[v][1] for v in vs]
        hit = self._nb[u] = (vs, cs, rs)
        return hit

    def edge(self, u: int, v: int) -> Tuple[float, int]:
        vs, cs, rs = self.neighbors(u)
        k = vs.index(v)
        return cs[k], rs[k]

    def to_go(self, dst: int) -> np.ndarray:
        """Per node, its distance to `dst` with nothing banned (inf when it cannot reach it): a lower bound of the
        distance left under any ban. One extra row of the matrix stands for `dst`, whose links are entered even when
        `dst` may not be a middle node."""
        hit = self._togo.get(dst)
        if hit is None:
            indptr, indices, costs = self.ix.mid_csr()
            size = len(indptr) - 1
            vs, cs, _rs = self.neighbors(dst)
            last = [(v, c) for v, c in zip(vs, cs) if self.ix.mid[v]]
            matrix = csr_matrix((np.concatenate([costs, [c for _, c in last]]),
                                 np.concatenate([indices, np.array([v for v, _ in last], dtype=np.int64)]),
                                 np.append(indptr, indptr[-1] + len(last))), shape=(size + 1, size + 1))
            hit = self._togo[dst] = dijkstra(matrix, indices=size)[:size]
            hit[dst] = 0.0
        return hit

    def path_cost(self, path: List[int]) -> float:
        return sum(self.edge(u, v)[0] for u, v in zip(path, path[1:]))


def _strict_shortest(g: _StrictGraph, src: int, dst: int, banned_nodes: frozenset = frozenset(),
                     banned_edges: frozenset = frozenset(),
                     only: Optional[Set[int]] = None) -> Optional[Tuple[float, List[int]]]:
    """Bidirectional Dijkstra over node indices; a mega-hub, a LOCATION or a holder of > OWN_MAX_ISSUERS issuers is
    only ever the first or the last node.

    `only` (SYS-357) limits the search to these nodes. Given every node of every cheapest route, the answer is the same
    one, ties included: nodes are read in (distance, side, node) order whatever else is in the heaps."""
    if src == dst:
        return None
    mid = g.ix.mid
    dist = ({src: 0.0}, {dst: 0.0})
    prev: Tuple[Dict[int, int], Dict[int, int]] = ({}, {})
    done: Tuple[Set[int], Set[int]] = (set(), set())
    heaps = ([(0.0, src)], [(0.0, dst)])
    ends = (dst, src)
    best, meet = math.inf, None
    while heaps[0] or heaps[1]:
        if only is None and not (heaps[0] and heaps[1]):
            break                   # one side has read all it can reach
        top0, top1 = (heap[0][0] if heap else math.inf for heap in heaps)
        if best < math.inf and top0 + top1 >= best:
            break
        side = 0 if top0 <= top1 else 1
        d, u = heapq.heappop(heaps[side])
        if u in done[side]:
            continue
        done[side].add(u)
        far, mine, other = ends[side], dist[side], dist[1 - side]
        vs, cs, _rs = g.neighbors(u)
        for v, cost in zip(vs, cs):
            if v != far and not mid[v]:
                continue
            if only is not None and v not in only:
                continue
            if banned_nodes and v in banned_nodes:
                continue
            if banned_edges and ((u, v) in banned_edges or (v, u) in banned_edges):
                continue
            nd = d + cost
            if nd < mine.get(v, math.inf):
                mine[v] = nd
                prev[side][v] = u
                heapq.heappush(heaps[side], (nd, v))
            if v in other and nd + other[v] < best:
                best, meet = nd + other[v], v
    if meet is None:
        return None
    left = [meet]
    while left[-1] != src:
        left.append(prev[0][left[-1]])
    left.reverse()
    right, node = [], meet
    while node != dst:
        node = prev[1][node]
        right.append(node)
    return best, left + right


_TIE = 1e-9                 # costs closer than this count as equal
_AIMED_LIMIT = 2000         # past this many nodes the bans have led the aimed search astray: search the plain way


def _strict_spur(g: _StrictGraph, src: int, dst: int, banned_nodes: frozenset = frozenset(),
                 banned_edges: frozenset = frozenset()) -> Optional[Tuple[float, List[int]]]:
    """`_strict_shortest`, reading far fewer nodes (SYS-357). Yen repeats the search under small bans, so an A* aimed
    by the unbanned distance to `dst` first finds the nodes of the cheapest routes, and the plain search then runs on
    those alone. A* does not pick the route itself: between equal costs it could pick another one."""
    togo, mid = g.to_go(dst), g.ix.mid
    dist = {src: 0.0}
    heap = [(0.0, 0.0, src)]
    closed: Dict[int, float] = {}
    best = math.inf
    while heap:
        estimate, d, u = heapq.heappop(heap)
        if estimate > best + _TIE:
            break
        if d > dist[u]:
            continue
        closed[u] = d
        if u == dst:
            best = d
            continue
        if len(closed) > _AIMED_LIMIT:
            return _strict_shortest(g, src, dst, banned_nodes, banned_edges)
        vs, cs, _rs = g.neighbors(u)
        for v, cost in zip(vs, cs):
            if (v != dst and not mid[v]) or v in banned_nodes or (u, v) in banned_edges or (v, u) in banned_edges:
                continue
            nd = d + cost
            if nd < dist.get(v, math.inf):
                left = togo.item(v)
                if left < math.inf:
                    dist[v] = nd
                    heapq.heappush(heap, (nd + left, nd, v))
    if best == math.inf:
        return None
    on_route, todo = {src, dst}, [dst]          # walk back from dst over every link that is on a cheapest route
    while todo:
        v = todo.pop()
        vs, cs, _rs = g.neighbors(v)
        for u, cost in zip(vs, cs):
            if (u != dst and u not in on_route and u in closed and closed[u] + cost <= closed[v] + _TIE
                    and (u, v) not in banned_edges and (v, u) not in banned_edges):
                on_route.add(u)
                todo.append(u)
    return _strict_shortest(g, src, dst, banned_nodes, banned_edges, only=on_route)


def _strict_candidates(g: _StrictGraph, src: int, dst: int, k: int = YEN_K):
    """Yen's k shortest loop-free paths over the strict graph, best first, one at a time."""
    first = _strict_spur(g, src, dst)
    if first is None:
        return
    accepted = [first]
    pool: List[Tuple[float, List[int]]] = []
    yield first
    searched: Dict[tuple, Optional[Tuple[float, List[int]]]] = {}       # the next round repeats most spur searches
    while len(accepted) < k:
        last = accepted[-1][1]
        for i in range(len(last) - 1):
            root = last[:i + 1]
            banned = frozenset((p[i], p[i + 1]) for _, p in accepted if p[:i + 1] == root and len(p) > i + 1)
            key = (last[i], frozenset(root[:-1]), banned)
            if key not in searched:
                searched[key] = _strict_spur(g, last[i], dst, key[1], banned)
            spur = searched[key]
            if spur is None:
                continue
            total = root[:-1] + spur[1]
            cand = (g.path_cost(total), total)
            if all(cand[1] != c[1] for c in pool) and all(cand[1] != a[1] for a in accepted):
                pool.append(cand)
        if not pool:
            break
        pool.sort(key=lambda c: (c[0], c[1]))
        accepted.append(pool.pop(0))
        yield accepted[-1]


def _strict_hops(g: _StrictGraph, nodes: List[int]) -> Optional[List[StrictHop]]:
    """The proven hops of a route (node indices), or None when a news hop lacks 2 exclusive naming articles from
    2 outlets. An article that is a proof of two hops is exclusive to neither."""
    raw = []
    for u, v in zip(nodes, nodes[1:]):
        _cost, ref = g.edge(u, v)
        raw.append(("news", ref, g.net.pool_at(ref)) if ref >= 0 else ("ownership", -ref - 1, []))
    owned = exclusive_proofs([{s for s, _ in pool} for _, _, pool in raw])
    hops: List[StrictHop] = []
    for (kind, ref, pool), mine in zip(raw, owned):
        if kind == "ownership":
            hops.append(StrictHop("ownership", [], ref))
            continue
        proofs = [(s, o) for s, o in pool if s in mine]
        if len(proofs) < MIN_PROOFS or len({o for _, o in proofs}) < MIN_OUTLETS:
            return None
        hops.append(StrictHop("news", proofs))
    return hops


def find_strict_path(net: GeneralNetwork, a: int, z: int, own: Optional[Ownership] = None,
                     k: int = YEN_K) -> StrictPath:
    """The cheapest route a -> z whose every hop is proven: a KSEI ownership row, or >= 2 articles from >= 2 outlets
    that name both ends and that no other hop uses. Else "no_clean_path". A mega-hub, a LOCATION and a holder of
    more than OWN_MAX_ISSUERS issuers may be a or z, never a middle node. Needs a window with evidence arrays."""
    g = _StrictGraph(net, own)
    ia, iz = g.index(int(a)), g.index(int(z))
    if ia is None or iz is None or ia == iz:
        return StrictPath("no_clean_path", [], [])
    ids = g.ix.ids
    vs, cs, _rs = g.neighbors(ia)
    if iz in vs:
        hops = _strict_hops(g, [ia, iz])
        if hops is not None:
            return StrictPath("direct", [int(a), int(z)], hops, 0, cs[vs.index(iz)])
    tried = 0
    for cost, nodes in _strict_candidates(g, ia, iz, k):
        tried += 1
        hops = _strict_hops(g, nodes)
        if hops is not None and len(nodes) > 2:
            return StrictPath("path", [int(ids[i]) for i in nodes], hops, tried, cost)
    return StrictPath("no_clean_path", [], [], tried)


# ------------------------------------------------------------------------------------------------ database
def open_readonly(connect: Callable):
    """Open a connection whose session is read-only with JIT off; the only place a connection is opened."""
    conn = connect()
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    cur.execute("SET jit = off")
    cur.close()
    conn.autocommit = False
    return conn


class PostgresProofSource:
    """`proofs` for find_path: one batched read-only query per path over idx_mentions_entity_posted."""

    def __init__(self, conn, shielded: Iterable[int] = (), cap: int = 200):
        self.conn, self.shielded, self.cap = conn, set(shielded), cap

    def __call__(self, nodes: List[int]) -> List[Set[int]]:
        us, vs = nodes[:-1], nodes[1:]
        sql = ("SELECT h.i, m.sitemap_id FROM unnest(%s::bigint[], %s::bigint[]) WITH ORDINALITY AS h(u, v, i) "
               "CROSS JOIN LATERAL (SELECT a.sitemap_id FROM entity_mentions a WHERE a.entity_id = h.u "
               "AND EXISTS (SELECT 1 FROM entity_mentions b WHERE b.sitemap_id = a.sitemap_id AND b.entity_id = h.v) "
               "ORDER BY a.posted_at DESC LIMIT %s) m")
        out: List[Set[int]] = [set() for _ in us]
        with self.conn.cursor() as cur:
            cur.execute("SET LOCAL jit = off")
            cur.execute(sql, (us, vs, self.cap))
            for i, sid in cur.fetchall():
                if int(sid) not in self.shielded:
                    out[int(i) - 1].add(int(sid))
        self.conn.rollback()
        return out


def read_manifest(directory) -> Optional[dict]:
    path = Path(directory) / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
