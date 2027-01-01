"""SYS-327 (#688, ADR-043): Media-conglomerate group map, syndication-collapsed story-level Share of Voice,
and MinHash body-similarity PR-blast classifier.

Pure domain logic (except `persist_event_origin_kinds`, which updates `events.origin_kind` on a given SQLAlchemy session).
Zero AVE / PR-value calculations (ADR-043 hard kill-list).
"""
import functools
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from datasketch import MinHash
from sqlalchemy import text

MEDIA_GROUPS_PATH = Path(__file__).resolve().parent / "reference" / "media_groups.json"
PR_BLAST_ELIGIBILITY_PATH = Path(__file__).resolve().parents[2] / "data" / "intel_eval" / "pr_blast_eligibility.json"

ORIGIN_KINDS: Tuple[str, ...] = ("scoop", "wire", "pr_blast", "organic")
PR_BLAST_MIN_PORTALS = 3
PR_BLAST_MIN_GROUPS = 2
PR_BLAST_WINDOW_MINUTES = 15
PR_BLAST_MIN_JACCARD = 0.55
SCOOP_LEAD_MINUTES = 30
WIRE_SOURCE = "ANTARANEWS"

SHINGLE_WORDS = 3
NUM_PERM = 128
SEED = 1
MIN_BODY_WORDS = 10

_WORD_RE = re.compile(r"\w+")
_WIRE_CITE_RE = re.compile(
    r"\b(?:lkbn\s+antara|antara\s*news|antaranews\.com|sumber\s*:\s*antara|dikutip\s+dari\s+antara)\b"
    r"|\(\s*antara\s*\)",
    re.IGNORECASE,
)


class StoryMember(NamedTuple):
    sitemap_id: int
    source: str
    canonical_sitemap_id: int
    published_at: Optional[datetime] = None
    body: str = ""
    headline: str = ""


class StoryReach(NamedTuple):
    n_raw_articles: int
    n_canonical_articles: int
    n_syndicated_collapsed: int
    n_distinct_portals: int
    n_media_groups: int
    media_groups: Tuple[str, ...]
    portals: Tuple[str, ...]


class OriginClassification(NamedTuple):
    origin_kind: str
    n_portals: int
    n_media_groups: int
    burst_span_minutes: Optional[float] = None
    min_pair_jaccard: Optional[float] = None
    burst_sitemap_ids: Tuple[int, ...] = ()
    reason: str = ""


def _norm_source(source: Optional[str]) -> str:
    return (source or "").strip().upper()


@functools.lru_cache(maxsize=4)
def _load_media_groups_cached(path_str: str) -> Dict[str, str]:
    with open(path_str, encoding="utf-8") as f:
        data = json.load(f)
    mapping: Dict[str, str] = {}
    for group_name, portals in data.get("groups", {}).items():
        for portal in portals:
            key = _norm_source(portal)
            if key:
                mapping[key] = group_name
    for portal in data.get("independent", []):
        key = _norm_source(portal)
        if key and key not in mapping:
            mapping[key] = key
    return mapping


def load_media_groups(path: Optional[Path] = None) -> Dict[str, str]:
    """Load the frozen portal -> media-conglomerate group map."""
    target = str((path or MEDIA_GROUPS_PATH).resolve())
    return dict(_load_media_groups_cached(target))


def media_group_of(source: str, media_groups: Optional[Mapping[str, str]] = None) -> str:
    """Resolve a portal source code to its parent media group, falling back 1:1 to the normalized portal name."""
    norm = _norm_source(source)
    if not norm:
        return ""
    group_map = media_groups if media_groups is not None else _load_media_groups_cached(str(MEDIA_GROUPS_PATH.resolve()))
    return group_map.get(norm, norm)


def collapse_syndicated_members(members: Sequence[StoryMember]) -> List[StoryMember]:
    """Collapse syndicated copies (`event_members.sitemap_id != canonical_sitemap_id`) to one canonical row per copy group."""
    by_canonical: Dict[int, List[StoryMember]] = {}
    for m in members:
        canon_id = int(m.canonical_sitemap_id) if m.canonical_sitemap_id is not None else int(m.sitemap_id)
        by_canonical.setdefault(canon_id, []).append(m)

    collapsed: List[StoryMember] = []
    for canon_id in sorted(by_canonical):
        group = by_canonical[canon_id]
        exact = [m for m in group if int(m.sitemap_id) == canon_id]
        if exact:
            collapsed.append(exact[0])
        else:
            collapsed.append(
                min(
                    group,
                    key=lambda m: (
                        m.published_at.timestamp() if m.published_at is not None else float("inf"),
                        int(m.sitemap_id),
                    ),
                )
            )
    return collapsed


