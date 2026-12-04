"""SYS-277 (#585, ADR-037 E1): constructed anchors for the judge panel's `ticker` task.

Builds deterministic known-label `(article, ticker)` pairs from pre-dev corpus candidates:
- `about` (rule `code_anchored`): single-ticker fast-lane articles with `Tbk (XXXX)` in the lead
  and the same non-collision code in the headline.
- `not_about` (rule `listed_only`): market recap / list articles paired with a valid ticker
  they only list in the body (absent from the headline).
- `not_about` (rule `collision`): non-finance articles without finance context whose headline
  carries an uppercase collision acronym (e.g. KONI, CSIS, NATO, KBRI) paired with that IDX ticker.
Pure: no DB read or write."""
import random
from collections import defaultdict
from typing import Dict, List, NamedTuple, Sequence, Tuple

from newscrawler.core.judge_panel import Anchor


N_ABOUT, N_LIST, N_COLLISION = 30, 15, 15


class TickerCandidate(NamedTuple):
    sitemap_id: int
    date: str
    source: str
    ticker: str
    company: str
    headline: str
    lead: str


class ConstructedTicker(NamedTuple):
    anchor: Anchor
    candidate: TickerCandidate


def _sample_diverse(
    cands: Sequence[TickerCandidate],
    k: int,
    rng: random.Random,
    seen_pairs: set,
) -> List[TickerCandidate]:
    """Sample up to `k` candidates round-robin across tickers so no single acronym dominates."""
    by_ticker: Dict[str, List[TickerCandidate]] = defaultdict(list)
    for c in sorted(cands, key=lambda x: (x.sitemap_id, x.ticker)):
        if (c.sitemap_id, c.ticker) not in seen_pairs:
            by_ticker[c.ticker].append(c)
    tickers = list(by_ticker.keys())
    rng.shuffle(tickers)
    for t in tickers:
        rng.shuffle(by_ticker[t])
    picked: List[TickerCandidate] = []
    while len(picked) < k:
        progressed = False
        for t in tickers:
            if by_ticker[t]:
                c = by_ticker[t].pop()
                if (c.sitemap_id, c.ticker) not in seen_pairs:
                    seen_pairs.add((c.sitemap_id, c.ticker))
                    picked.append(c)
                    progressed = True
                    if len(picked) >= k:
                        break
        if not progressed:
            break
    return picked


def construct_ticker_anchors(
    about_cands: Sequence[TickerCandidate],
    list_cands: Sequence[TickerCandidate],
    collision_cands: Sequence[TickerCandidate],
    seed: int,
    n_about: int = N_ABOUT,
    n_list: int = N_LIST,
    n_collision: int = N_COLLISION,
) -> List[ConstructedTicker]:
    """Construct seeded `about` (`code_anchored`) and `not_about` (`listed_only`, `collision`) anchors."""
    rng = random.Random(seed)
    seen: set = set()
    out: List[ConstructedTicker] = []

    about_sorted = sorted(about_cands, key=lambda x: (x.sitemap_id, x.ticker))
    for c in rng.sample(about_sorted, min(n_about, len(about_sorted))):
        if (c.sitemap_id, c.ticker) in seen:
            continue
        seen.add((c.sitemap_id, c.ticker))
        out.append(
            ConstructedTicker(
                Anchor(f"about|{c.sitemap_id}|{c.ticker}", "about", "constructed", "code_anchored"),
                c,
            )
        )

    for c in _sample_diverse(list_cands, n_list, rng, seen):
        out.append(
            ConstructedTicker(
                Anchor(f"list|{c.sitemap_id}|{c.ticker}", "not_about", "constructed", "listed_only"),
                c,
            )
        )

    for c in _sample_diverse(collision_cands, n_collision, rng, seen):
        out.append(
            ConstructedTicker(
                Anchor(f"coll|{c.sitemap_id}|{c.ticker}", "not_about", "constructed", "collision"),
                c,
            )
        )
    return out
