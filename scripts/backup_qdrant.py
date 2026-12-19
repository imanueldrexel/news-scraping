"""Snapshot Qdrant collections out of WSL2, check their age, restore one, or run the restore drill.

    venv\\Scripts\\python.exe scripts\\backup_qdrant.py                       # snapshot news_l1, news_l2
    venv\\Scripts\\python.exe scripts\\backup_qdrant.py --collections news_l2
    venv\\Scripts\\python.exe scripts\\backup_qdrant.py --check               # exit 1 if missing/too old
    venv\\Scripts\\python.exe scripts\\backup_qdrant.py --restore backups\\qdrant\\news_l2_<stamp>.snapshot
    venv\\Scripts\\python.exe scripts\\backup_qdrant.py --drill               # OPS-67 restore drill

ADR-040 (OPS-67): Qdrant is a derived index, but after the Phase 2 cutover it holds the only copy
of the vectors. A snapshot left in the container dies with the WSL2 distro, so each one is
downloaded to `backups/qdrant/` on the Windows disk, beside `backup_db.py`'s dumps:
1. refuse, before any call to Qdrant, when the disk has less free than HOST_MIN_FREE_GB or 1.5x the
   newest snapshot set (OPS-78);
2. delete every snapshot an earlier run left in the container;
3. ask Qdrant for a snapshot of the collection;
4. stream it to `<collection>_<UTC stamp>.snapshot.partial`, refuse an empty file or one shorter or
   longer than its Content-Length, rename to `.snapshot`;
5. delete the in-container copy, whether or not the download worked;
6. only after every collection has a verified snapshot, keep the newest KEEP per collection;
7. on the way out, success or failure, delete what is still listed in the container.
A failure exits 1 and prunes nothing, like backup_db.py. A failed in-container list or delete is only
printed.
"""
import argparse
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Dict, List, Optional, Sequence

import requests
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
load_dotenv(REPO_ROOT / ".env")

from newscrawler.tools import disk_space  # noqa: E402  -- after load_dotenv (repo_rules)

# OPS-82: a caller's run log (the 01:30 upkeep) records why a run failed. Run by hand, nothing configures
# logging, and the NullHandler keeps logging.lastResort from echoing the stderr line a second time. The
# guard keeps a repeated exec of this file (the unit tests do) from stacking handlers.
logger = logging.getLogger("backup_qdrant")
if not any(isinstance(h, logging.NullHandler) for h in logger.handlers):
    logger.addHandler(logging.NullHandler())

QDRANT_URL = "http://127.0.0.1:6333"
CONTAINER = "newsaggregator-qdrant"
VOLUME = "newsaggregator_qdrant"
BACKUP_DIR = REPO_ROOT / "backups" / "qdrant"
KEEP = 7
MAX_AGE_HOURS = float(os.getenv("QDRANT_BACKUP_MAX_AGE_HOURS", "48"))
DEFAULT_COLLECTIONS = ("news_l1", "news_l2")
TIMEOUT_S = 600  # snapshot create, download, restore
CONTROL_TIMEOUT_S = 30  # in-container list and delete
DRILL_POINTS = 200
DRILL_DIM = 8
WSLCONFIG = Path(os.path.expanduser("~")) / ".wslconfig"
# SYS-305 (ADR-040 P2-d): the restore drill writes only throwaway collections, never these.
PRODUCTION_COLLECTIONS = frozenset(DEFAULT_COLLECTIONS)
THROWAWAY_RX = re.compile(r"sys305_drill_l[12]_[0-9]{8}t[0-9]{6}z", re.ASCII)
UPLOAD_TIMEOUT_S = 3600  # a multi-GB upload answers only after the collection has recovered (wait=true)


class QdrantBackupError(RuntimeError):
    pass


def _http():
    return requests.Session()


