"""SYS-288 (#599): DocFrequency falls back to the capped count when fts_lexeme_df is unreadable."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError

from newscrawler.web import keywords
from newscrawler.web.keywords import DocFrequency

TOTAL = 1000
CAP = max(1, int(TOTAL * keywords.COUNT_CAP_DF))
TTL = 3600


def _missing_table():
    return ProgrammingError(
        "SELECT word, ndoc FROM fts_lexeme_df WHERE word = ANY(%(words)s)",
        {},
        Exception('relation "fts_lexeme_df" does not exist'),
    )


def _db_down():
    return OperationalError("SELECT 1", {}, Exception("server closed the connection unexpectedly"))


class _Session:
    def __init__(self, db, sid):
        self.db = db
        self.sid = sid

    def execute(self, sql, params=None):
        s = str(sql)
        p = dict(params or {})
        db = self.db
        if "pg_stats" in s:
            db.events.append(("execute", self.sid, "stats"))
            row = SimpleNamespace(elems=["indonesia"], freqs=[0.22, 0.01, 0.3, 0.0])
            return MagicMock(fetchone=MagicMock(return_value=row))
        if s.startswith("SELECT COUNT(*) FROM chunks"):
            db.events.append(("execute", self.sid, "total"))
            return MagicMock(scalar=MagicMock(return_value=TOTAL))
        if "fts_lexeme_df" in s:
            db.events.append(("execute", self.sid, "table"))
            if db.on_table_read is not None:
                hook, db.on_table_read = db.on_table_read, None
                hook()
            if db.table == "missing":
                raise _missing_table()
            if db.table == "missing_on_fetch":
                return MagicMock(fetchall=MagicMock(side_effect=_missing_table()))
            if db.table == "down":
                raise _db_down()
            rows = [(w, db.lexeme_rows[w]) for w in p.get("words") or [] if w in db.lexeme_rows]
            return MagicMock(fetchall=MagicMock(return_value=rows))
        db.events.append(("execute", self.sid, "count"))
        db.count_params.append((s, p))
        if db.count_down:
            raise _db_down()
        keys = sorted((k for k in p if k.startswith("t")), key=lambda k: int(k[1:]))
        vals = tuple(min(db.counts.get(p[k].strip("'"), 0), p["cap"]) for k in keys)
        return MagicMock(fetchone=MagicMock(return_value=vals))


class _Db:
    """A client whose get_session rolls back and closes a failed session, like SQLAlchemyClient's."""

    def __init__(self, table="missing", counts=None, lexeme_rows=None):
        self.table = table
        self.counts = counts or {}
        self.lexeme_rows = lexeme_rows or {}
        self.count_down = False
        self.on_table_read = None
        self.events = []
        self.count_params = []
        self._sessions = 0

    @contextmanager
    def get_session(self):
        self._sessions += 1
        sid = self._sessions
        self.events.append(("open", sid))
        try:
            yield _Session(self, sid)
        except Exception:
            self.events.append(("rollback", sid))
            raise
        finally:
            self.events.append(("close", sid))

    def sessions_of(self, kind):
        return [e[1] for e in self.events if e[0] == "execute" and e[2] == kind]

    def table_reads(self):
        return len(self.sessions_of("table"))

    def counted_words(self):
        out = []
        for _, p in self.count_params:
            keys = sorted((k for k in p if k.startswith("t")), key=lambda k: int(k[1:]))
            out.append([p[k].strip("'") for k in keys])
        return out


def _dfq(db, now):
    return DocFrequency(db, ttl_s=TTL, clock=lambda: now[0])


def _assert_rolled_back_before_count(db):
    table_sid = db.sessions_of("table")[0]
    count_sid = db.sessions_of("count")[0]
    assert table_sid != count_sid, "the count runs in a fresh session, not the failed one"
    rollback = db.events.index(("rollback", table_sid))
    close = db.events.index(("close", table_sid))
    count_open = db.events.index(("open", count_sid))
    assert rollback < close < count_open, db.events


def test_ac1_missing_table_returns_capped_count_share():
    now = [0.0]
    db = _Db(table="missing", counts={"sritex": 250})
    got = _dfq(db, now).get(["sritex"])

    assert got == {"sritex": pytest.approx(CAP / TOTAL)}
    assert db.table_reads() == 1
    assert db.counted_words() == [["sritex"]]
    sql, params = db.count_params[0]
    assert "LIMIT :cap" in sql and params["cap"] == CAP
    _assert_rolled_back_before_count(db)


