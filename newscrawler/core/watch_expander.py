"""Deterministic WATCH entity-universe expander (SYS-323, ADR-042)."""
from dataclasses import dataclass, field
import json
from typing import (
    AbstractSet,
    Any,
    Dict,
    Iterable,
    List,
    Mapping,
    NamedTuple,
    Optional,
    Set,
    Tuple,
)

from newscrawler.core.clean_graph import (
    CLEAN_ENTITY_TYPES,
    is_clean_node,
    load_credited_source_names,
)
from newscrawler.core.ksei_ownership import CUSTODIAN_PATTERNS

GLOBAL_SENTINEL_WATCH_ID: int = 0

VALID_EXPANSION_RULES: Tuple[str, ...] = (
    "none",
    "ksei_20pct",
    "w_eff_5pct",
    "controllers",
    "top_k_comention",
)

PROVENANCE_KINDS: Tuple[str, ...] = (
    "seed",
    "ksei_direct",
    "w_eff",
    "controller",
    "comention",
)

DEFAULT_KSEI_MIN_PCT: float = 20.0
DEFAULT_W_EFF_MIN: float = 0.05
DEFAULT_TOP_K_COMENTION: int = 20


def validate_expansion_rule(rule: str) -> str:
    if not isinstance(rule, str) or rule not in VALID_EXPANSION_RULES:
        raise ValueError(
            f"Unsupported expansion_rule {rule!r}; expected one of {VALID_EXPANSION_RULES}"
        )
    return rule


@dataclass(frozen=True)
class WatchSpec:
    slug: str
    name: str
    mode: str
    seed_entity_ids: Tuple[int, ...]
    expansion_rule: str
    watch_id: Optional[int] = None
    facets: Mapping[str, Any] = field(default_factory=dict)
    delivery_channel: str = "web"

    def __post_init__(self) -> None:
        validate_expansion_rule(self.expansion_rule)
        if self.watch_id is not None and self.watch_id < 1:
            raise ValueError(
                f"watch_id must be >= 1 (0 is reserved as global sentinel), got {self.watch_id!r}"
            )


class KseiEdge(NamedTuple):
    holder_id: int
    target_id: int
    stake_pct: float
    holder_kind: Optional[str] = None
    holder_name: Optional[str] = None


class WeffEdge(NamedTuple):
    holder_id: int
    target_id: int
    effective_pct: float
    hop_count: int = 1
    holder_name: Optional[str] = None


class ComentionEdge(NamedTuple):
    entity_a: int
    entity_b: int
    weight: float


@dataclass(frozen=True)
class ExpandedEntity:
    entity_id: int
    provenance: str
    score: Optional[float] = None
    via_entity_id: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "provenance": self.provenance,
            "score": self.score,
            "via_entity_id": self.via_entity_id,
        }


@dataclass(frozen=True)
class WatchExpansionResult:
    expansion_rule: str
    entities: Tuple[ExpandedEntity, ...]
    excluded_custodians: int = 0
    excluded_unclean: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "expansion_rule": self.expansion_rule,
            "entities": [e.to_dict() for e in self.entities],
            "excluded_custodians": self.excluded_custodians,
            "excluded_unclean": self.excluded_unclean,
        }

    def to_canonical_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))


def _entity_name(entity: Any) -> str:
    if entity is None:
        return ""
    if isinstance(entity, Mapping):
        return str(entity.get("name") or "")
    return str(getattr(entity, "name", "") or "")


def _is_custodian_name(name: str) -> bool:
    if not name:
        return False
    upper = name.upper()
    return any(pattern.search(upper) for pattern in CUSTODIAN_PATTERNS)


def _is_custodian_holder(
    holder_id: int,
    entities: Mapping[int, Any],
    *,
    holder_kind: Optional[str] = None,
    holder_name: Optional[str] = None,
) -> bool:
    if (holder_kind or "").strip().lower() == "custodian":
        return True
    name = holder_name if holder_name is not None else _entity_name(entities.get(holder_id))
    return _is_custodian_name(name)


