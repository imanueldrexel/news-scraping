"""SYS-284 (#593): unit acceptance tests for cold DocFrequency from nightly fts_lexeme_df."""
import importlib.util
import inspect
import os
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from newscrawler.web import keywords
from newscrawler.web.keywords import DocFrequency


EXTRACTION_SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "scripts",
    "run_scheduled_extraction.py",
)


def _fake_client(total=1000, elems=("indonesia",), freqs=(0.22,), lexeme_rows=None, count_fn=None):
    calls = []
    lexeme_rows = lexeme_rows or {}

    def script(sql, params):
        if "pg_stats" in sql:
            row = None if elems is None else SimpleNamespace(elems=list(elems), freqs=list(freqs) + [0.01, 0.3, 0.0])
            return MagicMock(fetchone=MagicMock(return_value=row))
        if sql.startswith("SELECT COUNT(*) FROM chunks"):
            return MagicMock(scalar=MagicMock(return_value=total))
        if "fts_lexeme_df" in sql:
            requested = params.get("words") or []
            rows = [(w, lexeme_rows[w]) for w in requested if w in lexeme_rows]
            return MagicMock(fetchall=MagicMock(return_value=rows))
        keys = sorted((k for k in params if k.startswith("t")), key=lambda k: int(k[1:]))
        words = [params[k].strip("'") for k in keys]
        vals = tuple(count_fn(w) if count_fn else 0 for w in words)
        return MagicMock(fetchone=MagicMock(return_value=vals))

    class _Session:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=None):
            s = str(sql)
            p = dict(params or {})
            calls.append((s, p))
            return script(s, p)

    client = MagicMock()
    client.get_session.side_effect = lambda: _Session()
    return client, calls


def test_ac1_doc_frequency_uses_lexeme_table_and_skips_chunks_count():
    now = [0.0]
    client, calls = _fake_client(
        total=1000,
        elems=("indonesia",),
        freqs=(0.22,),
        lexeme_rows={"danantara": 25, "sritex": 500},
    )
    dfq = DocFrequency(client, ttl_s=3600, clock=lambda: now[0])
    got = dfq.get(["danantara", "sritex"])

    assert any("fts_lexeme_df" in s for s, _ in calls)
    assert not any("to_tsquery" in s for s, _ in calls)
    cap = max(1, int(1000 * keywords.COUNT_CAP_DF))
    assert cap == 100
    assert got["danantara"] == pytest.approx(25 / 1000)
    assert got["sritex"] == pytest.approx(min(500, cap) / 1000)

    n_before = len(calls)
    now[0] = 60.0
    assert dfq.get(["danantara"]) == {"danantara": pytest.approx(25 / 1000)}
    assert len(calls) == n_before


def test_ac2_absent_word_falls_back_to_capped_count_and_zero_not_cached():
    now = [0.0]
    counts = {"newword": 0}
    client, calls = _fake_client(
        total=1000,
        elems=("indonesia",),
        freqs=(0.22,),
        lexeme_rows={},
        count_fn=lambda w: counts.get(w, 0),
    )
    dfq = DocFrequency(client, ttl_s=24 * 3600, clock=lambda: now[0])

    first = dfq.get(["newword"])
    assert first == {"newword": 0.0}
    assert any("fts_lexeme_df" in s for s, _ in calls)
    count_sqls = [s for s, _ in calls if "to_tsquery" in s]
    assert len(count_sqls) == 1 and "LIMIT :cap" in count_sqls[0]

    # 0 is NOT cached (SYS-108): next lookup queries again and sees the new count
    counts["newword"] = 12
    now[0] = 3600.0
    second = dfq.get(["newword"])
    assert second == {"newword": pytest.approx(12 / 1000)}

    # Positive fallback IS cached within TTL
    n_after_second = len(calls)
    now[0] = 7200.0
    assert dfq.get(["newword"]) == {"newword": pytest.approx(12 / 1000)}
    assert len(calls) == n_after_second

    # Nightly runner wires build_fts_lexeme_df
    spec = importlib.util.spec_from_file_location("run_scheduled_extraction", EXTRACTION_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "build_fts_lexeme_df")
    assert "build_fts_lexeme_df" in inspect.getsource(mod._run)
