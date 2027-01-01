"""OPS-82 (#646): Interrogate LOW-1, the two properties of backup_qdrant's logger that the acceptance tests miss.

L1 the NullHandler guard is idempotent: the unit tests exec scripts/backup_qdrant.py again and again, and an
   unguarded addHandler would stack one NullHandler per load.
L2 the logger is `getLogger("backup_qdrant")`, not `getLogger(__name__)`: `__name__` is `__main__` by hand
   and varies under spec_from_file_location, so a caller's run log (a handler on the root logger) would get
   a record under a name nobody can filter on. The record must also propagate to that root handler.
Every test patches QDRANT_URL, _http and snapshot (backup_qdrant.QDRANT_URL is hard-coded to the live :6333
and ignores the env), so nothing here reaches Qdrant.
"""
import importlib.util
import logging
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "backup_qdrant.py"
DEAD = "http://127.0.0.1:1"
REASON = "qa-reason-only 3.1 GB free"


def _load(module_name):
    spec = importlib.util.spec_from_file_location(module_name, SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = ["backup_qdrant.py"]
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


@pytest.fixture
def named_logger():
    """The shared `backup_qdrant` logger, emptied for the test and put back exactly as it was."""
    lg = logging.getLogger("backup_qdrant")
    saved = (list(lg.handlers), lg.level, lg.propagate, lg.disabled)
    lg.handlers[:] = []
    lg.setLevel(logging.NOTSET)
    lg.propagate = True
    lg.disabled = False
    yield lg
    lg.handlers[:] = saved[0]
    lg.setLevel(saved[1])
    lg.propagate, lg.disabled = saved[2], saved[3]


class _Collect(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


@pytest.fixture
def root_handler():
    root = logging.getLogger()
    handler = _Collect()
    saved_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield handler
    root.removeHandler(handler)
    root.setLevel(saved_level)


def _null_handlers(lg):
    return [h for h in lg.handlers if isinstance(h, logging.NullHandler)]


def test_l1_repeated_loads_leave_exactly_one_nullhandler(named_logger):
    for i in range(3):
        _load(f"backup_qdrant_probe_{i}")

    assert len(_null_handlers(named_logger)) == 1, named_logger.handlers
    assert len(named_logger.handlers) == 1


def test_l1_a_handler_already_on_the_logger_is_not_doubled(named_logger):
    named_logger.addHandler(logging.NullHandler())

    _load("backup_qdrant_probe_prior")

    assert len(_null_handlers(named_logger)) == 1, named_logger.handlers


def test_l2_logger_name_is_fixed_whatever_the_module_is_called(named_logger):
    mod = _load("backup_qdrant_probe_mod")

    assert mod.__name__ == "backup_qdrant_probe_mod"
    assert mod.logger is logging.getLogger("backup_qdrant")
    assert mod.logger.name == "backup_qdrant"
    assert mod.logger.propagate is True
    assert "backup_qdrant_probe_mod" not in logging.Logger.manager.loggerDict


def test_l2_failure_record_reaches_a_root_handler_under_the_fixed_name(named_logger, root_handler, monkeypatch, capsys):
    mod = _load("backup_qdrant_probe_mod")

    def snapshot(*a, **kw):
        raise mod.QdrantBackupError(REASON)
    monkeypatch.setattr(mod, "QDRANT_URL", DEAD)
    monkeypatch.setattr(mod, "_http", lambda: object())
    monkeypatch.setattr(mod, "snapshot", snapshot)

    assert mod.main([]) == 1

    errors = [r for r in root_handler.records if r.levelno == logging.ERROR]
    assert [(r.name, r.getMessage()) for r in errors] == [("backup_qdrant", f"backup_qdrant: {REASON}")]
    assert capsys.readouterr().err.splitlines() == [f"backup_qdrant: {REASON}"]
