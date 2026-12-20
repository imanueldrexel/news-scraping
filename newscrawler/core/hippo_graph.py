"""Compact sparse HippoRAG graph artifact, trigger gate, 10-step node-specificity PPR, and path builder (SYS-339, ADR-052)."""
from __future__ import annotations

import logging
import math
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np
from scipy import sparse

from newscrawler.core.clean_graph import CLEAN_ENTITY_TYPES, GraphNode, is_clean_node, load_credited_source_names
from newscrawler.core.entity_normalizer import EntityNormalizer

logger = logging.getLogger(__name__)

HIPPO_GRAPH_PATH = Path("data/hippo_graph.npz")
HIPPORAG_MIN_BRIDGE_COSINE = 0.45
HIPPORAG_PPR_STEPS = 10
HIPPORAG_PPR_ALPHA = 0.85
HIPPORAG_MIN_COMENTION_NPMI = 0.2
HIPPORAG_MIN_COMENTION_ARTICLES = 3
HIPPORAG_RRF_K = 60

MULTIHOP_RELATION_CUES: Tuple[str, ...] = (
    "terkait",
    "afiliasi",
    "pengendali",
    "anak usaha",
    "grup",
    "hubungan",
    "dampak ke",
    "pemegang saham",
    "tidak langsung",
    "dikendalikan",
    "kepemilikan",
    "induk usaha",
    "entitas anak",
    "konglomerasi",
    "kaitan",
    "terhubung",
)

_CUE_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(c) for c in MULTIHOP_RELATION_CUES) + r")\b",
    re.IGNORECASE,
)

# Sentence-initial Indonesian question words excluded from proper-noun span counting
_QUESTION_STARTERS: Set[str] = {
    "apa", "apakah", "siapa", "siapakah", "bagaimana", "berapa", "berapakah",
    "kapan", "mengapa", "kenapa", "dimana", "mengenai", "jelaskan", "sebutkan",
    "bandingkan", "daftar", "berita", "kinerja", "perkembangan", "bagaimanakah",
}

_PROPER_SPAN_RE = re.compile(
    r"\b(?:[A-Z]{3,5}|[A-Z][a-zA-Z0-9&.-]+(?:\s+[A-Z][a-zA-Z0-9&.-]+){0,4})\b"
)
_WORD_RE = re.compile(r"[a-z0-9]+")
_UPPER_TICKER_RE = re.compile(r"\b[A-Z]{4}\b")
_LEGAL_STRIP_RE = re.compile(r"\b(?:pt|tbk|persero|cv|ud|perum|ltd|pte|inc|corp|limited|holdings?)\b")

_NORMALIZER = EntityNormalizer()


class KseiEdge(NamedTuple):
    holder_id: int
    target_id: int
    stake_pct: float
    holder_kind: str = "holder"


class ComentionEdge(NamedTuple):
    entity_a: int
    entity_b: int
    npmi: float
    n_articles: int


class WeffEdge(NamedTuple):
    holder_id: int
    target_id: int
    direct_pct: float
    effective_pct: float
    hop_count: int
    path: Tuple[int, ...] = ()


def hipporag_enabled() -> bool:
    """Feature flag checked at runtime so rollback needs zero code changes."""
    return os.getenv("HIPPORAG_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off", "")


def has_multihop_cue(query: str) -> bool:
    """True when the query contains an Indonesian multi-hop ownership/policy relation cue."""
    return bool(_CUE_RE.search(query or ""))


def _candidate_entity_spans(query: str) -> List[str]:
    """Fast zero-load proper-noun / ticker span counter for the single-hop pre-gate."""
    if not query:
        return []
    spans: List[str] = []
    seen: Set[str] = set()
    for idx, match in enumerate(_PROPER_SPAN_RE.finditer(query)):
        raw = match.group(0).strip()
        words = raw.split()
        # Strip leading question starter when at the very start of the query
        if idx == 0 and match.start() == 0 and words and words[0].casefold() in _QUESTION_STARTERS:
            words = words[1:]
        if not words:
            continue
        cleaned = " ".join(words)
        key = cleaned.casefold()
        if len(key) < 2 or key in _QUESTION_STARTERS or key in seen:
            continue
        seen.add(key)
        spans.append(cleaned)
    return spans


