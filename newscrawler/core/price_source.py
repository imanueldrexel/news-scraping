"""SYS-120 (ADR-009): daily bars for the signal engine, read from the owner's price lake and never copied.

The lake is Springboard's parquet store: `<root>/<TICKER>.JK/<year>.parquet` (IHSG in `_idx_JKSE`), columns
`ticker, date, o, h, l, c, adj_c, v, source`. Its prices are split-adjusted and `adj_c` also dividend-adjusted, so a
Bar's close is `adj_c` and its open is `o` scaled by that day's `adj_c / c`. Only files are read.
A bar a source does not have is never made up: a missing day is absent, a missing field is None, and
`capabilities()` says which fields exist."""
import os
from datetime import date
from typing import Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Protocol, Sequence

INDEX_DIR = "_idx_JKSE"


class Bar(NamedTuple):
    date: date
    open: Optional[float]
    close: float
    volume: Optional[float]      # shares


class PriceSource(Protocol):
    def bars(self, ticker: str, start: date, end: date) -> List[Bar]: ...
    def index_bars(self, start: date, end: date) -> List[Bar]: ...
    def trading_days(self, start: date, end: date) -> List[date]: ...
    def capabilities(self) -> FrozenSet[str]: ...


def _capabilities(bars: Iterable[Bar]) -> FrozenSet[str]:
    bars = list(bars)
    caps = {"close"}
    if any(b.open is not None for b in bars):
        caps.add("open")
    if any(b.volume is not None for b in bars):
        caps.add("volume")
    return frozenset(caps)


def _within(bars: Iterable[Bar], start: date, end: date) -> List[Bar]:
    return sorted((b for b in bars if start <= b.date <= end), key=lambda b: b.date)


class FakePriceSource:
    def __init__(self, stocks: Dict[str, Sequence[Bar]], index: Sequence[Bar]):
        self._stocks, self._index = stocks, list(index)

    def bars(self, ticker, start, end):
        return _within(self._stocks.get(ticker, ()), start, end)

    def index_bars(self, start, end):
        return _within(self._index, start, end)

    def trading_days(self, start, end):
        return [b.date for b in self.index_bars(start, end)]

    def capabilities(self):
        return _capabilities([b for bars in self._stocks.values() for b in bars] + self._index)


class LakePriceSource:
    """Reads the lake under `root`; a ticker without files has no bars."""

    def __init__(self, root: str):
        if not root or not os.path.isdir(root):
            raise FileNotFoundError(f"PRICE_LAKE_DIR {root!r} is not a directory")
        self.root = root

    def _read(self, folder: str, start: date, end: date) -> List[Bar]:
        import pyarrow.parquet as pq
        directory = os.path.join(self.root, folder)
        out: List[Bar] = []
        for year in range(start.year, end.year + 1):
            path = os.path.join(directory, f"{year}.parquet")
            if not os.path.exists(path):
                continue
            for row in pq.read_table(path, columns=["date", "o", "c", "adj_c", "v"]).to_pylist():
                if start <= row["date"] <= end and row["adj_c"] is not None:
                    scale = row["adj_c"] / row["c"] if row["c"] else None
                    out.append(Bar(row["date"], row["o"] * scale if row["o"] is not None and scale else None,
                                   row["adj_c"], row["v"]))
        return sorted(out, key=lambda b: b.date)

    def bars(self, ticker, start, end):
        return self._read(f"{ticker}.JK", start, end)

    def index_bars(self, start, end):
        return self._read(INDEX_DIR, start, end)

    def trading_days(self, start, end):
        return [b.date for b in self.index_bars(start, end)]

    def capabilities(self):
        return frozenset({"close", "open", "volume"})     # the lake's schema; a null field stays None per bar


def index_gaps(source: PriceSource, tickers: Iterable[str], start: date, end: date) -> List[date]:
    """Days on which a stock has a bar and the index has none: a window across such a day would span an extra
    session (springboard#45), so a caller refuses to compute returns over it."""
    index_days = set(source.trading_days(start, end))
    return sorted({b.date for t in tickers for b in source.bars(t, start, end)} - index_days)
