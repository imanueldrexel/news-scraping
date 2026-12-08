#!/usr/bin/env python3
"""
SYS-213 (#479, ADR-009) gate G1: the price half of `group_divergence`, backtested on the whole price lake.

For every trading day and every owner group with >= 3 listed members (link_graph over the latest KSEI as_of
in entity_relations): a member with a big move is a trigger event, the members that had not reacted are its
candidates, and a candidate's outcome is its 5-day market-adjusted return against the mean |return| of the
matched baseline (same sector, same day, not reacted, outside the group). signal_gate decides on events.
Writes reports/group_divergence_backtest_<as_of>.md. Read-only on the DB and the lake.

    venv\\Scripts\\python.exe scripts/experiments/backtest_group_divergence.py

Exit codes: 0 report written, 1 refused (no KSEI rows, no sectors, or IHSG gap days in the lake).
"""
import os
import sys
from collections import defaultdict
from datetime import date
from typing import Dict, List, Mapping, Optional, Set

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core.link_graph import Edge, build_groups  # noqa: E402
from newscrawler.core.price_source import FakePriceSource, PriceSource, index_gaps  # noqa: E402
from newscrawler.core.signal_engine import (  # noqa: E402
    big_move, market_adjusted, not_reacted, sigma60, window_return)
from newscrawler.core.signal_gate import MAX_P, MIN_EVENTS, MIN_RATIO, Observation, events, gate  # noqa: E402

WINDOW = 5                  # the detector's one primary window (ADR-009)
MIN_LISTED = 3
CAVEATS = (
    "This tests the price half of the detector only: the live detector also needs group-related news on the "
    "trigger day, which the history before 2026-09 does not have.",
    "Today's ownership (one KSEI file) is applied to the whole past, so a group that formed later is treated as "
    "a group all along, and the lake holds only today's listed companies (survivorship).",
)


def observations(source: PriceSource, groups: List[Set[str]], sectors: Mapping[str, str], start: date, end: date,
                 window: int = WINDOW) -> List[Observation]:
    """One Observation per (trigger event, candidate) with a window return and a non-empty baseline."""
    days = source.trading_days(start, end)
    index = {b.date: b for b in source.index_bars(start, end)}
    stock: Dict[str, Dict[date, object]] = {}
    state: Dict[str, Dict[date, tuple]] = {}         # ticker -> day -> (r, sigma60 before the day)
    for t in sectors:
        bars = source.bars(t, start, end)
        stock[t] = {b.date: b for b in bars}
        returns = market_adjusted(bars, list(index.values()))
        series, state[t] = [], {}
        for d in sorted(returns):
            sigma = sigma60(series)
            if sigma:
                state[t][d] = (returns[d], sigma)
            series.append(returns[d])
    cache: Dict[tuple, Optional[float]] = {}

    def fwd(t, i):
        if (t, i) not in cache:
            cache[(t, i)] = window_return(stock[t], index, days, i, window)
        return cache[(t, i)]

    out = []
    for i, d in enumerate(days):
        calm: Dict[str, List[str]] = defaultdict(list)      # sector -> not-reacted tickers that day
        for t, by_day in state.items():
            if d in by_day and not_reacted(*by_day[d]):
                calm[sectors[t]].append(t)
        for group in groups:
            members = [t for t in group if t in state]
            for mover in members:
                if d not in state[mover] or not big_move(*state[mover][d]):
                    continue
                hint = 1 if state[mover][d][0] > 0 else -1
                for c in members:
                    if c == mover or d not in state[c] or not not_reacted(*state[c][d]):
                        continue
                    ret = fwd(c, i)
                    pool = [x for x in (fwd(b, i) for b in calm[sectors[c]] if b not in group) if x is not None]
                    if ret is not None and pool:
                        out.append(Observation((mover, d), ret, sum(abs(x) for x in pool) / len(pool), hint))
    return out