def might_trigger_hipporag(query: str) -> bool:
    """Zero-load pre-gate: True iff the query has a multi-hop cue or >= 2 proper-noun/ticker spans.

    Single-hop queries return False immediately without loading `hippo_graph.npz` (0 ms overhead).
    """
    if not query or not query.strip():
        return False
    if has_multihop_cue(query):
        return True
    return len(_candidate_entity_spans(query)) >= 2


def _norm_key(name: str) -> str:
    return " ".join(_WORD_RE.findall(_NORMALIZER.normalize(name or "").casefold()))


def _short_alias(name: str) -> str:
    norm = _norm_key(name)
    stripped = " ".join(_LEGAL_STRIP_RE.sub(" ", norm).split())
    return stripped if len(stripped) >= 4 else ""


def _pack_strings(strings: Sequence[str]) -> Tuple[np.ndarray, np.ndarray]:
    """Pack variable-length UTF-8 strings into compact (bytes, int32 offsets) arrays."""
    encoded = [s.encode("utf-8") for s in strings]
    offsets = np.empty(len(encoded) + 1, dtype=np.int32)
    offsets[0] = 0
    pos = 0
    for i, b in enumerate(encoded):
        pos += len(b)
        offsets[i + 1] = pos
    buf = np.frombuffer(b"".join(encoded), dtype=np.uint8).copy()
    return buf, offsets


def _unpack_strings(buf: np.ndarray, offsets: np.ndarray) -> List[str]:
    raw = buf.tobytes()
    return [raw[int(offsets[i]):int(offsets[i + 1])].decode("utf-8") for i in range(len(offsets) - 1)]


def rrf_merge(
    baseline_hits: Sequence[dict],
    bridge_hits: Sequence[dict],
    *,
    k_rrf: int = HIPPORAG_RRF_K,
    top_k: int = 5,
    bridge_weight: float = 1.0,
) -> List[dict]:
    """Deterministic Reciprocal Rank Fusion merging baseline hybrid hits and verified bridge chunks."""
    scores: Dict[int, float] = {}
    by_sid: Dict[int, dict] = {}
    order_hint: Dict[int, Tuple[int, int]] = {}

    for rank, hit in enumerate(baseline_hits, 1):
        sid = hit.get("sitemap_id")
        if sid is None:
            continue
        scores[sid] = scores.get(sid, 0.0) + 1.0 / (k_rrf + rank)
        by_sid[sid] = dict(hit)
        order_hint.setdefault(sid, (0, rank))

    for rank, hit in enumerate(bridge_hits, 1):
        sid = hit.get("sitemap_id")
        if sid is None:
            continue
        scores[sid] = scores.get(sid, 0.0) + bridge_weight / (k_rrf + rank)
        if sid not in by_sid:
            merged = dict(hit)
            merged.setdefault("origin", "hippo_bridge")
            by_sid[sid] = merged
            order_hint.setdefault(sid, (1, rank))
        else:
            # Preserve higher semantic score if bridge chunk matched better
            by_sid[sid]["semantic_score"] = max(
                float(by_sid[sid].get("semantic_score", 0.0)),
                float(hit.get("semantic_score", 0.0)),
            )

    ranked_sids = sorted(
        by_sid.keys(),
        key=lambda sid: (-scores[sid], order_hint[sid], sid),
    )
    out: List[dict] = []
    for sid in ranked_sids[:top_k]:
        item = by_sid[sid]
        item["rrf_score"] = scores[sid]
        out.append(item)
    return out


