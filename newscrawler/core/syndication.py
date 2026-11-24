"""SYS-236 (#516, ADR-036 stage 2): collapse an entity's syndicated copies before any clustering.

Two articles published within WINDOW_HOURS of each other are copies when, by the default `minhash` rule, the
MinHash Jaccard of their bodies' word shingles is >= `jaccard`, or, by the `cosine` rule, their embeddings' cosine
is >= `cosine` and their titles' word Jaccard is >= `title_jaccard`. One rule decides alone; SYS-240 R1 picks the
rule and its thresholds. Copies are grouped by union-find. A group's canonical member is its earliest article (ties:
the lowest sitemap_id); every member counts toward volume, and only distinct sources count toward outlets.
`collapse` is pure: no DB read or write."""
import re
from datetime import datetime, timedelta
from typing import Dict, List, NamedTuple, Optional, Sequence

from datasketch import MinHash

WINDOW_HOURS = 24
JACCARD = 0.8
COSINE, TITLE_JACCARD = 0.95, 0.6
SHINGLE_WORDS = 3
NUM_PERM, SEED = 128, 1         # fixed, so one corpus always collapses the same way
RULES = ("minhash", "cosine")
_WORD = re.compile(r"\w+")


class Article(NamedTuple):
    sitemap_id: int
    source: str
    published_at: datetime
    title: str
    body: str
    embedding: Optional[Sequence[float]] = None     # the `cosine` rule only


class Group(NamedTuple):
    members: List[Article]      # earliest first
    canonical: Article
    n_articles: int
    n_canonical: int            # always 1
    n_outlets: int              # distinct sources


def _words(text: str) -> List[str]:
    return _WORD.findall((text or "").lower())


def _minhash(body: str) -> MinHash:
    words = _words(body)
    m = MinHash(num_perm=NUM_PERM, seed=SEED)
    for i in range(max(1, len(words) - SHINGLE_WORDS + 1)):
        m.update(" ".join(words[i:i + SHINGLE_WORDS]).encode("utf-8"))
    return m


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return dot / norm if norm else 0.0


def collapse(articles: Sequence[Article], rule: str = "minhash", jaccard: float = JACCARD, cosine: float = COSINE,
             title_jaccard: float = TITLE_JACCARD, window_hours: float = WINDOW_HOURS) -> List[Group]:
    """The articles' copy groups, singletons included, ordered by their canonical member."""
    if rule not in RULES:
        raise ValueError(f"rule must be one of {RULES}, not {rule!r}")
    missing = [a.sitemap_id for a in articles if a.published_at is None
               or (rule == "cosine" and a.embedding is None)]
    if missing:
        raise ValueError(f"{rule} rule: no published_at{' or embedding' if rule == 'cosine' else ''} "
                         f"for sitemap_id {missing[:10]}")
    ordered = sorted(articles, key=lambda a: (a.published_at, a.sitemap_id))
    if rule == "minhash":
        signatures = [_minhash(a.body) for a in ordered]
    else:
        titles = [set(_words(a.title)) for a in ordered]
    parent = list(range(len(ordered)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    window = timedelta(hours=window_hours)
    for i, a in enumerate(ordered):
        for j in range(i + 1, len(ordered)):
            if ordered[j].published_at - a.published_at > window:
                break
            if rule == "minhash":
                copy = signatures[i].jaccard(signatures[j]) >= jaccard
            else:
                copy = (_cosine(a.embedding, ordered[j].embedding) >= cosine
                        and _jaccard(titles[i], titles[j]) >= title_jaccard)
            if copy:
                parent[find(j)] = find(i)

    members: Dict[int, List[Article]] = {}
    for i, a in enumerate(ordered):
        members.setdefault(find(i), []).append(a)
    return [Group(group, group[0], len(group), 1, len({a.source for a in group})) for group in members.values()]
