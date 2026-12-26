#!/usr/bin/env python3
"""
SYS-345 (#718, ADR-055): build the general entity network, one npz per window.

    venv\\Scripts\\python.exe scripts/build_general_network.py --output data/general_network [--report]
        [--checkpoint DIR [--resume]]

Reads entity_mentions / sitemaps / entities (and person_org_affiliations when it has rows) through a read-only
session with JIT off; writes only files: <window>.npz for the 28 windows (Last 1..12m, 2y..16y, All time),
shielded.npz and manifest.json. No model, no LLM, no migration.

Two streaming passes over 30-day buckets, newest to oldest, anchored at the newest mention:
  1. shields + per-window marginals (kept articles per window, entity document frequencies);
  2. the pair counts: per bucket, sorted unique pair keys (int64) with a count (int32) and an outlet bitmask
     (uint64), merged into the cumulative arrays in place; a window is the cumulative state at its edge.
Windows are prefixes of the stream, so every window is finalised the moment its edge is reached.
Exit codes: 0 built, 1 failed.

SYS-350 (#724, ADR-056): when <output>/canon.npz exists (scripts/build_entity_canon.py), every article's entity ids are
mapped to their canonical ids before counting, so one person or company is one node and no edge joins an entity to
itself; the 12m-or-shorter windows then also carry self_edges_before / self_edges_after / nodes_folded. Without the
file the build is exactly the SYS-345 one.

SYS-351 (#725, ADR-056): with `names` (entity id -> names) a third streaming pass runs once the 28 windows are written and
pass two's pair state is freed: per pair of the windows' edges it records the articles whose headline or one stored
context_snippet names both ends (whole words, any alias; shielded and rich-list / stock-list / roundup / recap
headlines excluded): an `EvidenceState` of sorted edge keys with a count, an outlet mask and the newest EVIDENCE_SLOTS
articles (<= EVIDENCE_OUTLET_CAP per outlet). Each window is rewritten with them as its `ev_*` arrays, so the path
search needs no per-hop DB scan, and the RAM peak stays that of pass two (the edge set, not every co-mentioned pair,
is what the state holds). Pass three is a pure function of the windows and the stream, so a resumed build, whose
pass two restarts from a checkpoint, rewrites identical bytes. `ownership` (a gn.Ownership from `build_ownership`) is
written as ksei.npz. Without `names` the build is exactly the SYS-345 / SYS-350 one.
"""
import argparse
import hashlib
import json
import logging
import os
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core import entity_canon as ec  # noqa: E402
from newscrawler.core.clean_graph import is_ksei_person_guarded  # noqa: E402
from newscrawler.core import general_network as gn  # noqa: E402
from newscrawler.core.general_network import Article, GraphParams  # noqa: E402

logger = logging.getLogger("build_general_network")

BUCKET_DAYS = 30
CHUNK_KEYS = 400_000
FINALIZE_CHUNK = 250_000
HIGH = np.uint64(0xFFFFFFFF)
CANON_FILE = "canon.npz"
OWNERSHIP_FILE = "ksei.npz"
RAW_DAYS = 360                      # windows up to 12m also count what the unmapped network would have held
DEFAULT_CHECKPOINT_DAYS = tuple([360] + [365 * y for y in range(2, 17)])
NOISY_BRIDGES = (("Cipedak", "Marulitua Sijabat"), ("Medan", "Tanjung Pinang"), ("Tanjung Pinang", "Jawa"),
                 ("KPP Madya Banjarmasin", "Silmy Karim"), ("Aminuddin Ma'ruf", "Cipedak"))


# --------------------------------------------------------------------------------------------- sources
class InMemorySource:
    """Articles held in memory (tests, the naive reference): same interface as DbSource."""

    def __init__(self, articles: Sequence[Article], anchor: date):
        self.anchor = anchor
        self._by_age: Dict[int, List[Article]] = {}
        for a in sorted(articles, key=lambda x: x.sitemap_id):
            self._by_age.setdefault((anchor - a.posted_at).days, []).append(a)

    def max_age_days(self) -> int:
        return max(self._by_age) if self._by_age else 0

    def iter_articles(self, lo: int, hi: int, headline: bool = True, snippets: bool = False) -> Iterator[Article]:
        for age in range(lo, min(hi, self.max_age_days() + 1)):
            yield from self._by_age.get(age, ())


class DbSource:
    """entity_mentions streamed per bucket through a server-side cursor on a read-only, jit-off session."""

    ITERSIZE = 5000

    def __init__(self, conn):
        self.conn = conn
        with conn.cursor() as cur:
            cur.execute("SELECT max(posted_at), min(posted_at) FROM entity_mentions")
            newest, oldest = cur.fetchone()
        conn.rollback()
        self.anchor, self._oldest = newest, oldest

    def max_age_days(self) -> int:
        return (self.anchor - self._oldest).days

    def iter_articles(self, lo: int, hi: int, headline: bool = True, snippets: bool = False) -> Iterator[Article]:
        newest, oldest = self.anchor - timedelta(days=lo), self.anchor - timedelta(days=hi - 1)
        if headline:
            extra = (", array_agg(DISTINCT em.context_snippet) FILTER (WHERE em.context_snippet IS NOT NULL)"
                     if snippets else ", NULL")
            sql = ("SELECT em.sitemap_id, min(em.source), array_agg(DISTINCT em.entity_id), min(em.event_type), "
                   "min(s.headline)" + extra + " FROM entity_mentions em JOIN sitemaps s ON s.sitemap_id = em.sitemap_id "
                   "WHERE em.posted_at BETWEEN %s AND %s GROUP BY em.sitemap_id")
        else:
            sql = ("SELECT sitemap_id, min(source), array_agg(DISTINCT entity_id), NULL, NULL, NULL FROM entity_mentions "
                   "WHERE posted_at BETWEEN %s AND %s GROUP BY sitemap_id")
        with self.conn.cursor() as plain:
            plain.execute("SET LOCAL jit = off")
        cur = self.conn.cursor(name="gn_bucket_%d_%d" % (lo, hi))
        cur.itersize = self.ITERSIZE
        cur.execute(sql, (oldest, newest))
        for sid, source, ids, event_type, head, snips in cur:
            yield Article(int(sid), source or "", tuple(int(i) for i in ids), event_type, head or "", None,
                          tuple(snips or ()))
        cur.close()
        self.conn.rollback()


