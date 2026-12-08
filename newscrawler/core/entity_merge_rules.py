"""SYS-225 (#497, ADR-034 §3, §6): the plan of a merge batch over persons and organisations. Pure.

Two entities of one type join when they share a Wikidata QID (SYS-224) or a ticker, or a name rule gives them a
common key:
  "Name (ACR)" <-> "ACR" <-> "Name"   either order, one side a single word; an ACR keys its most-mentioned long name
  leading honorifics stripped         Bapak, Ibu, H., Dr., Ir., Prof. ...
  the "RI" / "Republik Indonesia" suffix stripped
  edit distance <= 1 between names of >= 12 characters, unless the edit is in a number or a word of <= 3 letters
Only a key an anchor (the batch's top N) holds links anything, so the tail never merges among itself. A
single-word PERSON is in no group and a single-word key never links persons: "Prabowo" is also Listyo Sigit
Prabowo's (ADR-034 §6). The survivor of a group is its member with the most mentions."""
import re
from collections import defaultdict
from typing import Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

from newscrawler.core.entity_normalizer import EntityNormalizer

HONORIFICS = frozenset({"bapak", "pak", "ibu", "bu", "h", "hj", "dr", "drs", "dra", "ir", "prof", "kh"})
MIN_EDIT_LENGTH = 12
_PAREN = re.compile(r"^(.+?)\s*\(([^()]+)\)$")
_NUMBER = re.compile(r"^(\d+|x{0,2}(ix|iv|v?i{0,3}))$")

_normalize = EntityNormalizer().normalize


class Entity(NamedTuple):
    entity_id: int
    name: str
    normalized_name: str
    entity_type: str
    ticker: Optional[str]
    mentions: int


class MergeGroup(NamedTuple):
    survivor: Entity
    merged: List[Entity]


def strip_name(normalized: str) -> str:
    """Leading honorifics and the RI / Republik Indonesia suffix off a normalised name; never down to nothing."""
    words = normalized.split()
    while len(words) > 1 and words[0] in HONORIFICS:
        words = words[1:]
    if len(words) > 1 and words[-1] == "ri":
        words = words[:-1]
    elif len(words) > 2 and words[-2:] == ["republik", "indonesia"]:
        words = words[:-2]
    return " ".join(words)


def _parenthesised(name: str) -> Optional[Tuple[str, str]]:
    """("long name", "acr") of "Long Name (ACR)" or "ACR (Long Name)", both normalised and stripped, or None. One
    side must be a single word: "Partai Demokrat (Amerika Serikat)" qualifies a name, it is no acronym."""
    m = _PAREN.match(name.strip())
    if not m:
        return None
    outer, inner = strip_name(_normalize(m.group(1))), strip_name(_normalize(m.group(2)))
    if not outer or not inner or outer == inner:
        return None
    if len(inner.split()) == 1:
        return outer, inner
    return (inner, outer) if len(outer.split()) == 1 else None


def _within_one_edit(a: str, b: str) -> bool:
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:] if len(a) < len(b) else a[i + 1:] == b[i + 1:]


def _edit_is_no_typo(a: str, b: str) -> bool:
    """The edit is in a number or in a word of three letters or fewer: Komisi II / III, DPR / DPRD, SDM / ESDM."""
    return any(_NUMBER.match(w) or len(w) <= 3 for w in set(a.split()) ^ set(b.split()))


def _deletions(s: str) -> Set[str]:
    return {s} | {s[:i] + s[i + 1:] for i in range(len(s))}


def _name_keys(entity: Entity, acronym_owner: Dict[Tuple[str, str], str]) -> Set[str]:
    keys = {entity.normalized_name, strip_name(entity.normalized_name)}
    split = _parenthesised(entity.name)
    if split:
        long_name, acr = split
        keys.add(long_name)
        if acronym_owner[(entity.entity_type, acr)] == long_name:
            keys.add(acr)
    if entity.entity_type == "PERSON":
        keys = {k for k in keys if len(k.split()) > 1}
    return {k for k in keys if k}


def build_batch_plan(entities: Iterable[Entity], anchors: Iterable[int], qids: Dict[int, str]) -> List[MergeGroup]:
    """The merge groups that hold at least one anchor, the biggest survivor first. `qids`: entity_id -> QID."""
    rows = [e for e in entities if not (e.entity_type == "PERSON" and len(e.normalized_name.split()) < 2)]
    by_id = {e.entity_id: e for e in rows}
    anchor_ids = {a for a in anchors if a in by_id}
    # an ACR links only to the long name that carries it in the most mentions ("Polri" is also written
    # "Polri (Indonesian National Police)"; "BPS" may stand for a second body)
    carried: Dict[Tuple[str, str], Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in rows:
        split = _parenthesised(e.name)
        if split:
            carried[(e.entity_type, split[1])][split[0]] += e.mentions
    acronym_owner = {k: max(v.items(), key=lambda kv: (kv[1], kv[0]))[0] for k, v in carried.items()}

    buckets: Dict[tuple, List[int]] = defaultdict(list)
    for e in rows:
        for key in _name_keys(e, acronym_owner):
            buckets[("name", e.entity_type, key)].append(e.entity_id)
        if e.ticker:
            buckets[("ticker", e.entity_type, e.ticker)].append(e.entity_id)
        if qids.get(e.entity_id):
            buckets[("qid", e.entity_type, qids[e.entity_id])].append(e.entity_id)

    parent = {i: i for i in by_id}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        parent[find(a)] = find(b)

    for members in buckets.values():
        if len(members) > 1 and anchor_ids.intersection(members):
            for other in members[1:]:
                union(members[0], other)

    near: Dict[Tuple[str, str], Set[int]] = defaultdict(set)
    for a in anchor_ids:
        name = by_id[a].normalized_name
        if len(name) >= MIN_EDIT_LENGTH:
            for d in _deletions(name):
                near[(by_id[a].entity_type, d)].add(a)
    for e in rows:
        if len(e.normalized_name) < MIN_EDIT_LENGTH - 1:
            continue
        for d in _deletions(e.normalized_name):
            for a in near.get((e.entity_type, d), ()):
                other = by_id[a].normalized_name
                if (a != e.entity_id and len(e.normalized_name) >= MIN_EDIT_LENGTH
                        and _within_one_edit(e.normalized_name, other)
                        and not _edit_is_no_typo(e.normalized_name, other)):
                    union(a, e.entity_id)

    members_of: Dict[int, List[Entity]] = defaultdict(list)
    for i, e in by_id.items():
        members_of[find(i)].append(e)
    groups = []
    for members in members_of.values():
        if len(members) < 2:
            continue
        survivor = min(members, key=lambda e: (-e.mentions, e.entity_id))
        groups.append(MergeGroup(survivor, sorted((e for e in members if e is not survivor),
                                                  key=lambda e: (-e.mentions, e.entity_id))))
    return sorted(groups, key=lambda g: (-g.survivor.mentions, g.survivor.entity_id))