def compute_story_reach(
    members: Sequence[StoryMember],
    media_groups: Optional[Mapping[str, str]] = None,
) -> StoryReach:
    """Compute syndication-collapsed, conglomerate-deduped reach for one canonical story."""
    group_map = media_groups if media_groups is not None else load_media_groups()
    canonical = collapse_syndicated_members(members)
    portals = tuple(sorted({_norm_source(m.source) for m in canonical if _norm_source(m.source)}))
    groups = tuple(sorted({media_group_of(m.source, group_map) for m in canonical if _norm_source(m.source)}))
    n_raw = len(members)
    n_canon = len(canonical)
    return StoryReach(
        n_raw_articles=n_raw,
        n_canonical_articles=n_canon,
        n_syndicated_collapsed=n_raw - n_canon,
        n_distinct_portals=len(portals),
        n_media_groups=len(groups),
        media_groups=groups,
        portals=portals,
    )


def compute_story_sov(
    entity_stories: Mapping[str, Sequence[Sequence[StoryMember]]],
    media_groups: Optional[Mapping[str, str]] = None,
) -> Dict[str, dict]:
    """Compute syndication-collapsed story-level Share of Voice across entities using distinct media groups per story."""
    group_map = media_groups if media_groups is not None else load_media_groups()
    per_entity: Dict[str, dict] = {}
    total_group_reach = 0

    for entity_key, stories in entity_stories.items():
        reaches = [compute_story_reach(story, media_groups=group_map) for story in stories]
        group_reach = sum(r.n_media_groups for r in reaches)
        total_group_reach += group_reach
        per_entity[entity_key] = {
            "n_stories": len(reaches),
            "raw_articles": sum(r.n_raw_articles for r in reaches),
            "canonical_articles": sum(r.n_canonical_articles for r in reaches),
            "syndicated_collapsed": sum(r.n_syndicated_collapsed for r in reaches),
            "media_group_reach": group_reach,
            "share_of_voice": 0.0,
        }

    if total_group_reach > 0:
        for stats in per_entity.values():
            stats["share_of_voice"] = stats["media_group_reach"] / total_group_reach
    return per_entity


def _words(body: str) -> List[str]:
    return _WORD_RE.findall((body or "").lower())


def body_minhash(body: str) -> Optional[MinHash]:
    """Build a deterministic 3-word-shingle MinHash signature (aligned with core/syndication.py)."""
    words = _words(body)
    if len(words) < MIN_BODY_WORDS:
        return None
    mh = MinHash(num_perm=NUM_PERM, seed=SEED)
    for i in range(max(1, len(words) - SHINGLE_WORDS + 1)):
        mh.update(" ".join(words[i : i + SHINGLE_WORDS]).encode("utf-8"))
    return mh


def _sort_key(member: StoryMember) -> Tuple[float, int]:
    assert member.published_at is not None
    return (member.published_at.timestamp(), int(member.sitemap_id))


def _is_wire_event(
    ordered: Sequence[StoryMember],
    signatures: Sequence[Optional[MinHash]],
    jaccard_threshold: float,
) -> Tuple[bool, str]:
    """Return True if the event is an ANTARANEWS wire cascade (first mover or >=50% followers mirror/cite wire)."""
    if not ordered:
        return False, ""
    if _norm_source(ordered[0].source) == WIRE_SOURCE:
        return True, "first_mover_antaranews"

    wire_indices = [i for i, m in enumerate(ordered) if _norm_source(m.source) == WIRE_SOURCE]
    non_wire_indices = [i for i, m in enumerate(ordered) if _norm_source(m.source) != WIRE_SOURCE]
    if not non_wire_indices:
        return True, "all_antaranews"

    # Followers after the earliest timestamp (or all non-wire members if ANTARANEWS is present)
    followers = [i for i in non_wire_indices if i > 0]
    if not followers:
        return False, ""

    wire_cited_or_mirrored = 0
    for idx in followers:
        m = ordered[idx]
        cited = bool(_WIRE_CITE_RE.search(f"{m.headline}\n{m.body}"))
        mirrored = False
        if not cited and wire_indices and signatures[idx] is not None:
            for w_idx in wire_indices:
                if signatures[w_idx] is not None and signatures[idx].jaccard(signatures[w_idx]) >= jaccard_threshold:
                    mirrored = True
                    break
        if cited or mirrored:
            wire_cited_or_mirrored += 1

    if wire_cited_or_mirrored / len(followers) >= 0.5:
        return True, f"wire_followers={wire_cited_or_mirrored}/{len(followers)}"
    return False, ""