# ------------------------------------------------------------------------------------------ pair state
class PairState:
    """Cumulative pair counts: sorted int64 keys (a << 32 | b), int32 counts, uint64 outlet bitmasks."""

    def __init__(self):
        self.keys = np.zeros(0, dtype=np.int64)
        self.counts = np.zeros(0, dtype=np.int32)
        self.masks = np.zeros(0, dtype=np.uint64)

    def merge(self, keys: np.ndarray, counts: np.ndarray, masks: np.ndarray) -> None:
        """Add sorted unique `keys` in place: matches are added to, the rest are inserted."""
        if not len(keys):
            return
        if not len(self.keys):
            self.keys, self.counts, self.masks = keys.copy(), counts.astype(np.int32), masks.astype(np.uint64)
            return
        pos = np.searchsorted(self.keys, keys)
        clipped = np.minimum(pos, len(self.keys) - 1)
        match = (pos < len(self.keys)) & (self.keys[clipped] == keys)
        hit = pos[match]
        self.counts[hit] += counts[match].astype(np.int32)
        self.masks[hit] |= masks[match].astype(np.uint64)
        new = ~match
        if new.any():
            at = pos[new]
            self.keys = np.insert(self.keys, at, keys[new])
            self.counts = np.insert(self.counts, at, counts[new].astype(np.int32))
            self.masks = np.insert(self.masks, at, masks[new].astype(np.uint64))

    def __len__(self) -> int:
        return len(self.keys)


class EvidenceState:
    """Cumulative naming evidence per pair key (a << 32 | b), sorted: count (uint16), outlet mask (uint64) and the
    newest EVIDENCE_SLOTS articles (sitemap id int32, outlet code uint8), at most EVIDENCE_OUTLET_CAP per outlet.
    Buckets arrive newest first and each is merged highest sitemap id first, so the slots hold the newest articles."""
    K = gn.EVIDENCE_SLOTS
    CAP = gn.EVIDENCE_OUTLET_CAP
    FIELDS = ("keys", "cnt", "mask", "fill", "sid", "src")

    def __init__(self):
        self.keys = np.zeros(0, dtype=np.int64)
        self.cnt = np.zeros(0, dtype=np.uint16)
        self.mask = np.zeros(0, dtype=np.uint64)
        self.fill = np.zeros(0, dtype=np.uint8)
        self.sid = np.zeros((0, self.K), dtype=np.int32)
        self.src = np.zeros((0, self.K), dtype=np.uint8)

    def __len__(self) -> int:
        return len(self.keys)

    def merge(self, keys: np.ndarray, sids: np.ndarray, outlets: np.ndarray) -> None:
        """Add records (pair key, naming article, outlet code), one per pair and article, in any order."""
        if not len(keys):
            return
        order = np.lexsort((-np.asarray(sids, dtype=np.int64), np.asarray(keys, dtype=np.int64)))
        keys = np.asarray(keys, dtype=np.int64)[order]
        sids = np.asarray(sids, dtype=np.int64)[order]
        outlets = np.asarray(outlets, dtype=np.int64)[order]
        uk, start = np.unique(keys, return_index=True)
        end = np.append(start[1:], len(keys))
        pos = np.searchsorted(self.keys, uk)
        clipped = np.minimum(pos, max(len(self.keys) - 1, 0))
        match = (pos < len(self.keys)) & (self.keys[clipped] == uk) if len(self.keys) else np.zeros(len(uk), dtype=bool)
        if (~match).any():
            at = pos[~match]
            self.keys = np.insert(self.keys, at, uk[~match])
            self.cnt = np.insert(self.cnt, at, 0)
            self.mask = np.insert(self.mask, at, np.uint64(0))
            self.fill = np.insert(self.fill, at, 0)
            self.sid = np.insert(self.sid, at, -1, axis=0)
            self.src = np.insert(self.src, at, 0, axis=0)
            pos = np.searchsorted(self.keys, uk)
        for row, lo, hi in zip(pos.tolist(), start.tolist(), end.tolist()):
            self.cnt[row] = min(int(self.cnt[row]) + (hi - lo), 65535)
            bits = np.bitwise_or.reduce(np.uint64(1) << outlets[lo:hi].astype(np.uint64))
            self.mask[row] |= bits
            fill = int(self.fill[row])
            for sid, out in zip(sids[lo:hi].tolist(), outlets[lo:hi].tolist()):
                if fill >= self.K:
                    break
                if int(np.count_nonzero(self.src[row, :fill] == out)) >= self.CAP:
                    continue
                self.sid[row, fill], self.src[row, fill] = sid, out
                fill += 1
            self.fill[row] = fill

    def _row(self, key: int) -> Optional[int]:
        i = int(np.searchsorted(self.keys, key))
        return i if i < len(self.keys) and int(self.keys[i]) == int(key) else None

    def count(self, key: int) -> int:
        r = self._row(key)
        return 0 if r is None else int(self.cnt[r])

    def outlet_count(self, key: int) -> int:
        r = self._row(key)
        return 0 if r is None else int(np.bitwise_count(self.mask[r]))

    def slots(self, key: int) -> List[Tuple[int, int]]:
        r = self._row(key)
        if r is None:
            return []
        f = int(self.fill[r])
        return [(int(s), int(o)) for s, o in zip(self.sid[r, :f], self.src[r, :f])]

    def window_arrays(self, a: np.ndarray, b: np.ndarray) -> Dict[str, np.ndarray]:
        """The evidence of the edges (a[i], b[i]) as GeneralNetwork.from_arrays' per-edge arrays."""
        e = len(a)
        keys = (np.asarray(a, dtype=np.int64) << 32) | np.asarray(b, dtype=np.int64)
        if not e or not len(self.keys):
            return {"cnt": np.zeros(e, dtype=np.uint16), "out": np.zeros(e, dtype=np.uint8),
                    "ptr": np.zeros(e + 1, dtype=np.int64), "sid": np.zeros(0, dtype=np.int32),
                    "src": np.zeros(0, dtype=np.uint8)}
        pos = np.minimum(np.searchsorted(self.keys, keys), len(self.keys) - 1)
        found = self.keys[pos] == keys
        cnt = np.where(found, self.cnt[pos], 0).astype(np.uint16)
        out = np.where(found, np.bitwise_count(self.mask[pos]), 0).astype(np.uint8)
        fill = np.where(found, self.fill[pos], 0).astype(np.int64)
        take = np.arange(self.K)[None, :] < fill[:, None]
        return {"cnt": cnt, "out": out, "ptr": np.concatenate([[0], np.cumsum(fill)]).astype(np.int64),
                "sid": self.sid[pos][take].astype(np.int32), "src": self.src[pos][take].astype(np.uint8)}

    def arrays(self, prefix: str = "ev_") -> Dict[str, np.ndarray]:
        return {prefix + f: getattr(self, f) for f in self.FIELDS}

    @classmethod
    def from_arrays(cls, z, prefix: str = "ev_") -> "EvidenceState":
        st = cls()
        for f in cls.FIELDS:
            setattr(st, f, z[prefix + f])
        return st


