"""SYS-237 (#517, ADR-036; guardrails spec §2, as amended): the branch card the timeline's pair judge reads, built
by code at $0, and the branch-level vetoes that read the same facts.

The medoid atom (minimum average cosine distance of its centroid to the branch's other atoms; ties: the first given)
gives its earliest article's headline, lead (cut to LEAD_CHARS) and every fact it states. Any other fact joins only
when >= MIN_ATOMS distinct atoms state it, at most EXTRA_* of each kind, most frequent first, so a one-off figure in
a reaction piece never reaches the judge or a veto. `card_truncation` says a slot cap cut a consensus fact.

Facts are matched by meaning: an entity by entity_id, a number by value (`source_check.values`, the SYS-87 parser)
and the word after it ("Rp45 M" is "Rp 45 miliar"), a date only when written as an absolute date
(`source_check.date_mentions`; "pekan lalu" is none). Nothing beyond what those parsers find is extracted.
`render` keeps a card within MAX_TOKENS by the extractor's estimate of TOKEN_CHARS characters a token."""
import re
from collections import Counter
from datetime import datetime
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from newscrawler.core import source_check

LEAD_CHARS = 300
MIN_ATOMS = 2
EXTRA_ENTITIES, EXTRA_DATES, EXTRA_NUMBERS = 6, 4, 5
MAX_TOKENS = 240
TOKEN_CHARS = 3.5               # .10x/decisions/product-manager/knowledge-extraction-provider.md
TIE_EPS = 1e-9                  # numpy sums in another order than `_branch_sum`: closer than this is a tie
# what "Rp45 M" abbreviates; M and T only after Rp, where they cannot be metres or tonnes
_SCALE = {"miliar": "miliar", "triliun": "triliun", "juta": "juta", "jt": "juta", "ribu": "ribu", "rb": "ribu"}
_RP_SCALE = {"m": "miliar", "t": "triliun"}
_AFTER = re.compile(r"\s*([^\W\d_]+)")
# a function word after a number counts nothing, so it is no unit ("2 di antaranya", "2023 lalu") (SYS-242)
_NOT_UNIT = {"di", "ke", "dari", "pada", "dan", "atau", "yang", "ini", "itu", "lalu", "untuk", "dengan", "oleh",
             "dalam", "sejak", "hingga", "sampai", "tersebut", "juga"}
_RP_BEFORE = re.compile(r"rp\.?\s*$", re.IGNORECASE)

Entity = Tuple[int, str]                 # (entity_id, name)
Date = Tuple[int, int, str]              # (day, month, as written)
Number = Tuple[str, str, str]            # (canonical value, unit word, as written)


class Article(NamedTuple):
    sitemap_id: int
    published_at: datetime
    headline: str
    lead: str
    entities: Dict[int, str]             # entity_id -> the name this article uses


class Atom(NamedTuple):
    atom_id: str
    articles: Sequence[Article]
    centroid: Sequence[float]


class Card(NamedTuple):
    span: str                            # "2026-11-20" or "2026-11-20..2026-11-22"
    atom_count: int
    headline: str
    lead: str
    entities: List[Entity]
    dates: List[Date]
    numbers: List[Number]
    card_truncation: bool