def _find_pr_blast_burst(
    ordered: Sequence[StoryMember],
    signatures: Sequence[Optional[MinHash]],
    group_map: Mapping[str, str],
    window_minutes: float = PR_BLAST_WINDOW_MINUTES,
    min_portals: int = PR_BLAST_MIN_PORTALS,
    min_groups: int = PR_BLAST_MIN_GROUPS,
    min_jaccard: float = PR_BLAST_MIN_JACCARD,
) -> Optional[Tuple[Tuple[int, ...], float, float, int, int]]:
    """Find a <= window_minutes burst of >= min_portals across >= min_groups with pairwise MinHash Jaccard >= min_jaccard."""
    n = len(ordered)
    window_sec = window_minutes * 60.0
    timestamps = [m.published_at.timestamp() for m in ordered]
    sources = [_norm_source(m.source) for m in ordered]
    groups = [media_group_of(s, group_map) for s in sources]

    # Precompute pairwise Jaccard only for pairs within window_sec
    pair_jacc: Dict[Tuple[int, int], float] = {}
    for i in range(n):
        if signatures[i] is None:
            continue
        for j in range(i + 1, n):
            if timestamps[j] - timestamps[i] > window_sec:
                break
            if signatures[j] is None:
                continue
            j_val = float(signatures[i].jaccard(signatures[j]))
            if j_val >= min_jaccard:
                pair_jacc[(i, j)] = j_val
                pair_jacc[(j, i)] = j_val

    if not pair_jacc:
        return None

    best: Optional[Tuple[Tuple[int, ...], float, float, int, int]] = None
    for i in range(n):
        if signatures[i] is None:
            continue
        # Candidate neighbors in [t_i, t_i + window_sec] that have Jaccard >= min_jaccard with i
        neighbors = [
            j
            for j in range(i + 1, n)
            if timestamps[j] - timestamps[i] <= window_sec and (i, j) in pair_jacc
        ]
        if len(neighbors) < min_portals - 1:
            continue

        # Build a greedy pairwise clique anchored at i, preferring distinct portals and distinct media groups
        clique = [i]
        seen_portals = {sources[i]}
        for j in neighbors:
            if sources[j] in seen_portals:
                continue
            if all((c, j) in pair_jacc for c in clique):
                clique.append(j)
                seen_portals.add(sources[j])

        clique_groups = {groups[idx] for idx in clique}
        if len(seen_portals) >= min_portals and len(clique_groups) >= min_groups:
            pair_vals = [
                pair_jacc[(clique[a], clique[b])]
                for a in range(len(clique))
                for b in range(a + 1, len(clique))
            ]
            min_j = min(pair_vals)
            span_min = (timestamps[clique[-1]] - timestamps[clique[0]]) / 60.0
            sids = tuple(int(ordered[idx].sitemap_id) for idx in clique)
            cand = (sids, span_min, min_j, len(seen_portals), len(clique_groups))
            if best is None or (cand[3], cand[4], cand[2]) > (best[3], best[4], best[2]):
                best = cand
    return best


def classify_event_origin(
    members: Sequence[StoryMember],
    media_groups: Optional[Mapping[str, str]] = None,
    window_minutes: float = PR_BLAST_WINDOW_MINUTES,
    min_portals: int = PR_BLAST_MIN_PORTALS,
    min_groups: int = PR_BLAST_MIN_GROUPS,
    min_jaccard: float = PR_BLAST_MIN_JACCARD,
    scoop_lead_minutes: float = SCOOP_LEAD_MINUTES,
) -> OriginClassification:
    """Classify an event strictly into ('scoop', 'wire', 'pr_blast', 'organic') per ADR-043."""
    group_map = media_groups if media_groups is not None else load_media_groups()
    timestamped = [m for m in members if m.published_at is not None]
    ordered = sorted(timestamped, key=_sort_key)

    all_portals = {_norm_source(m.source) for m in members if _norm_source(m.source)}
    all_groups = {media_group_of(s, group_map) for s in all_portals}

    if len(ordered) < 2:
        return OriginClassification(
            origin_kind="organic",
            n_portals=len(all_portals),
            n_media_groups=len(all_groups),
            reason="fewer_than_2_timestamped_members",
        )

    signatures = [body_minhash(m.body) for m in ordered]

    # 1. Wire (ANTARANEWS first mover or >=50% followers cite/mirror wire) takes precedence over pr_blast
    is_wire, wire_reason = _is_wire_event(ordered, signatures, jaccard_threshold=min_jaccard)
    if is_wire:
        return OriginClassification(
            origin_kind="wire",
            n_portals=len(all_portals),
            n_media_groups=len(all_groups),
            reason=wire_reason,
        )

    # 2. PR blast (>=3 portals spanning >=2 media groups within 15 min and pairwise body MinHash Jaccard >= 0.55)
    burst = _find_pr_blast_burst(
        ordered,
        signatures,
        group_map,
        window_minutes=window_minutes,
        min_portals=min_portals,
        min_groups=min_groups,
        min_jaccard=min_jaccard,
    )
    if burst is not None:
        sids, span_min, min_j, n_p, n_g = burst
        return OriginClassification(
            origin_kind="pr_blast",
            n_portals=n_p,
            n_media_groups=n_g,
            burst_span_minutes=round(span_min, 3),
            min_pair_jaccard=round(min_j, 4),
            burst_sitemap_ids=sids,
            reason=f"burst_{n_p}p_{n_g}g_{span_min:.1f}m_j{min_j:.2f}",
        )

    # 3. Scoop (single originating portal leads all other distinct media groups by >= 30 min)
    first = ordered[0]
    first_group = media_group_of(first.source, group_map)
    other_group_members = [m for m in ordered[1:] if media_group_of(m.source, group_map) != first_group]
    if other_group_members:
        lead_seconds = other_group_members[0].published_at.timestamp() - first.published_at.timestamp()
        if lead_seconds >= scoop_lead_minutes * 60.0:
            return OriginClassification(
                origin_kind="scoop",
                n_portals=len(all_portals),
                n_media_groups=len(all_groups),
                reason=f"lead_{lead_seconds / 60.0:.1f}m_by_{_norm_source(first.source)}",
            )

    # 4. Organic
    return OriginClassification(
        origin_kind="organic",
        n_portals=len(all_portals),
        n_media_groups=len(all_groups),
        reason="organic_multi_outlet",
    )


