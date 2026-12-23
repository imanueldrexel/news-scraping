"""SYS-346 (#719, ADR-055): the readers behind /jaringan, the Canvas explorer of the general entity network.

Windows are read lazily from `data/general_network/<window>.npz` (SYS-345, `GeneralNetwork`, three-window LRU).
Names, proof articles and entity search come from Postgres through `PostgresJaringanDB`: read-only session, jit
off, never a write. Zero ML imports. Every response is cached under a key that holds the language, so an `id`
answer is never served to an `en` reader. Entity names and headlines are news, not chrome: each carries
`"lang": "id"` for the page to tag, and is never translated.
"""
import contextlib
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np

from newscrawler.core import entity_canon as ec
from newscrawler.core import general_network as gn
from newscrawler.web import i18n

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "data" / "general_network"
DEFAULT_WINDOW = "12m"
DEFAULT_LIMIT = 400
MAX_LIMIT = 2000
CLUSTERS_SHOWN = 40
CLUSTER_TOP = 3
EXPAND_LIMIT = 12
ENTITY_LIMIT = 12
CANON_FETCH = 10                    # SYS-350: rows asked of the search per slot, so aliases of one entity do not eat slots
MIN_QUERY = 2
HEADLINES_PER_HOP = 2
CACHE_TTL_S = 300.0
CACHE_MAX = 256
POOL_MAX = 4
NEWS_LANG = "id"                    # entity names and headlines are Indonesian news, whatever the chrome says

TYPE_KEYS = {"P": "PERSON", "O": "ORGANIZATION", "L": "LOCATION"}
CLEAN_TYPES = tuple(TYPE_KEYS.values())
_TYPE_NAMES = {code: name for name, code in gn.TYPE_CODES.items()}
WINDOW_NAMES = [name for name, _ in gn.WINDOWS]


def _type_name(code: int) -> str:
    return _TYPE_NAMES.get(int(code), "OTHER")


def _window(name: Optional[str]) -> str:
    return name if name in WINDOW_NAMES else DEFAULT_WINDOW


def _type_codes(types: Optional[str]) -> List[int]:
    """'P,O' / 'PO' -> the TYPE_CODES of those kinds; nothing recognised means all three."""
    chosen = {TYPE_KEYS[ch] for ch in (types or "POL").upper() if ch in TYPE_KEYS} or set(CLEAN_TYPES)
    return sorted(gn.TYPE_CODES[t] for t in chosen)


# ------------------------------------------------------------------------------------------------ database
class PostgresJaringanDB:
    """The reads /jaringan makes. `connect` is a zero-argument connection factory; `gn.open_readonly` is the only
    caller, so every session is read-only with jit off. A few connections are kept and reused."""

    def __init__(self, connect: Callable):
        self._connect = connect
        self._free: List = []
        self._lock = threading.Lock()

    @contextlib.contextmanager
    def _borrow(self):
        with self._lock:
            conn = self._free.pop() if self._free else None
        if conn is None or getattr(conn, "closed", 0):
            conn = gn.open_readonly(self._connect)
        try:
            yield conn
        except Exception:
            with contextlib.suppress(Exception):
                conn.close()
            raise
        else:
            with contextlib.suppress(Exception):
                conn.rollback()
            with self._lock:
                if len(self._free) < POOL_MAX:
                    self._free.append(conn)
                    return
            with contextlib.suppress(Exception):
                conn.close()

    def _rows(self, sql: str, params: tuple) -> list:
        with self._borrow() as conn:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL jit = off")
                cur.execute(sql, params)
                return cur.fetchall()

    def names(self, entity_ids: Iterable[int]) -> Dict[int, str]:
        ids = sorted({int(i) for i in entity_ids})
        if not ids:
            return {}
        rows = self._rows("SELECT entity_id, name FROM entities WHERE entity_id = ANY(%s)", (ids,))
        return {int(i): str(n) for i, n in rows}

    def proofs(self, nodes: List[int], shielded: Iterable[int]) -> List[Set[int]]:
        with self._borrow() as conn:
            return gn.PostgresProofSource(conn, shielded)(list(nodes))

    def headlines(self, sitemap_ids: Iterable[int]) -> Dict[int, Tuple[str, str, str]]:
        ids = sorted({int(i) for i in sitemap_ids})
        if not ids:
            return {}
        rows = self._rows("SELECT sitemap_id, headline, sources, link FROM sitemaps WHERE sitemap_id = ANY(%s)", (ids,))
        return {int(s): (_unescape(h or ""), str(src or ""), str(link or "")) for s, h, src, link in rows}

    def search(self, prefix: str, limit: int) -> List[Tuple[int, str, str]]:
        """Clean entities (people, organisations, places) over the whole `entities` table, busiest first."""
        norm = _normalise(prefix)
        like = _like(norm)
        rows = self._rows(
            "SELECT entity_id, name, entity_type FROM entities WHERE entity_type = ANY(%s) "
            "AND (normalized_name LIKE %s OR normalized_name LIKE %s) "
            "ORDER BY mention_count DESC, entity_id LIMIT %s",
            (list(CLEAN_TYPES), like + "%", "% " + like + "%", int(limit)))
        return [(int(i), str(n), str(t)) for i, n, t in rows]


