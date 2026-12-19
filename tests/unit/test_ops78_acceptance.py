"""OPS-78 (#641) AC1-AC4: the free-disk alarm on the 05:30 health line, and backup_qdrant.py's
free-space preflight, failed-download cleanup and in-container snapshot sweep.

No network, database or real free-space figure: Qdrant is a fake, and the free space is set on the one
seam, newscrawler.tools.disk_space.disk_usage.
"""
import builtins
import errno
import importlib
import importlib.util
import json
import logging
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests

from newscrawler.tools import repo_rules

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

URL = "http://127.0.0.1:6333"
GB = 1_000_000_000
MB = 1_000_000
PLENTY = 500 * GB
DENSE_NEEDLES = ("dense", "ADR-040", "enqueued_at", "health()", "backup_qdrant", "index_upkeep")


@pytest.fixture(autouse=True)
def _default_limit(monkeypatch):
    """The developer's .env must not move the limit under test."""
    monkeypatch.delenv("HOST_MIN_FREE_GB", raising=False)


def _disk_space():
    try:
        return importlib.import_module("newscrawler.tools.disk_space")
    except ImportError:
        pytest.fail("newscrawler/tools/disk_space.py is not built")


def _disk(monkeypatch, free=PLENTY, error=None):
    seen = []

    def usage(path):
        seen.append(str(path))
        if error is not None:
            raise error
        return SimpleNamespace(total=2 * PLENTY, used=0, free=free)

    monkeypatch.setattr(_disk_space(), "disk_usage", usage)
    return seen


def _load(name):
    path = SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{name}_ops78", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- AC1: the 05:30 health check


def _health_run(monkeypatch, *, causes=(), rc=0):
    """main() with every other alarm quiet; returns (exit code, sent messages)."""
    hc = _load("run_scheduled_health_check")
    monkeypatch.setattr(hc, "FILTER_AUDIT_WEEKDAY", -1)
    monkeypatch.setattr(hc, "_hours_since_last_health_check", lambda: None)
    monkeypatch.setattr(hc, "_stale_backup_message", lambda: None)
    monkeypatch.setattr(hc, "_orphaned_crawl_log_message", lambda: None)
    monkeypatch.setattr(hc, "_adr040_trigger_line", lambda: "adr040_trigger=below")
    line = "" if causes else "dense=ok queue=0 oldest=0h"
    monkeypatch.setattr(hc, "_dense_status", lambda: (list(causes), line))
    report = {"summary": "crawlers ok", "delta": {}}
    done = MagicMock(returncode=rc, stdout=json.dumps(report), stderr="")
    with patch.object(hc.subprocess, "run", return_value=done), patch("notify_telegram.send") as send:
        code = hc.main()
    return code, [c.args[0] for c in send.call_args_list]


def test_ac1_below_default_limit_sends_one_message_naming_drive_free_and_limit(monkeypatch):
    seen = _disk(monkeypatch, free=12_340_000_000)
    code, sent = _health_run(monkeypatch)
    assert code == 0
    assert len(sent) == 1, sent
    drive = ROOT.drive or ROOT.anchor
    assert drive in sent[0]
    assert "12.34" in sent[0]
    assert re.search(r"\b20 GB\b", sent[0]), sent[0]
    assert "HOST_MIN_FREE_GB" in sent[0]
    assert str(ROOT) in seen, "the free space must be read on the repo's drive"


def test_ac1_disk_message_is_separate_from_the_dense_message(monkeypatch):
    _disk(monkeypatch, free=12_340_000_000)
    _, sent = _health_run(monkeypatch, causes=["Qdrant health() is 'unavailable'"])
    assert len(sent) == 2, sent
    disk = [m for m in sent if "HOST_MIN_FREE_GB" in m]
    dense = [m for m in sent if "ADR-040" in m]
    assert len(disk) == 1 and len(dense) == 1 and disk != dense
    for needle in DENSE_NEEDLES:
        assert needle not in disk[0], (needle, disk[0])
    assert dense[0] == "🧭 NewsAggregator dense index (ADR-040):\n- Qdrant health() is 'unavailable'"


