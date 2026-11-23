"""SYS-212 (ADR-009): owner groups over KSEI ownership. Pure: the edges come from the latest `as_of` of
entity_relations (source 'ksei'), and the groups are computed on demand, never stored."""
from typing import Dict, FrozenSet, Hashable, List, NamedTuple, Set, Tuple

from newscrawler.core.entity_normalizer import EntityNormalizer

GROUP_STAKE_PCT = 20        # a non-custodian stake from here up is a group edge
FLAGGED = ("controller", "affiliate")    # the issuer's own CONTROLLER_OR_AFFILIATE flag is one too (owner 2026-11-19)
KINDS = ("holder", "custodian") + FLAGGED
MAX_LISTED = 60             # a component with more listed members is split
# The state's holding and pension funds hold a stake in most BUMN, so their stakes would join every state company
# into one group; they are no group edge at any stake or flag (owner 2026-11-22, SYS-229). Normalised names.
NOT_GROUP_HOLDERS = frozenset({"danantara asset management", "pt taspen persero", "pt asabri persero"})


class Edge(NamedTuple):
    holder: Hashable
    issuer: Hashable
    stake_pct: float
    holder_kind: str
    holder_name: str = ""   # the holder entity's name, for NOT_GROUP_HOLDERS


class Groups(NamedTuple):
    groups: List[FrozenSet]     # holders and issuers; the issuers are the listed members
    removed: List[Edge]         # cut by the split, lowest stake first, for the log


def is_group_edge(edge: Edge) -> bool:
    """Never a custodian: issuers flag their controller's nominee accounts too (EXPERIMENTS.md 2026-11-19)."""
    if edge.holder_kind not in KINDS:
        raise ValueError(f"unknown holder_kind {edge.holder_kind!r} on {edge}")
    if EntityNormalizer().normalize(edge.holder_name) in NOT_GROUP_HOLDERS:
        return False
    return edge.holder_kind != "custodian" and (edge.stake_pct >= GROUP_STAKE_PCT or edge.holder_kind in FLAGGED)


def _components(edges: List[Edge]) -> List[Tuple[Set, List[Edge]]]:
    parent: Dict = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in edges:
        parent[find(e.holder)] = find(e.issuer)
    nodes: Dict = {}
    members: Dict = {}
    for e in edges:
        root = find(e.holder)
        nodes.setdefault(root, set()).update((e.holder, e.issuer))
        members.setdefault(root, []).append(e)
    return [(nodes[r], members[r]) for r in nodes]


def build_groups(edges: List[Edge]) -> Groups:
    """Connected components over the group edges. One with more than MAX_LISTED listed members (issuers) loses
    its lowest-stake edge, again and again, until no part of it is above."""
    listed = {e.issuer for e in edges}
    groups, removed = [], []
    pending = [[e for e in edges if is_group_edge(e)]]
    while pending:
        for nodes, part in _components(pending.pop()):
            if len(nodes & listed) <= MAX_LISTED:
                groups.append(frozenset(nodes))
                continue
            lowest = min(part, key=lambda e: (e.stake_pct, str(e.holder), str(e.issuer)))
            removed.append(lowest)
            pending.append([e for e in part if e is not lowest])
    groups.sort(key=lambda g: (-len(g & listed), sorted(map(str, g))))
    return Groups(groups, removed)
