"""OPS-78 (#641): host free space, for the 05:30 health check and backup_qdrant.py. Stdlib only.

GB is decimal (1e9 bytes), as in the issue's snapshot sizes and tools/store_repair.py. Callers compare
bytes and use GB only to display.
"""
import logging
import math
import os
from pathlib import Path
import shutil

GB = 1_000_000_000
DEFAULT_MIN_FREE_GB = 20.0

# The one seam: tests patch this attribute, which survives the scripts being re-executed per test.
disk_usage = shutil.disk_usage

logger = logging.getLogger(__name__)


def free_bytes(path) -> int:
    return disk_usage(path).free


def min_free_gb(env=None, warn=None) -> float:
    """HOST_MIN_FREE_GB, read now. Anything but a finite number >= 0 warns and gives the default."""
    raw = (os.environ if env is None else env).get("HOST_MIN_FREE_GB")
    if raw is None:
        return DEFAULT_MIN_FREE_GB
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if math.isfinite(value) and value >= 0:
        return value
    (warn or logger.warning)(
        f"HOST_MIN_FREE_GB={raw!r} is not a number >= 0; using {DEFAULT_MIN_FREE_GB:g}")
    return DEFAULT_MIN_FREE_GB


def drive_of(path) -> str:
    return Path(path).drive or Path(path).anchor


def fmt_gb(n_bytes) -> str:
    return f"{n_bytes / GB:.2f}"