def test_ac1_low_disk_leaves_the_dense_ok_line_and_the_exit_code(monkeypatch, capsys):
    _disk(monkeypatch, free=1 * GB)
    code, sent = _health_run(monkeypatch, rc=1)
    assert code == 1
    assert "dense=ok queue=0 oldest=0h" in capsys.readouterr().out
    assert len(sent) == 2, sent
    assert sum("HOST_MIN_FREE_GB" in m for m in sent) == 1
    assert sum("dense=ok queue=0 oldest=0h" in m for m in sent) == 1


@pytest.mark.parametrize("free", [20 * GB, 20 * GB + 1, 21 * GB])
def test_ac1_at_and_above_the_limit_sends_no_disk_message(monkeypatch, free):
    seen = _disk(monkeypatch, free=free)
    code, sent = _health_run(monkeypatch)
    assert (code, sent) == (0, [])
    assert seen, "the free space was never read"


def test_ac1_one_byte_under_the_limit_sends(monkeypatch):
    _disk(monkeypatch, free=20 * GB - 1)
    _, sent = _health_run(monkeypatch)
    assert len(sent) == 1 and "HOST_MIN_FREE_GB" in sent[0]


def test_ac1_env_override_is_read_when_the_check_runs(monkeypatch):
    _disk(monkeypatch, free=30 * GB)
    hc = _load("run_scheduled_health_check")
    assert hc._low_disk_message() is None
    monkeypatch.setenv("HOST_MIN_FREE_GB", "50")
    message = hc._low_disk_message()
    assert message and "30.00" in message and "50 GB" in message


@pytest.mark.parametrize("raw", ["abc", "", "-1", "nan", "inf", "-inf"])
def test_ac1_bad_limit_warns_and_falls_back_to_20(monkeypatch, caplog, raw):
    monkeypatch.setenv("HOST_MIN_FREE_GB", raw)
    _disk(monkeypatch, free=19 * GB)
    with caplog.at_level(logging.WARNING):
        _, sent = _health_run(monkeypatch)
    assert len(sent) == 1 and "20 GB" in sent[0], sent
    assert any(r.levelno == logging.WARNING and "HOST_MIN_FREE_GB" in r.getMessage() for r in caplog.records)


def test_ac1_zero_limit_is_allowed(monkeypatch, caplog):
    monkeypatch.setenv("HOST_MIN_FREE_GB", "0")
    seen = _disk(monkeypatch, free=0)
    with caplog.at_level(logging.WARNING):
        _, sent = _health_run(monkeypatch)
    assert sent == [] and seen
    assert not any("HOST_MIN_FREE_GB" in r.getMessage() for r in caplog.records)


def test_ac1_failing_free_space_read_warns_and_never_raises(monkeypatch, caplog):
    _disk(monkeypatch, error=OSError("the device is not ready"))
    with caplog.at_level(logging.WARNING):
        code, sent = _health_run(monkeypatch, rc=1)
    assert code == 1
    assert len(sent) == 1 and "HOST_MIN_FREE_GB" not in sent[0]  # the crawler message only
    assert any(r.levelno == logging.WARNING and "the device is not ready" in r.getMessage()
               for r in caplog.records)


def test_ac1_existing_tests_see_unlimited_free_space():
    """tests/unit/conftest.py stubs the seam, so the older health-check and backup tests
    pass whatever the machine's disk holds."""
    assert _disk_space().free_bytes(ROOT) == 2**63 - 1


# ---------------------------------------------------------------- the fake Qdrant


