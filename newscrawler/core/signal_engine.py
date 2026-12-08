"""ADR-009 signal definitions over daily bars (architecture, "Signal definitions"). Pure.

So far the return pieces the group_divergence backtest needs (SYS-213); the engine reuses them."""
import math
from datetime import date
from typing import Dict, List, Mapping, Optional, Sequence

from newscrawler.core.price_source import Bar

BIG_MOVE_SIGMAS = 2.5
SIGMA_DAYS = 60


def market_adjusted(bars: Sequence[Bar], index: Sequence[Bar]) -> Dict[date, float]:
    """Daily r = stock return - IHSG return over the same span, close to close. A day the index lacks has no
    return: a window across it would span an extra session (springboard#45)."""
    closes = {b.date: b.close for b in index}
    out = {}
    for prev, cur in zip(bars, bars[1:]):
        if prev.date in closes and cur.date in closes:
            out[cur.date] = cur.close / prev.close - (closes[cur.date] / closes[prev.date])
    return out


def sigma60(previous: Sequence[float]) -> Optional[float]:
    """The standard deviation of the last SIGMA_DAYS returns before the day; None with fewer."""
    if len(previous) < SIGMA_DAYS:
        return None
    window = previous[-SIGMA_DAYS:]
    mean = sum(window) / SIGMA_DAYS
    return math.sqrt(sum((x - mean) ** 2 for x in window) / (SIGMA_DAYS - 1))      # sample deviation


def big_move(r: float, sigma: float) -> bool:
    return abs(r) >= BIG_MOVE_SIGMAS * sigma


def not_reacted(r: float, sigma: float) -> bool:
    return abs(r) < sigma


def window_return(stock: Mapping[date, Bar], index: Mapping[date, Bar], days: List[date], i: int,
                  w: int) -> Optional[float]:
    """Market-adjusted return over trading days i+1..i+w: from day i+1's open when the stock and the index have
    one, else from day i's close. None when a bar it needs is missing (never filled in)."""
    if i + w >= len(days):
        return None
    first, last = days[i + 1], days[i + w]
    s1, sw, x1, xw = stock.get(first), stock.get(last), index.get(first), index.get(last)
    if not (s1 and sw and x1 and xw):
        return None
    if s1.open and x1.open:
        return sw.close / s1.open - xw.close / x1.open
    s0, x0 = stock.get(days[i]), index.get(days[i])
    if not (s0 and x0):
        return None
    return sw.close / s0.close - xw.close / x0.close
