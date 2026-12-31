"""SYS-346 (#719, ADR-055): the readers behind /jaringan, the Canvas explorer of the general entity network.

Windows are read lazily from `data/general_network/<window>.npz` (SYS-345, `GeneralNetwork`, three-window LRU).
Names, proof articles and entity search come from Postgres through `PostgresJaringanDB`: read-only session, jit
off, never a write. Zero ML imports.

SYS-351 (#725, ADR-056): a window built with naming evidence is read by `gn.find_strict_path`: a hop is proven by a KSEI
ownership row (ksei.npz next to the windows) or by >= 2 articles from >= 2 outlets that name both ends, so no proof
query runs at read time; only the shown headlines and their naming snippets are read. Windows without the evidence
arrays keep the SYS-345 engine and its per-hop proof query. Every response is cached under a key that holds the language, so an `id`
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
from newscrawler.core import public_safe
from newscrawler.web import i18n
from newscrawler.web import jaringan_ego as ego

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
SNIPPET_MAX_CHARS = 600
PROOF_SHOWN = 4                     # SYS-354: naming articles one proof card shows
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

    def dated_headlines(self, sitemap_ids: Iterable[int]) -> Dict[int, Tuple[str, str, str, str]]:
        """SYS-354: headline, outlet, link and the ISO date of each article ("" when it has none). `headlines()` keeps its
        3-tuple because the older readers and their test fakes return that shape."""
        ids = sorted({int(i) for i in sitemap_ids})
        if not ids:
            return {}
        rows = self._rows("SELECT sitemap_id, headline, sources, link, posted_at FROM sitemaps "
                          "WHERE sitemap_id = ANY(%s)", (ids,))
        return {int(s): (_unescape(h or ""), str(src or ""), str(link or ""), _iso_day(day))
                for s, h, src, link, day in rows}

    def snippets(self, sitemap_ids: Iterable[int], entity_ids: Optional[Iterable[int]] = None) -> Dict[int, List[str]]:
        """The stored context_snippet texts of these articles (SYS-351). The builder counted a snippet of any of the
        article's mentions as naming evidence, so `entity_ids=None` reads them all; a list narrows it."""
        sids = sorted({int(i) for i in sitemap_ids})
        if not sids:
            return {}
        sql, params = ("SELECT sitemap_id, context_snippet FROM entity_mentions WHERE sitemap_id = ANY(%s) "
                       "AND context_snippet IS NOT NULL"), (sids,)
        if entity_ids is not None:
            sql, params = sql + " AND entity_id = ANY(%s)", (sids, sorted({int(i) for i in entity_ids}))
        out: Dict[int, List[str]] = {}
        for sid, text in self._rows(sql, params):
            if text and text not in out.setdefault(int(sid), []):
                out[int(sid)].append(str(text))
        return out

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


def _named_label(n: int, outlets: int, safe: bool) -> str:
    """SYS-359: with no excerpt on the public page, the count line says that both ends are named."""
    c = i18n.copy
    return (c.JARINGAN_BOTH_NAMED if safe else c.JARINGAN_NAMED_TOGETHER).format(n=n, outlets=outlets)


def gn_ownership_file() -> str:
    return "ksei.npz"


