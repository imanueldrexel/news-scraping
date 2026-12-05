"""QA of SYS-284 (follow-up SYS-288): DocFrequency on a DB without fts_lexeme_df (prod before the migration)."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from sqlalchemy.exc import ProgrammingError

from newscrawler.web.keywords import DocFrequency


def _client(total=1000):
    def execute(sql, params=None):
        s = str(sql)
        if "pg_stats" in s:
            return MagicMock(fetchone=MagicMock(return_value=SimpleNamespace(elems=["indonesia"], freqs=[0.22, 0.01, 0.3, 0.0])))
        if s.startswith("SELECT COUNT(*) FROM chunks"):
            return MagicMock(scalar=MagicMock(return_value=total))
        if "fts_lexeme_df" in s:
            raise ProgrammingError(s, params, Exception('relation "fts_lexeme_df" does not exist'))
        return MagicMock(fetchone=MagicMock(return_value=(25,)))

    session = MagicMock()
    session.__enter__.return_value = SimpleNamespace(execute=execute)
    session.__exit__.return_value = False
    client = MagicMock()
    client.get_session.return_value = session
    return client


def test_missing_lexeme_table_falls_back_to_the_count():
    assert DocFrequency(_client()).get(["sritex"]) == {"sritex": 25 / 1000}


def test_control_common_word_needs_no_table():
    assert DocFrequency(_client()).get(["indonesia"]) == {"indonesia": 0.22}
