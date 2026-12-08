"""OPS-67 (#604): acceptance tests for the Qdrant container, out-of-WSL2 snapshots and restore."""
import importlib.util
from pathlib import Path
import re
import sys

import pytest
import requests
import yaml


ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker" / "docker-compose.yaml"
SCRIPT = ROOT / "scripts" / "backup_qdrant.py"
URL = "http://127.0.0.1:6333"


def _load():
    assert SCRIPT.exists(), f"{SCRIPT} is not built"
    spec = importlib.util.spec_from_file_location("backup_qdrant", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class Resp:
    def __init__(self, status=200, payload=None, chunks=()):
        self.status_code = status
        self._payload = payload if payload is not None else {"result": True, "status": "ok"}
        self._chunks = chunks

    @property
    def ok(self):
        return self.status_code < 400

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error", response=self)

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=None):
        yield from (self._chunks() if callable(self._chunks) else self._chunks)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeQdrant:
    """Snapshot create/download/delete and snapshot upload, with switchable failures."""

    def __init__(self, backup_dir: Path, body=b"SNAPSHOT-BYTES" * 100, create_status=200, upload_status=200):
        self.backup_dir = backup_dir
        self.body = body
        self.create_status = create_status
        self.upload_status = upload_status
        self.calls = []
        self.seen_during_download = []
        self.uploads = []

    def post(self, url, params=None, json=None, files=None, timeout=None, **kw):
        self.calls.append(("POST", url, params))
        m = re.fullmatch(re.escape(URL) + r"/collections/([^/]+)/snapshots/upload", url)
        if m:
            data = files["snapshot"]
            content = data[1].read() if isinstance(data, tuple) else data.read()
            self.uploads.append((m.group(1), content, params))
            return Resp(self.upload_status, {"result": True, "status": "ok"})
        m = re.fullmatch(re.escape(URL) + r"/collections/([^/]+)/snapshots", url)
        if m:
            name = f"{m.group(1)}-1234-2026-12-07-09-00-00.snapshot"
            return Resp(self.create_status, {"result": {"name": name, "size": len(self.body)}, "status": "ok"})
        raise AssertionError(f"unexpected POST {url}")

    def get(self, url, stream=False, timeout=None, **kw):
        self.calls.append(("GET", url, None))

        def chunks():
            self.seen_during_download.append(sorted(p.name for p in self.backup_dir.iterdir()))
            if self.body:
                yield self.body

        return Resp(200, chunks=chunks)

    def delete(self, url, params=None, timeout=None, **kw):
        self.calls.append(("DELETE", url, params))
        return Resp(200)


def _old(dir_: Path, coll: str, n: int):
    dir_.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n):
        p = dir_ / f"{coll}_2026110{1 + i % 9}T0{i % 10}0000Z.snapshot"
        p.write_bytes(b"old")
        out.append(p)
    return out


def test_ac1_compose_defines_pinned_local_qdrant_on_a_named_volume():
    doc = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    q = doc["services"]["qdrant"]
    assert q["container_name"] == "newsaggregator-qdrant"
    assert re.fullmatch(r"qdrant/qdrant:v\d+\.\d+\.\d+", q["image"]), q["image"]
    assert q["restart"] == "unless-stopped"
    assert q["ports"], "qdrant publishes no port"
    for port in q["ports"]:
        assert str(port).startswith("127.0.0.1:"), port
    assert q["healthcheck"]["test"]
    mounts = q["volumes"]
    assert mounts
    for m in mounts:
        src = m.split(":")[0] if isinstance(m, str) else m["source"]
        assert not re.match(r"^([./~]|[A-Za-z]:|\\\\)", src), f"host bind mount {m}"
        assert src in doc["volumes"], f"{src} is not a declared named volume"
        assert doc["volumes"][src]["name"] == "newsaggregator_qdrant"
    # Postgres is untouched.
    assert doc["services"]["postgres"]["container_name"] == "newsaggregator-postgres"


