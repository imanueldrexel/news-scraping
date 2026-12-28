"""SYS-341 (#707, ADR-054): Zero-build Coastal Sky 2.0 server-rendered <svg>
intelligence surfaces wired to #context-inspector.

Reads Postgres with `SET LOCAL jit = off` and gracefully handles `42P01` when a
precomputed table is absent. Zero ML imports, zero stock prices, and zero paywalled
article body text.

SYS-367: an event without a stored label is titled by its earliest headline and outlet.

SYS-368 (Sidik Berita): a pasted news link is looked up by exact matches on `sitemaps.link`, and the event
page counts outlets, media groups and distinct texts over all members and lists its publications.
"""
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import networkx as nx
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from newscrawler.core import media_reach
from newscrawler.core import newsletter_copy as nc
from newscrawler.core import public_safe
from newscrawler.web import i18n
from newscrawler.web.i18n import copy

CACHE_TTL_S = 300.0
FAILURE_CACHE_TTL_S = 60.0
MAX_CACHE_ENTRIES = 512
MAX_LINK_CHARS = 2048
PUBLICATION_LIMIT = 48
_WIB = timezone(timedelta(hours=7))

_MEDIA_GROUPS_PATH = Path(__file__).resolve().parents[1] / "core" / "reference" / "media_groups.json"
_BLOCKED_PORTALS = ("TEMPO", "TIRTO")

_PRECOMPUTED_TABLES = frozenset({
    "entity_effective_ownership",
    "entity_structural_gaps",
    "outlet_intelligence_stats",
})


# Internal logic key of the "no media group" bucket; shown through copy.SVG_GROUP_INDEPENDENT only.
_INDEPENDENT = "Independen"


