#!/usr/bin/env python3
"""SYS-120 (#297): print the last N trading days of one stock and IHSG from the price lake (PRICE_LAKE_DIR).

Exits 1, printing the dates and no returns, when the stock has a bar on a day the index has none (springboard#45),
or when a file under the lake changed while it ran (the probe must only read). Exits 0 otherwise."""
import argparse
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env"))

from newscrawler.core.price_source import LakePriceSource, index_gaps  # noqa: E402


def _mtimes(root):
    return {os.path.join(d, f): os.stat(os.path.join(d, f)).st_mtime_ns for d, _, files in os.walk(root) for f in files}


def _print_series(label, bars):
    previous = None
    for b in bars:
        change = "-" if previous is None else "%+.2f%%" % (100 * (b.close / previous - 1))
        print("%-5s %s close %12.2f return %8s" % (label, b.date, b.close, change))
        previous = b.close


def main(argv=None, source=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ticker", default="BBCA")
    parser.add_argument("--days", type=int, default=60)
    args = parser.parse_args(argv)

    before = None
    if source is None:
        from newscrawler.core.constants import PRICE_LAKE_DIR
        source = LakePriceSource(PRICE_LAKE_DIR)
        before = _mtimes(PRICE_LAKE_DIR)
    horizon = date.today() + timedelta(days=1)
    window = source.trading_days(date.today() - timedelta(days=400), horizon)[-args.days:]
    if not window:
        print("no index bars in the window", file=sys.stderr)
        return 1
    gaps = index_gaps(source, [args.ticker], window[0], horizon)
    if gaps:
        print("IHSG has no bar on %s, where %s traded: not computing returns across it (springboard#45)"
              % (", ".join(str(d) for d in gaps), args.ticker), file=sys.stderr)
        return 1
    _print_series(args.ticker, source.bars(args.ticker, window[0], window[-1]))
    _print_series("IHSG", source.index_bars(window[0], window[-1]))
    if before is not None and _mtimes(PRICE_LAKE_DIR) != before:
        print("a file under PRICE_LAKE_DIR changed while the probe ran", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