# ------------------------------------------------------------------------------------------- planning
def bucket_edges(max_age: int, extra: Iterable[int]) -> List[int]:
    """Ages (days before the anchor) at which buckets start: every 30 days plus every window / checkpoint edge,
    ending one past the oldest day."""
    top = max_age + 1
    edges = {0, top}
    edges.update(range(BUCKET_DAYS, top, BUCKET_DAYS))
    edges.update(d for d in extra if 0 < d < top)
    return sorted(edges)


class TypeMap:
    """entity_id -> entity_type held as one uint8 per id (a 450k-entity dict costs ~90 MB, this ~1 MB)."""
    NAMES = {code: name for name, code in gn.TYPE_CODES.items()}

    def __init__(self, codes: np.ndarray):
        self.codes = codes

    def __len__(self) -> int:
        return int(np.count_nonzero(self.codes != 255))

    def get(self, entity_id: int, default: str = "") -> str:
        if 0 <= entity_id < len(self.codes) and self.codes[entity_id] != 255:
            return self.NAMES.get(int(self.codes[entity_id]), "OTHER")
        return default


def _type_codes(entity_types, size: int) -> np.ndarray:
    if isinstance(entity_types, TypeMap):
        out = np.full(size, gn.OTHER_TYPE, dtype=np.uint8)
        known = entity_types.codes[:size]
        out[:len(known)] = np.where(known == 255, gn.OTHER_TYPE, known)
        return out
    codes = np.full(size, gn.OTHER_TYPE, dtype=np.uint8)
    for e, t in entity_types.items():
        codes[e] = gn.TYPE_CODES.get(t, gn.OTHER_TYPE)
    return codes


# -------------------------------------------------------------------------------------------- pass one
def pass_one(source, edges: List[int], entity_types: Dict[int, str], params: GraphParams, size: int,
             canon: Optional[ec.Canon] = None, raw_snaps: Optional[Dict[int, np.ndarray]] = None):
    """Shields and marginals. Returns (shielded sorted ids, outlet names, {days: (n_kept, df_ids, df_cnt)}).
    With `canon`, ids are mapped first; `raw_snaps` then receives, per window edge up to RAW_DAYS, the unmapped
    document frequency of every id in the map (aligned with canon.alias_ids)."""
    window_edges = {d for _, d in gn.WINDOWS if d}
    df = np.zeros(size, dtype=np.int32)
    shielded: List[int] = []
    outlets = set()
    n_kept = 0
    snaps: Dict[int, Tuple[int, np.ndarray, np.ndarray]] = {}
    cmap = canon.as_dict() if canon is not None else None
    ridx = {int(a): i for i, a in enumerate(canon.alias_ids)} if canon is not None else {}
    rdf = np.zeros(len(ridx), dtype=np.int32)
    for lo, hi in zip(edges, edges[1:]):
        for art in source.iter_articles(lo, hi, headline=True):
            ids = sorted(set(art.entity_ids))
            raw_ids = ids
            if cmap is not None:
                ids = sorted({cmap.get(e, e) for e in ids})
            types = [entity_types.get(e, "") for e in ids]
            if gn.classify_article(art.headline, types, art.event_type):
                shielded.append(art.sitemap_id)
                continue
            outlets.add(art.source)
            n_kept += 1
            if cmap is not None and hi <= RAW_DAYS:
                for e in raw_ids:
                    j = ridx.get(e)
                    if j is not None:
                        rdf[j] += 1
            if ids and ids[-1] >= len(df):
                df = np.pad(df, (0, ids[-1] + 1 - len(df)))
            df[np.array(ids, dtype=np.int64)] += 1
        if hi in window_edges or hi == edges[-1]:
            keep = np.nonzero(df >= params.min_articles)[0]
            snaps[hi] = (n_kept, keep.astype(np.int32), df[keep].copy())
            if cmap is not None and raw_snaps is not None and hi <= RAW_DAYS:
                raw_snaps[hi] = rdf.copy()
    return np.array(sorted(shielded), dtype=np.int64), sorted(outlets), snaps


def _hub_flags(df_ids, df_cnt, n, is_loc, params: GraphParams) -> np.ndarray:
    return is_loc[df_ids] & (df_cnt >= params.hub_share * n)


def eligible_entities(snaps, window_days: Sequence[int], is_loc: np.ndarray, size: int, params: GraphParams):
    """Entities that can be in an edge of at least one window: df >= floor and not a hub there."""
    ok = np.zeros(size, dtype=bool)
    for days, (n, ids, cnt) in snaps.items():
        if n == 0:
            continue
        good = ~_hub_flags(ids, cnt, n, is_loc, params)
        ok[ids[good]] = True
    return ok


