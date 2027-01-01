"""OPS-78 (#641) regressions for the Interrogate findings on 44d424d.

The fakes and disk helpers are the frozen acceptance tests'. No network, database or real free-space
figure.
"""
import math
from pathlib import Path

import pytest
import requests

from .test_ops78_acceptance import (
    GB, LEFT, MB, FakeQdrant, Resp, _backup, _disk, _health_run, _listing, _load, _old_set, _posts,
    _sized,
)


@pytest.fixture(autouse=True)
def _default_limit(monkeypatch):
    monkeypatch.delenv("HOST_MIN_FREE_GB", raising=False)


class _WithLength(FakeQdrant):
    """Downloads carry a Content-Length header, as Qdrant's do for an identity request."""

    def __init__(self, *a, length, **kw):
        super().__init__(*a, **kw)
        self.length = length
        self.download_headers = []

    def get(self, url, stream=False, timeout=None, **kw):
        resp = super().get(url, stream=stream, timeout=timeout, **kw)
        if stream:
            self.download_headers.append(kw.get("headers"))
            resp.headers = {} if self.length is None else {"Content-Length": self.length}
        return resp


BODY = b"SNAPSHOT" * 64


# ------------------------------------------------------------ 1: a short download


@pytest.mark.parametrize("length", [len(BODY) + 1, len(BODY) - 1])
def test_a_download_that_does_not_match_content_length_is_refused(monkeypatch, tmp_path, capsys, length):
    bdir = tmp_path / "qdrant"
    _old_set(bdir)
    before = _listing(bdir)
    fake = _WithLength(body=BODY, length=str(length))
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch)

    assert bq.main([]) == 1
    err = capsys.readouterr().err
    name = fake.created[0][1]
    assert f"news_l1: truncated snapshot {name}: got {len(BODY)} of {length} bytes" in err
    assert len(err.strip().splitlines()) == 1
    assert _listing(bdir) == before, "no file, no .partial, nothing pruned"
    assert ("DELETE",) + fake.created[0] in fake.calls


@pytest.mark.parametrize("length", [str(len(BODY)), None, "0", "-1", "abc", ""])
def test_a_matching_or_unusable_content_length_is_accepted(monkeypatch, tmp_path, length):
    bdir = tmp_path / "qdrant"
    bq = _backup(monkeypatch, bdir, _WithLength(body=BODY, length=length))
    _disk(monkeypatch)
    assert bq.main([]) == 0
    assert [p.stat().st_size for p in bdir.glob("*.snapshot")] == [len(BODY)] * 2


def test_the_download_asks_for_an_unencoded_body(monkeypatch, tmp_path):
    """Qdrant gzips a snapshot when the client accepts it, and then sends no Content-Length."""
    fake = _WithLength(body=BODY, length=str(len(BODY)))
    bq = _backup(monkeypatch, tmp_path / "qdrant", fake)
    _disk(monkeypatch)
    assert bq.main([]) == 0
    assert fake.download_headers == [{"Accept-Encoding": "identity"}] * 2


# ------------------------------------------------------------ 2: malformed list entries


def test_a_malformed_list_entry_does_not_spare_its_siblings(monkeypatch, tmp_path, capsys):
    listed = [{"size": 1}, "text", None, {"name": 7}, {"name": ""}, {"name": "  "}, {"name": "good.snapshot"}]
    fake = FakeQdrant(list_payload={"result": listed})
    bq = _backup(monkeypatch, tmp_path / "qdrant", fake)
    _disk(monkeypatch)

    assert bq.main(["--collections", "news_l2"]) == 0
    out, err = capsys.readouterr()
    swept = [c for c in fake.calls if c[0] == "DELETE" and c[2] == "good.snapshot"]
    assert len(swept) == 2, "before the create and on the way out"
    deleted = {c[2] for c in fake.calls if c[0] == "DELETE"}
    assert deleted == {"good.snapshot", fake.created[0][1]}
    assert out.count("warning") == 2 * (len(listed) - 1) and err == ""


# ------------------------------------------------------------ 3: byte limits