class Resp:
    def __init__(self, status=200, payload=None, chunks=None, url=""):
        self.status_code = status
        self.url = url
        self._payload = payload
        self._chunks = chunks

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Server Error: Internal Server Error for url: {self.url}")

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=None):
        yield from self._chunks()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeQdrant:
    """In-container snapshots per collection, with switchable failures."""

    def __init__(self, remote=None, *, body=b"SNAPSHOT" * 64, download_status=200, list_status=200,
                 delete_status=200, list_payload=None, stream_error=None, fail_collection=None):
        self.remote = {c: list(n) for c, n in (remote or {}).items()}
        self.body = body
        self.download_status = download_status
        self.list_status = list_status
        self.delete_status = delete_status
        self.list_payload = list_payload
        self.stream_error = stream_error
        self.fail_collection = fail_collection
        self.created = []
        self.calls = []

    def _split(self, url):
        m = re.fullmatch(re.escape(URL) + r"/collections/([^/]+)/snapshots(?:/([^/]+))?", url)
        assert m, f"unexpected URL {url}"
        return m.group(1), m.group(2)

    def post(self, url, params=None, timeout=None, **kw):
        coll, name = self._split(url)
        assert name is None
        name = f"{coll}-new-{len(self.created)}.snapshot"
        self.calls.append(("POST", coll, None))
        self.created.append((coll, name))
        self.remote.setdefault(coll, []).append(name)
        return Resp(200, {"result": {"name": name}, "status": "ok"}, url=url)

    def get(self, url, stream=False, timeout=None, **kw):
        coll, name = self._split(url)
        if name is None:
            self.calls.append(("LIST", coll, None))
            payload = self.list_payload or {"result": [{"name": n, "size": 1} for n in self.remote.get(coll, [])]}
            return Resp(self.list_status, payload, url=url)
        self.calls.append(("DOWNLOAD", coll, name))
        failing = self.fail_collection in (None, coll)

        def chunks():
            if failing and self.stream_error is not None:
                yield self.body[:8]
                raise self.stream_error
            if not failing or self.body:
                yield self.body or b"SNAPSHOT"

        return Resp(self.download_status if failing else 200, chunks=chunks, url=url)

    def delete(self, url, params=None, timeout=None, **kw):
        coll, name = self._split(url)
        assert name, url
        self.calls.append(("DELETE", coll, name))
        if self.delete_status < 400 and name in self.remote.get(coll, []):
            self.remote[coll].remove(name)
        return Resp(self.delete_status, {"result": True}, url=url)