def persist_event_origin_kinds(
    session,
    event_ids: Optional[Sequence[int]] = None,
    media_groups: Optional[Mapping[str, str]] = None,
) -> Dict[int, str]:
    """Classify events from DB and persist `events.origin_kind` strictly within ORIGIN_KINDS."""
    group_map = media_groups if media_groups is not None else load_media_groups()

    if event_ids is not None:
        if not event_ids:
            return {}
        rows = session.execute(
            text(
                "SELECT em.event_id, em.sitemap_id, em.canonical_sitemap_id, s.sources, "
                "s.published_at, COALESCE(s.headline, ''), COALESCE(a.extracted_text, '') "
                "FROM event_members em "
                "JOIN sitemaps s ON s.sitemap_id = em.sitemap_id "
                "LEFT JOIN articles a ON a.sitemap_id = em.sitemap_id "
                "WHERE em.event_id = ANY(:ids) "
                "ORDER BY em.event_id, s.published_at NULLS LAST, em.sitemap_id"
            ),
            {"ids": [int(e) for e in event_ids]},
        ).fetchall()
    else:
        rows = session.execute(
            text(
                "SELECT em.event_id, em.sitemap_id, em.canonical_sitemap_id, s.sources, "
                "s.published_at, COALESCE(s.headline, ''), COALESCE(a.extracted_text, '') "
                "FROM event_members em "
                "JOIN events e ON e.event_id = em.event_id "
                "JOIN sitemaps s ON s.sitemap_id = em.sitemap_id "
                "LEFT JOIN articles a ON a.sitemap_id = em.sitemap_id "
                "WHERE e.status IN ('active', 'frozen') AND e.n_outlets >= 2 "
                "ORDER BY em.event_id, s.published_at NULLS LAST, em.sitemap_id"
            )
        ).fetchall()

    by_event: Dict[int, List[StoryMember]] = {}
    for eid, sid, canon_sid, src, pub_at, headline, body in rows:
        by_event.setdefault(int(eid), []).append(
            StoryMember(
                sitemap_id=int(sid),
                source=src or "",
                canonical_sitemap_id=int(canon_sid),
                published_at=pub_at,
                body=body or "",
                headline=headline or "",
            )
        )

    results: Dict[int, str] = {}
    for eid, members in by_event.items():
        res = classify_event_origin(members, media_groups=group_map)
        if res.origin_kind not in ORIGIN_KINDS:
            raise ValueError(f"Invalid origin_kind {res.origin_kind!r} for event_id={eid}")
        session.execute(
            text("UPDATE events SET origin_kind = :kind WHERE event_id = :eid"),
            {"kind": res.origin_kind, "eid": eid},
        )
        results[eid] = res.origin_kind
    return results


def is_pr_blast_badge_enabled(manifest_path: Optional[Path] = None) -> bool:
    """Read the frozen G43-2 eligibility manifest; defaults to False (fail-closed) when missing or below bar."""
    path = manifest_path or PR_BLAST_ELIGIBILITY_PATH
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    if not bool(data.get("badge_enabled")):
        return False
    res = data.get("result", {})
    n = int(res.get("n", data.get("sample_size", 0)))
    lb = float(res.get("wilson_lb_95", 0.0))
    ant = int(data.get("scan_counts", {}).get("antaranews_in_pr_blast", 0))
    cal_ok = bool(data.get("calibration", {}).get("calibrated", False))
    return cal_ok and n >= 150 and lb >= 0.88 and ant == 0
