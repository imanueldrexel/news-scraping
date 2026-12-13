"""OPS-81 (#645): what a full disk looks like, in one place. Pure: imports `errno` only.

The scheduled crawl names `disk full: <source>` when a source's detail carries one of DISK_FULL_MARKERS.
`DiskFullError` is raised when a batch save hits a full disk; the worker reports `type(e).__name__` first,
so its detail matches whatever the message says and however long it is.
"""
import errno

# OPS-79 (#642): the words for a full disk, lowercase; "winerror 112" and the sentence after it are Windows' own.
DISK_FULL_MARKERS = ("errno 28", "no space left on device", "winerror 112", "not enough space on the disk",
                     "diskfull")

_WINERROR_DISK_FULL = 112
_PGCODE_DISK_FULL = "53100"
_MAX_NODES = 32


class DiskFullError(RuntimeError):
    """A batch could not be saved because the disk is full. The name lowercases to a marker."""


def _says_disk_full(exc) -> bool:
    if getattr(exc, "errno", None) == errno.ENOSPC:
        return True
    # OSError(errno.ENOSPC) with no strerror keeps the number in args and leaves .errno None.
    args = getattr(exc, "args", ())
    if (isinstance(exc, OSError) and getattr(exc, "errno", None) is None and len(args) == 1
            and type(args[0]) is int and args[0] == errno.ENOSPC):
        return True
    if getattr(exc, "winerror", None) == _WINERROR_DISK_FULL:
        return True
    if getattr(exc, "pgcode", None) == _PGCODE_DISK_FULL:
        return True
    # psycopg2.errors.DiskFull, by name: core does not import the driver.
    if any(cls.__name__ == "DiskFull" for cls in type(exc).__mro__):
        return True
    try:
        text = str(exc).lower()
    except Exception:  # noqa: BLE001 -- a broken __str__ is not evidence either way
        return False
    return any(marker in text for marker in DISK_FULL_MARKERS)


def is_disk_full(exc) -> bool:
    """True when `exc`, its wrapped driver error (`.orig`), its `__cause__` or its `__context__` says the
    disk is full. The walk is bounded and cycle-safe."""
    stack, seen = [exc], set()
    while stack and len(seen) < _MAX_NODES:
        node = stack.pop()
        if node is None or id(node) in seen:
            continue
        seen.add(id(node))
        if _says_disk_full(node):
            return True
        stack.extend((getattr(node, "orig", None), node.__cause__ if isinstance(node, BaseException) else None,
                      node.__context__ if isinstance(node, BaseException) else None))
    return False