def _iso_day(posted_at) -> str:
    """The yyyymmdd integer of `sitemaps.posted_at` as YYYY-MM-DD; "" when it is missing or not a date."""
    try:
        day = int(posted_at)
    except (TypeError, ValueError):
        return ""
    return gn.int_to_iso(day) if 19000101 <= day <= 29991231 else ""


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
        self._own: Tuple[Optional[tuple], Optional[gn.Ownership]] = (None, None)
        self._ego_ix: Dict[str, tuple] = {}         # window -> (network, ownership, its EgoIndex)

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

    def _ownership(self) -> Tuple[Optional[tuple], Optional[gn.Ownership]]:
        """(stamp, KSEI ownership graph) from ksei.npz next to the windows; (None, None) when absent."""
        path = self.directory / gn_ownership_file()
        try:
            st = path.stat()
        except OSError:
            self._own = (None, None)
            return self._own
        stamp = (st.st_mtime_ns, st.st_size)
        if self._own[0] != stamp:
            self._own = (stamp, gn.load_ownership(path))
        return self._own

    def ksei_as_of(self) -> str:
        """SYS-356: the ISO date of the KSEI snapshot behind the ownership layer; "" when ksei.npz is absent or empty."""
        own = self._ownership()[1]
        if own is None or not len(own.as_of):
            return ""
        return _iso_day(int(own.as_of.max()))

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
        own_stamp, own = self._ownership()
        key = ("path", lang, window, int(a), int(z), own_stamp, public_safe.is_public_safe())
        with i18n.pinned(lang):
            net = self._network(window)
            if net is None:
                return {**self._chrome(lang, window, False), "status": "no_clean_path",
                        "message": i18n.copy.JARINGAN_UNAVAILABLE, "nodes": [], "hops": [], "tried": 0}
            if net.has_evidence:
                return self._memo(key, lambda: self._build_strict_path(net, own, canon, lang, window, int(a), int(z)))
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
        heads = self._dated({s for p in picked for s in p})
        safe = public_safe.is_public_safe()
        names = self.db.names(res.nodes)
        idx = [net.index_of(e) for e in res.nodes]
        hops = []
        for h, (u, v) in enumerate(zip(idx, idx[1:])):
            lo, hi = int(net.indptr[u]), int(net.indptr[u + 1])
            shared = next((int(net.n[p]) for p in range(lo, hi) if int(net.dst[p]) == v), 0)
            shown = []
            for s in picked[h]:
                head, source, link, day = heads.get(s, ("", "", "", ""))
                head, _ = self._scrub(head, source, "", safe)
                shown.append({"sitemap_id": s, "headline": head, "source": source, "url": _safe_url(link),
                              "date": day, "lang": NEWS_LANG})
            hops.append({"a": res.nodes[h], "b": res.nodes[h + 1], "shared": shared, "headlines": shown,
                         "disclaimer": c.JARINGAN_PROOF_DISCLAIMER})
        return {**out, "status": status, "message": message, "tried": res.tried,
                "nodes": [self._node(net, i, names) for i in idx], "hops": hops}

    # -- strict proof (SYS-351)
    @staticmethod
    def _members(canon: Optional[ec.Canon], entity_id: int) -> List[int]:
        """The entity and every alias id folded into it."""
        if canon is None:
            return [entity_id]
        return sorted({entity_id} | {int(x) for x in canon.alias_ids[canon.canon_ids == entity_id]})

    def _no_path(self, out: dict, tried: int) -> dict:
        return {**out, "status": "no_clean_path", "message": i18n.copy.JARINGAN_NO_PATH, "nodes": [], "hops": [],
                "tried": tried}

    def _off_window_node(self, eid: int, name: str, own: Optional[gn.Ownership], xy: Tuple[float, float]) -> dict:
        code = own.type_code(eid) if own is not None else None
        return {"id": eid, "name": name, "type": _type_name(code if code is not None else gn.OTHER_TYPE), "cluster": -1,
                "mega": False, "degree": 0, "x": round(xy[0], 3), "y": round(xy[1], 3), "lang": NEWS_LANG,
                "in_window": False}

    def _build_strict_path(self, net, own, canon, lang, window, a: int, z: int) -> dict:
        c = i18n.copy
        out = {**self._chrome(lang, window, True), "strict": True, "note": c.JARINGAN_STRICT_NOTE}
        res = gn.find_strict_path(net, a, z, own)
        if res.status == "no_clean_path":
            return self._no_path(out, res.tried)
        news_sids = sorted({s for hop in res.hops for s, _ in hop.proofs}, reverse=True)
        heads = self._dated(news_sids)
        picked: List[List[int]] = []
        for hop in res.hops:
            chosen, seen = [], set()
            for sid, _o in sorted(hop.proofs, reverse=True):
                source = heads.get(sid, ("", "", ""))[1]
                if hop.kind == "news" and sid in heads and source not in seen:
                    chosen.append(sid)
                    seen.add(source)
                if len(chosen) == HEADLINES_PER_HOP:
                    break
            if hop.kind == "news" and len(chosen) < HEADLINES_PER_HOP:
                return self._no_path(out, res.tried)          # two proofs must come from two named outlets
            picked.append(chosen)
        ends = [(res.nodes[h], res.nodes[h + 1]) for h in range(len(res.hops))]
        members = {e: self._members(canon, e) for pair in ends for e in pair}
        all_ids = sorted({m for ms in members.values() for m in ms} | set(res.nodes))
        names = self.db.names(all_ids)
        chosen_sids = sorted({s for p in picked for s in p})
        snippets = (self.db.snippets(chosen_sids, None) if chosen_sids and hasattr(self.db, "snippets") else {})
        safe = public_safe.is_public_safe()
        idx = [net.index_of(e) for e in res.nodes]
        hops = []
        for h, (hop, (u, v)) in enumerate(zip(res.hops, ends)):
            if hop.kind == "ownership":
                info = own.row_info(hop.own_row)
                hops.append({"a": u, "b": v, "kind": "ownership", "shared": 0, "headlines": [],
                             "ownership": {**info, "source": "KSEI"}, "label": self._own_label(info)})
                back = self._back_row(own, info)
                if back is not None:
                    hops[-1]["ownership_back"] = back
                continue
            pu, pv = net.index_of(u), net.index_of(v)
            edge = int(net.ev_edge[net.position(pu, pv)])
            fu = [gn.fold_text(names.get(m, "")) for m in members[u]]
            fv = [gn.fold_text(names.get(m, "")) for m in members[v]]
            shown = []
            for sid in picked[h]:
                shown.append(self._shown(sid, heads[sid], snippets.get(sid, ()), fu, fv, safe))
            hops.append({"a": u, "b": v, "kind": "news", "shared": int(net.ev_cnt[edge]), "headlines": shown,
                         "label": _named_label(int(net.ev_cnt[edge]), int(net.ev_out[edge]), safe),
                         "disclaimer": c.JARINGAN_PROOF_DISCLAIMER})
        nodes = []
        for k, (eid, i) in enumerate(zip(res.nodes, idx)):
            if i is not None:
                nodes.append(self._node(net, i, names))
                continue
            near = [net.xy[j] for j in idx[max(k - 1, 0):k + 2] if j is not None]
            base = (float(np.mean([p[0] for p in near])), float(np.mean([p[1] for p in near]))) if near else (0.0, 0.0)
            nodes.append(self._off_window_node(eid, names.get(eid, ""), own, (base[0] + 0.8 * (k + 1), base[1] + 0.8)))
        status, message = ("direct", c.JARINGAN_PATH_DIRECT) if res.status == "direct" else (
            "hidden_path", c.JARINGAN_PATH_HIDDEN)
        return {**out, "status": status, "message": message, "tried": res.tried, "nodes": nodes, "hops": hops}

    @staticmethod
    def _back_row(own: gn.Ownership, info: dict) -> Optional[dict]:
        """SYS-399: when the two parties of an ownership row hold each other, the issuer's best row in the holder."""
        rows = [r for o, r in own.neighbors(info["issuer"]) if o == info["holder"]
                and int(own.holder[r]) == info["issuer"]]
        if not rows:
            return None
        return own.row_info(min(rows, key=lambda r: (int(own.kind[r]), -float(own.stake[r]))))

    @staticmethod
    def _own_label(info: dict) -> str:
        c = i18n.copy
        kind = {"controller": c.JARINGAN_OWN_KIND_CONTROLLER, "affiliate": c.JARINGAN_OWN_KIND_AFFILIATE,
                "holder": c.JARINGAN_OWN_KIND_HOLDER}[info["holder_kind"]]
        stake = ("%.2f" % info["stake_pct"]).rstrip("0").rstrip(".")
        if i18n.current_lang() == "id":
            stake = stake.replace(".", ",")
        return c.JARINGAN_OWNERSHIP_LINE.format(kind=kind, stake=stake, date=info["as_of"])

    # -- proof articles (SYS-351, SYS-354)
    def _dated(self, sitemap_ids: Iterable[int]) -> Dict[int, Tuple[str, str, str, str]]:
        """(headline, outlet, link, ISO date) per article; a reader without `dated_headlines` gives an empty date."""
        ids = sorted({int(i) for i in sitemap_ids})
        if not ids:
            return {}
        if hasattr(self.db, "dated_headlines"):
            return self.db.dated_headlines(ids)
        return {s: (*v, "") for s, v in self.db.headlines(ids).items()}

    @staticmethod
    def _scrub(head: str, source: str, text: str, safe: bool) -> Tuple[str, str]:
        """ADR-037 / SYS-348: in public-safe mode a proof article whose headline or snippet is a benchmark wrap is the
        link-card stub (outlet and link stay) with no snippet."""
        if safe:
            for wrap in (head, text):
                if wrap and public_safe.is_benchmark_wrap(wrap):
                    return public_safe.link_card_headline(wrap, source), ""
        return head, text

    def _shown(self, sid: int, article: tuple, candidates: Iterable[str], names_a: List[str], names_b: List[str],
               safe: bool) -> dict:
        """One proof article of a news link: the naming snippet (a stored one that names both ends), scrubbed."""
        head, source, link, day = article
        text = ""
        for cand in candidates:
            folded = gn.fold_text(cand)
            if gn.names_in(folded, names_a) and gn.names_in(folded, names_b):
                text = cand[:SNIPPET_MAX_CHARS]
                break
        head, text = self._scrub(head, source, text, safe)
        if safe:                                                   # SYS-359: no article body text in public
            text = ""
        return {"sitemap_id": int(sid), "headline": head, "source": source, "url": _safe_url(link), "date": day,
                "lang": NEWS_LANG, "snippet": text, "snippet_lang": NEWS_LANG}

    # -- /api/jaringan/proof (SYS-354)
    def proof(self, a: int, b: int, window: Optional[str] = None, lang: Optional[str] = None) -> dict:
        """The proof card of one link: its KSEI rows and its naming articles, fetched when the link is tapped."""
        lang, window = self._lang(lang), _window(window)
        canon = self._canon_map()
        if canon is not None:
            a, b = canon.map(int(a)), canon.map(int(b))
        own_stamp, own = self._ownership()
        key = ("proof", lang, window, int(a), int(b), own_stamp, public_safe.is_public_safe())
        with i18n.pinned(lang):
            net = self._network(window)
            if net is None:
                return {**self._chrome(lang, window, False), "status": "none", "message": i18n.copy.JARINGAN_UNAVAILABLE,
                        "ownership": [], "news": None}
            return self._memo(key, lambda: self._build_proof(net, own, canon, lang, window, int(a), int(b)))

    def _build_proof(self, net, own, canon, lang, window, a: int, b: int) -> dict:
        c = i18n.copy
        out = self._chrome(lang, window, True)
        rows = sorted((r for o, r in (own.neighbors(a) if own is not None else ()) if o == b),
                      key=lambda r: (int(own.kind[r]), -float(own.stake[r])))
        ownership = []
        for r in rows:
            info = own.row_info(r)
            ownership.append({**info, "source": "KSEI", "label": self._own_label(info)})
        pool, edge = [], None
        i, j = net.index_of(a), net.index_of(b)
        if net.has_evidence and i is not None and j is not None and i != j:
            p = net.position(i, j)
            if p is not None and bool(net.provable()[p]):
                pool, edge = net.pool_at(p), int(net.ev_edge[p])
        news = None
        if pool:
            seen, order = set(), []
            for sid, outlet in sorted(pool, reverse=True):               # one per outlet first, then the newest rest
                if outlet not in seen:
                    seen.add(outlet)
                    order.append(sid)
            chosen = (order + [s for s, _ in sorted(pool, reverse=True) if s not in order])[:PROOF_SHOWN]
            chosen.sort(reverse=True)
            heads = self._dated(chosen)
            members = {e: self._members(canon, e) for e in (a, b)}
            names = self.db.names(sorted({m for ms in members.values() for m in ms} | {a, b}))
            snippets = self.db.snippets(chosen, None) if hasattr(self.db, "snippets") else {}
            fa = [gn.fold_text(names.get(m, "")) for m in members[a]]
            fb = [gn.fold_text(names.get(m, "")) for m in members[b]]
            safe = public_safe.is_public_safe()
            shown = [self._shown(sid, heads[sid], snippets.get(sid, ()), fa, fb, safe) for sid in chosen if sid in heads]
            cnt, outlets = int(net.ev_cnt[edge]), int(net.ev_out[edge])
            news = {"shared": cnt, "outlets": outlets, "headlines": shown,
                    "label": _named_label(cnt, outlets, safe),
                    "disclaimer": c.JARINGAN_PROOF_DISCLAIMER}
        else:
            names = self.db.names([a, b])
        ends = []
        for eid, k in ((a, i), (b, j)):
            code = int(net.type[k]) if k is not None else (own.type_code(eid) if own is not None else None)
            ends.append({"id": eid, "name": names.get(eid, ""), "lang": NEWS_LANG,
                         "type": _type_name(code if code is not None else gn.OTHER_TYPE)})
        if not ownership and news is None:
            return {**out, "status": "none", "message": c.JARINGAN_PROOF_NONE, "a": ends[0], "b": ends[1],
                    "ownership": [], "news": None}
        return {**out, "status": "ok", "message": "", "a": ends[0], "b": ends[1], "ownership": ownership, "news": news}

    # -- /api/jaringan/ego (SYS-354)
    def _ego_index(self, window: str, net, own) -> ego.EgoIndex:
        held = self._ego_ix.get(window)
        if held is None or held[0] is not net or held[1] is not own:
            held = self._ego_ix[window] = (net, own, ego.EgoIndex(net, own))
        return held[2]

    def ego(self, a: Optional[int] = None, n: int = ego.EGO_DEFAULT_N, x: Sequence[int] = (),
            window: Optional[str] = None, lang: Optional[str] = None) -> dict:
        """One graph grown ring by ring from `a` (or a fixed default): KSEI ownership plus strict-proven news links."""
        lang, window = self._lang(lang), _window(window)
        n = max(1, min(int(n), ego.EGO_MAX_N))
        canon = self._canon_map()
        mapper = canon.map if canon is not None else int
        seed = mapper(int(a)) if a is not None else None
        listed: List[int] = []
        for e in x:
            e = mapper(int(e))
            if e not in listed:
                listed.append(e)
        listed = listed[:ego.EXPAND_MAX_IDS]
        own_stamp, own = self._ownership()
        key = ("ego", lang, window, seed, n, tuple(listed), own_stamp, self._canon[0], public_safe.is_public_safe())
        with i18n.pinned(lang):
            net = self._network(window)
            if net is None:
                return self._ego_none(lang, window, False, i18n.copy.JARINGAN_UNAVAILABLE, seed)
            return self._memo(key, lambda: self._build_ego(net, own, lang, window, seed, n, listed))

    def _ego_none(self, lang, window, available: bool, message: str, seed: Optional[int]) -> dict:
        nodes = {k: [] for k in ("id", "name", "type", "cluster", "x", "y", "ring", "parent")}
        links = {k: [] for k in ("a", "b", "kind", "holder", "holder_kind", "stake_pct", "as_of",
                                 "back_holder_kind", "back_stake_pct", "back_as_of", "n", "outlets", "npmi")}
        return {**self._chrome(lang, window, available), "strict": False, "seed": seed, "default": False,
                "examples": [], "message": message, "nodes": nodes, "name_lang": NEWS_LANG, "links": links,
                "stats": {"nodes": 0, "links": 0}}

    def _build_ego(self, net, own, lang, window, seed: Optional[int], n: int, listed: List[int]) -> dict:
        ix = self._ego_index(window, net, own)
        default = seed is None
        examples = ix.default_candidates()[:ego.EXAMPLES] if default else []
        if default and examples:
            seed = examples[0][0]
        if seed is None or ix.index(seed) is None:
            return self._ego_none(lang, window, True, i18n.copy.JARINGAN_EGO_UNKNOWN, seed)
        lookup: dict = {}

        def start_names(ids):
            """The name read is I/O; run it while the links and clusters are being worked out."""
            def run():
                try:
                    lookup["names"] = self.db.names(set(ids) | {e for e, _ in examples}) if self.db is not None else {}
                except Exception as exc:  # noqa: BLE001 -- re-raised on the request thread below
                    lookup["error"] = exc
            lookup["thread"] = threading.Thread(target=run, daemon=True)
            lookup["thread"].start()

        g = ego.build(ix, seed, n, listed, on_grown=start_names)
        lookup["thread"].join()
        if "error" in lookup:
            raise lookup["error"]
        names = lookup["names"]
        out = self._chrome(lang, window, True)
        out.update({
            "strict": bool(net.has_evidence), "seed": int(seed), "default": default, "message": "",
            "examples": [{"id": e, "name": names.get(e, ""),
                          "type": _type_name(ix.type_code[ix.index(e)]), "lang": NEWS_LANG} for e, _ in examples],
            "nodes": {"id": g.ids, "name": [names.get(i, "") for i in g.ids], "type": g.types, "cluster": g.cluster,
                      "x": g.x, "y": g.y, "ring": g.ring, "parent": g.parent},
            "name_lang": NEWS_LANG, "links": g.links, "stats": {"nodes": len(g.ids), "links": len(g.links["a"])}})
        return out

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