def _cosine_distance(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return 1.0 - (dot / norm if norm else 0.0)


def _branch_sum(a: Atom, atoms: Sequence[Atom]) -> float:
    return sum(_cosine_distance(a.centroid, o.centroid) for o in atoms if o is not a)


def medoid(atoms: Sequence[Atom]) -> Atom:
    """The sums in numpy (the pure-Python O(n^2 d) loop did not finish on 1,197 atoms, DBT-88); every atom within
    TIE_EPS of the least is re-scored by `_branch_sum`, so float order cannot move the pick from the first given."""
    if not atoms:
        raise ValueError("a branch card needs at least one atom")
    m = np.asarray([a.centroid for a in atoms], dtype=np.float64)
    norms = np.linalg.norm(m, axis=1)
    unit = m / np.where(norms == 0, 1.0, norms)[:, None]
    dist = 1.0 - unit @ unit.T
    dist[norms == 0, :] = 1.0
    dist[:, norms == 0] = 1.0
    first = {}
    same = np.array([first.setdefault(id(a), i) for i, a in enumerate(atoms)])
    dist[same[:, None] == same[None, :]] = 0.0      # `o is not a`: an atom given twice is not its own neighbour
    sums = dist.sum(axis=1)
    close = np.flatnonzero(sums <= sums.min() + TIE_EPS)
    return min((atoms[i] for i in close), key=lambda a: _branch_sum(a, atoms))


def dates(text: str) -> List[Date]:
    return [(day, month, written) for _, day, month, written in source_check.date_mentions(text)]


def numbers(text: str) -> List[Number]:
    """Each number outside a date, by value, with the word after it as its unit (a scale word normalised)."""
    text = source_check.without_dates(text)
    found = []
    for m in source_check._NUMBER.finditer(text):
        after = _AFTER.match(text, m.end())
        unit = after.group(1).lower() if after else ""
        if unit in _NOT_UNIT:
            unit = ""
        if _RP_BEFORE.search(text[:m.start()]):
            unit = _RP_SCALE.get(unit, unit)
        unit = _SCALE.get(unit, unit)
        for value in sorted(source_check.values(m.group())):
            found.append((value, unit, (m.group() + (" " + unit if unit else ""))))
    return found


def _facts(atom: Atom):
    """(entities, dates, numbers) an atom states, each keyed by meaning, in the order first written."""
    entities: Dict[int, str] = {}
    by_date: Dict[Tuple[int, int], Date] = {}
    by_number: Dict[Tuple[str, str], Number] = {}
    for article in sorted(atom.articles, key=lambda a: (a.published_at, a.sitemap_id)):
        for entity_id, name in article.entities.items():
            entities.setdefault(entity_id, name)
        text = f"{article.headline}. {article.lead}"
        for d in dates(text):
            by_date.setdefault(d[:2], d)
        for n in numbers(text):
            by_number.setdefault(n[:2], n)
    return entities, by_date, by_number


def _extras(per_atom: List[dict], anchor: dict, cap: int):
    """The facts of >= MIN_ATOMS atoms that the anchor lacks, most frequent first (ties: first seen), capped."""
    counts = Counter(key for facts in per_atom for key in facts)
    first = {}
    for facts in per_atom:
        for key, value in facts.items():
            first.setdefault(key, value)
    ranked = sorted((k for k, c in counts.items() if c >= MIN_ATOMS and k not in anchor),
                    key=lambda k: -counts[k])
    return [(k, first[k]) for k in ranked[:cap]], len(ranked) > cap


def build_card(atoms: Sequence[Atom]) -> Card:
    centre = medoid(atoms)
    article = min(centre.articles, key=lambda a: (a.published_at, a.sitemap_id))
    facts = [_facts(a) for a in atoms]
    anchor_entities, anchor_dates, anchor_numbers = _facts(centre)
    extra_entities, cut_e = _extras([f[0] for f in facts], anchor_entities, EXTRA_ENTITIES)
    extra_dates, cut_d = _extras([f[1] for f in facts], anchor_dates, EXTRA_DATES)
    extra_numbers, cut_n = _extras([f[2] for f in facts], anchor_numbers, EXTRA_NUMBERS)
    days = sorted(a.published_at.date().isoformat() for atom in atoms for a in atom.articles)
    return Card(
        span=days[0] if days[0] == days[-1] else f"{days[0]}..{days[-1]}",
        atom_count=len(atoms),
        headline=article.headline,
        lead=article.lead[:LEAD_CHARS],
        entities=list(anchor_entities.items()) + extra_entities,
        dates=list(anchor_dates.values()) + [d for _, d in extra_dates],
        numbers=list(anchor_numbers.values()) + [n for _, n in extra_numbers],
        card_truncation=cut_e or cut_d or cut_n,
    )


def veto(a: Card, b: Card, target_id: int) -> Optional[str]:
    """The named branch-level veto, or None. Both cards must state the kind of fact for it to conflict:
    absolute dates with no (day, month) in common; for one unit, numbers with no value in common; non-target
    entities with no entity_id in common."""
    days_a, days_b = {d[:2] for d in a.dates}, {d[:2] for d in b.dates}
    if days_a and days_b and not days_a & days_b:
        return "conflicting_date"
    units: Dict[str, Tuple[set, set]] = {}
    for side, card in enumerate((a, b)):
        for value, unit, _ in card.numbers:
            if unit:
                units.setdefault(unit, (set(), set()))[side].add(value)
    if any(va and vb and not va & vb for va, vb in units.values()):
        return "conflicting_number"
    others_a = {e for e, _ in a.entities} - {target_id}
    others_b = {e for e, _ in b.entities} - {target_id}
    if others_a and others_b and not others_a & others_b:
        return "disjoint_entities"
    return None


def _text(card: Card, label: str, lead: str, entities, dates_, numbers_) -> str:
    return (f"[BRANCH {label}] (span: {card.span} | angles: {card.atom_count})\n"
            f"Headline: {card.headline}\nLead: {lead}\n"
            f"Entities: {', '.join(name for _, name in entities)}\n"
            f"Stated Dates: {', '.join(d[2] for d in dates_)}\n"
            f"Key Numbers: {', '.join(n[2] for n in numbers_)}")


def tokens(text: str) -> float:
    return len(text) / TOKEN_CHARS


def render(card: Card, label: str = "A") -> str:
    """The card as the judge reads it, within MAX_TOKENS: the lead is shortened first, then the headline, then the
    last-listed facts are dropped (extras before the medoid's own, which come first)."""
    lead, headline = card.lead, card.headline
    entities, dates_, numbers_ = list(card.entities), list(card.dates), list(card.numbers)

    def text():
        return _text(card._replace(headline=headline), label, lead, entities, dates_, numbers_)

    while tokens(text()) > MAX_TOKENS and lead:
        lead = lead[:max(0, len(lead) - 20)].rstrip()
    while tokens(text()) > MAX_TOKENS and len(headline) > 80:
        headline = headline[:len(headline) - 20].rstrip()
    while tokens(text()) > MAX_TOKENS and (entities or dates_ or numbers_):
        longest = max((entities, dates_, numbers_), key=len)
        longest.pop()
    return text()