def _sized(path: Path, size: int) -> Path:
    """A file of `size` bytes without writing them."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with builtins.open(path, "wb") as f:
        f.truncate(size)
    return path


def _old_set(bdir: Path):
    """Eight per collection, one more than KEEP=7, so a prune that runs shows."""
    return [_sized(bdir / f"{c}_2026120{d}T180000Z.snapshot", 3)
            for c in ("news_l1", "news_l2") for d in range(1, 9)]


def _listing(bdir: Path):
    return sorted((p.name, p.stat().st_size) for p in bdir.glob("*"))


def _backup(monkeypatch, bdir: Path, fake: FakeQdrant):
    bq = _load("backup_qdrant")
    monkeypatch.setattr(bq, "BACKUP_DIR", bdir)
    monkeypatch.setattr(bq, "_http", lambda: fake)
    return bq


def _posts(fake):
    return [c for c in fake.calls if c[0] == "POST"]


# ---------------------------------------------------------------- AC2: preflight


def test_ac2_below_the_floor_exits_1_before_any_call(monkeypatch, tmp_path, capsys):
    bdir = tmp_path / "qdrant"
    _old_set(bdir)
    before = _listing(bdir)
    fake = FakeQdrant({"news_l1": ["left"], "news_l2": ["over"]})
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch, free=12_340_000_000)

    assert bq.main([]) == 1
    err = capsys.readouterr().err
    assert "12.34" in err and "20.00" in err, err
    assert len(err.strip().splitlines()) == 1 and "Traceback" not in err
    assert fake.calls == []
    assert fake.remote == {"news_l1": ["left"], "news_l2": ["over"]}
    assert _listing(bdir) == before


def test_ac2_free_space_equal_to_the_floor_passes(monkeypatch, tmp_path):
    fake = FakeQdrant()
    bq = _backup(monkeypatch, tmp_path / "qdrant", fake)
    _disk(monkeypatch, free=20 * GB)
    assert bq.main([]) == 0
    assert len(_posts(fake)) == 2

    fake = FakeQdrant()
    bq = _backup(monkeypatch, tmp_path / "qdrant2", fake)
    _disk(monkeypatch, free=20 * GB - 1)
    assert bq.main([]) == 1
    assert fake.calls == []


def _big_history(bdir: Path):
    """Newest set = 20 MB + 40 MB = 60 MB, so 1.5x = 90 MB. The older 100 MB file and the .partial
    must not count."""
    _sized(bdir / "news_l1_20261211T180000Z.snapshot", 5 * MB)
    _sized(bdir / "news_l1_20261212T180000Z.snapshot", 20 * MB)
    _sized(bdir / "news_l2_20261211T180000Z.snapshot", 100 * MB)
    _sized(bdir / "news_l2_20261212T180100Z.snapshot", 40 * MB)
    _sized(bdir / "news_l2_20261213T180100Z.snapshot.partial", 200 * MB)


@pytest.mark.parametrize("free,code", [(90 * MB - 1, 1), (90 * MB, 0)])
def test_ac2_one_and_a_half_times_the_newest_set_binds(monkeypatch, tmp_path, capsys, free, code):
    monkeypatch.setenv("HOST_MIN_FREE_GB", "0")
    bdir = tmp_path / "qdrant"
    _big_history(bdir)
    before = _listing(bdir)
    fake = FakeQdrant()
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch, free=free)

    assert bq.main([]) == code
    err = capsys.readouterr().err
    if code:
        assert "need 0.09 GB" in err and "0.09 GB free" in err, err
        assert fake.calls == [] and _listing(bdir) == before
    else:
        assert len(_posts(fake)) == 2 and err == ""


def test_ac2_only_the_collections_of_this_run_count(monkeypatch, tmp_path):
    monkeypatch.setenv("HOST_MIN_FREE_GB", "0")
    bdir = tmp_path / "qdrant"
    _big_history(bdir)
    _disk(monkeypatch, free=60 * MB)  # news_l2 alone needs 1.5 x 40 MB; both need 90 MB

    fake = FakeQdrant()
    bq = _backup(monkeypatch, bdir, fake)
    assert bq.main([]) == 1 and fake.calls == []
    assert bq.main(["--collections", "news_l2"]) == 0
    assert _posts(fake) == [("POST", "news_l2", None)]


def test_ac2_an_empty_backup_dir_needs_only_the_floor(monkeypatch, tmp_path):
    monkeypatch.setenv("HOST_MIN_FREE_GB", "0")
    fake = FakeQdrant()
    bq = _backup(monkeypatch, tmp_path / "not_there_yet", fake)
    _disk(monkeypatch, free=0)
    assert bq.main([]) == 0
    assert len(_posts(fake)) == 2


def test_ac2_unreadable_free_space_is_a_one_line_exit_1(monkeypatch, tmp_path, capsys):
    fake = FakeQdrant()
    bq = _backup(monkeypatch, tmp_path / "qdrant", fake)
    _disk(monkeypatch, error=OSError("the device is\nnot ready"))
    assert bq.main([]) == 1
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1 and "not ready" in err
    assert fake.calls == []


# ---------------------------------------------------------------- AC3: a failed download


def _failed_run(monkeypatch, tmp_path, capsys, fake):
    """A run whose news_l1 download fails; checks everything AC3 asks and returns the stderr line."""
    bdir = tmp_path / "qdrant"
    _old_set(bdir)
    before = _listing(bdir)
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch)

    assert bq.main([]) == 1
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1, repr(err)
    assert "Traceback" not in err
    assert not list(bdir.glob("*.partial"))
    assert _listing(bdir) == before, "nothing may be pruned or added"
    coll, name = fake.created[0]
    assert ("DELETE", coll, name) in fake.calls
    assert _posts(fake) == [("POST", "news_l1", None)]
    return err


def test_ac3_http_error_on_download(monkeypatch, tmp_path, capsys):
    err = _failed_run(monkeypatch, tmp_path, capsys, FakeQdrant(download_status=500))
    assert "500 Server Error" in err


def test_ac3_connection_lost_mid_stream(monkeypatch, tmp_path, capsys):
    fake = FakeQdrant(stream_error=requests.ConnectionError("Connection aborted:\nreset by peer"))
    err = _failed_run(monkeypatch, tmp_path, capsys, fake)
    assert "reset by peer" in err


def test_ac3_empty_file(monkeypatch, tmp_path, capsys):
    err = _failed_run(monkeypatch, tmp_path, capsys, FakeQdrant(body=b""))
    assert "empty" in err


def _full_disk(monkeypatch):
    """Writing a .partial fails with ENOSPC after the file is created."""
    real_open = builtins.open

    class _Full:
        def __init__(self, f):
            self.f = f

        def write(self, data):
            raise OSError(errno.ENOSPC, "No space left on device")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.f.close()
            return False

    def fake_open(path, mode="r", *a, **kw):
        f = real_open(path, mode, *a, **kw)
        return _Full(f) if str(path).endswith(".partial") else f

    monkeypatch.setattr(builtins, "open", fake_open)


def test_ac3_enospc_on_write(monkeypatch, tmp_path, capsys):
    _full_disk(monkeypatch)
    err = _failed_run(monkeypatch, tmp_path, capsys, FakeQdrant())
    assert "No space left on device" in err


def test_ac3_a_failing_delete_does_not_mask_the_error_or_add_stderr_lines(monkeypatch, tmp_path, capsys):
    _full_disk(monkeypatch)
    bdir = tmp_path / "qdrant"
    fake = FakeQdrant(delete_status=500)
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch)

    assert bq.main([]) == 1
    out, err = capsys.readouterr()
    assert len(err.strip().splitlines()) == 1 and "No space left on device" in err
    assert ("DELETE",) + fake.created[0] in fake.calls
    assert fake.created[0][1] in out, "the failed DELETE is printed"


def test_ac3_second_collection_failing_prunes_nothing(monkeypatch, tmp_path, capsys):
    bdir = tmp_path / "qdrant"
    old = _old_set(bdir)
    fake = FakeQdrant(download_status=500, fail_collection="news_l2")
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch)

    assert bq.main([]) == 1
    assert len(capsys.readouterr().err.strip().splitlines()) == 1
    assert all(p.exists() for p in old)
    assert not list(bdir.glob("*.partial"))
    assert ("DELETE",) + fake.created[1] in fake.calls


def test_ac3_a_bad_limit_keeps_stderr_to_one_line(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("HOST_MIN_FREE_GB", "lots")
    bdir = tmp_path / "qdrant"
    bq = _backup(monkeypatch, bdir, FakeQdrant(download_status=500))
    _disk(monkeypatch)
    assert bq.main([]) == 1
    out, err = capsys.readouterr()
    assert len(err.strip().splitlines()) == 1
    assert "HOST_MIN_FREE_GB" in out


# ---------------------------------------------------------------- AC4: in-container leftovers


LEFT = {"news_l1": ["a.snapshot"], "news_l2": ["b.snapshot", "c.snapshot"]}


def test_ac4_leftovers_are_listed_and_deleted_before_the_create_and_after(monkeypatch, tmp_path):
    fake = FakeQdrant(LEFT)
    bq = _backup(monkeypatch, tmp_path / "qdrant", fake)
    _disk(monkeypatch)
    assert bq.main([]) == 0

    calls = fake.calls
    first_post = calls.index(("POST", "news_l1", None))
    for coll, names in LEFT.items():
        listed = calls.index(("LIST", coll, None))
        for name in names:
            assert listed < calls.index(("DELETE", coll, name)) < first_post
    last_download = max(i for i, c in enumerate(calls) if c[0] == "DOWNLOAD")
    for coll in LEFT:
        assert ("LIST", coll, None) in calls[last_download + 1:]
    assert fake.remote == {"news_l1": [], "news_l2": []}


def test_ac4_leftovers_appearing_during_the_run_go_on_the_way_out(monkeypatch, tmp_path):
    fake = FakeQdrant()
    real_post = fake.post

    def post(url, **kw):
        fake.remote.setdefault("news_l2", []).append("late.snapshot")
        return real_post(url, **kw)

    fake.post = post
    bq = _backup(monkeypatch, tmp_path / "qdrant", fake)
    _disk(monkeypatch)
    assert bq.main(["--collections", "news_l2"]) == 0
    assert fake.remote == {"news_l2": []}


@pytest.mark.parametrize("failure", [dict(download_status=500), dict(body=b"")])
def test_ac4_cleanup_also_runs_after_a_failed_download(monkeypatch, tmp_path, failure):
    fake = FakeQdrant(LEFT, **failure)
    bq = _backup(monkeypatch, tmp_path / "qdrant", fake)
    _disk(monkeypatch)
    assert bq.main([]) == 1

    failed = max(i for i, c in enumerate(fake.calls) if c[0] == "DOWNLOAD")
    for coll in LEFT:
        assert ("LIST", coll, None) in fake.calls[failed + 1:], fake.calls
    assert fake.remote == {"news_l1": [], "news_l2": []}


@pytest.mark.parametrize("failure", [
    dict(list_status=500),
    dict(delete_status=500),
    dict(list_payload={"result": True, "status": "ok"}),
    dict(list_payload={"status": "ok"}),
    dict(list_payload={"result": [{"size": 1}]}),
])
def test_ac4_a_failing_list_or_delete_is_printed_and_leaves_the_exit_code(monkeypatch, tmp_path, capsys, failure):
    bdir = tmp_path / "qdrant"
    fake = FakeQdrant(LEFT, **failure)
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch)

    assert bq.main([]) == 0
    out, err = capsys.readouterr()
    assert "warning" in out and "news_l1" in out, out
    assert err == ""
    assert len(list(bdir.glob("*.snapshot"))) == 2
    assert [c[1] for c in fake.calls if c[0] == "LIST"] == ["news_l1", "news_l2"] * 2


# ---------------------------------------------------------------- static


def _guard():
    spec = importlib.util.spec_from_file_location("guard_ops78", ROOT / "tests" / "unit" / "test_vector_writer_guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_static_no_vector_index_write_and_dotenv_before_imports():
    guard = _guard()
    for rel in ("scripts/backup_qdrant.py", "scripts/run_scheduled_health_check.py",
                "newscrawler/tools/disk_space.py"):
        path = ROOT / rel
        assert path.is_file(), rel
        assert guard.violations(rel, path.read_text(encoding="utf-8")) == [], rel
    assert repo_rules.dotenv_violations(ROOT) == []


def test_static_disk_space_is_stdlib_only_and_the_seam_is_not_bound_at_load():
    path = ROOT / "newscrawler" / "tools" / "disk_space.py"
    assert path.is_file(), path
    imported = set(re.findall(r"^(?:from|import)\s+([\w.]+)", path.read_text(encoding="utf-8"), re.M))
    assert imported <= {"logging", "math", "os", "pathlib", "shutil"}, imported
    for name in ("backup_qdrant", "run_scheduled_health_check"):
        source = (SCRIPTS / f"{name}.py").read_text(encoding="utf-8")
        assert "disk_space" in source, name
        assert not re.search(r"from\s+[\w.]+\s+import\s+.*\bdisk_usage\b", source), name


def test_static_the_knob_is_documented():
    assert "HOST_MIN_FREE_GB" in (ROOT / "OPERATIONS.md").read_text(encoding="utf-8")