@pytest.mark.parametrize("raw,expected", [
    ("1.07", 1_070_000_000),
    ("0.07", 70_000_000),
    ("4.015", 4_015_000_000),
    ("20", 20 * GB),
    ("0", 0),
    ("-0.0", 0),
])
def test_limit_bytes_is_exact(monkeypatch, raw, expected):
    from newscrawler.tools import disk_space
    monkeypatch.setenv("HOST_MIN_FREE_GB", raw)
    got = disk_space.limit_bytes(disk_space.min_free_gb())
    assert type(got) is int and got == expected


def test_minus_zero_is_zero(monkeypatch):
    from newscrawler.tools import disk_space
    monkeypatch.setenv("HOST_MIN_FREE_GB", "-0.0")
    value = disk_space.min_free_gb()
    assert math.copysign(1.0, value) == 1.0 and f"{value:g}" == "0"


# 1.07 * 1e9 is 1070000000.0000001 as a float (0.067 likewise), so free space equal to the limit used
# to fail.
DRIFTING = [("1.07", 1_070_000_000), ("0.067", 67_000_000)]


@pytest.mark.parametrize("raw,limit", DRIFTING)
@pytest.mark.parametrize("short", [0, 1])
def test_a_fractional_floor_has_no_boundary_drift_in_the_preflight(monkeypatch, tmp_path, raw, limit, short):
    monkeypatch.setenv("HOST_MIN_FREE_GB", raw)
    bq = _backup(monkeypatch, tmp_path / "qdrant", FakeQdrant())
    _disk(monkeypatch, free=limit - short)
    assert bq.main([]) == short


@pytest.mark.parametrize("raw,limit", DRIFTING)
@pytest.mark.parametrize("short", [0, 1])
def test_a_fractional_floor_has_no_boundary_drift_in_the_alarm(monkeypatch, raw, limit, short):
    monkeypatch.setenv("HOST_MIN_FREE_GB", raw)
    _disk(monkeypatch, free=limit - short)
    _, sent = _health_run(monkeypatch)
    assert len(sent) == short


@pytest.mark.parametrize("newest,needed", [
    (3, 5),                                               # 4.5 bytes rounds up
    (4, 6),
    (6_004_799_503_160_662, 9_007_199_254_740_993),       # 2**53 + 1: 1.5 * n rounds down as a float
])
def test_one_and_a_half_times_the_newest_set_is_integer_exact(monkeypatch, tmp_path, newest, needed):
    monkeypatch.setenv("HOST_MIN_FREE_GB", "0")
    bq = _load("backup_qdrant")
    monkeypatch.setattr(bq, "_newest_set_bytes", lambda collections, backup_dir: newest)
    _disk(monkeypatch, free=needed)
    bq._preflight(["news_l1"], tmp_path)
    _disk(monkeypatch, free=needed - 1)
    with pytest.raises(bq.QdrantBackupError):
        bq._preflight(["news_l1"], tmp_path)


def test_the_newest_set_rule_still_reads_the_files(monkeypatch, tmp_path):
    monkeypatch.setenv("HOST_MIN_FREE_GB", "0")
    bdir = tmp_path / "qdrant"
    _sized(bdir / "news_l1_20261212T180000Z.snapshot", 10 * MB + 1)
    fake = FakeQdrant()
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch, free=15 * MB + 1)
    assert bq.main(["--collections", "news_l1"]) == 1 and fake.calls == []


# ------------------------------------------------------------ 4: metadata timeouts


class _Timeouts(FakeQdrant):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.timeouts = []

    def post(self, url, params=None, timeout=None, **kw):
        self.timeouts.append(("POST", timeout))
        return super().post(url, params=params, timeout=timeout, **kw)

    def get(self, url, stream=False, timeout=None, **kw):
        self.timeouts.append(("DOWNLOAD" if stream else "LIST", timeout))
        return super().get(url, stream=stream, timeout=timeout, **kw)

    def delete(self, url, params=None, timeout=None, **kw):
        self.timeouts.append(("DELETE", timeout))
        return super().delete(url, params=params, timeout=timeout, **kw)