def _stamp(now: Optional[datetime] = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")


def _snapshots(collection: str, backup_dir: Path) -> List[Path]:
    rx = re.compile(re.escape(collection) + r"_(\d{8}T\d{6}Z)\.snapshot")
    return sorted(p for p in Path(backup_dir).glob("*.snapshot") if rx.fullmatch(p.name))


def _call(method, url: str, timeout: Optional[float] = None, **kw):
    try:
        resp = method(url, timeout=TIMEOUT_S if timeout is None else timeout, **kw)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise QdrantBackupError(f"{url}: {e}") from e
    return resp


def _one_line(text) -> str:
    return " ".join(str(text).split())


def _warn(message: str) -> None:
    """To stdout: stderr carries the one line that explains a failed run."""
    print(f"backup_qdrant: warning: {_one_line(message)}")


def _delete_remote(http, collection: str, name: str) -> None:
    """Delete an in-container snapshot. Never raises, so it cannot hide the error being handled."""
    try:
        _call(http.delete, f"{QDRANT_URL}/collections/{collection}/snapshots/{name}", timeout=CONTROL_TIMEOUT_S)
    except Exception as e:
        _warn(f"could not delete in-container snapshot {name}: {e}")


def _clear_remote(http, collection: str) -> None:
    """Delete every snapshot the container lists for `collection`. Never raises."""
    try:
        listed = _call(http.get, f"{QDRANT_URL}/collections/{collection}/snapshots",
                       timeout=CONTROL_TIMEOUT_S).json()["result"]
        if not isinstance(listed, list):
            raise ValueError(f"'result' is {type(listed).__name__}, not a list")
    except Exception as e:
        _warn(f"{collection}: could not list in-container snapshots: {e}")
        return
    for item in listed:
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or not name.strip():
            _warn(f"{collection}: skipping a malformed in-container snapshot entry: {item!r}")
            continue
        _delete_remote(http, collection, name)


def _newest_set_bytes(collections: Sequence[str], backup_dir: Path) -> int:
    """Summed size of each collection's newest snapshot on disk; 0 with none. A run's files do not
    share a stamp, so "the newest set" is per collection."""
    return sum(p.stat().st_size for c in collections for p in _snapshots(c, backup_dir)[-1:])


def _preflight(collections: Sequence[str], backup_dir: Path) -> None:
    """Refuse to start a set the disk cannot hold (OPS-78)."""
    limit_gb = disk_space.min_free_gb(warn=_warn)
    newest = _newest_set_bytes(collections, backup_dir)
    needed = max(disk_space.limit_bytes(limit_gb), (3 * newest + 1) // 2)  # 1.5x, rounded up
    free = disk_space.free_bytes(backup_dir)
    if free < needed:
        raise QdrantBackupError(
            f"only {disk_space.fmt_gb(free)} GB free for {backup_dir}; need {disk_space.fmt_gb(needed)} GB "
            f"(HOST_MIN_FREE_GB={limit_gb:g}; newest snapshot set {disk_space.fmt_gb(newest)} GB x 1.5)")


def _content_length(resp) -> int:
    """The response's Content-Length if it is a positive integer, else 0."""
    try:
        return max(int((getattr(resp, "headers", None) or {}).get("Content-Length")), 0)
    except (TypeError, ValueError):
        return 0


def _download_one(http, collection: str, backup_dir: Path) -> Path:
    created = _call(http.post, f"{QDRANT_URL}/collections/{collection}/snapshots", params={"wait": "true"})
    try:
        name = created.json()["result"]["name"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"'name' is {name!r}")
    except (ValueError, KeyError, TypeError) as e:
        raise QdrantBackupError(f"{collection}: malformed snapshot response: {e!r}") from e
    final = Path(backup_dir) / f"{collection}_{_stamp()}.snapshot"
    partial = final.with_name(final.name + ".partial")
    try:
        try:
            # identity: Qdrant gzips for requests' default Accept-Encoding and then sends no Content-Length
            with _call(http.get, f"{QDRANT_URL}/collections/{collection}/snapshots/{name}", stream=True,
                       headers={"Accept-Encoding": "identity"}) as resp, open(partial, "wb") as f:
                expected = _content_length(resp)
                for chunk in resp.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
            written_bytes = partial.stat().st_size
            if expected and written_bytes != expected:
                raise QdrantBackupError(
                    f"{collection}: truncated snapshot {name}: got {written_bytes} of {expected} bytes")
            if written_bytes == 0:
                raise QdrantBackupError(f"{collection}: downloaded snapshot {name} is empty")
            os.replace(partial, final)
        except OSError as e:  # a full disk, and requests' errors mid-stream
            raise QdrantBackupError(f"{collection}: saving snapshot {name}: {e}") from e
        finally:
            try:
                if partial.exists():
                    partial.unlink()
            except OSError as e:  # must not replace the error being handled
                _warn(f"could not remove {partial}: {e}")
    finally:
        _delete_remote(http, collection, name)
    return final


def prune(collection: str, keep: int, backup_dir: Path) -> List[Path]:
    doomed = _snapshots(collection, backup_dir)[:-keep]
    for p in doomed:
        p.unlink()
    return doomed


def snapshot(collections: Sequence[str], backup_dir: Path, keep: int = KEEP, http=None) -> List[Path]:
    """Download one verified snapshot per collection, then prune; raises before pruning anything.
    A run the preflight refuses makes no call to Qdrant and deletes nothing."""
    http = http or _http()
    Path(backup_dir).mkdir(parents=True, exist_ok=True)
    _preflight(collections, backup_dir)
    for c in collections:
        _clear_remote(http, c)
    try:
        return _download_then_prune(http, collections, backup_dir, keep)
    finally:
        for c in collections:
            _clear_remote(http, c)


def _download_then_prune(http, collections: Sequence[str], backup_dir: Path, keep: int) -> List[Path]:
    written = [_download_one(http, c, backup_dir) for c in collections]
    for c in collections:
        prune(c, keep, backup_dir)
    return written


def newest_age_hours(collection: str, backup_dir: Path, now: Optional[datetime] = None) -> Optional[float]:
    snaps = _snapshots(collection, backup_dir)
    if not snaps:
        return None
    taken = datetime.strptime(snaps[-1].name[len(collection) + 1 : -len(".snapshot")], "%Y%m%dT%H%M%SZ")
    return ((now or datetime.now(timezone.utc)) - taken.replace(tzinfo=timezone.utc)).total_seconds() / 3600


def check(collections: Sequence[str], backup_dir: Path, max_age_hours: float) -> int:
    status = 0
    for c in collections:
        age = newest_age_hours(c, backup_dir)
        if age is None or age > max_age_hours:
            status = 1
        print(f"{c}: " + ("no snapshot" if age is None else f"newest {age:.1f} h old") + f" (max {max_age_hours:g} h)")
    return status


def restore(path: Path, http=None) -> str:
    """Upload a snapshot file and recover its collection (named by the file). Returns the collection."""
    path = Path(path)
    m = re.fullmatch(r"(.+)_\d{8}T\d{6}Z\.snapshot", path.name)
    if not m:
        raise QdrantBackupError(f"{path.name} is not a <collection>_<stamp>.snapshot file")
    if not path.is_file():
        raise QdrantBackupError(f"{path} does not exist")
    http = http or _http()
    with open(path, "rb") as f:
        _call(http.post, f"{QDRANT_URL}/collections/{m.group(1)}/snapshots/upload",
              params={"priority": "snapshot", "wait": "true"}, files={"snapshot": (path.name, f)})
    return m.group(1)


def assert_throwaway(name: str) -> None:
    """Raise unless `name` is a drill collection. restore_into() and drop_collection() go through here;
    restore() and drill() name their collections themselves and do not."""
    if (not isinstance(name, str) or name.strip().lower() in PRODUCTION_COLLECTIONS
            or not THROWAWAY_RX.fullmatch(name)):
        raise QdrantBackupError(f"refusing collection {name!r}: not a sys305_drill_l[12]_<stamp> throwaway")


def _status(http, url: str) -> int:
    try:
        return http.get(url, timeout=CONTROL_TIMEOUT_S).status_code
    except requests.RequestException as e:
        raise QdrantBackupError(f"{url}: {e}") from e


def restore_into(path: Path, collection: str, http=None, timeout: float = UPLOAD_TIMEOUT_S,
                 before_post=None) -> str:
    """Recover a snapshot file into the throwaway `collection`, which must not exist yet.

    Unlike restore(), the caller names the target (the file's own name is a live collection) and the
    body is streamed: requests' `files=` holds the whole snapshot in memory twice. `before_post` is
    called right before the upload is sent, so the caller knows from when the collection may exist."""
    from requests_toolbelt import MultipartEncoder

    assert_throwaway(collection)
    path = Path(path)
    if not path.is_file():
        raise QdrantBackupError(f"{path} does not exist")
    http = http or _http()
    url = f"{QDRANT_URL}/collections/{collection}"
    status = _status(http, url)
    if status != 404:
        raise QdrantBackupError(f"refusing to restore into {collection}: GET answered {status}, not 404")
    with open(path, "rb") as f:
        body = MultipartEncoder(fields={"snapshot": (path.name, f, "application/octet-stream")})
        if before_post is not None:
            before_post()
        _call(http.post, f"{url}/snapshots/upload", timeout=timeout,
              params={"priority": "snapshot", "wait": "true"}, data=body,
              headers={"Content-Type": body.content_type})
    return collection


def drop_collection(name: str, http=None) -> bool:
    """Delete a throwaway collection and check it is gone. An HTTP failure returns False and prints
    the command to delete it by hand: it runs in a `finally`, where raising would hide the first error."""
    assert_throwaway(name)
    http = http or _http()
    url = f"{QDRANT_URL}/collections/{name}"
    try:
        try:
            _call(http.delete, url)
        except Exception as e:  # noqa: BLE001 -- the GET below decides whether it is gone
            _warn(f"could not delete {name}: {e}")
        status = _status(http, url)
    except Exception as e:  # noqa: BLE001
        _warn(f"could not check that {name} is gone: {e}")
        status = None
    if status == 404:
        return True
    print(f"LEFTOVER: curl -X DELETE {url}")
    return False


def _wsl_memory_cap() -> Optional[str]:
    if not WSLCONFIG.exists():
        return None
    for line in WSLCONFIG.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\s*memory\s*=\s*(\S+)", line, re.I)
        if m:
            return m.group(1)
    return None


def _volume_mounted() -> bool:
    out = subprocess.run(["docker", "inspect", CONTAINER, "--format", "{{json .Mounts}}"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise QdrantBackupError(f"docker inspect {CONTAINER} failed: {out.stderr.strip()[:200]}")
    return any(m.get("Type") == "volume" and m.get("Name") == VOLUME and m.get("Destination") == "/qdrant/storage"
               for m in json.loads(out.stdout or "[]"))


def _points(http, collection: str) -> Dict[int, dict]:
    resp = _call(http.post, f"{QDRANT_URL}/collections/{collection}/points/scroll",
                 json={"limit": DRILL_POINTS * 2, "with_payload": True, "with_vector": False})
    return {p["id"]: p["payload"] for p in resp.json()["result"]["points"]}


def drill(backup_dir: Path) -> int:
    """Seed a throwaway collection, snapshot it out of WSL2, drop it, restore it from the Windows file, verify."""
    import psutil

    from newscrawler.tools import run_lock

    if run_lock.holder() is not None:
        print("RESTORE DRILL: REFUSED (a scheduled crawl holds .scheduled_crawl.lock)")
        return 2
    http = _http()
    coll = f"ops67_restore_drill_{_stamp().lower()}"
    seeded = {i: {"sitemap_id": 100000 + i, "posted_at": 20261207, "topic": f"t{i % 13}", "source": "DRILL"}
              for i in range(DRILL_POINTS)}
    start = time.monotonic()
    snap = None
    try:
        _call(http.put, f"{QDRANT_URL}/collections/{coll}", json={"vectors": {"size": DRILL_DIM, "distance": "Cosine"}})
        points = [{"id": i, "vector": [((i * 7 + d) % 11) + 1.0 for d in range(DRILL_DIM)], "payload": p}
                  for i, p in seeded.items()]
        _call(http.put, f"{QDRANT_URL}/collections/{coll}/points", params={"wait": "true"}, json={"points": points})
        snap = snapshot([coll], backup_dir, http=http)[0]
        _call(http.delete, f"{QDRANT_URL}/collections/{coll}")
        if http.get(f"{QDRANT_URL}/collections/{coll}", timeout=TIMEOUT_S).status_code != 404:
            raise QdrantBackupError(f"{coll} still exists after the drop")
        restore(snap, http=http)
        count = _call(http.post, f"{QDRANT_URL}/collections/{coll}/points/count", json={"exact": True})
        restored = _points(http, coll)
        ok = count.json()["result"]["count"] == DRILL_POINTS and restored == seeded
    finally:
        http.delete(f"{QDRANT_URL}/collections/{coll}", timeout=TIMEOUT_S)
    elapsed = time.monotonic() - start
    volume_ok = _volume_mounted()
    cap = _wsl_memory_cap()
    vm = psutil.virtual_memory()
    print(f"snapshot: {snap} ({snap.stat().st_size} bytes, on the Windows disk)")
    print(f"restored: {len(restored)}/{DRILL_POINTS} points, payloads {'identical' if restored == seeded else 'DIFFER'}")
    print(f"named volume: {VOLUME} at /qdrant/storage {'verified' if volume_ok else 'NOT MOUNTED'}")
    print(f".wslconfig memory cap: {cap or 'none'}; host free RAM {vm.available / 2**30:.1f} of {vm.total / 2**30:.1f} GB "
          f"(Qdrant up, no crawl)")
    print(f"elapsed: {elapsed:.1f} s")
    passed = ok and volume_ok and cap is not None
    print(f"RESTORE DRILL: {'PASS' if passed else 'FAIL'}")
    snap.unlink()
    return 0 if passed else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--collections", default=",".join(DEFAULT_COLLECTIONS), help="comma-separated (default %(default)s)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="only report the newest snapshot's age; exit 1 if too old")
    mode.add_argument("--restore", type=Path, help="upload this snapshot file and recover its collection")
    mode.add_argument("--drill", action="store_true", help="run the restore drill on a throwaway collection")
    args = ap.parse_args(argv)
    collections = [c.strip() for c in args.collections.split(",") if c.strip()]

    try:
        if args.check:
            return check(collections, BACKUP_DIR, MAX_AGE_HOURS)
        if args.drill:
            return drill(BACKUP_DIR)
        if args.restore is not None:
            print(f"restored collection {restore(args.restore, http=_http())} from {args.restore}")
            return 0
        for p in snapshot(collections, BACKUP_DIR, http=_http()):
            print(f"wrote {p} ({p.stat().st_size} bytes)")
        return 0
    except (QdrantBackupError, OSError) as e:
        line = f"backup_qdrant: {_one_line(e)}"
        logger.error("%s", line)
        print(line, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
