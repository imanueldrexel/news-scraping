r"""OPS-80 (#643): list, then delete, old repair backup dirs under backups/.

    venv\Scripts\python.exe scripts\prune_repair_backups.py                  # dry run: old dirs and sizes
    venv\Scripts\python.exe scripts\prune_repair_backups.py --apply          # delete exactly those
    venv\Scripts\python.exe scripts\prune_repair_backups.py --keep-days 30

A dir's age is that of its newest file (a dir holding no file: its own mtime). Never touched:
pg_dump/, qdrant/, a top-level file, a symlink or a junction.
"""
import argparse
import os
import shutil
import stat
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKUP_DIR = REPO_ROOT / "backups"
PROTECTED = frozenset({"pg_dump", "qdrant"})
KEEP_DAYS = 14
DAY = 86400


def _is_link(st):
    """A symlink or a Windows junction. Python 3.9's islink() and os.walk() both miss junctions."""
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse)


def scan(path):
    """(newest mtime, total bytes) under `path`, never following a link out of it.

    A link counts as its own mtime and no bytes. With no file or link at all, the age is the dir's.
    """
    top = os.lstat(path)
    if _is_link(top):
        return top.st_mtime, 0
    newest, total, pending = None, 0, [path]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                # not entry.stat(): NTFS can leave the listing's copy of a file's mtime behind
                st = os.lstat(entry.path)
                link = _is_link(st)
                if stat.S_ISDIR(st.st_mode) and not link:
                    pending.append(entry.path)
                    continue
                total += 0 if link else st.st_size
                newest = st.st_mtime if newest is None else max(newest, st.st_mtime)
    return (top.st_mtime if newest is None else newest), total


def _candidates(backup_dir):
    """The top-level real dirs that may be pruned, by name."""
    with os.scandir(backup_dir) as entries:
        return sorted(
            (Path(e.path) for e in entries
             if e.is_dir(follow_symlinks=False) and not _is_link(os.lstat(e.path))
             and e.name.casefold() not in PROTECTED),
            key=lambda p: p.name,
        )


def _gib(size):
    return f"{size / 2 ** 30:.2f} GiB"


def _chmod_retry(function, path, excinfo):
    """rmtree's onerror: Windows will not delete a read-only file.

    Only a failed delete is retried. Any other error (rmtree refusing a junction) and a second
    failure are raised.
    """
    if function not in (os.unlink, os.remove, os.rmdir):
        raise excinfo[1]
    os.chmod(path, stat.S_IWRITE)
    function(path)


def prune(backup_dir, keep_days, apply, now=None, out=print):
    """List the dirs older than `keep_days`, delete them if `apply`; return the exit code."""
    if not backup_dir.is_dir():
        print(f"no backup dir at {backup_dir}", file=sys.stderr)
        return 1
    now = time.time() if now is None else now
    limit = keep_days * DAY  # compare ages with it: `now - limit` overflows float for a huge --keep-days
    old, kept = [], 0
    for path in _candidates(backup_dir):
        newest, size = scan(path)
        if now - newest > limit:
            old.append((path, newest, size))
        else:
            kept += 1
    if not old:
        out(f"nothing older than {keep_days} days in {backup_dir}")
        return 0

    if not apply:
        total = sum(size for _, _, size in old)
        out(f"DRY RUN (--apply deletes): {len(old)} dir(s), {_gib(total)} "
            f"older than {keep_days} days in {backup_dir}")
        for path, newest, size in old:
            try:
                stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(newest))
            except (OSError, OverflowError, ValueError):  # Windows: no local time before 1970
                stamp = f"epoch {newest:.0f}"
            out(f"{path.name}  {_gib(size)} ({size} bytes)  newest {stamp}  {(now - newest) / DAY:.1f} d")
        out(f"total: {len(old)} dir(s), {_gib(total)} ({total} bytes); kept {kept} dir(s)")
        return 0

    deleted, freed, failed = 0, 0, 0
    for path, _, _ in old:
        try:
            newest, size = scan(path)  # again: something may have been written here since the listing
            if _is_link(os.lstat(path)):  # an old junction passes the age check below
                out(f"skipped {path.name}: became a symlink or a junction since the listing")
                kept += 1
                continue
            if now - newest <= limit:
                out(f"skipped {path.name}: written to since the listing")
                kept += 1
                continue
            shutil.rmtree(path, onerror=_chmod_retry)
        except OSError as exc:
            print(f"failed to delete {path.name}: {exc}", file=sys.stderr)
            failed += 1
            continue
        out(f"deleted {path.name} ({_gib(size)}, {size} bytes)")
        deleted += 1
        freed += size
    out(f"total: deleted {deleted} dir(s), {_gib(freed)} ({freed} bytes); kept {kept} dir(s), {failed} failed")
    return 1 if failed else 0


def _dir_arg(value):
    """--backup-dir: Path("") is the current directory, so an empty value is refused."""
    if not value.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return Path(value)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # a dir name the console cannot encode must not abort a run
        getattr(stream, "reconfigure", lambda **_: None)(errors="backslashreplace")
    # allow_abbrev=False: `--a` must never mean --apply
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    ap.add_argument("--keep-days", type=int, default=KEEP_DAYS,
                    help=f"keep a dir whose newest file is at most this old (default {KEEP_DAYS})")
    ap.add_argument("--apply", action="store_true", help="delete; without it, only list")
    ap.add_argument("--backup-dir", type=_dir_arg, default=BACKUP_DIR, help=f"default {BACKUP_DIR}")
    args = ap.parse_args(argv)
    if args.keep_days < 1:
        ap.error("--keep-days must be at least 1")
    return prune(args.backup_dir, args.keep_days, args.apply)


if __name__ == "__main__":
    sys.exit(main())
