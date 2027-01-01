"""OPS-80 (#643): regressions for the Interrogate findings F1-F5.

Every test works on a scratch tree under tmp_path. Nothing here reads or writes the real backups/.
"""
import importlib.util
import io
import os
from pathlib import Path
import shutil
import sys
import time

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "prune_repair_backups.py"
DAY = 86400


@pytest.fixture
def mod(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("prune_repair_backups_reg", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "BACKUP_DIR", tmp_path / "no_default")
    return module


def _old_dir(root, name, when=None):
    when = time.time() - 30 * DAY if when is None else when
    path = root / name / "rows.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x" * 10)
    os.utime(path, (when, when))
    return path


def _junction(target, link):
    try:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    except (ImportError, AttributeError, OSError) as exc:
        pytest.skip(f"cannot create a junction here: {exc}")


# ---------------------------------------------------------------- F1: empty --backup-dir, --a


@pytest.mark.parametrize("value", ["", "   "])
def test_f1_an_empty_backup_dir_is_refused_and_the_cwd_survives(mod, tmp_path, monkeypatch, value):
    kept = _old_dir(tmp_path, "old_a")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit) as exc:
        mod.main(["--backup-dir", value, "--apply"])

    assert exc.value.code == 2
    assert kept.exists()


def test_f1_an_abbreviated_apply_is_refused(mod, tmp_path):
    kept = _old_dir(tmp_path, "old_a")

    with pytest.raises(SystemExit) as exc:
        mod.main(["--backup-dir", str(tmp_path), "--a"])

    assert exc.value.code == 2
    assert kept.exists()


# ---------------------------------------------------------------- F2: a junction swapped in


def _swap(path, target):
    """Replace the dir `path` with a junction to `target`."""
    shutil.rmtree(path)
    _junction(target, path)


@pytest.fixture
def swap_tree(tmp_path, monkeypatch):
    """Two old dirs and a junction target, on a clock late enough that a new junction is old too."""
    real_now = time.time()
    root, outside = tmp_path / "backups", tmp_path / "outside"
    _old_dir(root, "old_a")
    _old_dir(root, "old_b")
    outside.mkdir()
    (outside / "keep.bin").write_bytes(b"k")
    monkeypatch.setattr(time, "time", lambda: real_now + 100 * DAY)
    return root, outside


def test_f2_an_old_junction_swapped_in_after_the_listing_is_skipped(mod, swap_tree, monkeypatch, capsys):
    root, outside = swap_tree
    real, seen = mod.scan, []

    def scan(path):
        if Path(path).name == "old_b":
            seen.append(path)
            if len(seen) == 2:  # the re-check just before the delete
                _swap(path, outside)
        return real(path)

    monkeypatch.setattr(mod, "scan", scan)

    assert mod.main(["--backup-dir", str(root), "--apply"]) == 0

    out = capsys.readouterr().out
    assert "skipped old_b: became a symlink or a junction" in out
    assert "deleted old_b" not in out
    assert out.splitlines()[-1].startswith("total: deleted 1 dir(s)")
    assert out.splitlines()[-1].endswith("kept 1 dir(s), 0 failed")
    assert os.path.lexists(root / "old_b")
    assert (outside / "keep.bin").read_bytes() == b"k"


def test_f2_a_junction_swapped_in_at_the_delete_is_a_failure_not_a_delete(mod, swap_tree, monkeypatch, capsys):
    root, outside = swap_tree
    real = shutil.rmtree

    def rmtree(path, *args, **kwargs):
        if Path(path).name == "old_b" and kwargs:
            monkeypatch.setattr(shutil, "rmtree", real)
            _swap(path, outside)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", rmtree)

    assert mod.main(["--backup-dir", str(root), "--apply"]) == 1

    captured = capsys.readouterr()
    assert "failed to delete old_b" in captured.err
    assert "deleted old_b" not in captured.out
    assert (outside / "keep.bin").read_bytes() == b"k"


@pytest.mark.parametrize("function", [os.path.islink, os.scandir], ids=["islink", "scandir"])
def test_f2_the_rmtree_error_hook_raises_what_it_cannot_retry(mod, tmp_path, function):
    error = OSError("Cannot call rmtree on a symbolic link")

    with pytest.raises(OSError) as exc:
        mod._chmod_retry(function, str(tmp_path), (OSError, error, None))

    assert exc.value is error


# ---------------------------------------------------------------- F3: a name cp1252 cannot encode


NAME = "a_日本_Ł"  # sorts before b_old


def _cp1252(monkeypatch):
    """Replace stdout and stderr with strict cp1252 streams; return a reader for each."""
    readers = []
    for stream_name in ("stdout", "stderr"):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
        monkeypatch.setattr(sys, stream_name, stream)
        readers.append(lambda s=stream, r=raw: (s.flush(), r.getvalue().decode("cp1252"))[1])
    return readers


@pytest.mark.parametrize("flags", [(), ("--apply",)], ids=["dry", "apply"])
def test_f3_a_non_ascii_dir_does_not_abort_the_run(mod, tmp_path, monkeypatch, flags):
    _old_dir(tmp_path, NAME)
    _old_dir(tmp_path, "b_old")
    out, _ = _cp1252(monkeypatch)

    assert mod.main(["--backup-dir", str(tmp_path), *flags]) == 0

    text = out()
    assert "a_\\u65e5\\u672c_\\u0141" in text
    assert "b_old" in text
    assert text.splitlines()[-1].startswith("total: ")
    left = sorted(p.name for p in tmp_path.iterdir())
    assert left == ([] if flags else [NAME, "b_old"])


def test_f3_a_non_ascii_failure_on_stderr_does_not_abort_the_run(mod, tmp_path, monkeypatch):
    _old_dir(tmp_path, NAME)
    _old_dir(tmp_path, "b_old")
    real = shutil.rmtree

    def rmtree(path, *args, **kwargs):
        if Path(path).name == NAME:
            raise PermissionError(f"locked: {path}")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", rmtree)
    _, err = _cp1252(monkeypatch)

    assert mod.main(["--backup-dir", str(tmp_path), "--apply"]) == 1

    assert "failed to delete a_\\u65e5\\u672c_\\u0141" in err()
    assert not (tmp_path / "b_old").exists()


# ---------------------------------------------------------------- F4: a huge --keep-days


@pytest.mark.parametrize("flags", [(), ("--apply",)], ids=["dry", "apply"])
def test_f4_a_huge_keep_days_keeps_everything(mod, tmp_path, capsys, flags):
    kept = _old_dir(tmp_path, "old_a")

    assert mod.main(["--backup-dir", str(tmp_path), "--keep-days", str(10 ** 305), *flags]) == 0

    assert "nothing older than" in capsys.readouterr().out
    assert kept.exists()


# ---------------------------------------------------------------- F5: a pre-1970 mtime


def test_f5_a_pre_1970_mtime_is_listed(mod, tmp_path, capsys):
    path = _old_dir(tmp_path, "old_a", when=-86400.0)
    if os.stat(path).st_mtime != -86400.0:
        pytest.skip("this filesystem keeps no time before 1970")

    assert mod.main(["--backup-dir", str(tmp_path)]) == 0

    line = next(l for l in capsys.readouterr().out.splitlines() if l.startswith("old_a"))
    if os.name == "nt":
        assert "newest epoch -86400" in line