def _load(session):
    """(as_of, groups as ticker sets with >= MIN_LISTED listed, {ticker: sector or None})."""
    from sqlalchemy import text
    as_of = session.execute(text("SELECT max(as_of) FROM entity_relations WHERE source = 'ksei'")).scalar()
    if as_of is None:
        return None, [], {}
    edges = [Edge(r.subject_id, r.object_id, float(r.stake_pct), r.holder_kind) for r in session.execute(text(
        "SELECT subject_id, object_id, stake_pct, holder_kind FROM entity_relations "
        "WHERE source = 'ksei' AND as_of = :d"), {"d": as_of})]
    ticker_of = {r.entity_id: r.ticker for r in session.execute(text(
        "SELECT entity_id, ticker FROM entities WHERE ticker IS NOT NULL"))}
    groups = [{ticker_of[n] for n in g if n in ticker_of} for g in build_groups(edges).groups]
    sectors = {r.ticker: r.sector for r in session.execute(text("SELECT ticker, sector FROM listed_companies"))}
    return as_of, [g for g in groups if len(g) >= MIN_LISTED], sectors


def report(as_of, groups, obs, start, end, opens: bool) -> str:
    evts = events(obs)
    result = gate(evts)
    lines = [
        "# group_divergence backtest (SYS-213, gate G1)", "",
        f"Ownership: KSEI as_of {as_of}, {len(groups)} groups with >= {MIN_LISTED} listed members. "
        f"Prices: {start} .. {end}. Window: {WINDOW} trading days, "
        + ("from the next day's open." if opens else "from the trigger day's close (the lake has no opens)."), "",
        f"- Trigger events: **{result.events}** ({len(obs)} candidates)",
        f"- Statistic (mean event |return| / mean event baseline): **{result.statistic:.3f}**"
        if result.statistic is not None else "- Statistic: none (no events)",
        f"- Bootstrap p (one-sided, 10,000 event resamples): **{result.p:.4f}**" if result.p is not None else "",
        f"- Gate (>= {MIN_RATIO}, >= {MIN_EVENTS} events, p < {MAX_P}): **{'PASS' if result.passed else 'FAIL'}**",
        f"- Direction accuracy (candidates move with the mover): **{result.direction_accuracy:.3f}** over "
        f"{result.direction_events} events, binomial p {result.direction_p:.4f}"
        if result.direction_accuracy is not None else "- Direction accuracy: none", "",
        "| year | events | mean event return | mean event baseline | ratio |", "|---|---|---|---|---|"]
    by_year = defaultdict(list)
    for e in evts:
        by_year[e.key[1].year].append(e)
    for year in sorted(by_year):
        v = sum(e.value for e in by_year[year]) / len(by_year[year])
        b = sum(e.baseline for e in by_year[year]) / len(by_year[year])
        lines.append(f"| {year} | {len(by_year[year])} | {v:.4f} | {b:.4f} | {v / b:.3f} |")
    lines += ["", "## Caveats", ""] + [f"- {c}" for c in CAVEATS] + [""]
    return "\n".join(lines)


def main() -> int:
    from newscrawler.core.constants import PRICE_LAKE_DIR
    from newscrawler.core.price_source import LakePriceSource
    from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
    with SQLAlchemyClient().get_session() as session:
        as_of, groups, sectors = _load(session)
    if as_of is None:
        print("refused: no KSEI rows in entity_relations (scripts/ingest_ksei_ownership.py --apply first)")
        return 1
    known = {t: s for t, s in sectors.items() if s}
    if not known:
        print("refused: listed_companies.sector is empty for all %d companies; the matched baseline is "
              "same-sector" % len(sectors))
        return 1
    lake = LakePriceSource(PRICE_LAKE_DIR)
    days = lake.trading_days(date(2000, 1, 1), date.today())
    start, end = days[0], days[-1]
    loaded = FakePriceSource({t: lake.bars(t, start, end) for t in known}, lake.index_bars(start, end))
    gaps = index_gaps(loaded, known, start, end)
    if gaps:
        print("refused: the lake's IHSG lacks %d day(s) that stocks trade: %s" % (len(gaps), ", ".join(map(str, gaps))))
        return 1
    obs = observations(loaded, [{t for t in g if t in known} for g in groups], known, start, end)
    text = report(as_of, groups, obs, start, end, "open" in loaded.capabilities())
    os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
    path = os.path.join(ROOT, "reports", f"group_divergence_backtest_{as_of}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print(f"written: {path} ({len(sectors) - len(known)} listed companies without a sector left out)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