# -------------------------------------------------------------------------------------------- pass two
def _bucket_pairs(arts: List[Tuple[np.ndarray, int]]) -> Iterator[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Sorted unique pair keys with counts and OR-ed masks for a list of (sorted entity array, outlet bit)."""
    tri: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}
    keys: List[np.ndarray] = []
    masks: List[np.ndarray] = []
    size = 0

    def flush():
        k = np.concatenate(keys)
        m = np.concatenate(masks)
        order = np.argsort(k, kind="stable")
        k, m = k[order], m[order]
        start = np.concatenate([[True], k[1:] != k[:-1]])
        idx = np.nonzero(start)[0]
        counts = np.diff(np.append(idx, len(k))).astype(np.int32)
        return k[idx], counts, np.bitwise_or.reduceat(m, idx)

    for ids, bit in arts:
        m = len(ids)
        if m < 2:
            continue
        if m not in tri:
            tri[m] = np.triu_indices(m, 1)
        i, j = tri[m]
        keys.append((ids[i] << 32) | ids[j])
        masks.append(np.full(len(i), bit, dtype=np.uint64))
        size += len(i)
        if size >= CHUNK_KEYS:
            yield flush()
            keys, masks, size = [], [], 0
    if size:
        yield flush()


def _popcount(masks: np.ndarray) -> np.ndarray:
    return np.bitwise_count(masks).astype(np.uint8)


def alias_table(names, eligible: np.ndarray, canon: Optional[ec.Canon], size: int) -> Dict[int, Tuple[str, ...]]:
    """canonical entity id -> the folded names that count as naming it (its own and those of every alias folded into
    it). `names` is {entity id: [names]} or a callable taking the wanted raw ids (a read-only DB query)."""
    raw_names = names
    if callable(names):
        wanted = np.nonzero(eligible)[0]
        if canon is not None and len(canon):
            members = canon.alias_ids[canon.alias_ids < size]
            wanted = np.union1d(wanted, members[eligible[canon.map_array(members)]])
        raw_names = names(wanted)
    table: Dict[int, set] = {}
    for rid, lst in raw_names.items():
        cid = canon.map(int(rid)) if canon is not None else int(rid)
        if not (0 <= cid < size and eligible[cid]):
            continue
        for name in ([lst] if isinstance(lst, str) else lst):
            folded = gn.fold_text(name)
            if len(folded.strip()) >= gn.MIN_ALIAS_CHARS:
                table.setdefault(cid, set()).add(folded)
    return {c: tuple(sorted(v)) for c, v in table.items()}


def named_pairs(art: Article, ids: Sequence[int], aliases: Dict[int, Tuple[str, ...]]) -> List[Tuple[int, int]]:
    """The pairs of `ids` (ascending) that one text of the article names together: its headline or one snippet.
    A rich-list / stock-list / roundup / recap headline makes the whole article no evidence."""
    if gn.is_listicle_headline(art.headline):
        return []
    found = set()
    for text in [art.headline] + [t for t in art.snippets if t]:
        folded = gn.fold_text(text)
        named = [e for e in ids if e in aliases and gn.names_in(folded, aliases[e])]
        for i, x in enumerate(named):
            for y in named[i + 1:]:
                found.add((x, y))
    return sorted(found)


def finalize_window(name: str, days: int, state: PairState, snap, is_loc: np.ndarray, type_codes: np.ndarray,
                    params: GraphParams, affiliations: Sequence[Tuple[int, int, float, int]] = ()):
    """The window's network and its manifest entry from the cumulative pair state at its edge."""
    n, df_ids, df_cnt = snap
    stats = {"days": days, "n_articles": int(n)}
    size = len(type_codes)
    df = np.zeros(size, dtype=np.int64)
    df[df_ids] = df_cnt
    hub = np.zeros(size, dtype=bool)
    if n:
        hub[df_ids[_hub_flags(df_ids, df_cnt, n, is_loc, params)]] = True
    ea, eb, en, eo, ev = [], [], [], [], []
    for lo in range(0, len(state), FINALIZE_CHUNK):          # small slices keep the int64 temporaries under the RAM cap
        k = state.keys[lo:lo + FINALIZE_CHUNK]
        c = state.counts[lo:lo + FINALIZE_CHUNK]
        m = state.masks[lo:lo + FINALIZE_CHUNK]
        a = (k >> 32).astype(np.int64)
        b = (k & 0xFFFFFFFF).astype(np.int64)
        pc = _popcount(m)
        ok = (c >= params.min_articles) & (pc >= params.min_outlets) & ~hub[a] & ~hub[b]
        if not ok.any():
            continue
        a, b, c, pc = a[ok], b[ok], c[ok], pc[ok]
        v = gn.npmi_values(c, df[a], df[b], n)
        good = v >= params.npmi_min
        ea.append(a[good]); eb.append(b[good]); en.append(c[good]); eo.append(pc[good]); ev.append(v[good])
    cat = lambda xs, dt: np.concatenate(xs).astype(dt) if xs else np.zeros(0, dtype=dt)  # noqa: E731
    a, b = cat(ea, np.int64), cat(eb, np.int64)
    cnt, outl, val = cat(en, np.int32), cat(eo, np.uint8), cat(ev, np.float64)
    if affiliations:
        have = set(zip(a.tolist(), b.tolist()))
        extra = [(p, o, conf, ev_n) for p, o, conf, ev_n in affiliations
                 if p != o and df[p] >= params.min_articles and df[o] >= params.min_articles
                 and (min(p, o), max(p, o)) not in have]
        if extra:
            a = np.concatenate([a, [min(e[0], e[1]) for e in extra]]).astype(np.int64)
            b = np.concatenate([b, [max(e[0], e[1]) for e in extra]]).astype(np.int64)
            cnt = np.concatenate([cnt, [e[3] for e in extra]]).astype(np.int32)
            outl = np.concatenate([outl, np.zeros(len(extra), dtype=np.uint8)])
            val = np.concatenate([val, [e[2] for e in extra]])
    ids = np.unique(np.concatenate([a, b])) if len(a) else np.zeros(0, dtype=np.int64)
    ai, bi = np.searchsorted(ids, a), np.searchsorted(ids, b)
    deg = np.bincount(np.concatenate([ai, bi]), minlength=len(ids))
    mega = (df[ids] >= params.mega_share * max(n, 1)) if len(ids) else np.zeros(0, dtype=bool)
    if len(ids) >= params.mega_min_nodes:
        mega |= deg >= np.percentile(deg, params.mega_degree_pct)
    npmi16 = val.astype(np.float16)
    keep = ~(mega[ai] | mega[bi])
    free = np.nonzero(~mega)[0]
    remap = np.full(len(ids), -1, dtype=np.int64)
    remap[free] = np.arange(len(free))
    labels, q = gn.louvain_csr(len(free), remap[ai[keep]], remap[bi[keep]], npmi16[keep].astype(np.float64),
                               params.seed)
    cluster = np.full(len(ids), -1, dtype=np.int32)
    cluster[free] = labels
    net = gn.GeneralNetwork.from_arrays(ids, type_codes[ids], ai, bi, npmi16, cnt, outl, mega.astype(np.uint8), cluster)
    stats.update(nodes=int(len(ids)), edges=int(len(a)), mega_hubs=int(mega.sum()),
                 communities=int(labels.max() + 1) if len(labels) else 0, louvain_q=round(q, 6))
    return net, stats


def peak_mb() -> float:
    try:
        import psutil
        info = psutil.Process().memory_info()
        return round(getattr(info, "peak_wset", info.rss) / 1048576.0, 1)
    except Exception:  # noqa: BLE001
        return 0.0


def map_affiliations(affiliations: Sequence[Tuple[int, int, float, int]], canon: Optional[ec.Canon]):
    """Affiliation rows on canonical ids: a row whose two ends fold together is dropped, duplicates keep the best."""
    if canon is None:
        return list(affiliations)
    best: Dict[Tuple[int, int], Tuple[float, int]] = {}
    for p, o, conf, n in affiliations:
        p, o = canon.map(int(p)), canon.map(int(o))
        if p != o:
            old = best.get((p, o))
            best[(p, o)] = (max(conf, old[0]), max(n, old[1])) if old else (conf, n)
    return [(p, o, conf, n) for (p, o), (conf, n) in sorted(best.items())]


def raw_window_stats(raw_state: PairState, snap, rdf: np.ndarray, canon: ec.Canon, is_loc: np.ndarray,
                     params: GraphParams, size: int) -> Tuple[int, int]:
    """(edges joining an entity to itself, nodes folded) of the window as the unmapped network would have been:
    pairs of raw ids with the same thresholds, document frequencies of the raw ids."""
    n, df_ids, df_cnt = snap
    if not n or not len(raw_state):
        return 0, 0
    df = np.zeros(size, dtype=np.int64)
    df[df_ids] = df_cnt
    known = canon.alias_ids[canon.alias_ids < size]
    df[known] = rdf[:len(known)]
    hub = is_loc & (df >= params.hub_share * n)
    a = (raw_state.keys >> 32).astype(np.int64)
    b = (raw_state.keys & 0xFFFFFFFF).astype(np.int64)
    ok = ((raw_state.counts >= params.min_articles) & (_popcount(raw_state.masks) >= params.min_outlets)
          & ~hub[a] & ~hub[b])
    a, b, c = a[ok], b[ok], raw_state.counts[ok]
    good = gn.npmi_values(c, df[a], df[b], n) >= params.npmi_min
    a, b = a[good], b[good]
    self_edges = int(np.count_nonzero(canon.map_array(a) == canon.map_array(b)))
    nodes = np.unique(np.concatenate([a, b]))
    return self_edges, int(np.count_nonzero(canon.map_array(nodes) != nodes))


def self_edges_after(net: gn.GeneralNetwork, canon: ec.Canon) -> int:
    src = np.repeat(np.arange(len(net.entity_id)), np.diff(net.indptr))
    keep = src < net.dst
    ea, eb = net.entity_id[src[keep]], net.entity_id[net.dst[keep]]
    return int(np.count_nonzero(canon.map_array(ea) == canon.map_array(eb)))


def evidence_pass(source, out: Path, edges: List[int], shield_set, canon: Optional[ec.Canon], eligible: np.ndarray,
                  aliases: Dict[int, Tuple[str, ...]], outlet_idx: Dict[str, int], size: int) -> int:
    """Pass three (SYS-351): rewrite every window under `out` with its `ev_*` naming-evidence arrays. Returns the
    number of edge keys the evidence state held. The state keeps only keys that are an edge of some window."""
    paths = {nm: out / ("%s.npz" % nm) for nm, _ in gn.WINDOWS}
    union = np.zeros(0, dtype=np.int64)
    for nm, path in paths.items():
        net = gn.GeneralNetwork.load(path)
        union = np.union1d(union, net.forward_edge_keys())
    state = EvidenceState()
    top = edges[-1]
    done: set = set()
    for lo, hi in zip(edges, edges[1:]):
        keys: List[int] = []
        sids: List[int] = []
        outs: List[int] = []
        for art in source.iter_articles(lo, hi, headline=True, snippets=True):
            if art.sitemap_id in shield_set:
                continue
            ids = np.array(sorted(set(art.entity_ids)), dtype=np.int64)
            if canon is not None:
                ids = np.unique(canon.map_array(ids))
            if len(ids) and ids[-1] >= size:
                ids = ids[ids < size]
            ids = ids[eligible[ids]] if len(ids) else ids
            if len(ids) < 2:
                continue
            for x, y in named_pairs(art, ids.tolist(), aliases):
                keys.append((x << 32) | y)
                sids.append(art.sitemap_id)
                outs.append(outlet_idx.get(art.source, 0))
        if keys:
            k = np.array(keys, dtype=np.int64)
            pos = np.minimum(np.searchsorted(union, k), len(union) - 1)
            keep = union[pos] == k
            state.merge(k[keep], np.array(sids, dtype=np.int64)[keep], np.array(outs, dtype=np.int64)[keep])
        del keys, sids, outs
        for name, days in [(nm, d) for nm, d in gn.WINDOWS if nm not in done and ((d and d == hi) or hi == top)]:
            net = gn.GeneralNetwork.load(paths[name])
            a = net.forward_edge_keys()
            net.shielded = set()
            net = net.with_evidence(state.window_arrays(a >> 32, a & 0xFFFFFFFF))
            net.save(paths[name])
            done.add(name)
            logger.info("evidence %-4s edges=%d (state %d keys, peak %.0f MB)", name, len(a), len(state), peak_mb())
    return len(state)


# SYS-364: the names build_network writes beside pass1.*; nothing else in the checkpoint folder is touched.
_CKPT_FILE = re.compile(r"ckpt_(\d+)\.(npz|json)")


def window_digest(path: Path, skip_evidence: bool) -> str:
    """SYS-364: the content of a window npz. Pass three rewrites the `ev_*` arrays, so a build with evidence leaves
    them out; the npz bytes themselves carry write times."""
    digest = hashlib.sha256()
    with np.load(path, allow_pickle=False) as z:
        for key in sorted(z.files):
            if skip_evidence and key.startswith("ev_"):
                continue
            a = z[key]
            digest.update(("%s %s %s;" % (key, a.dtype.str, a.shape)).encode())
            digest.update(a.tobytes())
    return digest.hexdigest()


def build_network(source, output_dir, entity_types: Dict[int, str], params: GraphParams = GraphParams(),
                  checkpoint_dir=None, checkpoint_days: Sequence[int] = DEFAULT_CHECKPOINT_DAYS,
                  resume: bool = False, affiliations: Sequence[Tuple[int, int, float, int]] = (),
                  names=None, ownership: Optional[gn.Ownership] = None) -> dict:
    """Build every window under `output_dir`; returns the manifest. With `resume`, windows already past the
    newest checkpoint in `checkpoint_dir` are not rebuilt (their npz and manifest entries are kept), provided pass
    one was checkpointed under the same canon.npz bytes; otherwise every checkpoint is discarded (SYS-352).
    A damaged checkpoint, or one whose windows under `output_dir` were rewritten since, is not used (SYS-364).
    `names` ({entity id: [names]} or a callable of the wanted ids) turns the SYS-351 naming evidence on;
    `ownership` is written as ksei.npz."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    ckpt = Path(checkpoint_dir) if checkpoint_dir else None
    if ckpt:
        ckpt.mkdir(parents=True, exist_ok=True)
    started = time.time()
    canon_path = out / CANON_FILE
    canon = ec.load_canon(canon_path) if canon_path.exists() else None
    canon_sha = hashlib.sha256(canon_path.read_bytes()).hexdigest() if canon is not None else None
    affiliations = map_affiliations(affiliations, canon)
    size = len(entity_types.codes) if isinstance(entity_types, TypeMap) else ((max(entity_types) + 1) if entity_types else 1)
    type_codes = _type_codes(entity_types, size)
    is_loc = type_codes == gn.TYPE_CODES["LOCATION"]
    max_age = source.max_age_days()
    window_days = [d for _, d in gn.WINDOWS if d]
    edges = bucket_edges(max_age, list(window_days) + list(checkpoint_days if ckpt else ()))
    top = edges[-1]

    # pass one (or its checkpointed result)
    p1_npz, p1_json = (ckpt / "pass1.npz", ckpt / "pass1.json") if ckpt else (None, None)
    raw_snaps: Dict[int, np.ndarray] = {}
    reused = None
    if resume and ckpt and p1_json.exists():
        try:
            meta = json.loads(p1_json.read_text())
            if "canon" in meta and meta["canon"] == canon_sha:  # no key: pre-SYS-352
                with np.load(p1_npz) as z:
                    reused = (z["shielded"],
                              {int(d): (int(z["n_%d" % d]), z["ids_%d" % d], z["cnt_%d" % d]) for d in meta["snap_days"]},
                              {int(d): z["rdf_%d" % d] for d in meta.get("raw_days", [])} if canon is not None else {},
                              meta["outlets"])
        except Exception as e:  # noqa: BLE001 -- cut or half written: recomputed
            logger.warning("pass-one checkpoint not used: %s: %s", type(e).__name__, e)
    if reused:
        shielded, snaps, raw_snaps, outlet_names = reused
    else:
        if ckpt:
            # pass1.json goes first: without it nothing here is resumed, so a crash cannot pair old pair counts
            # with a new pass one.
            p1_json.unlink(missing_ok=True)
            for old in ckpt.glob("ckpt_*"):
                if _CKPT_FILE.fullmatch(old.name) and old.is_file():
                    old.unlink()
        shielded, outlet_names, snaps = pass_one(source, edges, entity_types, params, size, canon, raw_snaps)
        if ckpt:
            arrs = {"shielded": shielded}
            for d, (n, ids, cnt) in snaps.items():
                arrs["n_%d" % d], arrs["ids_%d" % d], arrs["cnt_%d" % d] = np.array(n), ids, cnt
            for d, rdf in raw_snaps.items():
                arrs["rdf_%d" % d] = rdf
            np.savez(p1_npz, **arrs)
            meta = {"snap_days": sorted(snaps), "outlets": outlet_names, "canon": canon_sha}
            if raw_snaps:
                meta["raw_days"] = sorted(raw_snaps)
            p1_json.write_text(json.dumps(meta))
    gn.write_arrays(out / "shielded.npz", {"sitemap_id": shielded})
    outlet_idx = {name: i % 64 for i, name in enumerate(outlet_names)}
    shield_set = set(int(s) for s in shielded)
    eligible = eligible_entities(snaps, window_days, is_loc, size, params)
    aliases = alias_table(names, eligible, canon, size) if names is not None else None
    if ownership is not None:
        ownership.save(out / OWNERSHIP_FILE)

    # pass two
    state = PairState()
    raw_state = PairState()
    windows: Dict[str, dict] = {}
    digests: Dict[str, str] = {}                      # per finalised window, for the checkpoint
    start_index = 0
    if resume and ckpt:
        matches = (_CKPT_FILE.fullmatch(p.name) for p in ckpt.glob("ckpt_*.npz"))
        for age in sorted((int(m.group(1)) for m in matches if m), reverse=True):
            if canon is not None and age < RAW_DAYS:  # raw_state is not checkpointed
                continue
            try:
                saved = json.loads((ckpt / ("ckpt_%d.json" % age)).read_text())
                for name in saved["windows"]:
                    if window_digest(out / ("%s.npz" % name), aliases is not None) != saved["files"][name]:
                        raise ValueError("window %s was rewritten since" % name)
                with np.load(ckpt / ("ckpt_%d.npz" % age)) as z:
                    arrays = z["keys"], z["counts"], z["masks"]
                index = edges.index(age)
            except Exception as e:  # noqa: BLE001 -- an older checkpoint, else pass two from the start
                logger.warning("checkpoint at %d days not used: %s: %s", age, type(e).__name__, e)
                continue
            state.keys, state.counts, state.masks = arrays
            windows, digests, start_index = saved["windows"], saved["files"], index
            break
    finalised = {name for name in windows}

    def due(hi: int) -> List[Tuple[str, int]]:
        return [(nm, d) for nm, d in gn.WINDOWS if nm not in finalised and ((d and d == hi) or (hi == top))]

    for lo, hi in zip(edges[start_index:], edges[start_index + 1:]):
        arts: List[Tuple[np.ndarray, int]] = []
        raw_arts: List[Tuple[np.ndarray, int]] = []
        for art in source.iter_articles(lo, hi, headline=False):
            if art.sitemap_id in shield_set:
                continue
            ids = np.array(sorted(set(art.entity_ids)), dtype=np.int64)
            if canon is not None:
                mapped = canon.map_array(ids)
                if hi <= RAW_DAYS and len(ids) >= 2 and (mapped != ids).any():
                    raw_arts.append((ids, np.uint64(1) << np.uint64(outlet_idx.get(art.source, 0))))
                ids = np.unique(mapped)
            if len(ids) and ids[-1] >= size:
                ids = ids[ids < size]
            ids = ids[eligible[ids]] if len(ids) else ids
            if len(ids) >= 2:
                arts.append((ids, np.uint64(1) << np.uint64(outlet_idx.get(art.source, 0))))
        for k, c, m in _bucket_pairs(arts):
            state.merge(k, c, m)
        del arts

        if hi <= RAW_DAYS:
            for k, c, m in _bucket_pairs(raw_arts):
                raw_state.merge(k, c, m)
        del raw_arts
        for name, days in due(hi):
            snap = snaps[hi if hi in snaps else top]
            net, stats = finalize_window(name, days, state, snap, is_loc, type_codes, params, affiliations)
            if canon is not None and days and days <= RAW_DAYS:
                before, folded = raw_window_stats(raw_state, snap, raw_snaps[hi if hi in raw_snaps else top], canon, is_loc, params, size)
                stats.update(self_edges_before=before, self_edges_after=self_edges_after(net, canon),
                             nodes_folded=folded)
            net.save(out / ("%s.npz" % name))
            if ckpt:
                digests[name] = window_digest(out / ("%s.npz" % name), False)
            windows[name] = stats
            finalised.add(name)
            logger.info("window %-4s n=%d nodes=%d edges=%d mega=%d Q=%.3f (pairs %d, peak %.0f MB)", name,
                        stats["n_articles"], stats["nodes"], stats["edges"], stats["mega_hubs"], stats["louvain_q"],
                        len(state), peak_mb())
        if ckpt and hi in checkpoint_days and hi != top:
            np.savez(ckpt / ("ckpt_%d.npz" % hi), keys=state.keys, counts=state.counts, masks=state.masks)
            (ckpt / ("ckpt_%d.json" % hi)).write_text(json.dumps({"windows": windows, "files": digests}, sort_keys=True))
    del state, raw_state
    evidence_pairs = 0
    if aliases is not None:
        evidence_pairs = evidence_pass(source, out, edges, shield_set, canon, eligible, aliases, outlet_idx, size)
    manifest = {
        "rule_version": gn.RULE_VERSION,
        "anchor": source.anchor.isoformat(),
        "params": params.__dict__,
        "outlets": outlet_names,
        "shielded_articles": int(len(shielded)),
        "windows": {nm: windows[nm] for nm, _ in gn.WINDOWS},
        "peak_mb": peak_mb(),
        "seconds": round(time.time() - started, 1),
    }
    if canon is not None:
        manifest["canon"] = {"ids": int(len(canon)), "aliases": int(len(canon.folded_ids()))}
    if aliases is not None:
        manifest["evidence"] = {"pairs": int(evidence_pairs), "slots": gn.EVIDENCE_SLOTS,
                                "aliased_entities": int(len(aliases))}
    if ownership is not None:
        manifest["ownership"] = {"rows": int(len(ownership)), "as_of": int_to_iso_max(ownership)}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
    return manifest


# ----------------------------------------------------------------------------------------------- ownership
def int_to_iso_max(own: gn.Ownership) -> Optional[str]:
    return gn.int_to_iso(int(own.as_of.max())) if len(own) else None


def build_ownership(rows: Iterable[Sequence], entity_types, entity_names: Dict[int, str],
                    canon: Optional[ec.Canon] = None) -> gn.Ownership:
    """ksei.npz from (holder_id, issuer_id, stake_pct, as_of, holder_kind) rows (entity_relations, relation
    'shareholder_of', source 'ksei'): the latest as_of only; controller, affiliate and holder kinds only (a custodian
    holds for someone else); a PERSON holder that `is_ksei_person_guarded` rejects (one-word names, homonyms), or whose
    name is unknown, is left out; ids go through the SYS-350 map and a row that folds to one entity is dropped.
    A holder and issuer pair seen twice keeps the larger stake and the stronger kind."""
    rows = [r for r in rows]
    latest = max((r[3] for r in rows), default=None)
    best: Dict[Tuple[int, int], Tuple[float, int, int]] = {}
    for holder, issuer, stake, as_of, kind in rows:
        if as_of != latest or kind not in gn.OWN_KIND_CODES:
            continue
        if entity_types.get(int(holder), "") == "PERSON":
            name = entity_names.get(int(holder))
            if not name or is_ksei_person_guarded(name):
                continue
        h, i = (canon.map(int(holder)), canon.map(int(issuer))) if canon is not None else (int(holder), int(issuer))
        if h == i:
            continue
        old = best.get((h, i))
        cand = (float(stake), gn.OWN_KIND_CODES[kind], gn.date_to_int(as_of))
        best[(h, i)] = cand if old is None else (max(old[0], cand[0]), min(old[1], cand[1]), cand[2])
    keys = sorted(best)
    ents = sorted({e for k in keys for e in k})
    return gn.Ownership(
        [h for h, _ in keys], [i for _, i in keys], [best[k][0] for k in keys], [best[k][1] for k in keys],
        [best[k][2] for k in keys], ents,
        [gn.TYPE_CODES.get(entity_types.get(e, ""), gn.OTHER_TYPE) for e in ents])


# ------------------------------------------------------------------------------------------------ CLI
def _connect():
    """A zero-argument connection factory; gn.open_readonly is the only caller that opens it."""
    import functools
    import psycopg2
    return functools.partial(psycopg2.connect, host=os.environ["POSTGRES_DB_HOST"],
                             port=os.environ["POSTGRES_DB_PORT"], user=os.environ["POSTGRES_DB_USER"],
                             password=os.environ["POSTGRES_DB_PASS"], dbname=os.environ["POSTGRES_DB_NAME"])


def load_entity_types(conn) -> TypeMap:
    with conn.cursor() as cur:
        cur.execute("SELECT max(entity_id) FROM entities")
        top = int(cur.fetchone()[0] or 0)
    codes = np.full(top + 1, 255, dtype=np.uint8)
    cur = conn.cursor(name="gn_entity_types")
    cur.itersize = 20000
    cur.execute("SELECT entity_id, entity_type FROM entities")
    for e, t in cur:
        codes[int(e)] = gn.TYPE_CODES.get(t, gn.OTHER_TYPE)
    cur.close()
    conn.rollback()
    return TypeMap(codes)


def load_affiliations(conn) -> List[Tuple[int, int, float, int]]:
    """Non-former person-org rows (SYS-335); [] when the table is absent or empty."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.person_org_affiliations')")
        if cur.fetchone()[0] is None:
            conn.rollback()
            return []
        cur.execute("SELECT person_entity_id, org_entity_id, confidence, evidence_count "
                    "FROM person_org_affiliations WHERE NOT is_former AND role_label <> 'co_mentioned_affiliate'")
        rows = cur.fetchall()
    conn.rollback()
    return [(int(p), int(o), float(c), int(n)) for p, o, c, n in rows]


