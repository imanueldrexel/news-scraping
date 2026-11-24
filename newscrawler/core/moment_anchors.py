"""OPS-57 (#515, ADR-036): known-label anchors for the judge panel's `moment` task, built from an entity's syndicated
copy groups (core.syndication) so no one has to label them. A group of >= MIN_OUTLETS outlets is one occurrence:
`pure` (rule `syndicated`). Two groups of one entity whose canonical articles are more than SPLICE_GAP_DAYS apart --
past a moment's 7-day span cap, so never one moment -- and whose titles share under SPLICE_TITLE_JACCARD of their
words are spliced into one `mixed` moment (rule `splice`), MEMBERS articles from each. Each kind draws at most CAP
anchors, seeded. Pure: no DB read or write."""
import random
import re
from datetime import timedelta
from typing import Dict, List, NamedTuple, Sequence, Tuple

from newscrawler.core.judge_panel import Anchor
from newscrawler.core.syndication import Article, Group

CAP, MIN_OUTLETS, MEMBERS = 40, 2, 2
SPLICE_GAP_DAYS, SPLICE_TITLE_JACCARD = 7, 0.2
_WORD = re.compile(r"\w+")


class ConstructedMoment(NamedTuple):
    anchor: Anchor
    entity_id: int
    entity: str
    members: List[Article]      # earliest first


def _title_words(group: Group) -> set:
    return set(_WORD.findall(group.canonical.title.lower()))


def _spliced(a: Group, b: Group) -> bool:
    if b.canonical.published_at - a.canonical.published_at <= timedelta(days=SPLICE_GAP_DAYS):
        return False
    wa, wb = _title_words(a), _title_words(b)
    return len(wa & wb) / len(wa | wb) < SPLICE_TITLE_JACCARD if wa | wb else False


def construct_moment_anchors(groups: Dict[Tuple[int, str], Sequence[Group]], seed: int,
                             cap: int = CAP) -> List[ConstructedMoment]:
    """`groups`: (entity_id, name) -> that entity's copy groups. The pure anchors first, then the splices."""
    pure, splices = [], []
    for (entity_id, name), entity_groups in sorted(groups.items()):
        kept = sorted((g for g in entity_groups if g.n_outlets >= MIN_OUTLETS),
                      key=lambda g: (g.canonical.published_at, g.canonical.sitemap_id))
        pure += [(entity_id, name, g) for g in kept]
        splices += [(entity_id, name, a, b) for i, a in enumerate(kept) for b in kept[i + 1:] if _spliced(a, b)]
    rng = random.Random(seed)
    out = []
    for entity_id, name, g in rng.sample(pure, min(cap, len(pure))):
        out.append(ConstructedMoment(Anchor(f"pure|{entity_id}|{g.canonical.sitemap_id}", "pure", "constructed",
                                            "syndicated"), entity_id, name, list(g.members[:2 * MEMBERS])))
    for entity_id, name, a, b in rng.sample(splices, min(cap, len(splices))):
        members = sorted(list(a.members[:MEMBERS]) + list(b.members[:MEMBERS]),
                         key=lambda m: (m.published_at, m.sitemap_id))
        out.append(ConstructedMoment(Anchor(f"splice|{entity_id}|{a.canonical.sitemap_id}+{b.canonical.sitemap_id}",
                                            "mixed", "constructed", "splice"), entity_id, name, members))
    return out
