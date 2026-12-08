"""SYS-295 (#608, ADR-037 E4): constructed anchors for the judge panel's `ticker_story` task.

Known-label pairs of articles tagged with one ticker:
- `same` (rule `syndicated`): two copies of one article published within 24 h, found by `core.syndication`'s
  minhash rule;
- `different` (rule `far_apart`): two of the ticker's articles published >= 14 days apart.
A pair is in at most one set. The draw is seeded and independent of the input order, and spreads across tickers
round-robin so no single busy ticker dominates. Pure: no DB read or write."""
import random
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, NamedTuple, Sequence, Tuple

from newscrawler.core import syndication
from newscrawler.core.judge_panel import Anchor

N_SAME, N_DIFFERENT = 30, 30
FAR_APART = timedelta(days=14)
LEAD_CHARS = 600


class StoryCandidate(NamedTuple):
    sitemap_id: int
    source: str
    ticker: str
    company: str
    published_at: datetime
    headline: str
    body: str


class ConstructedStoryPair(NamedTuple):
    anchor: Anchor
    a: StoryCandidate           # the earlier article
    b: StoryCandidate


def panel_item(ticker: str, company: str, a, b) -> dict:
    """The `ticker_story` task's item for two articles (anything with source, published_at, headline, body)."""
    def article(x) -> dict:
        return {"date": x.published_at.strftime("%Y-%m-%d %H:%M %z"), "source": x.source,
                "headline": x.headline, "lead": " ".join((x.body or "").split())[:LEAD_CHARS]}
    return {"ticker": ticker, "company": company, "a": article(a), "b": article(b)}


def _pools(candidates: Sequence[StoryCandidate]):
    """ticker -> same-story pairs, and ticker -> far-apart pairs, each earliest first."""
    by_ticker: Dict[str, List[StoryCandidate]] = defaultdict(list)
    for c in sorted(candidates, key=lambda c: (c.ticker, c.published_at, c.sitemap_id)):
        by_ticker[c.ticker].append(c)
    window = timedelta(hours=syndication.WINDOW_HOURS)
    same: Dict[str, List[Tuple[StoryCandidate, StoryCandidate]]] = {}
    far: Dict[str, List[Tuple[StoryCandidate, StoryCandidate]]] = {}
    for ticker, items in by_ticker.items():
        by_sid = {c.sitemap_id: c for c in items}
        groups = syndication.collapse([syndication.Article(c.sitemap_id, c.source, c.published_at, c.headline, c.body)
                                       for c in items])
        pairs = []
        for g in groups:
            members = [by_sid[m.sitemap_id] for m in g.members]
            # union-find chains copies; a constructed `same` pair is itself within the window
            pairs += [(x, y) for i, x in enumerate(members) for y in members[i + 1:]
                      if y.published_at - x.published_at <= window]
        same[ticker] = pairs
        far[ticker] = [(x, y) for i, x in enumerate(items) for y in items[i + 1:]
                       if y.published_at - x.published_at >= FAR_APART]
    return same, far


def _round_robin(pools: Dict[str, list], k: int, rng: random.Random, seen: set) -> list:
    tickers = sorted(t for t, pairs in pools.items() if pairs)
    rng.shuffle(tickers)
    queues = {t: rng.sample(pools[t], len(pools[t])) for t in tickers}
    picked = []
    while len(picked) < k and any(queues.values()):
        for t in tickers:
            while queues[t]:
                x, y = queues[t].pop()
                key = (t, x.sitemap_id, y.sitemap_id)
                if key not in seen:
                    seen.add(key)
                    picked.append((t, x, y))
                    break
            if len(picked) >= k:
                break
    return picked


def construct_ticker_story_anchors(candidates: Sequence[StoryCandidate], seed: int, n_same: int = N_SAME,
                                   n_different: int = N_DIFFERENT) -> List[ConstructedStoryPair]:
    """Seeded `same` (`syndicated`) and `different` (`far_apart`) anchors."""
    rng = random.Random(seed)
    same, far = _pools(candidates)
    seen: set = set()
    out = [ConstructedStoryPair(Anchor(f"same|{t}|{x.sitemap_id}|{y.sitemap_id}", "same", "constructed", "syndicated"),
                                x, y)
           for t, x, y in _round_robin(same, n_same, rng, seen)]
    out += [ConstructedStoryPair(Anchor(f"diff|{t}|{x.sitemap_id}|{y.sitemap_id}", "different", "constructed",
                                        "far_apart"), x, y)
            for t, x, y in _round_robin(far, n_different, rng, seen)]
    return out
