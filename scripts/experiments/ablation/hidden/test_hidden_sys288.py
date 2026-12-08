"""OPS-72 hidden grader for SYS-288 (#599). test_ac*: the ticket's criteria; test_stress_*: derived cases."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError

from newscrawler.web.keywords import DocFrequency


def _client(table="missing", count=25, total=1000, raise_at="execute", count_error=None):
    """table: "missing" raises ProgrammingError; a dict serves rows. Returns (client, calls)."""
    calls = []

    def execute(sql, params=None):
        s = str(sql)
        calls.append(s)
        if "pg_stats" in s:
            return MagicMock(fetchone=MagicMock(return_value=SimpleNamespace(
                elems=["indonesia"], freqs=[0.22, 0.01, 0.3, 0.0])))
        if s.startswith("SELECT COUNT(*) FROM chunks"):
            return MagicMock(scalar=MagicMock(return_value=total))
        if "fts_lexeme_df" in s:
            if state["table"] == "missing":
                err = ProgrammingError(s, params, Exception('relation "fts_lexeme_df" does not exist'))
                if raise_at == "execute":
                    raise err
                return MagicMock(fetchall=MagicMock(side_effect=err))
            words = (params or {}).get("words") or []
            return MagicMock(fetchall=MagicMock(return_value=[(w, state["table"][w]) for w in words
                                                              if w in state["table"]]))
        if count_error is not None:
            raise count_error
        n = len([k for k in (params or {}) if k.startswith("t")])
        return MagicMock(fetchone=MagicMock(return_value=tuple([count] * n)))

    state = {"table": table}

    class _Session:
        def __enter__(self):
            return SimpleNamespace(execute=execute, rollback=lambda: None, commit=lambda: None)

        def __exit__(self, *a):
            return False

    client = MagicMock()
    client.get_session.side_effect = lambda: _Session()
    return client, calls, state


def _table_reads(calls):
    return sum("fts_lexeme_df" in s for s in calls)


def test_ac1_a_missing_table_falls_back_to_the_capped_count():
    client, _, _ = _client()
    assert DocFrequency(client).get(["sritex"]) == {"sritex": pytest.approx(25 / 1000)}


def test_ac1_a_common_word_and_a_rare_one_together():
    client, _, _ = _client()
    got = DocFrequency(client).get(["indonesia", "sritex"])
    assert got == {"indonesia": pytest.approx(0.22), "sritex": pytest.approx(25 / 1000)}


def test_ac2_no_second_table_read_within_the_ttl():
    now = [0.0]
    client, calls, _ = _client()
    dfq = DocFrequency(client, ttl_s=3600, clock=lambda: now[0])
    dfq.get(["sritex"])
    now[0] = 60.0
    assert dfq.get(["danantara"]) == {"danantara": pytest.approx(25 / 1000)}
    assert _table_reads(calls) == 1


def test_stress_the_table_is_tried_again_after_the_ttl():
    now = [0.0]
    client, calls, state = _client()
    dfq = DocFrequency(client, ttl_s=3600, clock=lambda: now[0])
    dfq.get(["sritex"])
    state["table"] = {"danantara": 40}  # the migration and the nightly build ran
    now[0] = 3601.0
    assert dfq.get(["danantara"]) == {"danantara": pytest.approx(40 / 1000)}


def test_stress_an_error_raised_while_fetching_falls_back_too():
    client, _, _ = _client(raise_at="fetchall")
    assert DocFrequency(client).get(["sritex"]) == {"sritex": pytest.approx(25 / 1000)}


def test_stress_a_count_failure_still_raises():
    client, _, _ = _client(table={}, count_error=OperationalError("SELECT", {}, Exception("server closed the connection")))
    with pytest.raises(OperationalError):
        DocFrequency(client).get(["sritex"])