class HippoGraph:
    """Compact sparse graph for 10-step node-specificity PPR and deterministic KSEI path extraction."""

    def __init__(
        self,
        entity_ids: np.ndarray,
        names: List[str],
        tickers_map: Dict[int, str],
        transition_t: sparse.csr_matrix,
        node_specificity: np.ndarray,
        ksei_src: np.ndarray,
        ksei_dst: np.ndarray,
        ksei_pct: np.ndarray,
        weff_src: np.ndarray,
        weff_dst: np.ndarray,
        weff_pct: np.ndarray,
        weff_hop: np.ndarray,
    ):
        self.entity_ids = entity_ids
        self.names = names
        self.tickers_map = tickers_map  # node_idx -> uppercase ticker
        self.transition_t = transition_t  # column-stochastic transpose for fast (P^T @ r)
        self.node_specificity = node_specificity
        self.ksei_src = ksei_src
        self.ksei_dst = ksei_dst
        self.ksei_pct = ksei_pct
        self.weff_src = weff_src
        self.weff_dst = weff_dst
        self.weff_pct = weff_pct
        self.weff_hop = weff_hop

        self.n_nodes = int(len(entity_ids))
        self.id_to_idx: Dict[int, int] = {int(eid): i for i, eid in enumerate(entity_ids)}
        self.ticker_to_idx: Dict[str, int] = {t: i for i, t in tickers_map.items()}
        self.norm_to_idx: Dict[str, int] = {}
        for i, name in enumerate(names):
            nk = _norm_key(name)
            if nk and nk not in self.norm_to_idx:
                self.norm_to_idx[nk] = i
            sa = _short_alias(name)
            if sa and sa not in self.norm_to_idx:
                self.norm_to_idx[sa] = i

        # Fast KSEI adjacency for deterministic 1-to-2-hop path extraction
        self._ksei_out: Dict[int, List[Tuple[int, float]]] = defaultdict(list)
        self._ksei_in: Dict[int, List[Tuple[int, float]]] = defaultdict(list)
        for s, d, pct in zip(ksei_src, ksei_dst, ksei_pct):
            si, di, pf = int(s), int(d), float(pct)
            self._ksei_out[si].append((di, pf))
            self._ksei_in[di].append((si, pf))
        for adj in self._ksei_out.values():
            adj.sort(key=lambda x: (-x[1], x[0]))
        for adj in self._ksei_in.values():
            adj.sort(key=lambda x: (-x[1], x[0]))

        self._weff_pair: Dict[Tuple[int, int], Tuple[float, int]] = {}
        for s, d, pct, hop in zip(weff_src, weff_dst, weff_pct, weff_hop):
            self._weff_pair[(int(s), int(d))] = (float(pct), int(hop))

    @classmethod
    def build(
        cls,
        nodes: Iterable[GraphNode],
        ksei_edges: Iterable[KseiEdge],
        comention_edges: Iterable[ComentionEdge],
        weff_edges: Iterable[WeffEdge] = (),
        *,
        min_npmi: float = HIPPORAG_MIN_COMENTION_NPMI,
        min_articles: int = HIPPORAG_MIN_COMENTION_ARTICLES,
    ) -> "HippoGraph":
        """Build a clean-graph HippoGraph enforcing CLEAN_ENTITY_TYPES and hub-damped node specificity."""
        credited = load_credited_source_names()
        clean_nodes: Dict[int, GraphNode] = {}
        for node in nodes:
            if node.entity_type not in CLEAN_ENTITY_TYPES:
                continue
            if not is_clean_node(node, credited_names=credited):
                continue
            clean_nodes[int(node.entity_id)] = node

        # Collect valid edges and active entity IDs (only entities participating in >= 1 clean edge)
        edge_weights: Dict[Tuple[int, int], float] = defaultdict(float)
        ksei_clean: List[Tuple[int, int, float]] = []
        weff_clean: List[Tuple[int, int, float, int]] = []
        active_ids: Set[int] = set()

        for ke in ksei_edges:
            if (ke.holder_kind or "").strip().lower() == "custodian":
                continue
            h_id, t_id = int(ke.holder_id), int(ke.target_id)
            if h_id == t_id or h_id not in clean_nodes or t_id not in clean_nodes:
                continue
            pct = max(0.0, float(ke.stake_pct or 0.0))
            if pct <= 0.0:
                continue
            w = 1.0 + pct / 100.0
            edge_weights[(h_id, t_id)] += w
            edge_weights[(t_id, h_id)] += w * 0.85
            ksei_clean.append((h_id, t_id, pct))
            active_ids.add(h_id)
            active_ids.add(t_id)

        for we in weff_edges:
            h_id, t_id = int(we.holder_id), int(we.target_id)
            if h_id == t_id or h_id not in clean_nodes or t_id not in clean_nodes:
                continue
            pct = max(0.0, float(we.effective_pct or 0.0))
            if pct <= 0.0:
                continue
            weff_clean.append((h_id, t_id, pct, int(we.hop_count or 1)))
            if we.hop_count >= 2:
                w = 0.8 + pct / 100.0
                edge_weights[(h_id, t_id)] += w
                edge_weights[(t_id, h_id)] += w * 0.7
            active_ids.add(h_id)
            active_ids.add(t_id)

        for ce in comention_edges:
            if float(ce.npmi) < min_npmi or int(ce.n_articles) < min_articles:
                continue
            a_id, b_id = int(ce.entity_a), int(ce.entity_b)
            if a_id == b_id or a_id not in clean_nodes or b_id not in clean_nodes:
                continue
            w = float(ce.npmi) * min(1.0, math.log1p(int(ce.n_articles)) / math.log1p(20.0))
            edge_weights[(a_id, b_id)] += w
            edge_weights[(b_id, a_id)] += w
            active_ids.add(a_id)
            active_ids.add(b_id)

        sorted_ids = sorted(active_ids)
        id_to_idx = {eid: i for i, eid in enumerate(sorted_ids)}
        n = len(sorted_ids)

        entity_ids = np.array(sorted_ids, dtype=np.int64)
        names = [clean_nodes[eid].name for eid in sorted_ids]
        tickers_map: Dict[int, str] = {}
        for i, eid in enumerate(sorted_ids):
            t = (clean_nodes[eid].ticker or "").strip().upper()
            if t:
                tickers_map[i] = t

        if n == 0:
            empty_csr = sparse.csr_matrix((0, 0), dtype=np.float32)
            empty_i32 = np.empty(0, dtype=np.int32)
            empty_f32 = np.empty(0, dtype=np.float32)
            empty_i8 = np.empty(0, dtype=np.int8)
            return cls(
                entity_ids, names, tickers_map, empty_csr, empty_f32,
                empty_i32, empty_i32, empty_f32, empty_i32, empty_i32, empty_f32, empty_i8,
            )

        rows = np.empty(len(edge_weights), dtype=np.int32)
        cols = np.empty(len(edge_weights), dtype=np.int32)
        vals = np.empty(len(edge_weights), dtype=np.float32)
        deg = np.zeros(n, dtype=np.int32)
        for k, ((u, v), w) in enumerate(edge_weights.items()):
            ui = id_to_idx[u]
            vi = id_to_idx[v]
            rows[k] = ui
            cols[k] = vi
            vals[k] = float(w)
            deg[ui] += 1

        # Node specificity = 1 / log(1 + degree) so star-hubs cannot hijack PPR walks
        node_specificity = (1.0 / np.log1p(np.maximum(deg, 1).astype(np.float64))).astype(np.float32)

        # Weight outgoing transitions by destination node_specificity before row-normalizing
        weighted_vals = vals * node_specificity[cols]
        adj = sparse.csr_matrix((weighted_vals, (rows, cols)), shape=(n, n), dtype=np.float32)
        row_sums = np.asarray(adj.sum(axis=1)).ravel()
        inv_row = np.where(row_sums > 0.0, 1.0 / np.where(row_sums > 0.0, row_sums, 1.0), 0.0).astype(np.float32)
        p_mat = sparse.diags(inv_row) @ adj
        transition_t = p_mat.T.tocsr()

        ksei_src = np.array([id_to_idx[h] for h, _, _ in ksei_clean], dtype=np.int32)
        ksei_dst = np.array([id_to_idx[t] for _, t, _ in ksei_clean], dtype=np.int32)
        ksei_pct = np.array([p for _, _, p in ksei_clean], dtype=np.float32)

        weff_src = np.array([id_to_idx[h] for h, _, _, _ in weff_clean], dtype=np.int32)
        weff_dst = np.array([id_to_idx[t] for _, t, _, _ in weff_clean], dtype=np.int32)
        weff_pct = np.array([p for _, _, p, _ in weff_clean], dtype=np.float32)
        weff_hop = np.array([min(127, hop) for _, _, _, hop in weff_clean], dtype=np.int8)

        return cls(
            entity_ids=entity_ids,
            names=names,
            tickers_map=tickers_map,
            transition_t=transition_t,
            node_specificity=node_specificity,
            ksei_src=ksei_src,
            ksei_dst=ksei_dst,
            ksei_pct=ksei_pct,
            weff_src=weff_src,
            weff_dst=weff_dst,
            weff_pct=weff_pct,
            weff_hop=weff_hop,
        )

    def save(self, path: Path) -> Path:
        """Persist compact compressed .npz artifact (< 45 MB on disk)."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        name_bytes, name_offsets = _pack_strings(self.names)
        ticker_items = sorted(self.tickers_map.items())
        ticker_indices = np.array([idx for idx, _ in ticker_items], dtype=np.int32)
        ticker_bytes, ticker_offsets = _pack_strings([t for _, t in ticker_items])

        np.savez_compressed(
            path,
            entity_ids=self.entity_ids,
            name_bytes=name_bytes,
            name_offsets=name_offsets,
            ticker_indices=ticker_indices,
            ticker_bytes=ticker_bytes,
            ticker_offsets=ticker_offsets,
            tr_data=self.transition_t.data.astype(np.float32),
            tr_indices=self.transition_t.indices.astype(np.int32),
            tr_indptr=self.transition_t.indptr.astype(np.int32),
            tr_shape=np.array(self.transition_t.shape, dtype=np.int32),
            node_specificity=self.node_specificity.astype(np.float32),
            ksei_src=self.ksei_src,
            ksei_dst=self.ksei_dst,
            ksei_pct=self.ksei_pct,
            weff_src=self.weff_src,
            weff_dst=self.weff_dst,
            weff_pct=self.weff_pct,
            weff_hop=self.weff_hop,
        )
        return path

    @classmethod
    def load(cls, path: Path = HIPPO_GRAPH_PATH) -> Optional["HippoGraph"]:
        """Load `hippo_graph.npz` lazily; returns None gracefully when the file is absent."""
        path = Path(path)
        if not path.is_file():
            return None
        with np.load(path, allow_pickle=False) as z:
            entity_ids = z["entity_ids"].astype(np.int64, copy=True)
            names = _unpack_strings(z["name_bytes"], z["name_offsets"])
            ticker_indices = z["ticker_indices"]
            ticker_vals = _unpack_strings(z["ticker_bytes"], z["ticker_offsets"])
            tickers_map = {int(idx): val for idx, val in zip(ticker_indices, ticker_vals)}
            shape = tuple(int(x) for x in z["tr_shape"])
            transition_t = sparse.csr_matrix(
                (z["tr_data"].astype(np.float32, copy=True),
                 z["tr_indices"].astype(np.int32, copy=True),
                 z["tr_indptr"].astype(np.int32, copy=True)),
                shape=shape,
                dtype=np.float32,
            )
            node_specificity = z["node_specificity"].astype(np.float32, copy=True)
            return cls(
                entity_ids=entity_ids,
                names=names,
                tickers_map=tickers_map,
                transition_t=transition_t,
                node_specificity=node_specificity,
                ksei_src=z["ksei_src"].astype(np.int32, copy=True),
                ksei_dst=z["ksei_dst"].astype(np.int32, copy=True),
                ksei_pct=z["ksei_pct"].astype(np.float32, copy=True),
                weff_src=z["weff_src"].astype(np.int32, copy=True),
                weff_dst=z["weff_dst"].astype(np.int32, copy=True),
                weff_pct=z["weff_pct"].astype(np.float32, copy=True),
                weff_hop=z["weff_hop"].astype(np.int8, copy=True),
            )

    def resolve_entities(self, query: str) -> List[int]:
        """Resolve canonical entity IDs mentioned in `query` via ticker + longest n-gram match."""
        if not query or self.n_nodes == 0:
            return []
        matched_indices: List[int] = []
        seen: Set[int] = set()

        # 1. Exact 4-letter uppercase tickers (e.g. BRIS, BMRI, BBCA)
        for m in _UPPER_TICKER_RE.finditer(query):
            idx = self.ticker_to_idx.get(m.group(0))
            if idx is not None and idx not in seen:
                seen.add(idx)
                matched_indices.append(idx)

        # 2. Longest non-overlapping n-grams against normalized names & short aliases
        tokens = _WORD_RE.findall(_NORMALIZER.normalize(query).casefold())
        n_tok = len(tokens)
        used = [False] * n_tok
        for span in range(min(6, n_tok), 0, -1):
            for start in range(0, n_tok - span + 1):
                if any(used[start:start + span]):
                    continue
                phrase = " ".join(tokens[start:start + span])
                if span == 1 and (len(phrase) < 4 or phrase in _QUESTION_STARTERS):
                    continue
                idx = self.norm_to_idx.get(phrase)
                if idx is not None:
                    for pos in range(start, start + span):
                        used[pos] = True
                    if idx not in seen:
                        seen.add(idx)
                        matched_indices.append(idx)

        return [int(self.entity_ids[i]) for i in matched_indices]

    def should_trigger(self, query: str) -> Tuple[bool, List[int]]:
        """Trigger gate: True iff >= 2 canonical entities OR (relation cue and >= 1 canonical entity)."""
        if not might_trigger_hipporag(query):
            return False, []
        seeds = self.resolve_entities(query)
        if len(seeds) >= 2:
            return True, seeds
        if has_multihop_cue(query) and len(seeds) >= 1:
            return True, seeds
        return False, seeds

    def ppr(
        self,
        seed_entity_ids: Sequence[int],
        *,
        steps: int = HIPPORAG_PPR_STEPS,
        alpha: float = HIPPORAG_PPR_ALPHA,
        top_k: int = 15,
    ) -> List[Tuple[int, float]]:
        """Run fixed 10-step sparse power-iteration PPR damped by node specificity."""
        if self.n_nodes == 0:
            return []
        seed_indices = [self.id_to_idx[int(eid)] for eid in seed_entity_ids if int(eid) in self.id_to_idx]
        if not seed_indices:
            return []

        v = np.zeros(self.n_nodes, dtype=np.float32)
        for idx in seed_indices:
            v[idx] = float(self.node_specificity[idx])
        v_sum = float(v.sum())
        if v_sum <= 0.0:
            return []
        v /= v_sum

        r = v.copy()
        one_minus_a = np.float32(1.0 - alpha)
        alpha_f = np.float32(alpha)
        for _ in range(max(1, int(steps))):
            r = one_minus_a * v + alpha_f * (self.transition_t @ r)

        # Extra node-specificity damping on readout so star-hubs cannot dominate bridge ranking
        scored = r * self.node_specificity
        for idx in seed_indices:
            scored[idx] = 0.0

        nonzero = np.flatnonzero(scored > 0.0)
        if len(nonzero) == 0:
            return []
        if len(nonzero) > top_k:
            part = np.argpartition(scored[nonzero], -top_k)[-top_k:]
            top_indices = nonzero[part]
        else:
            top_indices = nonzero
        top_indices = sorted(top_indices, key=lambda i: (-float(scored[i]), int(self.entity_ids[i])))
        return [(int(self.entity_ids[i]), float(scored[i])) for i in top_indices[:top_k]]

    def _label(self, idx: int) -> str:
        name = self.names[idx]
        ticker = self.tickers_map.get(idx)
        if ticker and ticker not in name:
            return f"{name} ({ticker})"
        return name

    def extract_paths(
        self,
        seed_entity_ids: Sequence[int],
        bridge_entity_ids: Sequence[int],
        *,
        max_paths: int = 5,
    ) -> List[dict]:
        """Extract deterministic verified 1-to-2-hop KSEI ownership or co-mention paths ($0 LLM)."""
        seed_idx = [self.id_to_idx[int(e)] for e in seed_entity_ids if int(e) in self.id_to_idx]
        bridge_idx = [self.id_to_idx[int(e)] for e in bridge_entity_ids if int(e) in self.id_to_idx]
        if not seed_idx:
            return []

        bridge_set = set(bridge_idx)
        paths: List[dict] = []
        seen_keys: Set[Tuple[int, ...]] = set()

        # 1. Verified 2-hop KSEI chains: seed -> mid -> target (both mid and target in bridge_set or seed_set)
        for s in seed_idx:
            for mid, pct1 in self._ksei_out.get(s, ()):
                for tgt, pct2 in self._ksei_out.get(mid, ()):
                    if tgt == s or tgt == mid:
                        continue
                    if mid not in bridge_set and tgt not in bridge_set:
                        continue
                    key = (s, mid, tgt)
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    weff_info = self._weff_pair.get((s, tgt))
                    eff_pct = weff_info[0] if weff_info else round((pct1 / 100.0) * (pct2 / 100.0) * 100.0, 2)
                    text = (
                        f"{self._label(s)} -> {self._label(mid)} ({pct1:.2f}%) "
                        f"-> {self._label(tgt)} ({eff_pct:.2f}% efektif)"
                    )
                    paths.append(
                        {
                            "kind": "ksei",
                            "hops": 2,
                            "nodes": [int(self.entity_ids[s]), int(self.entity_ids[mid]), int(self.entity_ids[tgt])],
                            "labels": [self._label(s), self._label(mid), self._label(tgt)],
                            "effective_pct": round(eff_pct, 2),
                            "text": text,
                        }
                    )

        # Also check reverse 2-hop KSEI chains when the user seeded on the target issuer: holder -> mid -> seed
        for s in seed_idx:
            for mid, pct2 in self._ksei_in.get(s, ()):
                for holder, pct1 in self._ksei_in.get(mid, ()):
                    if holder == s or holder == mid:
                        continue
                    if mid not in bridge_set and holder not in bridge_set:
                        continue
                    key = (holder, mid, s)
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    weff_info = self._weff_pair.get((holder, s))
                    eff_pct = weff_info[0] if weff_info else round((pct1 / 100.0) * (pct2 / 100.0) * 100.0, 2)
                    text = (
                        f"{self._label(holder)} -> {self._label(mid)} ({pct1:.2f}%) "
                        f"-> {self._label(s)} ({eff_pct:.2f}% efektif)"
                    )
                    paths.append(
                        {
                            "kind": "ksei",
                            "hops": 2,
                            "nodes": [int(self.entity_ids[holder]), int(self.entity_ids[mid]), int(self.entity_ids[s])],
                            "labels": [self._label(holder), self._label(mid), self._label(s)],
                            "effective_pct": round(eff_pct, 2),
                            "text": text,
                        }
                    )

        # 2. Direct 1-hop KSEI edges if fewer than max_paths
        if len(paths) < max_paths:
            for s in seed_idx:
                for dst, pct in self._ksei_out.get(s, ()):
                    if dst not in bridge_set and dst not in seed_idx:
                        continue
                    key = (s, dst)
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    text = f"{self._label(s)} -> {self._label(dst)} ({pct:.2f}%)"
                    paths.append(
                        {
                            "kind": "ksei",
                            "hops": 1,
                            "nodes": [int(self.entity_ids[s]), int(self.entity_ids[dst])],
                            "labels": [self._label(s), self._label(dst)],
                            "effective_pct": round(pct, 2),
                            "text": text,
                        }
                    )

        paths.sort(key=lambda p: (-p["hops"], -float(p.get("effective_pct", 0.0)), p["nodes"]))

        # 3. Fallback to deterministic co-mention bridge path if no KSEI path found
        if not paths and bridge_idx:
            s0 = seed_idx[0]
            for b in bridge_idx[:max_paths]:
                if b == s0:
                    continue
                paths.append(
                    {
                        "kind": "comention",
                        "hops": 1,
                        "nodes": [int(self.entity_ids[s0]), int(self.entity_ids[b])],
                        "labels": [self._label(s0), self._label(b)],
                        "effective_pct": None,
                        "text": f"{self._label(s0)} <-> {self._label(b)} (ko-sebutan berita)",
                    }
                )

        return paths[:max_paths]
