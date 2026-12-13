import json
from fractions import Fraction

import pytest

from newscrawler.web.filters import Filters
from tests.unit import test_sys302_acceptance as acc

FULL = [1, 2, 3, 4, 5]
ONE_MOVED = [1, 2, 3, 4, 9]


class TableProcessor:
    def __init__(self, table):
        self.table = table

    def candidates(self, question, filters, today, history=()):
        return [{"sitemap_id": s, "semantic_score": 0.99} for s in self.table[question]], {}


def _parity(mod, rows):
    exact, approx, turns = {}, {}, []
    for count, e, a in rows:
        for _ in range(count):
            q = f"t{len(turns)}"
            exact[q], approx[q] = e, a
            turns.append(mod.Turn("unfiltered", q, q, Filters()))
    return mod.run_parity(turns, acc.TODAY, TableProcessor(exact), TableProcessor(approx))


@pytest.mark.parametrize("vals,want", [
    ([0.9] * 25 + [1.0] * 25, True),
    ([1.0] * 57 + [0.8] * 16 + [0.5], True),
    ([0.9499], False),
    ([0.9] * 26 + [1.0] * 24, False),
])
def test_f1_the_bar_compares_the_exact_rational_mean(vals, want):
    mod = acc._script()
    assert sum(vals) / len(vals) != 0.95 or not want
    mean = mod.exact_mean(vals)
    assert isinstance(mean, Fraction)
    assert mod.meets_bar(mean, mod.RECALL_BAR) is want
    assert mod.meets_bar(mean, mod.PARITY_BAR) is want


def test_f1_no_values_has_no_mean_and_misses_the_bar():
    mod = acc._script()
    assert mod.exact_mean([]) is None
    assert mod.meets_bar(None, mod.RECALL_BAR) is False


def test_f1_a_recall_slice_of_25_at_0_9_and_25_at_1_0_passes(capsys):
    mod = acc._script()
    report = acc._graded(mod, acc._queries()["queries"], "l2_7d", 25)
    out = capsys.readouterr().out
    assert isinstance(report.means["l2_7d"], float)
    assert report.means["l2_7d"] == pytest.approx(0.95)
    assert report.passed and "RECALL: PASS" in out
    assert float(acc._summary(out, "l2_7d")["mean"]) == pytest.approx(0.95)


def test_f1_a_recall_slice_one_query_below_the_bar_fails(capsys):
    mod = acc._script()
    report = acc._graded(mod, acc._queries()["queries"], "l2_7d", 26)
    assert not report.passed and "RECALL: FAIL" in capsys.readouterr().out


def test_f1_parity_turns_meaning_exactly_0_95_pass(capsys):
    mod = acc._script()
    report = _parity(mod, [(57, FULL, FULL), (16, FULL, ONE_MOVED), (1, [1, 2], [1])])
    out = capsys.readouterr().out
    assert isinstance(report.mean, float) and report.mean == pytest.approx(0.95)
    assert report.max_displaced == 1
    assert report.passed
    assert "mean_top5_overlap=0.9500 max_displaced=1" in out and "PARITY: PASS" in out


def test_f1_parity_turns_meaning_0_9499_fail(capsys):
    mod = acc._script()
    report = _parity(mod, [(7495, FULL, FULL), (2505, FULL, ONE_MOVED)])
    out = capsys.readouterr().out
    assert report.max_displaced == 1
    assert not report.passed
    assert "mean_top5_overlap=0.9499" in out and "PARITY: FAIL" in out


def _no_preflight(mod, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("pre-flight ran before the arguments were validated")
    for name in ("_preflight", "_sql_client", "_qdrant_repository", "_faiss_ntotal", "build_arms"):
        monkeypatch.setattr(mod, name, boom)


@pytest.mark.parametrize("argv,needle", [
    (["--hnsw-ef", "0"], "--hnsw-ef"),
    (["--hnsw-ef", "-5"], "--hnsw-ef"),
    (["--oversampling", "0"], "--oversampling"),
    (["--oversampling", "0.99"], "--oversampling"),
    (["--oversampling", "nan"], "--oversampling"),
    (["--oversampling", "inf"], "--oversampling"),
    (["--oversampling=-inf"], "--oversampling"),
])
def test_f2_invalid_search_params_exit_2_before_pre_flight(argv, needle, monkeypatch, capsys):
    mod = acc._script()
    _no_preflight(mod, monkeypatch)
    rc, out = acc._main(mod, capsys, argv=argv)
    assert rc == 2
    assert "refusing:" in out and needle in out


@pytest.mark.parametrize("argv", [["--hnsw-ef", "1"], ["--oversampling", "1.0"],
                                  ["--hnsw-ef", "256", "--oversampling", "3.0"]])
def test_f2_valid_search_params_reach_pre_flight(argv, monkeypatch, capsys):
    mod = acc._script()
    seen = []

    def preflight(now_fn, params):
        seen.append(params)
        raise mod.Refused("reached pre-flight")

    monkeypatch.setattr(mod, "_preflight", preflight)
    rc, out = acc._main(mod, capsys, argv=argv)
    assert rc == 2 and "reached pre-flight" in out
    assert len(seen) == 1 and seen[0] is not None


def _queries_file(tmp_path, body):
    path = tmp_path / "queries.json"
    path.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("body,needle", [
    (None, "cannot be read"),
    ("{not json", "not valid JSON"),
    ([], "JSON object"),
    ({"queries": [{"query": "x"}]}, "today"),
    ({"today": 20261206, "queries": [{"query": "x"}]}, "today"),
    ({"today": "06-12-2026", "queries": [{"query": "x"}]}, "today"),
    ({"today": "2026-12-06"}, "queries"),
    ({"today": "2026-12-06", "queries": []}, "queries"),
    ({"today": "2026-12-06", "queries": {"query": "x"}}, "queries"),
    ({"today": "2026-12-06", "queries": [{"topic": "markets"}]}, "query"),
    ({"today": "2026-12-06", "queries": ["x"]}, "query"),
])
def test_f3_invalid_queries_file_exits_2_before_pre_flight(body, needle, tmp_path, monkeypatch, capsys):
    mod = acc._script()
    _no_preflight(mod, monkeypatch)
    path = str(tmp_path / "missing.json") if body is None else _queries_file(tmp_path, body)
    rc, out = acc._main(mod, capsys, argv=["--queries", path])
    assert rc == 2
    assert "refusing:" in out and "--queries" in out and needle in out


def test_f3_a_valid_queries_file_loads_and_reaches_pre_flight(tmp_path, monkeypatch, capsys):
    mod = acc._script()
    path = _queries_file(tmp_path, {"today": "2026-12-06", "queries": [{"query": "Kenapa rupiah melemah?"}]})
    assert mod.load_queries(path)[0].isoformat() == "2026-12-06"
    monkeypatch.setattr(mod, "_preflight", lambda now_fn, params: (_ for _ in ()).throw(mod.Refused("reached")))
    rc, out = acc._main(mod, capsys, argv=["--queries", path])
    assert rc == 2 and "reached" in out


def test_f3_the_frozen_query_set_loads():
    mod = acc._script()
    today, queries = mod.load_queries(mod.QUERIES_PATH)
    assert today == acc.TODAY and len(queries) == 50