def test_ac2_snapshot_atomic_out_of_wsl_retention_and_check(tmp_path, monkeypatch):
    bq = _load()
    assert bq.BACKUP_DIR == ROOT / "backups" / "qdrant"
    assert bq.KEEP == 7
    monkeypatch.delenv("QDRANT_BACKUP_MAX_AGE_HOURS", raising=False)
    assert _load().MAX_AGE_HOURS == 48

    bdir = tmp_path / "backups" / "qdrant"
    old_l2 = _old(bdir, "news_l2", 9)
    old_l1 = _old(bdir, "news_l1", 2)
    monkeypatch.setattr(bq, "BACKUP_DIR", bdir)

    # HTTP failure: non-zero, nothing pruned, nothing partial left.
    fake = FakeQdrant(bdir, create_status=500)
    monkeypatch.setattr(bq, "_http", lambda: fake)
    assert bq.main(["--collections", "news_l1,news_l2"]) != 0
    assert all(p.exists() for p in old_l2 + old_l1)
    assert not list(bdir.glob("*.partial"))

    # Empty download: non-zero, nothing pruned, no empty .snapshot kept.
    fake = FakeQdrant(bdir, body=b"")
    monkeypatch.setattr(bq, "_http", lambda: fake)
    assert bq.main(["--collections", "news_l1,news_l2"]) != 0
    assert all(p.exists() for p in old_l2 + old_l1)
    assert not list(bdir.glob("*.partial"))
    assert sorted(bdir.glob("*.snapshot")) == sorted(old_l2 + old_l1)

    # Success: written via .partial, renamed, in-volume copy deleted, newest 7 per collection kept.
    fake = FakeQdrant(bdir)
    monkeypatch.setattr(bq, "_http", lambda: fake)
    assert bq.main(["--collections", "news_l1,news_l2"]) == 0
    assert any(any(n.endswith(".snapshot.partial") for n in seen) for seen in fake.seen_during_download)
    assert not list(bdir.glob("*.partial"))
    l2 = sorted(bdir.glob("news_l2_*.snapshot"))
    l1 = sorted(bdir.glob("news_l1_*.snapshot"))
    assert len(l2) == 7 and len(l1) == 3
    new_l2 = [p for p in l2 if p not in old_l2]
    assert len(new_l2) == 1 and new_l2[0].read_bytes() == fake.body
    assert any(c[0] == "DELETE" and "/collections/news_l2/snapshots/" in c[1] for c in fake.calls)

    # --check: fresh -> 0; missing or older than 48 h -> 1.
    assert bq.main(["--check", "--collections", "news_l1,news_l2"]) == 0
    assert bq.main(["--check", "--collections", "news_l2,news_l3"]) == 1
    stale = tmp_path / "stale"
    stale.mkdir()
    (stale / "news_l2_20261101T000000Z.snapshot").write_bytes(b"x")
    monkeypatch.setattr(bq, "BACKUP_DIR", stale)
    assert bq.main(["--check", "--collections", "news_l2"]) == 1
    monkeypatch.setattr(bq, "MAX_AGE_HOURS", 10_000.0)
    assert bq.main(["--check", "--collections", "news_l2"]) == 0


def test_ac3_restore_uploads_and_recovers_and_fails_loudly(tmp_path, monkeypatch):
    bq = _load()
    bdir = tmp_path / "backups" / "qdrant"
    bdir.mkdir(parents=True)
    snap = bdir / "news_l2_20261207T090000Z.snapshot"
    snap.write_bytes(b"REAL-SNAPSHOT")
    monkeypatch.setattr(bq, "BACKUP_DIR", bdir)

    fake = FakeQdrant(bdir)
    monkeypatch.setattr(bq, "_http", lambda: fake)
    assert bq.main(["--restore", str(snap)]) == 0
    assert len(fake.uploads) == 1
    coll, content, params = fake.uploads[0]
    assert coll == "news_l2" and content == b"REAL-SNAPSHOT"
    assert (params or {}).get("priority") == "snapshot"

    assert bq.main(["--restore", str(bdir / "news_l2_20261208T090000Z.snapshot")]) != 0

    fake = FakeQdrant(bdir, upload_status=500)
    monkeypatch.setattr(bq, "_http", lambda: fake)
    assert bq.main(["--restore", str(snap)]) != 0
