"""SYS-216 (#485) acceptance AC2: a sector file that is missing its ticker or sector column, or that names a
ticker listed_companies does not have, is refused before anything is written, and the error names the
problem. No database: the connection is a fake that records every statement."""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _loader():
    spec = importlib.util.spec_from_file_location(
        "load_listed_sectors", os.path.join(ROOT, "scripts", "load_listed_sectors.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Cursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.statements.append(sql)

    def fetchall(self):
        return [(t,) for t in self.conn.tickers]


class _Conn:
    def __init__(self, tickers):
        self.tickers = tickers
        self.statements = []
        self.committed = False

    def cursor(self):
        return _Cursor(self)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass


def _writes(conn):
    return [s for s in conn.statements if not s.lstrip().upper().startswith("SELECT")]


@pytest.mark.parametrize("header,rows,named", [
    ("code,sector\n", "ZZQA,A\nZZQB,B\n", "ticker"),
    ("ticker,idx_ic\n", "ZZQA,A111\nZZQB,B111\n", "sector"),
    ("ticker,sector\n", "ZZQA,A\nZZQX,B\n", "ZZQX"),
])
def test_ac2_a_bad_sector_file_raises_before_any_write_and_names_the_problem(tmp_path, header, rows, named):
    loader = _loader()
    path = tmp_path / "sectors.csv"
    path.write_text(header + rows, encoding="utf-8")
    conn = _Conn(["ZZQA", "ZZQB"])

    with pytest.raises(loader.ListedSectorsError) as err:
        loader.load(conn, str(path))

    assert named in str(err.value)
    assert _writes(conn) == [] and not conn.committed