def test_list_and_delete_use_the_short_timeout_create_and_download_the_long_one(monkeypatch, tmp_path):
    fake = _Timeouts(LEFT)
    bq = _backup(monkeypatch, tmp_path / "qdrant", fake)
    _disk(monkeypatch)
    assert bq.main([]) == 0
    assert (bq.CONTROL_TIMEOUT_S, bq.TIMEOUT_S) == (30, 600)
    assert set(fake.timeouts) == {("LIST", 30), ("DELETE", 30), ("POST", 600), ("DOWNLOAD", 600)}


def test_a_hung_list_is_a_warning(monkeypatch, tmp_path, capsys):
    class _Hung(FakeQdrant):
        def get(self, url, stream=False, timeout=None, **kw):
            if not stream:
                raise requests.ReadTimeout("read timed out")
            return super().get(url, stream=stream, timeout=timeout, **kw)

    bq = _backup(monkeypatch, tmp_path / "qdrant", _Hung())
    _disk(monkeypatch)
    assert bq.main([]) == 0
    assert "read timed out" in capsys.readouterr().out


# ------------------------------------------------------------ 5: a malformed create response


class _BadCreate(FakeQdrant):
    def __init__(self, payload, **kw):
        super().__init__(**kw)
        self.payload = payload

    def post(self, url, params=None, timeout=None, **kw):
        super().post(url, params=params, timeout=timeout, **kw)
        if isinstance(self.payload, Exception):
            class _NotJson(Resp):
                def json(inner):
                    raise self.payload
            return _NotJson(200, url=url)
        return Resp(200, self.payload, url=url)


@pytest.mark.parametrize("payload", [
    requests.exceptions.JSONDecodeError("Expecting value", "<html>", 0),
    ValueError("not json"),
    {"status": "ok"},
    {"result": True},
    {"result": {}},
    {"result": {"name": None}},
    {"result": {"name": 7}},
    {"result": {"name": ""}},
    {"result": {"name": "  "}},
    [],
    None,
])
def test_a_malformed_create_response_is_a_one_line_exit_1(monkeypatch, tmp_path, capsys, payload):
    bdir = tmp_path / "qdrant"
    fake = _BadCreate(payload)
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch)

    assert bq.main([]) == 1
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1 and "news_l1: malformed snapshot response" in err, err
    assert "Traceback" not in err
    assert not [c for c in fake.calls if c[0] == "DOWNLOAD"] and not list(bdir.glob("*"))
    assert _posts(fake) == [("POST", "news_l1", None)]
    assert fake.remote["news_l1"] == [], "the sweep on the way out still removes what was created"


# ------------------------------------------------------------ 6: a .partial that cannot be removed


@pytest.mark.parametrize("failure,needle", [
    (dict(download_status=500), "500 Server Error"),
    (dict(stream_error=OSError(28, "No space left on device")), "No space left on device"),
])
def test_a_failing_unlink_does_not_replace_the_download_error(monkeypatch, tmp_path, capsys, failure, needle):
    bdir = tmp_path / "qdrant"
    fake = FakeQdrant(**failure)
    bq = _backup(monkeypatch, bdir, fake)
    _disk(monkeypatch)
    bdir.mkdir()
    real_unlink = Path.unlink

    def unlink(self, *a, **kw):
        if self.name.endswith(".partial"):
            raise PermissionError(13, "file is in use")
        return real_unlink(self, *a, **kw)

    monkeypatch.setattr(Path, "unlink", unlink)
    # an HTTP error leaves no .partial of its own, so put one there
    monkeypatch.setattr(bq, "_stamp", lambda now=None: "20261213T180000Z")
    (bdir / "news_l1_20261213T180000Z.snapshot.partial").write_bytes(b"x")

    assert bq.main([]) == 1
    out, err = capsys.readouterr()
    assert len(err.strip().splitlines()) == 1 and needle in err and "file is in use" not in err, err
    assert "warning" in out and "file is in use" in out
    assert ("DELETE",) + fake.created[0] in fake.calls
