"""OPS-58 (#523, D6): wrong-merge anchors for the judge panel's `merge` task, wrong by construction so no one has to
label them. Two entities of one type that share a name token are a wrong merge when they hold different tickers
(`ticker`), different accepted QIDs (`qid`, SYS-224's data/wikidata/keys.jsonl), or are two multi-word person names
with different first tokens, neither contained in the other (`person`). A pair that shares a ticker or a QID is
never emitted. Each rule draws at most CAP pairs, seeded, from entities with >= MIN_MENTIONS mentions.
"""
import random
from collections import defaultdict
from typing import Dict, List, NamedTuple, Optional

from newscrawler.core.entity_merge_rules import HONORIFICS, Entity
from newscrawler.core.judge_panel import Anchor

RULES = ("ticker", "qid", "person")
CAP, MIN_MENTIONS = 40, 20


class Constructed(NamedTuple):
    anchor: Anchor
    a: Entity       # the side with more mentions: the merge would fold b into a
    b: Entity


def _words(e: Entity) -> List[str]:
    return [w for w in e.normalized_name.split() if w not in HONORIFICS]


def _different_people(a: Entity, b: Entity) -> bool:
    wa, wb = _words(a), _words(b)
    if a.entity_type != "PERSON" or len(wa) < 2 or len(wb) < 2:
        return False
    # an initial or short form of one first name ("m lutfi" ~ "muhammad lutfi") is not a different person by key
    if wa[0].startswith(wb[0]) or wb[0].startswith(wa[0]):
        return False
    na, nb = " ".join(wa), " ".join(wb)
    return na not in nb and nb not in na


def rule_of(a: Entity, b: Entity, qids: Dict[int, str]) -> Optional[str]:
    """The rule that makes a~b a wrong merge, or None (a shared ticker or QID never is one)."""
    qa, qb = qids.get(a.entity_id), qids.get(b.entity_id)
    if (a.ticker and a.ticker == b.ticker) or (qa and qa == qb):
        return None
    if a.ticker and b.ticker:
        return "ticker"
    if qa and qb:
        return "qid"
    return "person" if _different_people(a, b) else None


def construct_wrong_merges(entities: List[Entity], qids: Dict[int, str], seed: int, cap: int = CAP,
                           min_mentions: int = MIN_MENTIONS) -> List[Constructed]:
    keyed = [e for e in entities if e.mentions >= min_mentions and (
        e.ticker or e.entity_id in qids or (e.entity_type == "PERSON" and len(_words(e)) >= 2))]
    by_id = {e.entity_id: e for e in keyed}
    buckets = defaultdict(set)
    for e in keyed:
        for w in set(_words(e)):
            buckets[(e.entity_type, w)].add(e.entity_id)
    candidates = defaultdict(set)
    for ids in buckets.values():
        ordered = sorted(ids)
        for i, x in enumerate(ordered):
            for y in ordered[i + 1:]:
                rule = rule_of(by_id[x], by_id[y], qids)
                if rule:
                    candidates[rule].add((x, y))
    rng = random.Random(seed)
    out = []
    for rule in RULES:
        pairs = sorted(candidates[rule])
        for x, y in sorted(rng.sample(pairs, min(cap, len(pairs)))):
            a, b = sorted((by_id[x], by_id[y]), key=lambda e: (-e.mentions, e.entity_id))
            out.append(Constructed(Anchor(f"{a.entity_id}<-{b.entity_id}", "wrong", "constructed", rule), a, b))
    return out
