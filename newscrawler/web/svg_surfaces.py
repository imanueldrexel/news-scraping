"""SYS-341 (#707, ADR-054): Zero-build Coastal Sky 2.0 server-rendered <svg>
intelligence surfaces wired to #context-inspector.

Reads strictly from precomputed Postgres tables with `SET LOCAL jit = off`
and gracefully handles `42P01` when optional retired tables
(`event_framing_scores`, `outlet_alignment_edges`) are absent. Zero ML imports,
zero stock prices, and zero paywalled article body text.
"""
from collections import OrderedDict
from datetime import date, datetime
import json
from pathlib import Path
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import networkx as nx
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from newscrawler.core import newsletter_copy as nc
from newscrawler.web import i18n
from newscrawler.web.i18n import copy

CACHE_TTL_S = 300.0
FAILURE_CACHE_TTL_S = 60.0
MAX_CACHE_ENTRIES = 512

_MEDIA_GROUPS_PATH = Path(__file__).resolve().parents[1] / "core" / "reference" / "media_groups.json"
_BLOCKED_PORTALS = ("TEMPO", "TIRTO")

_PRECOMPUTED_TABLES = frozenset({
    "entity_effective_ownership",
    "entity_structural_gaps",
    "outlet_intelligence_stats",
    "outlet_alignment_edges",
})


# Internal logic key of the "no media group" bucket; shown through copy.SVG_GROUP_INDEPENDENT only.
_INDEPENDENT = "Independen"


def _load_media_groups() -> Tuple[Dict[str, str], List[str], Dict[str, List[str]]]:
    """Return (source->group, ordered_38_portals, groups_map) from media_groups.json."""
    try:
        raw = json.loads(_MEDIA_GROUPS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}, [], {}
    groups = raw.get("groups") or {}
    indep = list(raw.get("independent") or [])
    source_to_group: Dict[str, str] = {}
    ordered: List[str] = []
    for gname in sorted(groups.keys()):
        for src in groups[gname]:
            code = str(src).upper()
            source_to_group[code] = gname
            if code not in ordered:
                ordered.append(code)
    for src in indep:
        code = str(src).upper()
        source_to_group.setdefault(code, _INDEPENDENT)
        if code not in ordered:
            ordered.append(code)
    return source_to_group, ordered, {k: [str(x).upper() for x in v] for k, v in groups.items()}