def load_ownership_rows(conn) -> List[Tuple[int, int, float, date, str]]:
    """KSEI shareholder rows (entity_relations, source 'ksei'); [] when the columns are absent. Read-only."""
    with conn.cursor() as cur:
        cur.execute("SELECT subject_id, object_id, stake_pct, as_of, holder_kind FROM entity_relations "
                    "WHERE relation_type = 'shareholder_of' AND source = 'ksei' AND as_of IS NOT NULL")
        rows = cur.fetchall()
    conn.rollback()
    return [(int(h), int(i), float(p or 0.0), d, k) for h, i, p, d, k in rows]


def load_names(conn):
    """A callable for build_network: {entity id: [name]} of the wanted ids, read in chunks."""
    def fetch(ids) -> Dict[int, List[str]]:
        out: Dict[int, List[str]] = {}
        wanted = [int(i) for i in ids]
        for lo in range(0, len(wanted), 20000):
            with conn.cursor() as cur:
                cur.execute("SELECT entity_id, name FROM entities WHERE entity_id = ANY(%s)", (wanted[lo:lo + 20000],))
                for e, n in cur.fetchall():
                    out.setdefault(int(e), []).append(str(n))
        conn.rollback()
        return out
    return fetch


def holder_names(conn, rows) -> Dict[int, str]:
    """Names of the PERSON holders of `rows`, for the guarded-person check."""
    ids = sorted({int(r[0]) for r in rows})
    out: Dict[int, str] = {}
    for lo in range(0, len(ids), 20000):
        with conn.cursor() as cur:
            cur.execute("SELECT entity_id, name FROM entities WHERE entity_id = ANY(%s)", (ids[lo:lo + 20000],))
            out.update({int(e): str(n) for e, n in cur.fetchall()})
    conn.rollback()
    return out


