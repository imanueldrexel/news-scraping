"""SYS-278 (#586): constructed anchors for the `badge` judge-panel task (pure, no DB I/O)."""
from dataclasses import dataclass
import random
import re
from typing import Dict, List, Sequence, Tuple

from newscrawler.core import judge_panel as jp


EVENT_BADGES: Tuple[str, ...] = (
    "DIVIDEN",
    "LABA/LK",
    "RIGHTS ISSUE/PP",
    "SUSPENSI/UMA",
    "M&A",
)

BADGE_PATTERNS: Dict[str, re.Pattern] = {
    "DIVIDEN": re.compile(r"\bdividen\b", re.I),
    "LABA/LK": re.compile(r"\b(laba|rugi bersih|laporan keuangan|kinerja keuangan|pendapatan)\b", re.I),
    "RIGHTS ISSUE/PP": re.compile(r"\b(rights issue|hmetd|private placement|pmthmetd|penambahan modal)\b", re.I),
    "SUSPENSI/UMA": re.compile(r"\b(suspensi|suspend|disuspensi|uma|unusual market activity|digembok)\b", re.I),
    "M&A": re.compile(
        r"\b(akuisisi|mengakuisisi|diakuisisi|merger|caplok|mencaplok|dicaplok|ambil alih|pengambilalihan)\b",
        re.I,
    ),
}


@dataclass(frozen=True)
class BadgeCandidate:
    sitemap_id: int
    date: str
    source: str
    ticker: str
    company: str
    headline: str
    lead: str
    matched_badges: Tuple[str, ...]


@dataclass(frozen=True)
class ConstructedBadgeAnchor:
    anchor: jp.Anchor
    item: dict


def _badge_item(c: BadgeCandidate, badge: str) -> dict:
    return {
        "badge": badge,
        "badge_definition": jp.BADGE_DEFINITIONS[badge],
        "ticker": c.ticker,
        "company": c.company,
        "date": c.date,
        "source": c.source,
        "headline": c.headline,
        "lead": c.lead,
    }


def _clean_other_badges(c: BadgeCandidate, true_badge: str) -> List[str]:
    text = f"{c.headline} {c.lead}"
    return [
        b
        for b in EVENT_BADGES
        if b != true_badge and not BADGE_PATTERNS[b].search(text)
    ]


def construct_badge_anchors(
    candidates: Sequence[BadgeCandidate],
    seed: int,
    n_each: int = 25,
) -> List[ConstructedBadgeAnchor]:
    """Build deterministic `correct` (true positive) and `wrong` (same headline, swapped badge) anchors."""
    rng = random.Random(seed)
    eligible: Dict[str, List[BadgeCandidate]] = {b: [] for b in EVENT_BADGES}
    seen_ids = set()
    for c in sorted(candidates, key=lambda x: (x.sitemap_id, x.ticker)):
        if c.sitemap_id in seen_ids or len(c.matched_badges) != 1:
            continue
        if not (c.headline or "").strip() or not (c.lead or "").strip():
            continue
        true_badge = c.matched_badges[0]
        if true_badge not in eligible or not _clean_other_badges(c, true_badge):
            continue
        seen_ids.add(c.sitemap_id)
        eligible[true_badge].append(c)

    chosen: List[Tuple[BadgeCandidate, str]] = []
    chosen_sids = set()
    per_badge = max(1, n_each // len(EVENT_BADGES))
    for b in EVENT_BADGES:
        pool = list(eligible[b])
        rng.shuffle(pool)
        take = pool[:per_badge]
        for c in take:
            chosen.append((c, b))
            chosen_sids.add(c.sitemap_id)

    if len(chosen) < n_each:
        leftover: List[Tuple[BadgeCandidate, str]] = []
        for b in EVENT_BADGES:
            for c in eligible[b]:
                if c.sitemap_id not in chosen_sids:
                    leftover.append((c, b))
        rng.shuffle(leftover)
        for c, b in leftover[: n_each - len(chosen)]:
            chosen.append((c, b))
            chosen_sids.add(c.sitemap_id)

    out: List[ConstructedBadgeAnchor] = []
    for c, true_badge in chosen:
        other_badge = rng.choice(_clean_other_badges(c, true_badge))
        corr_id = f"{c.sitemap_id}|{c.ticker}|{true_badge}"
        wrong_id = f"{c.sitemap_id}|{c.ticker}|{other_badge}"
        out.append(
            ConstructedBadgeAnchor(
                anchor=jp.Anchor(corr_id, "correct", "constructed", "true_positive"),
                item=_badge_item(c, true_badge),
            )
        )
        out.append(
            ConstructedBadgeAnchor(
                anchor=jp.Anchor(wrong_id, "wrong", "constructed", "swapped_badge"),
                item=_badge_item(c, other_badge),
            )
        )
    return out