def _node_is_clean(
    entity_id: int,
    entities: Mapping[int, Any],
    credited_names: AbstractSet[str],
    clean_cache: Dict[int, bool],
) -> bool:
    cached = clean_cache.get(entity_id)
    if cached is not None:
        return cached
    node = entities.get(entity_id)
    if node is None:
        result = True
    else:
        result = is_clean_node(node, credited_names=credited_names)
    clean_cache[entity_id] = result
    return result


def _record_candidate(
    candidates: Dict[int, Tuple[float, int]],
    entity_id: int,
    score: float,
    via_entity_id: int,
) -> None:
    prev = candidates.get(entity_id)
    if prev is None or score > prev[0] or (score == prev[0] and via_entity_id < prev[1]):
        candidates[entity_id] = (score, via_entity_id)


def expand_watch(
    *,
    seed_entity_ids: Iterable[int],
    expansion_rule: str,
    entities: Optional[Mapping[int, Any]] = None,
    ksei_edges: Iterable[KseiEdge] = (),
    w_eff_edges: Iterable[WeffEdge] = (),
    comention_edges: Iterable[ComentionEdge] = (),
    min_ksei_pct: float = DEFAULT_KSEI_MIN_PCT,
    min_w_eff: float = DEFAULT_W_EFF_MIN,
    top_k: int = DEFAULT_TOP_K_COMENTION,
    credited_names: Optional[AbstractSet[str]] = None,
) -> WatchExpansionResult:
    rule = validate_expansion_rule(expansion_rule)
    entity_map: Mapping[int, Any] = entities if entities is not None else {}
    credited = load_credited_source_names() if credited_names is None else credited_names
    clean_cache: Dict[int, bool] = {}

    excluded_custodians = 0
    excluded_unclean = 0

    clean_seeds: Set[int] = set()
    for raw_id in seed_entity_ids:
        eid = int(raw_id)
        if _node_is_clean(eid, entity_map, credited, clean_cache):
            clean_seeds.add(eid)
        else:
            excluded_unclean += 1

    expanded: Dict[int, ExpandedEntity] = {
        eid: ExpandedEntity(entity_id=eid, provenance="seed")
        for eid in clean_seeds
    }

    if rule == "none":
        ordered = tuple(expanded[eid] for eid in sorted(expanded))
        return WatchExpansionResult(
            expansion_rule=rule,
            entities=ordered,
            excluded_custodians=excluded_custodians,
            excluded_unclean=excluded_unclean,
        )

    candidates: Dict[int, Tuple[float, int]] = {}
    provenance = ""

    if rule == "ksei_20pct":
        provenance = "ksei_direct"
        for edge in ksei_edges:
            if _is_custodian_holder(
                edge.holder_id,
                entity_map,
                holder_kind=edge.holder_kind,
                holder_name=edge.holder_name,
            ):
                excluded_custodians += 1
                continue
            if edge.stake_pct < min_ksei_pct:
                continue
            if edge.target_id in clean_seeds and edge.holder_id not in clean_seeds:
                if _node_is_clean(edge.holder_id, entity_map, credited, clean_cache):
                    _record_candidate(candidates, edge.holder_id, float(edge.stake_pct), edge.target_id)
                else:
                    excluded_unclean += 1
            if edge.holder_id in clean_seeds and edge.target_id not in clean_seeds:
                if _node_is_clean(edge.target_id, entity_map, credited, clean_cache):
                    _record_candidate(candidates, edge.target_id, float(edge.stake_pct), edge.holder_id)
                else:
                    excluded_unclean += 1

    elif rule == "w_eff_5pct":
        provenance = "w_eff"
        for edge in w_eff_edges:
            if _is_custodian_holder(
                edge.holder_id,
                entity_map,
                holder_name=edge.holder_name,
            ):
                excluded_custodians += 1
                continue
            if edge.effective_pct < min_w_eff:
                continue
            if edge.target_id in clean_seeds and edge.holder_id not in clean_seeds:
                if _node_is_clean(edge.holder_id, entity_map, credited, clean_cache):
                    _record_candidate(candidates, edge.holder_id, float(edge.effective_pct), edge.target_id)
                else:
                    excluded_unclean += 1
            if edge.holder_id in clean_seeds and edge.target_id not in clean_seeds:
                if _node_is_clean(edge.target_id, entity_map, credited, clean_cache):
                    _record_candidate(candidates, edge.target_id, float(edge.effective_pct), edge.holder_id)
                else:
                    excluded_unclean += 1

    elif rule == "controllers":
        provenance = "controller"
        parents_by_target: Dict[int, List[Tuple[int, float]]] = {}
        for edge in ksei_edges:
            if _is_custodian_holder(
                edge.holder_id,
                entity_map,
                holder_kind=edge.holder_kind,
                holder_name=edge.holder_name,
            ):
                excluded_custodians += 1
                continue
            if (edge.holder_kind or "").strip().lower() != "controller":
                continue
            parents_by_target.setdefault(edge.target_id, []).append(
                (edge.holder_id, float(edge.stake_pct))
            )

        for target_id in parents_by_target:
            parents_by_target[target_id].sort(key=lambda item: (-item[1], item[0]))

        frontier = sorted(clean_seeds)
        visited: Set[int] = set(clean_seeds)
        while frontier:
            next_frontier: Set[int] = set()
            for current in frontier:
                for holder_id, stake_pct in parents_by_target.get(current, ()):
                    if not _node_is_clean(holder_id, entity_map, credited, clean_cache):
                        excluded_unclean += 1
                        continue
                    if holder_id not in clean_seeds:
                        _record_candidate(candidates, holder_id, stake_pct, current)
                    if holder_id not in visited:
                        visited.add(holder_id)
                        next_frontier.add(holder_id)
            frontier = sorted(next_frontier)

    elif rule == "top_k_comention":
        provenance = "comention"
        for edge in comention_edges:
            if edge.entity_a in clean_seeds and edge.entity_b not in clean_seeds:
                if _node_is_clean(edge.entity_b, entity_map, credited, clean_cache):
                    _record_candidate(candidates, edge.entity_b, float(edge.weight), edge.entity_a)
                else:
                    excluded_unclean += 1
            if edge.entity_b in clean_seeds and edge.entity_a not in clean_seeds:
                if _node_is_clean(edge.entity_a, entity_map, credited, clean_cache):
                    _record_candidate(candidates, edge.entity_a, float(edge.weight), edge.entity_b)
                else:
                    excluded_unclean += 1

        ranked = sorted(candidates.items(), key=lambda item: (-item[1][0], item[0]))
        candidates = dict(ranked[: max(0, top_k)])

    for eid, (score, via_id) in candidates.items():
        expanded[eid] = ExpandedEntity(
            entity_id=eid,
            provenance=provenance,
            score=score,
            via_entity_id=via_id,
        )

    ordered = tuple(expanded[eid] for eid in sorted(expanded))
    return WatchExpansionResult(
        expansion_rule=rule,
        entities=ordered,
        excluded_custodians=excluded_custodians,
        excluded_unclean=excluded_unclean,
    )


__all__ = [
    "CLEAN_ENTITY_TYPES",
    "ComentionEdge",
    "DEFAULT_KSEI_MIN_PCT",
    "DEFAULT_TOP_K_COMENTION",
    "DEFAULT_W_EFF_MIN",
    "ExpandedEntity",
    "GLOBAL_SENTINEL_WATCH_ID",
    "KseiEdge",
    "PROVENANCE_KINDS",
    "VALID_EXPANSION_RULES",
    "WatchExpansionResult",
    "WatchSpec",
    "WeffEdge",
    "expand_watch",
    "validate_expansion_rule",
]
