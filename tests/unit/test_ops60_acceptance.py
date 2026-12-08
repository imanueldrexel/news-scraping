"""OPS-60 (#527): timeline_r0_draws.py never overwrites an existing draw file with a different draw (exit 2, both
sha256 printed); an identical one is a no-op, `--out` writes elsewhere under the same rule. main() runs against a
fake database session and tmp paths; the committed reports/timeline_eval/dev_entities.json is never touched."""
import hashlib
import importlib.util
import os
import sys
from datetime import date, timedelta

import pytest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "experiments", "timeline_r0_draws.py")
COMMITTED = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "timeline_eval", "dev_entities.json")


def _module():
    spec = importlib.util.spec_from_file_location("timeline_r0_draws_ops60", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _entities():
    rows = [(1000 + i, f"Top {i}", 1000 + 37 * i) for i in range(25)]
    rows += [(2000 + i, f"Mid {i}", 242 + 25 * i) for i in range(30)]
    rows += [(3000 + i, f"Tail {i}", 20 + 5 * i) for i in range(40)]
    return rows


def _daily():
    start = date(2026, 9, 25)
    out = {}
    for entity_id, _, _ in _entities():
        if entity_id < 2000:
            days = {start + timedelta(days=d): 5 for d in range(60)}
            days[start + timedelta(days=entity_id % 50)] = entity_id - 900
            out[entity_id] = days
    return out


class _Result(list):
    def fetchall(self):
        return list(self)


class _Session:
    def execute(self, statement, params=None):
        if "GROUP BY 1, 2 HAVING" in str(statement):
            return _Result(_entities())
        return _Result((e, d, n) for e, days in _daily().items() if e in params["ids"] for d, n in days.items())

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Client:
    def get_session(self):
        return _Session()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def r0(tmp_path, monkeypatch):
    import dotenv
    from newscrawler.infrastructure.network.clients import sqlalchemy_client

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(sqlalchemy_client, "SQLAlchemyClient", _Client)
    module = _module()
    out_dir = tmp_path / "timeline_eval"
    monkeypatch.setattr(module, "OUT_DIR", str(out_dir))
    monkeypatch.setattr(module, "OUT", str(out_dir / "dev_entities.json"))
    monkeypatch.setattr(module, "EXCLUDED", str(out_dir / "test_entities_excluded.txt"))
    module.expected = module.to_json(module.SEED, module.draw(_entities(), _daily(), module.SEED, set())).encode()
    before = open(COMMITTED, "rb").read() if os.path.exists(COMMITTED) else None
    yield module
    after = open(COMMITTED, "rb").read() if os.path.exists(COMMITTED) else None
    assert after == before, "the committed dev draw was touched"


def _run(r0, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["timeline_r0_draws.py", *args])
    return r0.main()


def test_ac1_a_different_existing_draw_is_refused_unchanged_with_both_sha256(r0, monkeypatch, capsys):
    os.makedirs(r0.OUT_DIR)
    old = b'{"seed": 1, "entities": []}\n'
    open(r0.OUT, "wb").write(old)
    assert _run(r0, monkeypatch) == 2
    assert open(r0.OUT, "rb").read() == old
    out = capsys.readouterr()
    text = out.out + out.err
    assert _sha(old) in text and _sha(r0.expected) in text, text


def test_ac2_an_identical_existing_draw_exits_0_unchanged(r0, monkeypatch):
    os.makedirs(r0.OUT_DIR)
    open(r0.OUT, "wb").write(r0.expected)
    mtime = os.stat(r0.OUT).st_mtime_ns
    assert _run(r0, monkeypatch) == 0
    assert open(r0.OUT, "rb").read() == r0.expected
    assert os.stat(r0.OUT).st_mtime_ns == mtime


def test_ac3_out_writes_elsewhere_and_leaves_the_default_untouched(r0, monkeypatch, tmp_path):
    os.makedirs(r0.OUT_DIR)
    default = b'{"seed": 1}\n'
    open(r0.OUT, "wb").write(default)
    target = tmp_path / "elsewhere" / "draw.json"
    assert _run(r0, monkeypatch, "--out", str(target)) == 0
    assert target.exists(), "--out was not written"
    assert target.read_bytes() == r0.expected
    assert open(r0.OUT, "rb").read() == default


def test_ac3_an_existing_different_out_path_is_refused(r0, monkeypatch, tmp_path, capsys):
    target = tmp_path / "draw.json"
    old = b'{"seed": 2}\n'
    target.write_bytes(old)
    assert _run(r0, monkeypatch, "--out", str(target)) == 2
    assert target.read_bytes() == old
    assert not os.path.exists(r0.OUT)
    out = capsys.readouterr()
    assert _sha(old) in out.out + out.err and _sha(r0.expected) in out.out + out.err


def test_ac4_no_existing_file_writes_the_default_path(r0, monkeypatch):
    assert not os.path.exists(r0.OUT)
    assert _run(r0, monkeypatch) == 0
    assert open(r0.OUT, "rb").read() == r0.expected