def _unescape(text: str) -> str:
    from newscrawler.core.utils.utils import unescape_headline
    return unescape_headline(text)


def _normalise(text: str) -> str:
    from newscrawler.core.entity_normalizer import EntityNormalizer
    return EntityNormalizer().normalize(text)


def _like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def postgres_db() -> PostgresJaringanDB:
    """The production reader: the SYS-345 builder's connection factory (POSTGRES_DB_* from .env)."""
    import functools
    import os
    import psycopg2
    return PostgresJaringanDB(functools.partial(
        psycopg2.connect, host=os.environ["POSTGRES_DB_HOST"], port=os.environ["POSTGRES_DB_PORT"],
        user=os.environ["POSTGRES_DB_USER"], password=os.environ["POSTGRES_DB_PASS"],
        dbname=os.environ["POSTGRES_DB_NAME"]))


# ------------------------------------------------------------------------------------------------- service
def _safe_url(link: str) -> str:
    return link if link.lower().startswith(("http://", "https://")) else ""


class JaringanService:
    def __init__(self, directory=DEFAULT_DIR, db=None, ttl_s: float = CACHE_TTL_S, clock=time.monotonic):
        self.directory = Path(directory)
        self.db = db
        self.cache = gn.WindowCache(self.directory)
        self._ttl, self._clock = float(ttl_s), clock
        self._responses: "OrderedDict[tuple, tuple]" = OrderedDict()
        self._lock = threading.Lock()
        self._load_lock = threading.Lock()
        self._summaries: Dict[str, tuple] = {}     # window -> (network, its cluster summary): built once per load
        self._canon: Tuple[Optional[tuple], Optional[ec.Canon]] = (None, None)

    # -- plumbing
    def _network(self, window: str) -> Optional[gn.GeneralNetwork]:
        with self._load_lock:
            return self.cache.get(window)

    def _memo(self, key: tuple, build: Callable[[], object], store: bool = True):
        now = self._clock()
        with self._lock:
            hit = self._responses.get(key)
            if hit is not None and hit[0] > now:
                self._responses.move_to_end(key)
                return hit[1]
        value = build()
        if store:
            with self._lock:
                self._responses[key] = (now + self._ttl, value)
                self._responses.move_to_end(key)
                while len(self._responses) > CACHE_MAX:
                    self._responses.popitem(last=False)
        return value

    def _canon_map(self) -> Optional[ec.Canon]:
        """SYS-350 alias map next to the windows (canon.npz); None when absent, reread when the file changes."""
        path = self.directory / "canon.npz"
        try:
            st = path.stat()
        except OSError:
            self._canon = (None, None)
            return None
        stamp = (st.st_mtime_ns, st.st_size)
        if self._canon[0] != stamp:
            self._canon = (stamp, ec.load_canon(path))
        return self._canon[1]

    @staticmethod
    def _lang(lang: Optional[str]) -> str:
        return lang if lang in i18n.LANGS else i18n.DEFAULT_LANG

    def _chrome(self, lang: str, window: str, available: bool) -> dict:
        """The language-dependent frame every response carries."""
        c = i18n.copy
        return {
            "lang": lang, "window": window, "available": available,
            "legend": {"P": c.JARINGAN_TYPE_P, "O": c.JARINGAN_TYPE_O, "L": c.JARINGAN_TYPE_L},
            "windows": [{"name": w, "label": c.jaringan_window_label(w)} for w in WINDOW_NAMES],
        }

    def _node(self, net: gn.GeneralNetwork, i: int, names: Dict[int, str]) -> dict:
        eid = int(net.entity_id[i])
        return {"id": eid, "name": names.get(eid, ""), "type": _type_name(net.type[i]), "cluster": int(net.cluster[i]),
                "mega": bool(net.mega[i]), "degree": int(net.degree[i]),
                "x": round(float(net.xy[i][0]), 3), "y": round(float(net.xy[i][1]), 3), "lang": NEWS_LANG}

    def _edge(self, net: gn.GeneralNetwork, i: int, p: int) -> dict:
        return {"a": int(net.entity_id[i]), "b": int(net.entity_id[int(net.dst[p])]),
                "npmi": round(float(net.npmi[p]), 3), "n": int(net.n[p])}

    # -- /api/jaringan/slice
    def slice(self, window: Optional[str] = None, limit: int = DEFAULT_LIMIT, cluster: Optional[int] = None,
              types: Optional[str] = None, lang: Optional[str] = None) -> dict:
        lang, window = self._lang(lang), _window(window)
        limit = max(1, min(int(limit), MAX_LIMIT))
        codes = _type_codes(types)
        key = ("slice", lang, window, limit, cluster, tuple(codes))
        with i18n.pinned(lang):
            net = self._network(window)
            if net is None:
                return {**self._chrome(lang, window, False), "message": i18n.copy.JARINGAN_UNAVAILABLE,
                        "nodes": [], "edges": [], "clusters": [], "stats": {"nodes": 0, "edges": 0}}
            return self._memo(key, lambda: self._build_slice(net, lang, window, limit, cluster, codes))

    def _clusters(self, net: gn.GeneralNetwork) -> List[Tuple[int, int, List[int]]]:
        """(cluster id, size, its CLUSTER_TOP busiest members as node indices), biggest first."""
        members = np.nonzero(net.cluster >= 0)[0]
        if len(members) == 0:
            return []
        order = members[np.lexsort((net.entity_id[members], -net.degree[members], net.cluster[members]))]
        labels = net.cluster[order]
        starts = np.concatenate([[0], np.nonzero(np.diff(labels))[0] + 1])
        ends = np.concatenate([starts[1:], [len(order)]])
        out = [(int(labels[s]), int(e - s), [int(x) for x in order[s:min(e, s + CLUSTER_TOP)]])
               for s, e in zip(starts, ends)]
        out.sort(key=lambda c: (-c[1], c[0]))
        return out[:CLUSTERS_SHOWN]

    def _build_slice(self, net, lang, window, limit, cluster, codes) -> dict:
        keep = np.isin(net.type, codes)
        if cluster is not None:
            keep &= net.cluster == int(cluster)
        cand = np.nonzero(keep)[0]
        cand = cand[np.lexsort((net.entity_id[cand], -net.degree[cand]))][:limit]
        sel = np.zeros(len(net.entity_id), dtype=bool)
        sel[cand] = True
        edges = []
        for i in sorted(int(c) for c in cand):
            lo, hi = int(net.indptr[i]), int(net.indptr[i + 1])
            for p in np.nonzero(sel[net.dst[lo:hi]] & (net.dst[lo:hi] > i))[0] + lo:
                edges.append(self._edge(net, i, int(p)))
        held = self._summaries.get(window)
        if held is None or held[0] is not net:
            held = self._summaries[window] = (net, self._clusters(net))
        clusters = held[1]
        wanted = {int(net.entity_id[i]) for i in cand} | {int(net.entity_id[j]) for _, _, top in clusters for j in top}
        names = self.db.names(wanted) if self.db is not None else {}
        out = self._chrome(lang, window, True)
        out["nodes"] = [self._node(net, int(i), names) for i in sorted(cand, key=lambda i: int(net.entity_id[i]))]
        out["edges"] = edges
        out["clusters"] = [{"id": cid, "size": size,
                            "top": [{"id": int(net.entity_id[j]), "name": names.get(int(net.entity_id[j]), ""),
                                     "lang": NEWS_LANG} for j in top]} for cid, size, top in clusters]
        stats = {"nodes": int(len(net.entity_id)), "edges": int(len(net.dst) // 2)}
        out["stats"] = stats
        out["stats_text"] = i18n.copy.JARINGAN_STATS.format(**stats)
        return out

    # -- /api/jaringan/path
    def path(self, a: int, z: int, window: Optional[str] = None, lang: Optional[str] = None) -> dict:
        lang, window = self._lang(lang), _window(window)
        canon = self._canon_map()
        if canon is not None:
            a, z = canon.map(int(a)), canon.map(int(z))
        key = ("path", lang, window, int(a), int(z))
        with i18n.pinned(lang):
            net = self._network(window)
            if net is None:
                return {**self._chrome(lang, window, False), "status": "no_clean_path",
                        "message": i18n.copy.JARINGAN_UNAVAILABLE, "nodes": [], "hops": [], "tried": 0}
            return self._memo(key, lambda: self._build_path(net, lang, window, int(a), int(z)))

    def _build_path(self, net, lang, window, a: int, z: int) -> dict:
        c = i18n.copy
        out = self._chrome(lang, window, True)
        shielded = net.shielded
        res = gn.find_path(net, a, z, lambda nodes: self.db.proofs(nodes, shielded))
        if res.status == "no_clean_path":
            return {**out, "status": "no_clean_path", "message": c.JARINGAN_NO_PATH, "nodes": [], "hops": [],
                    "tried": res.tried}
        if res.status == "direct":
            hop_proofs = [sorted(self.db.proofs(res.nodes, shielded)[0], reverse=True)]
            status, message = "direct", c.JARINGAN_PATH_DIRECT
        else:
            hop_proofs = [sorted(p, reverse=True) for p in res.hop_proofs]
            status, message = "hidden_path", c.JARINGAN_PATH_HIDDEN
        picked = [p[:HEADLINES_PER_HOP] for p in hop_proofs]
        heads = self.db.headlines({s for p in picked for s in p})
        names = self.db.names(res.nodes)
        idx = [net.index_of(e) for e in res.nodes]
        hops = []
        for h, (u, v) in enumerate(zip(idx, idx[1:])):
            lo, hi = int(net.indptr[u]), int(net.indptr[u + 1])
            shared = next((int(net.n[p]) for p in range(lo, hi) if int(net.dst[p]) == v), 0)
            hops.append({
                "a": res.nodes[h], "b": res.nodes[h + 1], "shared": shared,
                "headlines": [{"sitemap_id": s, "headline": heads.get(s, ("", "", ""))[0],
                               "source": heads.get(s, ("", "", ""))[1], "url": _safe_url(heads.get(s, ("", "", ""))[2]),
                               "lang": NEWS_LANG} for s in picked[h]]})
        return {**out, "status": status, "message": message, "tried": res.tried,
                "nodes": [self._node(net, i, names) for i in idx], "hops": hops}

    # -- /api/jaringan/expand
    def expand(self, entity_id: int, window: Optional[str] = None, exclude: Sequence[int] = (),
               lang: Optional[str] = None) -> dict:
        lang, window = self._lang(lang), _window(window)
        canon = self._canon_map()
        if canon is not None:
            entity_id = canon.map(int(entity_id))
            exclude = [canon.map(int(e)) for e in exclude]
        skip = tuple(sorted({int(e) for e in exclude}))
        key = ("expand", lang, window, int(entity_id), skip)
        with i18n.pinned(lang):
            net = self._network(window)
            if net is None:
                return {**self._chrome(lang, window, False), "entity_id": int(entity_id), "nodes": [], "edges": []}
            return self._memo(key, lambda: self._build_expand(net, lang, window, int(entity_id), set(skip)))

    def _build_expand(self, net, lang, window, entity_id: int, skip: Set[int]) -> dict:
        out = {**self._chrome(lang, window, True), "entity_id": entity_id, "nodes": [], "edges": []}
        i = net.index_of(entity_id)
        if i is None:
            return out
        lo, hi = int(net.indptr[i]), int(net.indptr[i + 1])
        ps = [p for p in range(lo, hi)
              if not net.mega[int(net.dst[p])] and int(net.entity_id[int(net.dst[p])]) not in skip
              and _type_name(net.type[int(net.dst[p])]) in CLEAN_TYPES]
        ps.sort(key=lambda p: (-float(net.npmi[p]), int(net.entity_id[int(net.dst[p])])))
        ps = ps[:EXPAND_LIMIT]
        names = self.db.names([int(net.entity_id[int(net.dst[p])]) for p in ps]) if self.db is not None else {}
        out["nodes"] = [self._node(net, int(net.dst[p]), names) for p in ps]
        out["edges"] = [self._edge(net, i, p) for p in ps]
        return out

    # -- /api/jaringan/entities
    def entities(self, q: str, lang: Optional[str] = None) -> List[dict]:
        text = (q or "").strip()
        if len(text) < MIN_QUERY:
            return []
        lang = self._lang(lang)
        canon = self._canon_map()
        return self._memo(("entities", lang, text.lower(), canon is not None),
                          lambda: self._search(text, canon))

    def _search(self, text: str, canon: Optional[ec.Canon] = None) -> List[dict]:
        if canon is None:
            rows = [r for r in self.db.search(text, ENTITY_LIMIT) if r[2] in CLEAN_TYPES]
            return [{"id": int(i), "name": n, "type": t, "lang": NEWS_LANG} for i, n, t in rows[:ENTITY_LIMIT]]
        # one row per canonical entity, named by it, with the busiest matching name in `matched`
        found: Dict[int, Tuple[str, str]] = {}
        for i, n, t in self.db.search(text, ENTITY_LIMIT * CANON_FETCH):
            if t in CLEAN_TYPES:
                found.setdefault(canon.map(int(i)), (n, t))
            if len(found) >= ENTITY_LIMIT:
                break
        names = self.db.names([c for c in found]) if self.db is not None and found else {}
        return [{"id": c, "name": names.get(c, matched), "type": t, "matched": matched, "lang": NEWS_LANG}
                for c, (matched, t) in found.items()]

    def names(self, entity_ids: Iterable[int]) -> Dict[int, str]:
        return self.db.names(entity_ids) if self.db is not None else {}