def test_ac1_mixed_common_and_rare_word_both_returned():
    now = [0.0]
    db = _Db(table="missing", counts={"danantara": 16})
    got = _dfq(db, now).get(["indonesia", "danantara"])

    assert got == {"indonesia": 0.22, "danantara": pytest.approx(16 / TOTAL)}
    assert db.counted_words() == [["danantara"]], "the common word needs no count"


def test_ac1_failure_while_fetching_rows_rolls_back_and_falls_back_to_count():
    now = [0.0]
    db = _Db(table="missing_on_fetch", counts={"danantara": 16})
    got = _dfq(db, now).get(["danantara"])

    assert got == {"danantara": pytest.approx(16 / TOTAL)}
    assert db.table_reads() == 1
    _assert_rolled_back_before_count(db)


def test_ac2_second_call_within_ttl_does_not_retry_table_read():
    now = [0.0]
    db = _Db(table="missing", counts={"sritex": 250, "danantara": 16})
    dfq = _dfq(db, now)
    assert dfq.get(["sritex"]) == {"sritex": pytest.approx(CAP / TOTAL)}
    assert db.table_reads() == 1

    now[0] = 60.0
    assert dfq.get(["sritex"]) == {"sritex": pytest.approx(CAP / TOTAL)}
    assert dfq.get(["danantara"]) == {"danantara": pytest.approx(16 / TOTAL)}
    assert db.table_reads() == 1, "a known-missing table is not read again within the TTL"
    assert db.counted_words() == [["sritex"], ["danantara"]]


def test_ac2_zero_share_is_recounted_but_table_not_retried():
    now = [0.0]
    db = _Db(table="missing", counts={})
    dfq = _dfq(db, now)
    assert dfq.get(["newword"]) == {"newword": 0.0}
    db.counts["newword"] = 12
    now[0] = 120.0
    assert dfq.get(["newword"]) == {"newword": pytest.approx(12 / TOTAL)}
    assert db.table_reads() == 1
    assert db.counted_words() == [["newword"], ["newword"]], "a 0 is not cached (SYS-108)"


def test_ttl_expiry_rearms_the_table_read():
    now = [0.0]
    db = _Db(table="missing", counts={"sritex": 250, "danantara": 99})
    dfq = _dfq(db, now)
    dfq.get(["sritex"])
    assert db.table_reads() == 1

    db.table = "present"
    db.lexeme_rows = {"danantara": 16}
    now[0] = float(TTL)
    assert dfq.get(["danantara"]) == {"danantara": pytest.approx(16 / TOTAL)}
    assert db.table_reads() == 2, "after the TTL the table is tried again"
    assert db.counted_words() == [["sritex"]], "the table answered: no count"


def test_count_failure_still_raises():
    now = [0.0]
    db = _Db(table="missing", counts={"danantara": 16})
    db.count_down = True
    with pytest.raises(OperationalError):
        _dfq(db, now).get(["danantara"])


def test_transient_table_error_raises_and_does_not_disable_the_table():
    now = [0.0]
    db = _Db(table="down", counts={"danantara": 99})
    dfq = _dfq(db, now)
    with pytest.raises(OperationalError):
        dfq.get(["danantara"])

    db.table = "present"
    db.lexeme_rows = {"danantara": 16}
    now[0] = 60.0
    assert dfq.get(["danantara"]) == {"danantara": pytest.approx(16 / TOTAL)}
    assert db.table_reads() == 2
    assert db.counted_words() == []


def test_stale_failure_does_not_disable_the_table_for_a_newer_epoch():
    now = [0.0]
    db = _Db(table="missing", counts={"sritex": 250, "danantara": 99})
    dfq = _dfq(db, now)

    def reload_meanwhile():
        now[0] = float(TTL)
        dfq._reload()

    db.on_table_read = reload_meanwhile
    assert dfq.get(["sritex"]) == {"sritex": pytest.approx(CAP / TOTAL)}
    assert db.table_reads() == 1

    db.table = "present"
    db.lexeme_rows = {"danantara": 16}
    now[0] = float(TTL) + 60.0
    assert dfq.get(["danantara"]) == {"danantara": pytest.approx(16 / TOTAL)}
    assert db.table_reads() == 2, "a failure from the old epoch does not stop the new epoch's table read"