def report(conn, out: Path, manifest: dict) -> dict:
    """AC4 numbers: peak, windows written, v1 noisy bridges still in the 12m graph, 12m Louvain Q."""
    names = sorted({n for pair in NOISY_BRIDGES for n in pair})
    with conn.cursor() as cur:
        cur.execute("SELECT entity_id, name FROM entities WHERE name = ANY(%s)", (names,))
        rows = cur.fetchall()
    conn.rollback()
    by_name: Dict[str, List[int]] = {}
    for e, n in rows:
        by_name.setdefault(n, []).append(int(e))
    net = gn.load_window(out, "12m")
    edges = net.edge_list() if net is not None else {}
    canon = ec.load_canon(out / CANON_FILE) if (out / CANON_FILE).exists() else None
    fold = canon.map if canon is not None else int
    kept = []
    for a, b in NOISY_BRIDGES:
        if any((min(fold(x), fold(y)), max(fold(x), fold(y))) in edges
               for x in by_name.get(a, []) for y in by_name.get(b, [])):
            kept.append("%s-%s" % (a, b))
    rep = {
        "peak_mb": manifest["peak_mb"], "seconds": manifest["seconds"],
        "windows_written": sum((out / ("%s.npz" % nm)).exists() for nm, _ in gn.WINDOWS),
        "noisy_bridges_kept_12m": len(kept), "noisy_bridges_found": kept,
        "noisy_bridge_entities_resolved": {n: len(v) for n, v in by_name.items()},
        "louvain_q_12m": manifest["windows"]["12m"]["louvain_q"],
        "nodes_12m": manifest["windows"]["12m"]["nodes"], "edges_12m": manifest["windows"]["12m"]["edges"],
    }
    win = manifest["windows"]["12m"]
    if "self_edges_before" in win:
        rep.update(self_edges_12m_before=win["self_edges_before"], self_edges_12m_after=win["self_edges_after"],
                   nodes_folded_12m=win["nodes_folded"], canon_aliases=manifest["canon"]["aliases"])
    return rep


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--output", default=os.path.join(ROOT, "data", "general_network"))
    ap.add_argument("--report", action="store_true", help="print the AC4 numbers after the build")
    ap.add_argument("--checkpoint", default=None, help="directory for pass-one and per-year checkpoints")
    ap.add_argument("--resume", action="store_true", help="continue from the newest checkpoint in --checkpoint")
    ap.add_argument("--no-evidence", action="store_true", help="build the SYS-345 windows without naming evidence")
    args = ap.parse_args(argv)
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
    try:
        conn = gn.open_readonly(_connect())
        types = load_entity_types(conn)
        affiliations = load_affiliations(conn)
        canon_file = Path(args.output) / CANON_FILE
        canon = ec.load_canon(canon_file) if canon_file.exists() else None
        rows = load_ownership_rows(conn)
        ownership = build_ownership(rows, types, holder_names(conn, rows), canon) if rows else None
        manifest = build_network(DbSource(conn), args.output, types, checkpoint_dir=args.checkpoint,
                                 resume=args.resume, affiliations=affiliations,
                                 names=None if args.no_evidence else load_names(conn), ownership=ownership)
        if args.report:
            print(json.dumps(report(conn, Path(args.output), manifest), indent=1))
        conn.close()
    except Exception:  # noqa: BLE001
        logger.exception("general network build failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