_SOURCE_TO_GROUP, _ORDERED_PORTALS, _GROUPS_MAP = _load_media_groups()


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
            eff_str = _fmt_pct(n["effective_pct"]) if n["layer"] > 0 else copy.SVG_PYRAMID_ROOT_TAG
            positioned_nodes.append({
                "entity_id": n["entity_id"],
                "name": n["name"],
                "short_name": _short_label(n["name"], 22),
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
            x1, y1 = sx + node_w // 2, sy + node_h
            x2, y2 = tx + node_w // 2, ty
            mid_y = (y1 + y2) // 2
            positioned_edges.append({
                "d": f"M {x1} {y1} C {x1} {mid_y}, {x2} {mid_y}, {x2} {y2}",
                "label_x": (x1 + x2) // 2,
                "label_y": mid_y - 4,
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
                "short_label": _short_label(ev.get("label") or copy.SVG_EVENT_FALLBACK.format(id=ev_id), 26),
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


def build_event_spectrum_view(event: dict, members: List[dict], framing_rows: List[dict], framing_available: bool) -> dict:
    """Build paired horizontal Cascade Gantt SVG + Framing Compass SVG."""
    timed = [m for m in members if isinstance(m.get("posted_at"), datetime)]
    first_ts = min((m["posted_at"] for m in timed), default=None)

    cascade_bars: List[dict] = []
    seen_sources: set = set()
    for m in members:
        src = str(m.get("sources") or "").upper()
        if not src or src in seen_sources:
            continue
        seen_sources.add(src)
        ts = m.get("posted_at")
        delta_min = 0.0
        if first_ts is not None and isinstance(ts, datetime):
            delta_min = max(0.0, (ts - first_ts).total_seconds() / 60.0)
        group_name = _group_display(_SOURCE_TO_GROUP.get(src, _INDEPENDENT))
        cascade_bars.append({
            "source": src,
            "outlet_name": _outlet_display(src),
            "media_group": group_name,
            "headline": m.get("headline") or "",
            "short_headline": _short_label(m.get("headline") or "", 44),
            "link": m.get("link") or "",
            "delta_min": round(delta_min, 1),
            "delta_label": copy.SVG_DELTA_MIN.format(n=int(round(delta_min))) if delta_min >= 1.0 else copy.SVG_DELTA_PIONEER,
            "inspector_url": f"/media/{src}/inspector",
        })

    cascade_bars.sort(key=lambda b: (b["delta_min"], b["source"]))
    cascade_bars = cascade_bars[:18]
    max_delta = max((b["delta_min"] for b in cascade_bars), default=60.0)
    scale_max = max(30.0, max_delta)

    row_h = 28
    pad_top = 24
    label_w = 138
    track_w = 420
    svg_w = label_w + track_w + 90
    svg_h = max(120, pad_top + len(cascade_bars) * row_h + 24)

    for idx, b in enumerate(cascade_bars):
        y = pad_top + idx * row_h
        offset_x = label_w + int(round((b["delta_min"] / scale_max) * (track_w - 28)))
        bar_w = max(18, min(64, track_w - (offset_x - label_w)))
        b["y"] = y
        b["bar_x"] = offset_x
        b["bar_w"] = bar_w
        b["aria_label"] = f"{b['outlet_name']} ({b['media_group']}): {b['delta_label']}"

    # Framing Compass (2D scatter: institutional_vs_critical on X, bullish_vs_risk on Y)
    compass_size = 280
    center = compass_size // 2
    radius = 104
    compass_points: List[dict] = []
    for f in framing_rows:
        src = str(f.get("source") or "").upper()
        x_val = max(-1.0, min(1.0, float(f.get("institutional_vs_critical") or 0.0)))
        y_val = max(-1.0, min(1.0, float(f.get("bullish_vs_risk") or 0.0)))
        hype_val = max(-1.0, min(1.0, float(f.get("hype_vs_analytical") or 0.0)))
        cx = int(round(center + x_val * radius))
        cy = int(round(center - y_val * radius))
        compass_points.append({
            "source": src,
            "outlet_name": _outlet_display(src),
            "cx": cx,
            "cy": cy,
            "x_val": round(x_val, 2),
            "y_val": round(y_val, 2),
            "hype_val": round(hype_val, 2),
            "inspector_url": f"/media/{src}/inspector",
            "aria_label": copy.SVG_SPECTRUM_ARIA.format(outlet=_outlet_display(src), x=x_val, y=y_val, h=hype_val),
        })

    two_poles: List[dict] = []
    if len(cascade_bars) >= 2:
        two_poles = [cascade_bars[0], cascade_bars[-1]]
    elif cascade_bars:
        two_poles = [cascade_bars[0]]

    return {
        "event": event,
        "cascade_bars": cascade_bars,
        "gantt_width": svg_w,
        "gantt_height": svg_h,
        "framing_available": framing_available and bool(compass_points),
        "compass_size": compass_size,
        "compass_center": center,
        "compass_points": compass_points,
        "two_poles": two_poles,
    }


def build_media_heatmap_view(
    alignment_edges: List[dict],
    outlet_stats: List[dict],
    as_of: Optional[date],
    alignment_available: bool,
) -> dict:
    """Build deterministic block-diagonal 38-portal editorial alignment heatmap SVG."""
    portals = list(_ORDERED_PORTALS)
    if not portals:
        seen = sorted({str(r.get("source") or "").upper() for r in outlet_stats if r.get("source")})
        portals = seen

    # Window & rolling 30d ARI stability check
    window_days = 30
    rolling_ari: Optional[float] = None
    stability_warning = True
    if alignment_available and alignment_edges:
        first = alignment_edges[0]
        window_days = int(first.get("window_days") or 30)
        raw_ari = first.get("rolling_30d_ari")
        rolling_ari = float(raw_ari) if raw_ari is not None else None
        stability_warning = bool(first.get("stability_warning")) or (rolling_ari is None)

    suppress_bloc_labels = (rolling_ari is None) or stability_warning

    # Build pair score lookup
    pair_score: Dict[Tuple[str, str], float] = {}
    if alignment_available and alignment_edges:
        G = nx.Graph()
        for p in portals:
            G.add_node(p)
        for e in alignment_edges:
            a = str(e.get("source_a") or "").upper()
            b = str(e.get("source_b") or "").upper()
            val = float(e.get("residual_alignment") or 0.0)
            pair_score[(a, b)] = val
            pair_score[(b, a)] = val
            if val > 0:
                G.add_edge(a, b, weight=val)
        if G.number_of_edges() > 0:
            try:
                comms = list(nx.algorithms.community.greedy_modularity_communities(G, weight="weight"))
                ordered_by_bloc: List[str] = []
                for c in comms:
                    ordered_by_bloc.extend(sorted(c))
                for p in portals:
                    if p not in ordered_by_bloc:
                        ordered_by_bloc.append(p)
                portals = ordered_by_bloc
            except Exception:
                pass
    else:
        # Fallback when outlet_alignment_edges is retired (42P01): conglomerate affinity + authority proxy
        auth_by_src = {str(r.get("source") or "").upper(): float(r.get("empirical_authority") or 0.0) for r in outlet_stats}
        for i, a in enumerate(portals):
            ga = _SOURCE_TO_GROUP.get(a, _INDEPENDENT)
            for b in portals[i + 1:]:
                gb = _SOURCE_TO_GROUP.get(b, _INDEPENDENT)
                if ga != _INDEPENDENT and ga == gb:
                    score = 0.72
                elif a in auth_by_src and b in auth_by_src:
                    score = round(max(0.0, 0.35 - abs(auth_by_src[a] - auth_by_src[b])), 2)
                else:
                    score = 0.0
                pair_score[(a, b)] = score
                pair_score[(b, a)] = score

    # Render up to 38 portals compactly
    portals = portals[:38]
    n = len(portals)
    cell = 14
    label_pad = 112
    top_pad = 24
    svg_w = label_pad + n * cell + 16
    svg_h = top_pad + n * cell + 20

    cells: List[dict] = []
    for r_idx, src_a in enumerate(portals):
        for c_idx, src_b in enumerate(portals):
            if r_idx == c_idx:
                val = 1.0
                level = "high"
            else:
                val = pair_score.get((src_a, src_b), 0.0)
                if val >= 0.5:
                    level = "high"
                elif val >= 0.2:
                    level = "mid"
                else:
                    level = "low"
            cells.append({
                "x": label_pad + c_idx * cell,
                "y": top_pad + r_idx * cell,
                "size": cell - 1,
                "source_a": src_a,
                "source_b": src_b,
                "level": level,
                "score": round(val, 2),
                "inspector_url": f"/media/{src_a}/inspector",
                "aria_label": copy.SVG_HEATMAP_ARIA.format(a=_outlet_display(src_a), b=_outlet_display(src_b), v=val),
            })

    portal_rows = [
        {
            "source": p,
            "outlet_name": _outlet_display(p),
            "media_group": _group_display(_SOURCE_TO_GROUP.get(p, _INDEPENDENT)),
            "y": top_pad + idx * cell + cell - 3,
            "is_blocked": p in _BLOCKED_PORTALS,
            "inspector_url": f"/media/{p}/inspector",
        }
        for idx, p in enumerate(portals)
    ]

    return {
        "as_of_label": copy.tanggal_singkat(as_of) if as_of else None,
        "alignment_available": alignment_available,
        "window_days": window_days,
        "rolling_ari": rolling_ari,
        "suppress_bloc_labels": suppress_bloc_labels,
        "blocked_portals": list(_BLOCKED_PORTALS),
        "portal_count": n,
        "portals": portal_rows,
        "cells": cells,
        "svg_width": svg_w,
        "svg_height": svg_h,
        "label_pad": label_pad,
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
                for ev in ev_rows:
                    events_by_id[int(ev.event_id)] = {
                        "event_id": int(ev.event_id),
                        "label": ev.label or copy.SVG_EVENT_FALLBACK.format(id=ev.event_id),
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

            event = {
                "event_id": int(ev.event_id),
                "label": ev.label or copy.SVG_EVENT_FALLBACK.format(id=ev.event_id),
                "date_label": copy.rentang_tanggal(ev.first_date, ev.last_date, ev.event_date),
                "n_articles": int(ev.n_articles or 0),
                "n_canonical": int(ev.n_canonical or 0),
                "n_outlets": int(ev.n_outlets or 0),
            }

            mem_rows = session.execute(
                text(
                    "WITH mem AS ("
                    "  SELECT sitemap_id FROM event_members WHERE event_id = :evid LIMIT 48"
                    ") "
                    "SELECT s.sitemap_id, s.sources, s.headline, s.link, "
                    "       COALESCE(s.published_at, to_timestamp(s.posted_at)) AS posted_at "
                    "FROM mem m "
                    "JOIN sitemaps s ON s.sitemap_id = m.sitemap_id "
                    "ORDER BY COALESCE(s.published_at, to_timestamp(s.posted_at)) ASC NULLS LAST, s.sitemap_id ASC "
                    "LIMIT 36"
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

            framing_rows: List[dict] = []
            framing_available = True
            try:
                f_rows = session.execute(
                    text(
                        "SELECT source, institutional_vs_critical, hype_vs_analytical, bullish_vs_risk "
                        "FROM event_framing_scores "
                        "WHERE event_id = :evid ORDER BY source ASC LIMIT 38"
                    ),
                    {"evid": event_id},
                ).fetchall()
                for f in f_rows:
                    framing_rows.append({
                        "source": f.source,
                        "institutional_vs_critical": float(f.institutional_vs_critical or 0.0),
                        "hype_vs_analytical": float(f.hype_vs_analytical or 0.0),
                        "bullish_vs_risk": float(f.bullish_vs_risk or 0.0),
                    })
            except ProgrammingError as exc:
                if _is_undefined_table(exc):
                    _safe_rollback_and_jit_off(session)
                    framing_available = False
                else:
                    raise

            return build_event_spectrum_view(event, members, framing_rows, framing_available)

    def load_media_heatmap(self) -> dict:
        return self._cached(
            ("media_peta",),
            self._load_media_heatmap,
            is_empty_fn=lambda v: not v.get("portals"),
        )

    def _load_media_heatmap(self) -> dict:
        with self.client.get_session() as session:
            session.execute(text("SET LOCAL jit = off"))
            align_as_of = _latest_as_of(session, "outlet_alignment_edges")
            alignment_edges: List[dict] = []
            alignment_available = align_as_of is not None
            if align_as_of is not None:
                try:
                    a_rows = session.execute(
                        text(
                            "SELECT source_a, source_b, residual_alignment, shared_events, "
                            "       window_days, rolling_30d_ari, stability_warning "
                            "FROM outlet_alignment_edges "
                            "WHERE as_of = :as_of AND shared_events >= 4 "
                            "ORDER BY source_a ASC, source_b ASC LIMIT 1500"
                        ),
                        {"as_of": align_as_of},
                    ).fetchall()
                    for r in a_rows:
                        alignment_edges.append({
                            "source_a": r.source_a,
                            "source_b": r.source_b,
                            "residual_alignment": float(r.residual_alignment or 0.0),
                            "shared_events": int(r.shared_events or 0),
                            "window_days": int(r.window_days or 30),
                            "rolling_30d_ari": float(r.rolling_30d_ari) if r.rolling_30d_ari is not None else None,
                            "stability_warning": bool(r.stability_warning),
                        })
                except ProgrammingError as exc:
                    if _is_undefined_table(exc):
                        _safe_rollback_and_jit_off(session)
                        alignment_available = False
                    else:
                        raise

            stats_as_of = _latest_as_of(session, "outlet_intelligence_stats")
            outlet_stats: List[dict] = []
            if stats_as_of is not None:
                s_rows = session.execute(
                    text(
                        "SELECT source, beat, events_participated, first_mover_wins, "
                        "       first_mover_rate, exclusivity_rate, empirical_authority "
                        "FROM outlet_intelligence_stats "
                        "WHERE as_of = :as_of AND beat = 'all' "
                        "ORDER BY source ASC LIMIT 60"
                    ),
                    {"as_of": stats_as_of},
                ).fetchall()
                for r in s_rows:
                    outlet_stats.append({
                        "source": r.source,
                        "beat": r.beat,
                        "events_participated": int(r.events_participated or 0),
                        "first_mover_wins": int(r.first_mover_wins or 0),
                        "first_mover_rate": float(r.first_mover_rate or 0.0),
                        "exclusivity_rate": float(r.exclusivity_rate or 0.0),
                        "empirical_authority": float(r.empirical_authority or 0.0),
                    })

            return build_media_heatmap_view(
                alignment_edges=alignment_edges,
                outlet_stats=outlet_stats,
                as_of=align_as_of or stats_as_of,
                alignment_available=alignment_available,
            )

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
            "full_href": "/media/peta",
            "full_label": copy.SVG_MEDIA_PETA_TITLE,
            "items": items,
        }
