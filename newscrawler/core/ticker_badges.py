"""v1 ticker-alert badges (ADR-037 §3.1, SYS-291): pure, no I/O.

Only two badges ship in v1. SYS-278 (E1b) kept `[SUSPENSI/UMA]` (LB 0.9527) and dropped DIVIDEN,
LABA/LK, RIGHTS ISSUE/PP and M&A; INSIDER was dropped before E1b for supply. `[Paywall]` marks a
Kontan Insight URL. Tier F (an opinion/SEO headline) wins over the event badge.
"""
from typing import List, Mapping
from urllib.parse import urlparse
import re

from newscrawler.core.badge_anchors import BADGE_PATTERNS
from newscrawler.core.ticker_tagger import TIER_F_RE


SUSPENSI_UMA = "[SUSPENSI/UMA]"
PAYWALL = "[Paywall]"
# SYS-278's finance-context check: the suspension must be of a listed stock, not an account or a licence.
SUSPENSI_CTX_RE = re.compile(r"\b(saham|emiten|bei|idx|ihsg|bursa|tbk|perseroan|fca|ara|arb|pasar modal)\b", re.I)


def is_paywall_url(url: str) -> bool:
    """Kontan Insight: `insight.kontan.co.id` or a `kontan.co.id/insight` path."""
    parsed = urlparse((url or "").strip())
    host = (parsed.netloc or "").lower().split(":")[0]
    if host == "insight.kontan.co.id":
        return True
    return (host == "kontan.co.id" or host.endswith(".kontan.co.id")) and (parsed.path or "").lower().startswith("/insight")


def badges(headline: str, url: str, tags: Mapping[str, str], lead: str = "") -> List[str]:
    """Badges for an article: `tags` is `{ticker: tier}` after verification (`A`, `L`, `F`, `M`)."""
    head = headline or ""
    out: List[str] = []
    if (
        not TIER_F_RE.search(head)
        and any(tier == "A" for tier in tags.values())
        and BADGE_PATTERNS["SUSPENSI/UMA"].search(head)
        and SUSPENSI_CTX_RE.search(f"{head} {(lead or '')[:600]}")
    ):
        out.append(SUSPENSI_UMA)
    if is_paywall_url(url):
        out.append(PAYWALL)
    return out
