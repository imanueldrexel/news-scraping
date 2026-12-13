"""OPS-81 (#645): what a full disk looks like, in one place. Pure: imports `errno` and `re` only.

The scheduled crawl names `disk full: <source>` when a source's detail carries one of DISK_FULL_MARKERS.
`DiskFullError` is raised when a batch save hits a full disk; the worker reports `type(e).__name__` first,
so its detail matches whatever the message says and however long it is.
"""
import errno
import re

# OPS-79 (#642): the words for a full disk, lowercase; "winerror 112" and the sentence after it are Windows' own.
DISK_FULL_MARKERS = ("errno 28", "no space left on device", "winerror 112", "not enough space on the disk",
                     "diskfull")

_WINERROR_DISK_FULL = (112, 39)  # ERROR_DISK_FULL, ERROR_HANDLE_DISK_FULL
_DISK_FULL_ERRNOS = frozenset(e for e in (errno.ENOSPC, getattr(errno, "EDQUOT", None)) if e is not None)
_PGCODE_DISK_FULL = "53100"
_MAX_NODES = 32

# The markers again, but on word boundaries: "[Errno 280]" and "NotDiskFull" are not a full disk.
_MARKER_RE = re.compile("|".join(r"\b" + re.escape(m) + (r"\b" if m[-1].isdigit() else "")
                                 for m in DISK_FULL_MARKERS))


class DiskFullError(RuntimeError):
    """A batch could not be saved because the disk is full. The name lowercases to a marker."""


def _safe_getattr(obj, name, default=None):
    try:
        return getattr(obj, name, default)
    except Exception:  # noqa: BLE001 -- a property that raises is not evidence either way
        return default


def _has_attr(obj, name) -> bool:
    try:
        return hasattr(obj, name)
    except Exception:  # noqa: BLE001
        return False


def safe_exc_text(exc) -> str:
    """str(exc), else repr(exc), else the type's name: a broken __str__ must not hide a full disk."""
    for render in (str, repr):
        try:
            return render(exc)
        except Exception:  # noqa: BLE001
            continue
    return type(exc).__name__


def _is_sqlalchemy_wrapper(exc) -> bool:
    """A statement error: its text embeds the SQL and its [parameters], i.e. scraped article text."""
    return _safe_getattr(exc, "orig") is not None and (_has_attr(exc, "statement") or _has_attr(exc, "params"))


def _says_disk_full(exc) -> bool:
    if isinstance(exc, DiskFullError):
        return True
    err = _safe_getattr(exc, "errno")
    if isinstance(err, int) and err in _DISK_FULL_ERRNOS:
        return True
    # OSError(errno.ENOSPC) with no strerror keeps the number in args and leaves .errno None.
    args = _safe_getattr(exc, "args", ())
    if (isinstance(exc, OSError) and err is None and isinstance(args, tuple) and len(args) == 1
            and type(args[0]) is int and args[0] == errno.ENOSPC):
        return True
    winerror = _safe_getattr(exc, "winerror")
    if isinstance(winerror, int) and winerror in _WINERROR_DISK_FULL:
        return True
    if _safe_getattr(exc, "pgcode") == _PGCODE_DISK_FULL:
        return True
    # psycopg2.errors.DiskFull, by name: core does not import the driver.
    if any(cls.__name__ == "DiskFull" for cls in type(exc).__mro__):
        return True
    if _is_sqlalchemy_wrapper(exc):
        return False  # its text carries the statement's parameters; the walk reads `.orig` instead
    try:
        text = str(exc).lower()
    except Exception:  # noqa: BLE001 -- a broken __str__ is not evidence either way
        return False
    return _MARKER_RE.search(text) is not None


def is_disk_full(exc) -> bool:
    """True when `exc`, its wrapped driver error (`.orig`), its `__cause__` or its `__context__` says the
    disk is full. The walk is breadth-first (a deep `__context__` chain cannot starve `.orig`), bounded and
    cycle-safe."""
    queue, seen, i = [exc], set(), 0
    while i < len(queue) and len(seen) < _MAX_NODES:
        node = queue[i]
        i += 1
        if node is None or id(node) in seen:
            continue
        seen.add(id(node))
        if _says_disk_full(node):
            return True
        is_exc = isinstance(node, BaseException)
        queue.extend((_safe_getattr(node, "orig"), _safe_getattr(node, "__cause__") if is_exc else None,
                      _safe_getattr(node, "__context__") if is_exc else None))
    return False
