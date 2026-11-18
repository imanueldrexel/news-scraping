"""SYS-120 (#297, ADR-009): PriceSource -- daily bars read from the owner's price lake, never invented."""
import importlib.util
import os
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
D1, D2, D3, D4 = date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)


def _bar(day, close=100.0, volume=1000.0, open_=99.0):
    from newscrawler.core.price_source import Bar
    return Bar(day, open_, close, volume)


def _fake(stocks, index, **kw):
    from newscrawler.core.price_source import FakePriceSource
    return FakePriceSource(stocks, index, **kw)


def _probe():
    spec = importlib.util.spec_from_file_location("probe_price_source", os.path.join(
        ROOT, "scripts", "experiments", "probe_price_source.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ac1_trading_days_are_the_index_days_and_no_bar_is_invented():
    src = _fake({"BBCA": [_bar(D1), _bar(D2), _bar(D4)]}, [_bar(D1), _bar(D2), _bar(D4)])    # D3: nobody traded
    assert src.trading_days(D1, D4) == [D1, D2, D4]
    assert [b.date for b in src.bars("BBCA", D1, D4)] == [D1, D2, D4]
    assert src.bars("NONE", D1, D4) == []


def test_ac2_a_source_without_volume_says_so_and_guesses_nothing():
    no_volume = [_bar(D1, volume=None), _bar(D2, volume=None)]
    src = _fake({"BBCA": no_volume}, no_volume)
    assert "volume" not in src.capabilities() and "close" in src.capabilities()
    assert all(b.volume is None for b in src.bars("BBCA", D1, D2))
    full = _fake({"BBCA": [_bar(D1)]}, [_bar(D1)])
    assert "volume" in full.capabilities()


def test_ac2_the_lake_maps_the_ticker_and_reads_the_adjusted_close(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from newscrawler.core.price_source import LakePriceSource
    for folder, ticker, o, c, adj in (("TEST.JK", "TEST.JK", 10.0, 10.0, 5.0), ("_idx_JKSE", "^JKSE", 7.0, 7.0, 7.0)):
        (tmp_path / folder).mkdir()
        pq.write_table(pa.table({"ticker": [ticker], "date": [D1], "o": [o], "h": [o], "l": [o], "c": [c],
                                 "adj_c": [adj], "v": [123.0], "source": ["yfinance"]}),
                       str(tmp_path / folder / "2026.parquet"))
    src = LakePriceSource(str(tmp_path))
    (bar,) = src.bars("TEST", D1, D2)
    assert (bar.close, bar.open, bar.volume) == (5.0, 5.0, 123.0)       # the open is scaled by adj_c / c
    assert src.trading_days(D1, D2) == [D1]
    assert src.bars("MISSING", D1, D2) == []


def test_ac5_the_gap_check_names_a_stock_day_the_index_lacks():
    from newscrawler.core.price_source import index_gaps
    src = _fake({"BBCA": [_bar(D1), _bar(D2), _bar(D3)]}, [_bar(D1), _bar(D2)])           # IHSG missed D3
    assert index_gaps(src, ["BBCA"], D1, D4) == [D3]


def test_ac5_the_probe_exits_1_and_prints_no_returns_on_a_gap(capsys):
    src = _fake({"BBCA": [_bar(D1), _bar(D2), _bar(D3)]}, [_bar(D1), _bar(D2)])
    assert _probe().main([], source=src) == 1
    out = capsys.readouterr()
    assert out.out == "" and str(D3) in out.err


def test_the_probe_prints_the_window_of_both_series_when_there_is_no_gap(capsys):
    src = _fake({"BBCA": [_bar(D1), _bar(D2), _bar(D4)]}, [_bar(D1), _bar(D2), _bar(D4)])
    assert _probe().main(["--days", "3"], source=src) == 0
    out = capsys.readouterr().out
    assert "BBCA" in out and "IHSG" in out and out.count(str(D4)) == 2