def _load_media_groups() -> Dict[str, str]:
    """Return source->group from media_groups.json."""
    try:
        raw = json.loads(_MEDIA_GROUPS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    source_to_group: Dict[str, str] = {}
    groups = raw.get("groups") or {}
    for gname in sorted(groups.keys()):
        for src in groups[gname]:
            source_to_group[str(src).upper()] = gname
    for src in raw.get("independent") or []:
        source_to_group.setdefault(str(src).upper(), _INDEPENDENT)
    return source_to_group


_SOURCE_TO_GROUP = _load_media_groups()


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


def _short_label(text_val: str, limit: int = 24) -> str:
    cleaned = " ".join((text_val or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip() + "…"


def _text_px(value: str) -> float:
    """A generous width estimate of .svg-node-title text (12px, weight 600)."""
    return sum(11.0 if c in "MWmw@%" else 4.2 if c in " .,:;'!|ijlIftr()[]-" else 8.6 if c.isupper() else 7.2
               for c in value)


def _fit_label(text_val: str, max_px: float) -> str:
    """The text, cut with an ellipsis until it fits a node box."""
    cleaned = " ".join((text_val or "").split())
    if _text_px(cleaned) <= max_px:
        return cleaned
    cut = cleaned
    while len(cut) > 1 and _text_px(cut.rstrip() + "…") > max_px:
        cut = cut[:-1]
    return cut.rstrip() + "…"


def _fmt_pct(val: Optional[float]) -> str:
    if val is None:
        return "—"
    return f"{float(val):.1f}%".replace(".", ",")


def _outlet_display(source: str) -> str:
    code = (source or "").upper()
    return nc.outlet(code) if code else copy.SVG_PORTAL_FALLBACK


def _group_display(group_key: str) -> str:
    """The reader's name of a media group; only the internal "independent" key is translated."""
    return copy.SVG_GROUP_INDEPENDENT if group_key == _INDEPENDENT else group_key


def _headline_title(headline: Optional[str], source: str) -> str:
    """"headline — outlet"; a benchmark-figure headline is its SYS-348 link-card stub in public-safe mode."""
    outlet = _outlet_display(source)
    cleaned = " ".join((headline or "").split())
    if public_safe.is_public_safe() and public_safe.is_benchmark_wrap(cleaned):
        return public_safe.link_card_headline(cleaned, outlet)
    return f"{cleaned} — {outlet}" if cleaned else outlet


def _event_titles(session, event_ids: List[int]) -> Dict[int, str]:
    """The title of each event from its earliest published member; an undated one only when none is dated.

    Events with no member are absent from the result."""
    if not event_ids:
        return {}
    rows = session.execute(
        text(
            "SELECT event_id, sources, headline FROM ("
            "  SELECT m.event_id, s.sources, s.headline, ROW_NUMBER() OVER ("
            "           PARTITION BY m.event_id ORDER BY s.published_at ASC NULLS LAST, s.sitemap_id ASC) AS rn "
            "  FROM event_members m JOIN sitemaps s ON s.sitemap_id = m.sitemap_id "
            "  WHERE m.event_id = ANY(:eids)"
            ") first_member WHERE rn = 1"
        ),
        {"eids": sorted(event_ids)},
    ).fetchall()
    return {int(r.event_id): _headline_title(r.headline, r.sources) for r in rows}


# ── Sidik Berita (SYS-368) ────────────────────────────────────────────────────


def link_candidates(value: str) -> Optional[List[str]]:
    """The exact `sitemaps.link` values a pasted link may be stored as, or None when it is not a web link.

    The crawler stores most links with `?page=all` appended, also after another query (`?id=7?page=all`).
    Fragment, `utm_*`, `page=all`, a trailing slash and the scheme are what may differ; nothing else is."""
    value = (value or "").strip()
    if not value or len(value) > MAX_LINK_CHARS or "\x00" in value:
        return None
    try:
        parts = urlsplit(value)
        host = parts.netloc.lower()
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host:
        return None
    query = parts.query.rstrip("/").replace("?page=all", "&page=all")
    kept = "&".join(q for q in query.split("&") if q and q != "page=all" and not q.lower().startswith("utm_"))
    path = parts.path.rstrip("/")
    suffixes = [f"?{kept}", f"?{kept}?page=all", f"?{kept}&page=all"] if kept else ["", "?page=all"]
    schemes = (parts.scheme, "http" if parts.scheme == "https" else "https")
    candidates = [value.split("#", 1)[0]]
    candidates += [f"{s}://{host}{path}{slash}{suffix}" for s in schemes for slash in ("", "/") for suffix in suffixes]
    return list(dict.fromkeys(candidates))


def _wib_label(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return copy.waktu_wib(moment.astimezone(_WIB))


def _delay(ts: Any, first_ts: Optional[datetime]) -> Tuple[Optional[float], str]:
    """Minutes from the first publication and their label; no minutes when either time is unknown."""
    if first_ts is None or not isinstance(ts, datetime):
        return None, copy.SVG_DELTA_UNDATED
    delta_min = round(max(0.0, (ts - first_ts).total_seconds() / 60.0), 1)
    if delta_min >= 1.0:
        return delta_min, copy.SVG_DELTA_MIN.format(n=int(round(delta_min)))
    return delta_min, copy.SVG_DELTA_PIONEER


def build_publication_view(rows: List[dict]) -> dict:
    """Counts over every member, and the first PUBLICATION_LIMIT of them; `rows` come earliest first, undated last.

    Not `media_reach.compute_story_reach`: that collapses near-identical texts before it counts outlets."""
    group_map = media_reach.load_media_groups()
    sources = {str(r["sources"] or "").strip().upper() for r in rows} - {""}
    first_ts = min((r["posted_at"] for r in rows if isinstance(r["posted_at"], datetime)), default=None)
    publications = []
    for r in rows[:PUBLICATION_LIMIT]:
        source = str(r["sources"] or "").strip().upper()
        outlet = _outlet_display(source)
        headline = " ".join((r["headline"] or "").split())
        if public_safe.is_public_safe() and public_safe.is_benchmark_wrap(headline):
            headline = public_safe.link_card_headline(headline, outlet)
        link = r["link"] or ""
        publications.append({
            "time_label": _wib_label(r["posted_at"]) if isinstance(r["posted_at"], datetime) else "",
            "delay_label": _delay(r["posted_at"], first_ts)[1] if isinstance(r["posted_at"], datetime) else "",
            "source": source,
            "outlet_name": outlet,
            "headline": headline or link,
            "link": link if link.startswith(("http://", "https://")) else "",
        })
    return {
        "n_outlets": len(sources),
        "n_groups": len({media_reach.media_group_of(s, group_map) for s in sources}),
        "n_texts": len({r["canonical_sitemap_id"] for r in rows}),
        "publications": publications,
        "n_hidden": len(rows) - len(publications),
    }


# ── Deterministic SVG Layout Builders ─────────────────────────────────────────


def build_ownership_pyramid_view(entity: dict, stakes: List[dict], blind_spot_ids: set, as_of: Optional[date]) -> dict:
    """Build deterministic top-down layered pyramid SVG coordinates and tree fallback."""
    nodes_by_id: Dict[int, dict] = {}
    root_id = int(entity["entity_id"])
    nodes_by_id[root_id] = {
        "entity_id": root_id,
        "name": entity["name"],
        "ticker": entity.get("ticker"),
        "layer": 0,
        "effective_pct": 100.0,
        "direct_pct": None,
        "is_cycle": False,
        "is_blind_spot": False,
        "mentions": int(entity.get("mention_count") or 0),
    }

    edges: List[dict] = []
    for s in stakes:
        hid = int(s["holder_entity_id"])
        tid = int(s["target_entity_id"])
        hop = max(1, int(s.get("hop_count") or 1))
        is_cyc = bool(s.get("is_cycle_member"))
        t_mentions = int(s.get("target_mentions") or 0)
        is_blind = (tid in blind_spot_ids) or (t_mentions == 0 and bool(s.get("target_ticker")))

        if hid not in nodes_by_id:
            nodes_by_id[hid] = {
                "entity_id": hid,
                "name": s["holder_name"],
                "ticker": s.get("holder_ticker"),
                "layer": 0 if hid == root_id else max(0, hop - 1),
                "effective_pct": None,
                "direct_pct": None,
                "is_cycle": is_cyc,
                "is_blind_spot": False,
                "mentions": 1,
            }
        else:
            nodes_by_id[hid]["is_cycle"] = nodes_by_id[hid]["is_cycle"] or is_cyc

        if tid not in nodes_by_id:
            nodes_by_id[tid] = {
                "entity_id": tid,
                "name": s["target_name"],
                "ticker": s.get("target_ticker"),
                "layer": hop,
                "effective_pct": float(s.get("effective_pct") or 0.0),
                "direct_pct": float(s.get("direct_pct") or 0.0),
                "is_cycle": is_cyc,
                "is_blind_spot": is_blind,
                "mentions": t_mentions,
            }
        else:
            existing = nodes_by_id[tid]
            existing["layer"] = max(existing["layer"], hop) if tid != root_id else 0
            existing["is_cycle"] = existing["is_cycle"] or is_cyc
            existing["is_blind_spot"] = existing["is_blind_spot"] or is_blind
            if existing["effective_pct"] is None or float(s.get("effective_pct") or 0.0) > existing["effective_pct"]:
                existing["effective_pct"] = float(s.get("effective_pct") or 0.0)

        edges.append({
            "source": hid,
            "target": tid,
            "effective_label": _fmt_pct(s.get("effective_pct")),
            "direct_label": _fmt_pct(s.get("direct_pct")),
            "is_cycle": is_cyc,
        })

    stake_in_root = {int(s["holder_entity_id"]): float(s.get("effective_pct") or 0.0)
                     for s in stakes if int(s["target_entity_id"]) == root_id}

    layers: Dict[int, List[dict]] = {}
    for node in nodes_by_id.values():
        layers.setdefault(node["layer"], []).append(node)
    for lvl in layers:
        layers[lvl].sort(key=lambda n: (-(n["effective_pct"] or 0.0), n["name"], n["entity_id"]))

    sorted_levels = sorted(layers.keys())
    max_per_layer = max((len(layers[lvl]) for lvl in sorted_levels), default=1)
    node_w = 176
    node_h = 62
    gap_x = 24
    gap_y = 58
    pad_x = 24
    pad_y = 24

    svg_w = max(640, pad_x * 2 + max_per_layer * node_w + max(0, max_per_layer - 1) * gap_x)
    svg_h = max(220, pad_y * 2 + len(sorted_levels) * node_h + max(0, len(sorted_levels) - 1) * gap_y)

    positioned_nodes: List[dict] = []
    pos_map: Dict[int, Tuple[int, int]] = {}
    for row_idx, lvl in enumerate(sorted_levels):
        row_nodes = layers[lvl]
        row_total_w = len(row_nodes) * node_w + max(0, len(row_nodes) - 1) * gap_x
        start_x = (svg_w - row_total_w) // 2
        y = pad_y + row_idx * (node_h + gap_y)
        for col_idx, n in enumerate(row_nodes):
            x = start_x + col_idx * (node_w + gap_x)
            pos_map[n["entity_id"]] = (x, y)
            badges = []
            if n["is_cycle"]:
                badges.append(copy.SVG_BADGE_CYCLE)
            if n["is_blind_spot"]:
                badges.append(copy.SVG_BADGE_BLINDSPOT)
            eff_str = (copy.SVG_PYRAMID_ROOT_TAG if n["entity_id"] == root_id
                       else _fmt_pct(stake_in_root.get(n["entity_id"], n["effective_pct"])))
            positioned_nodes.append({
                "entity_id": n["entity_id"],
                "name": n["name"],
                "short_name": _fit_label(n["name"], node_w - 18),
                "ticker": n["ticker"],
                "layer": lvl,
                "x": x,
                "y": y,
                "w": node_w,
                "h": node_h,
                "effective_label": eff_str,
                "is_cycle": n["is_cycle"],
                "is_blind_spot": n["is_blind_spot"],
                "badges": badges,
                "inspector_url": f"/entitas/{n['entity_id']}/inspector",
                "aria_label": f"{n['name']} ({n['ticker'] or copy.SVG_ENTITY_FALLBACK}), {eff_str}",
            })

    positioned_edges: List[dict] = []
    for e in edges:
        if e["source"] in pos_map and e["target"] in pos_map:
            sx, sy = pos_map[e["source"]]
            tx, ty = pos_map[e["target"]]
            x1, x2 = sx + node_w // 2, tx + node_w // 2
            if sy == ty:
                y1 = y2 = sy + node_h
                c1 = c2 = y1 + gap_y - 6
                label_x, label_y = (x1 + x2) // 2, y1 + gap_y - 5   # below the next-row labels
                svg_h = max(svg_h, y1 + gap_y + pad_y)
            else:
                down = 1 if ty > sy else -1
                y1, y2 = (sy + node_h, ty) if down > 0 else (sy, ty + node_h)
                c1 = c2 = (y1 + y2) // 2
                if abs(y2 - y1) == gap_y:
                    label_x, label_y = (x1 + x2) // 2, c1 + 4
                elif e["source"] == root_id:  # skips a row: label next to the other company, one per edge
                    label_x, label_y = x2, y2 - down * (gap_y // 2) + 4
                else:
                    label_x, label_y = x1, y1 + down * (gap_y // 2) + 4
            positioned_edges.append({
                "d": f"M {x1} {y1} C {x1} {c1}, {x2} {c2}, {x2} {y2}",
                "label_x": label_x,
                "label_y": label_y,
                "effective_label": e["effective_label"],
                "is_cycle": e["is_cycle"],
            })

    return {
        "entity": entity,
        "as_of_label": copy.tanggal_singkat(as_of) if as_of else None,
        "svg_width": svg_w,
        "svg_height": svg_h,
        "nodes": positioned_nodes,
        "edges": positioned_edges,
        "has_cycle": any(n["is_cycle"] for n in positioned_nodes),
        "has_blind_spot": any(n["is_blind_spot"] for n in positioned_nodes),
    }


def build_story_arc_dag_view(entity: dict, arcs: List[dict], edges: List[dict], events_by_id: Dict[int, dict]) -> dict:
    """Build deterministic left-to-right Sugiyama-style swimlane DAG SVG and tree fallback."""
    G = nx.DiGraph()
    for ev_id, ev in events_by_id.items():
        G.add_node(ev_id, **ev)
    for e in edges:
        u = int(e["parent_event_id"])
        v = int(e["child_event_id"])
        if u != v and u in events_by_id and v in events_by_id:
            G.add_edge(u, v, cosine_sim=float(e.get("cosine_sim") or 0.0))

    # Break any defensive cycles deterministically by chronological order
    if not nx.is_directed_acyclic_graph(G):
        dag = nx.DiGraph()
        for n_id, attrs in G.nodes(data=True):
            dag.add_node(n_id, **attrs)
        for u, v, attrs in sorted(G.edges(data=True)):
            du = events_by_id[u].get("event_date") or date.min
            dv = events_by_id[v].get("event_date") or date.min
            if (du, u) < (dv, v):
                dag.add_edge(u, v, **attrs)
        G = dag

    # Topological layering (longest-path depth from roots)
    layer_of: Dict[int, int] = {}
    if G.number_of_nodes() > 0:
        for n_id in nx.topological_sort(G):
            preds = list(G.predecessors(n_id))
            layer_of[n_id] = 0 if not preds else max(layer_of[p] + 1 for p in preds)

    # Retrospective turning-point score: out_degree * log-scaled outlet spread
    turning_scores: Dict[int, float] = {}
    for n_id in G.nodes():
        out_deg = G.out_degree(n_id)
        n_outlets = int(events_by_id[n_id].get("n_outlets") or 1)
        turning_scores[n_id] = out_deg * (1.0 + n_outlets / 10.0)
    max_turn = max(turning_scores.values(), default=0.0)

    columns: Dict[int, List[int]] = {}
    for n_id, col in layer_of.items():
        columns.setdefault(col, []).append(n_id)
    for col in columns:
        columns[col].sort(key=lambda eid: (
            events_by_id[eid].get("event_date") or date.max,
            -(events_by_id[eid].get("n_outlets") or 0),
            eid,
        ))

    sorted_cols = sorted(columns.keys())
    max_rows = max((len(columns[c]) for c in sorted_cols), default=1)
    node_w = 188
    node_h = 68
    gap_x = 46
    gap_y = 26
    pad_x = 24
    pad_y = 24

    svg_w = max(680, pad_x * 2 + max(1, len(sorted_cols)) * node_w + max(0, len(sorted_cols) - 1) * gap_x)
    svg_h = max(210, pad_y * 2 + max_rows * node_h + max(0, max_rows - 1) * gap_y)

    positioned_nodes: List[dict] = []
    pos_map: Dict[int, Tuple[int, int]] = {}
    for col_idx, col in enumerate(sorted_cols):
        col_nodes = columns[col]
        col_h = len(col_nodes) * node_h + max(0, len(col_nodes) - 1) * gap_y
        start_y = (svg_h - col_h) // 2
        x = pad_x + col_idx * (node_w + gap_x)
        for row_idx, ev_id in enumerate(col_nodes):
            y = start_y + row_idx * (node_h + gap_y)
            pos_map[ev_id] = (x, y)
            ev = events_by_id[ev_id]
            outlets = int(ev.get("n_outlets") or 1)
            radius = min(14, max(5, 4 + outlets // 2))
            is_turning = max_turn > 0 and turning_scores[ev_id] >= max_turn and G.out_degree(ev_id) >= 2
            ev_date = ev.get("event_date")
            date_label = copy.tanggal_singkat(ev_date) if isinstance(ev_date, date) else ""
            positioned_nodes.append({
                "event_id": ev_id,
                "label": ev.get("label") or copy.SVG_EVENT_FALLBACK.format(id=ev_id),
                "short_label": _fit_label(ev.get("label") or copy.SVG_EVENT_FALLBACK.format(id=ev_id), node_w - 38),
                "date_label": date_label,
                "n_outlets": outlets,
                "n_canonical": int(ev.get("n_canonical") or 0),
                "layer": col,
                "x": x,
                "y": y,
                "w": node_w,
                "h": node_h,
                "dot_r": radius,
                "is_turning_point": is_turning,
                "inspector_url": f"/peristiwa/{ev_id}/inspector",
                "aria_label": copy.SVG_EVENT_ARIA.format(label=ev.get("label") or ev_id, date=date_label, n=outlets),
            })

    positioned_edges: List[dict] = []
    for u, v in sorted(G.edges()):
        if u in pos_map and v in pos_map:
            ux, uy = pos_map[u]
            vx, vy = pos_map[v]
            x1, y1 = ux + node_w, uy + node_h // 2
            x2, y2 = vx, vy + node_h // 2
            mid_x = (x1 + x2) // 2
            positioned_edges.append({
                "d": f"M {x1} {y1} C {mid_x} {y1}, {mid_x} {y2}, {x2} {y2}",
            })

    return {
        "entity": entity,
        "arcs": arcs,
        "svg_width": svg_w,
        "svg_height": svg_h,
        "nodes": positioned_nodes,
        "edges": positioned_edges,
    }


def build_event_spectrum_view(event: dict, members: List[dict]) -> dict:
    """Build the horizontal publication Cascade Gantt SVG."""
    timed = [m for m in members if isinstance(m.get("posted_at"), datetime)]
    first_ts = min((m["posted_at"] for m in timed), default=None)

    cascade_bars: List[dict] = []
    seen_sources: set = set()
    for m in members:
        src = str(m.get("sources") or "").upper()
        if not src or src in seen_sources:
            continue
        seen_sources.add(src)
        delta_min, delta_label = _delay(m.get("posted_at"), first_ts)   # no time: listed last, with no bar
        group_name = _group_display(_SOURCE_TO_GROUP.get(src, _INDEPENDENT))
        cascade_bars.append({
            "source": src,
            "outlet_name": _outlet_display(src),
            "media_group": group_name,
            "headline": m.get("headline") or "",
            "short_headline": _short_label(m.get("headline") or "", 44),
            "link": m.get("link") or "",
            "delta_min": delta_min,
            "delta_label": delta_label,
            "inspector_url": f"/media/{src}/inspector",
        })

    cascade_bars.sort(key=lambda b: (b["delta_min"] is None, b["delta_min"] or 0.0, b["source"]))
    cascade_bars = cascade_bars[:18]
    max_delta = max((b["delta_min"] or 0.0 for b in cascade_bars), default=60.0)
    scale_max = max(30.0, max_delta)

    row_h = 28
    pad_top = 24
    label_w = 138
    track_w = 420
    svg_w = label_w + track_w + 90
    svg_h = max(120, pad_top + len(cascade_bars) * row_h + 24)

    for idx, b in enumerate(cascade_bars):
        y = pad_top + idx * row_h
        offset_x = label_w + int(round(((b["delta_min"] or 0.0) / scale_max) * (track_w - 28)))
        bar_w = max(18, min(64, track_w - (offset_x - label_w)))
        b["y"] = y
        b["bar_x"] = offset_x
        b["bar_w"] = bar_w
        b["aria_label"] = f"{b['outlet_name']} ({b['media_group']}): {b['delta_label']}"

    return {
        "event": event,
        "cascade_bars": cascade_bars,
        "gantt_width": svg_w,
        "gantt_height": svg_h,
    }


# ── Read-only Postgres Store ──────────────────────────────────────────────────


class SvgSurfaceStore:
    """Read-only Postgres store for ADR-054 SVG intelligence surfaces."""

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
        key = (i18n.current_lang(),) + tuple(key)   # SYS-344: en and id views never share an entry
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
                while len(self._cache) > self._max_entries:
                    self._cache.popitem(last=False)
        return value

    def load_ownership_pyramid(self, entity_id: int) -> Optional[dict]:
        return self._cached(
            ("peta_grup", int(entity_id)),
            lambda: self._load_ownership_pyramid(int(entity_id)),
            is_empty_fn=lambda v: v is None,
        )

    def _load_ownership_pyramid(self, entity_id: int) -> Optional[dict]:
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))
            row = session.execute(
                text(
                    "SELECT entity_id, name, entity_type, ticker, COALESCE(mention_count, 0) AS mention_count "
                    "FROM entities WHERE entity_id = :eid"
                ),
                {"eid": entity_id},
            ).fetchone()
            if row is None:
                return None
            entity = {
                "entity_id": int(row.entity_id),
                "name": row.name,
                "entity_type": row.entity_type,
                "ticker": row.ticker,
                "mention_count": int(row.mention_count or 0),
            }

            eff_as_of = _latest_as_of(session, "entity_effective_ownership")
            stakes: List[dict] = []
            node_ids = {entity_id}
            if eff_as_of is not None:
                stake_rows = session.execute(
                    text(
                        "WITH top_own AS ("
                        "  SELECT holder_entity_id, target_entity_id, direct_pct, effective_pct, "
                        "         hop_count, is_cycle_member "
                        "  FROM entity_effective_ownership "
                        "  WHERE as_of = :as_of "
                        "    AND (holder_entity_id = :eid OR target_entity_id = :eid) "
                        "    AND (effective_pct >= 5.0 OR direct_pct >= 20.0) "
                        "  ORDER BY hop_count ASC, effective_pct DESC "
                        "  LIMIT 24"
                        ") "
                        "SELECT t.holder_entity_id, eh.name AS holder_name, eh.ticker AS holder_ticker, "
                        "       t.target_entity_id, et.name AS target_name, et.ticker AS target_ticker, "
                        "       t.direct_pct, t.effective_pct, t.hop_count, t.is_cycle_member, "
                        "       COALESCE(et.mention_count, 0) AS target_mentions "
                        "FROM top_own t "
                        "JOIN entities eh ON eh.entity_id = t.holder_entity_id "
                        "JOIN entities et ON et.entity_id = t.target_entity_id "
                        "ORDER BY t.hop_count ASC, t.effective_pct DESC, et.name ASC"
                    ),
                    {"as_of": eff_as_of, "eid": entity_id},
                ).fetchall()
                for r in stake_rows:
                    stakes.append({
                        "holder_entity_id": int(r.holder_entity_id),
                        "holder_name": r.holder_name,
                        "holder_ticker": r.holder_ticker,
                        "target_entity_id": int(r.target_entity_id),
                        "target_name": r.target_name,
                        "target_ticker": r.target_ticker,
                        "direct_pct": float(r.direct_pct or 0.0),
                        "effective_pct": float(r.effective_pct or 0.0),
                        "hop_count": int(r.hop_count or 1),
                        "is_cycle_member": bool(r.is_cycle_member),
                        "target_mentions": int(r.target_mentions or 0),
                    })
                    node_ids.add(int(r.holder_entity_id))
                    node_ids.add(int(r.target_entity_id))

            blind_spot_ids: set = set()
            gap_as_of = _latest_as_of(session, "entity_structural_gaps")
            if gap_as_of is not None and node_ids:
                gap_rows = session.execute(
                    text(
                        "SELECT entity_a, entity_b, gap_kind, weight, evidence_count "
                        "FROM entity_structural_gaps "
                        "WHERE as_of = :as_of AND gap_kind = 'ksei_blind_spot' "
                        "  AND (entity_a = ANY(:eids) OR entity_b = ANY(:eids)) "
                        "ORDER BY weight DESC LIMIT 20"
                    ),
                    {"as_of": gap_as_of, "eids": sorted(node_ids)},
                ).fetchall()
                for g in gap_rows:
                    blind_spot_ids.add(int(g.entity_a))
                    blind_spot_ids.add(int(g.entity_b))

            return build_ownership_pyramid_view(entity, stakes, blind_spot_ids, eff_as_of)

    def load_story_arc_dag(self, entity_id: int) -> Optional[dict]:
        return self._cached(
            ("alur", int(entity_id)),
            lambda: self._load_story_arc_dag(int(entity_id)),
            is_empty_fn=lambda v: v is None,
        )

    def _load_story_arc_dag(self, entity_id: int) -> Optional[dict]:
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))
            row = session.execute(
                text(
                    "SELECT entity_id, name, entity_type, ticker, COALESCE(mention_count, 0) AS mention_count "
                    "FROM entities WHERE entity_id = :eid"
                ),
                {"eid": entity_id},
            ).fetchone()
            if row is None:
                return None
            entity = {
                "entity_id": int(row.entity_id),
                "name": row.name,
                "entity_type": row.entity_type,
                "ticker": row.ticker,
                "mention_count": int(row.mention_count or 0),
            }

            arcs: List[dict] = []
            edges: List[dict] = []
            events_by_id: Dict[int, dict] = {}
            try:
                arc_rows = session.execute(
                    text(
                        "SELECT arc_id, root_event_id, title, start_date, last_date, event_count "
                        "FROM story_arcs "
                        "WHERE :eid = ANY(anchor_entity_ids) "
                        "ORDER BY event_count DESC, last_date DESC LIMIT 3"
                    ),
                    {"eid": entity_id},
                ).fetchall()
            except ProgrammingError as exc:
                if _is_undefined_table(exc):
                    _safe_rollback_and_jit_off(session)
                    arc_rows = []
                else:
                    raise

            arc_ids = []
            event_ids = set()
            for a in arc_rows:
                arc_ids.append(int(a.arc_id))
                if a.root_event_id is not None:
                    event_ids.add(int(a.root_event_id))
                arcs.append({
                    "arc_id": int(a.arc_id),
                    "root_event_id": int(a.root_event_id),
                    "title": a.title,
                    "start_label": copy.tanggal_singkat(a.start_date) if a.start_date else "",
                    "last_label": copy.tanggal_singkat(a.last_date) if a.last_date else "",
                    "event_count": int(a.event_count or 0),
                })

            if arc_ids:
                try:
                    edge_rows = session.execute(
                        text(
                            "SELECT arc_id, parent_event_id, child_event_id, cosine_sim, idf_jaccard, link_method "
                            "FROM story_arc_edges "
                            "WHERE arc_id = ANY(:arc_ids) "
                            "ORDER BY arc_id ASC, parent_event_id ASC, child_event_id ASC LIMIT 60"
                        ),
                        {"arc_ids": arc_ids},
                    ).fetchall()
                except ProgrammingError as exc:
                    if _is_undefined_table(exc):
                        _safe_rollback_and_jit_off(session)
                        edge_rows = []
                    else:
                        raise

                for e in edge_rows:
                    p_id = int(e.parent_event_id)
                    c_id = int(e.child_event_id)
                    event_ids.add(p_id)
                    event_ids.add(c_id)
                    edges.append({
                        "arc_id": int(e.arc_id),
                        "parent_event_id": p_id,
                        "child_event_id": c_id,
                        "cosine_sim": float(e.cosine_sim or 0.0),
                    })

            if event_ids:
                ev_rows = session.execute(
                    text(
                        "SELECT event_id, label, event_date, n_canonical, n_outlets "
                        "FROM events "
                        "WHERE event_id = ANY(:eids) "
                        "ORDER BY event_date ASC NULLS LAST, event_id ASC"
                    ),
                    {"eids": sorted(event_ids)},
                ).fetchall()
                titles = _event_titles(session, [int(ev.event_id) for ev in ev_rows if not ev.label])
                for ev in ev_rows:
                    events_by_id[int(ev.event_id)] = {
                        "event_id": int(ev.event_id),
                        "label": ev.label or titles.get(int(ev.event_id))
                        or copy.SVG_EVENT_FALLBACK.format(id=ev.event_id),
                        "event_date": ev.event_date,
                        "n_canonical": int(ev.n_canonical or 0),
                        "n_outlets": int(ev.n_outlets or 1),
                    }

            return build_story_arc_dag_view(entity, arcs, edges, events_by_id)

    def load_event_spectrum(self, event_id: int) -> Optional[dict]:
        return self._cached(
            ("spektrum", int(event_id)),
            lambda: self._load_event_spectrum(int(event_id)),
            is_empty_fn=lambda v: v is None,
        )

    def _load_event_spectrum(self, event_id: int) -> Optional[dict]:
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))
            ev = session.execute(
                text(
                    "SELECT event_id, label, event_date, first_date, last_date, "
                    "       n_articles, n_canonical, n_outlets "
                    "FROM events WHERE event_id = :evid"
                ),
                {"evid": event_id},
            ).fetchone()
            if ev is None:
                return None

            label = ev.label or _event_titles(session, [int(ev.event_id)]).get(int(ev.event_id))
            event = {
                "event_id": int(ev.event_id),
                "label": label or copy.SVG_EVENT_FALLBACK.format(id=ev.event_id),
                "date_label": copy.rentang_tanggal(ev.first_date, ev.last_date, ev.event_date),
                "n_articles": int(ev.n_articles or 0),
                "n_canonical": int(ev.n_canonical or 0),
                "n_outlets": int(ev.n_outlets or 0),
            }

            # Each source's earliest article, over all members; `posted_at` is the publication time or NULL.
            mem_rows = session.execute(
                text(
                    "SELECT sitemap_id, sources, headline, link, posted_at FROM ("
                    "  SELECT s.sitemap_id, s.sources, s.headline, s.link, s.published_at AS posted_at, "
                    "         ROW_NUMBER() OVER (PARTITION BY s.sources "
                    "                            ORDER BY s.published_at ASC NULLS LAST, s.sitemap_id ASC) AS rn "
                    "  FROM event_members m JOIN sitemaps s ON s.sitemap_id = m.sitemap_id "
                    "  WHERE m.event_id = :evid"
                    ") per_source WHERE rn = 1 "
                    "ORDER BY posted_at ASC NULLS LAST, sitemap_id ASC"
                ),
                {"evid": event_id},
            ).fetchall()
            members = [
                {
                    "sitemap_id": int(r.sitemap_id),
                    "sources": r.sources,
                    "headline": r.headline,
                    "link": r.link,
                    "posted_at": r.posted_at,
                }
                for r in mem_rows
            ]

            # Every member, for the counts and the publication list. `m.*` carries canonical_sitemap_id.
            all_rows = session.execute(
                text(
                    "SELECT m.*, s.sources, s.headline, s.link, s.published_at AS posted_at "
                    "FROM event_members m JOIN sitemaps s ON s.sitemap_id = m.sitemap_id "
                    "WHERE m.event_id = :evid "
                    "ORDER BY s.published_at ASC NULLS LAST, m.sitemap_id ASC"
                ),
                {"evid": event_id},
            ).fetchall()
            view = build_event_spectrum_view(event, members)
            view["reach"] = build_publication_view([
                {
                    "canonical_sitemap_id": getattr(r, "canonical_sitemap_id", None) or r.sitemap_id,
                    "sources": r.sources,
                    "headline": r.headline,
                    "link": r.link,
                    "posted_at": r.posted_at,
                }
                for r in all_rows
            ])
            return view

    def lookup_link(self, candidates: List[str]) -> Tuple[bool, Optional[int]]:
        """(the link is in the archive, its event). Exact matches on sitemaps.link only; a retired event
        is followed along successor_id. Not cached: the key would be whatever a visitor pasted."""
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))
            rows = session.execute(
                text(
                    "SELECT s.link, m.event_id FROM sitemaps s "
                    "LEFT JOIN event_members m ON m.sitemap_id = s.sitemap_id "
                    "WHERE s.link = ANY(:links)"
                ),
                {"links": candidates},
            ).fetchall()
            if not rows:
                return False, None
            best = min(rows, key=lambda r: (r.event_id is None, candidates.index(r.link)))
            event_id, seen = best.event_id, set()
            while event_id is not None and event_id not in seen:
                seen.add(event_id)
                ev = session.execute(
                    text("SELECT status, successor_id FROM events WHERE event_id = :evid"), {"evid": event_id}
                ).fetchone()
                if ev is None:
                    break
                if ev.status != "retired":
                    return True, int(event_id)
                event_id = ev.successor_id
            return True, None

    def load_event_inspector(self, event_id: int) -> Optional[dict]:
        """Lightweight read-only event inspector payload (headlines + outlet metadata only)."""
        spec = self.load_event_spectrum(event_id)
        if spec is None:
            return None
        ev = spec["event"]
        return {
            "kind": "event",
            "title": ev["label"],
            "subtitle": copy.SVG_EVENT_SUBTITLE.format(date=ev["date_label"], n_outlets=ev["n_outlets"], n_canonical=ev["n_canonical"]),
            "badges": [copy.SVG_INSPECTOR_EVENT_BADGE],
            "full_href": f"/peristiwa/{ev['event_id']}/spektrum",
            "full_label": copy.SVG_SPEKTRUM_TITLE,
            "items": [
                {
                    "title": b["headline"],
                    "meta": f"{b['outlet_name']} ({b['media_group']}) · {b['delta_label']}",
                    "link": b["link"],
                }
                for b in spec["cascade_bars"][:6]
            ],
        }

    def load_media_inspector(self, source: str) -> Optional[dict]:
        """Lightweight read-only portal inspector payload (authority & group metadata only)."""
        code = (source or "").strip().upper()
        if not code:
            return None
        group_name = _group_display(_SOURCE_TO_GROUP.get(code, _INDEPENDENT))
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))
            stats_as_of = _latest_as_of(session, "outlet_intelligence_stats")
            rows = []
            if stats_as_of is not None:
                rows = session.execute(
                    text(
                        "SELECT source, beat, events_participated, first_mover_wins, "
                        "       first_mover_rate, exclusivity_rate, empirical_authority "
                        "FROM outlet_intelligence_stats "
                        "WHERE as_of = :as_of AND source = :src "
                        "ORDER BY beat ASC LIMIT 10"
                    ),
                    {"as_of": stats_as_of, "src": code},
                ).fetchall()
        items = [
            {
                "title": copy.SVG_CHANNEL_TITLE.format(beat=r.beat),
                "meta": copy.SVG_CHANNEL_META.format(
                    n=int(r.events_participated or 0),
                    excl=_fmt_pct(float(r.exclusivity_rate or 0.0) * 100.0),
                    auth=f"{float(r.empirical_authority or 0.0):.2f}",
                ),
                "link": "",
            }
            for r in rows
        ]
        badges = [copy.SVG_INSPECTOR_MEDIA_BADGE, group_name]
        if code in _BLOCKED_PORTALS:
            badges.append(copy.SVG_COVERAGE_GAP_BADGE)
        return {
            "kind": "media",
            "title": _outlet_display(code),
            "subtitle": copy.SVG_MEDIA_SUBTITLE.format(code=code, group=group_name),
            "badges": badges,
            "items": items,
        }
