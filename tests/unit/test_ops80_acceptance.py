"""OPS-80 (#643): acceptance tests for pruning old repair backups and rotating the container logs.

Every test works on a scratch tree under tmp_path. Nothing here reads or writes the real backups/.
"""
import ast
import collections
import importlib.util
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import time

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "prune_repair_backups.py"
COMPOSE = ROOT / "docker" / "docker-compose.yaml"
DAY = 86400
# what the fixture below holds, older than the default 14 days, in the order a listing shows it
OLD = ["edge_14d_plus1s", "empty_old", "old_a", "old_b"]
OLD_BYTES = {"edge_14d_plus1s": 10, "empty_old": 0, "old_a": 1200, "old_b": 300}


def _load_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _load():
    assert SCRIPT.exists(), f"{SCRIPT} is not built"
    return _load_path("prune_repair_backups", SCRIPT)


@pytest.fixture
def mod():
    return _load()


@pytest.fixture
def now(monkeypatch):
    """A frozen clock, so an age of exactly 14 days stays exactly 14 days."""
    value = int(time.time())
    monkeypatch.setattr(time, "time", lambda: float(value))
    return value


def _age(path, when):
    os.utime(path, (when, when))


def _file(path, size, when):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    _age(path, when)
    return path


@pytest.fixture
def backups(tmp_path, now):
    root = tmp_path / "backups"

    def ago(days, extra=0):
        return now - days * DAY - extra

    _file(root / "old_a" / "NEWS_L2" / "index.faiss", 1000, ago(30))
    _file(root / "old_a" / "rows.json", 200, ago(40))
    _file(root / "old_b" / "rows.json", 300, ago(15))
    _file(root / "new_c" / "rows.json", 40, ago(20))
    _file(root / "new_c" / "NEWS_L2" / "index.faiss", 50, ago(1))
    _file(root / "edge_14d" / "rows.json", 20, ago(14))
    _file(root / "edge_14d_plus1s" / "rows.json", 10, ago(14, 1))
    (root / "empty_old").mkdir()
    (root / "empty_new").mkdir()
    _file(root / "pg_dump" / "x.dump", 70, ago(90))
    _file(root / "qdrant" / "y.snapshot", 80, ago(90))
    _file(root / "top.json", 5, ago(90))
    _file(root / "top.log", 6, ago(90))
    _file(root / "faiss_20260101T000000Z", 7, ago(90))  # a file named like a repair dir
    # a dir with files is as old as its newest file, whatever its own mtime says
    for path in (root / "old_a" / "NEWS_L2", root / "old_a", root / "old_b", root / "edge_14d_plus1s"):
        _age(path, now)
    for path in (root / "new_c" / "NEWS_L2", root / "new_c", root / "edge_14d"):
        _age(path, ago(90))
    _age(root / "empty_old", ago(30))
    _age(root / "empty_new", ago(1))
    return root


def _snapshot(root):
    """Every path under root: a file's content and mtime, a dir's presence."""
    seen = {}
    for base, dirs, files in os.walk(root):
        for name in dirs:
            seen[Path(base, name).relative_to(root).as_posix()] = "dir"
        for name in files:
            path = Path(base, name)
            seen[path.relative_to(root).as_posix()] = (path.read_bytes(), path.stat().st_mtime_ns)
    return seen


def _without(snapshot, names):
    return {k: v for k, v in snapshot.items() if k.split("/")[0] not in names}


def _run(mod, root, *args):
    return mod.main(["--backup-dir", str(root), *args])


def _listed(out):
    """The dir lines of a listing: the lines that start with a fixture dir's name."""
    names = set(OLD) | {"new_c", "edge_14d", "empty_new", "pg_dump", "qdrant",
                        "top.json", "top.log", "faiss_20260101T000000Z"}
    return [line.split()[0] for line in out.splitlines() if line.split() and line.split()[0] in names]


def _junction(target, link):
    try:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    except (ImportError, AttributeError, OSError) as exc:
        pytest.skip(f"cannot create a junction here: {exc}")


# ---------------------------------------------------------------- AC1: dry run


def test_ac1_defaults_point_at_the_repo_backups(mod):
    assert mod.BACKUP_DIR == ROOT / "backups"
    assert mod.PROTECTED == frozenset({"pg_dump", "qdrant"})
    assert mod.KEEP_DAYS == 14


def test_ac1_no_arguments_is_a_dry_run_of_the_default_dir(mod, backups, monkeypatch, capsys):
    monkeypatch.setattr(mod, "BACKUP_DIR", backups)
    before = _snapshot(backups)

    assert mod.main([]) == 0

    assert _listed(capsys.readouterr().out) == OLD
    assert _snapshot(backups) == before


def test_ac1_dry_run_lists_each_old_dir_with_its_size_and_deletes_nothing(mod, backups, now, capsys):
    before = _snapshot(backups)

    assert _run(mod, backups) == 0

    out = capsys.readouterr().out
    assert _listed(out) == OLD
    header = out.splitlines()[0]
    assert header.startswith("DRY RUN (--apply deletes): 4 dir(s), 0.00 GiB older than 14 days in ")
    assert str(backups) in header
    newest = {"edge_14d_plus1s": now - 14 * DAY - 1, "empty_old": now - 30 * DAY,
              "old_a": now - 30 * DAY, "old_b": now - 15 * DAY}
    age = {"edge_14d_plus1s": 14, "empty_old": 30, "old_a": 30, "old_b": 15}
    for name in OLD:
        line = next(l for l in out.splitlines() if l.split() and l.split()[0] == name)
        assert "0.00 GiB" in line
        assert re.search(rf"\b{OLD_BYTES[name]} bytes\b", line)
        assert time.strftime("%Y-%m-%d %H:%M", time.localtime(newest[name])) in line
        assert re.search(rf"\b{age[name]}(\.\d+)? d\b", line)
    assert re.search(r"\b1510 bytes\b", out)  # the total
    assert re.search(r"\bkept 3\b", out)  # new_c, edge_14d, empty_new
    assert _snapshot(backups) == before


def test_ac1_sizes_are_binary_gib_and_exact_bytes(mod, backups, monkeypatch, capsys):
    real = mod.scan
    monkeypatch.setattr(mod, "scan", lambda path: (
        (real(path)[0], 11_123_456_789) if Path(path).name == "old_b" else real(path)))

    assert _run(mod, backups) == 0

    line = next(l for l in capsys.readouterr().out.splitlines() if l.startswith("old_b"))
    assert "10.36 GiB" in line
    assert "11123456789 bytes" in line


def test_ac1_keep_days_moves_the_cutoff(mod, backups, capsys):
    assert _run(mod, backups, "--keep-days", "20") == 0

    assert _listed(capsys.readouterr().out) == ["empty_old", "old_a"]


@pytest.mark.parametrize("flags", [(), ("--apply",)])
def test_ac1_nothing_old_says_so_and_deletes_nothing(mod, backups, capsys, flags):
    before = _snapshot(backups)

    assert _run(mod, backups, "--keep-days", "60", *flags) == 0

    assert "nothing older than 60 days" in capsys.readouterr().out
    assert _snapshot(backups) == before


# ---------------------------------------------------------------- AC1: --apply


def test_ac1_apply_deletes_exactly_the_old_dirs(mod, backups, capsys):
    before = _snapshot(backups)

    assert _run(mod, backups, "--apply") == 0

    assert _snapshot(backups) == _without(before, OLD)
    out = capsys.readouterr().out
    for name in OLD:
        assert f"deleted {name} (" in out
    assert out.count("deleted old_a (") == 1
    assert "DRY RUN" not in out
    assert "4 dir(s)" in out.splitlines()[-1]


def test_ac1_apply_never_touches_pg_dump_qdrant_or_top_level_files(mod, backups, now):
    for base, dirs, files in os.walk(backups):
        for name in files + dirs:
            _age(os.path.join(base, name), now - 90 * DAY)
    before = _snapshot(backups)

    assert _run(mod, backups, "--keep-days", "1", "--apply") == 0

    after = _snapshot(backups)
    assert after == {k: v for k, v in before.items()
                     if k.split("/")[0] in ("pg_dump", "qdrant", "top.json", "top.log", "faiss_20260101T000000Z")}


def test_ac1_protected_names_match_whatever_their_case(mod, tmp_path, now, capsys):
    root = tmp_path / "backups"
    for name in ("PG_DUMP", "Qdrant", "old_a"):
        _file(root / name / "f.bin", 9, now - 90 * DAY)

    assert _run(mod, root, "--apply") == 0

    assert sorted(p.name for p in root.iterdir()) == ["PG_DUMP", "Qdrant"]
    assert (root / "PG_DUMP" / "f.bin").exists()
    assert (root / "Qdrant" / "f.bin").exists()


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "1.5", "abc"])
def test_ac1_keep_days_must_be_a_positive_integer(mod, backups, value):
    before = _snapshot(backups)

    with pytest.raises(SystemExit) as exc:
        _run(mod, backups, "--keep-days", value, "--apply")

    assert exc.value.code == 2
    assert _snapshot(backups) == before


@pytest.mark.parametrize("flags", [(), ("--apply",)])
def test_ac1_a_missing_backup_dir_exits_1_and_is_not_created(mod, tmp_path, capsys, flags):
    missing = tmp_path / "nowhere"

    assert _run(mod, missing, *flags) == 1

    assert not missing.exists()
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1
    assert str(missing) in err


def test_ac1_a_file_given_as_backup_dir_exits_1(mod, tmp_path, now):
    path = _file(tmp_path / "file", 3, now - 90 * DAY)

    assert _run(mod, path, "--apply") == 1

    assert path.read_bytes() == b"xxx"


def test_ac1_a_dir_that_gains_a_fresh_file_after_the_listing_is_not_deleted(mod, backups, now, monkeypatch,
                                                                             capsys):
    real, calls = mod.scan, collections.Counter()

    def scan(path):
        name = Path(path).name
        calls[name] += 1
        if name == "old_b" and calls[name] == 2:  # the re-check just before the delete
            _file(Path(path) / "fresh.json", 1, now)
        return real(path)

    monkeypatch.setattr(mod, "scan", scan)

    assert _run(mod, backups, "--apply") == 0

    assert calls["old_b"] == 2
    assert (backups / "old_b" / "fresh.json").exists()
    assert (backups / "old_b" / "rows.json").exists()
    assert not (backups / "old_a").exists()
    assert "deleted old_b" not in capsys.readouterr().out


def test_ac1_a_read_only_file_does_not_stop_the_delete(mod, backups):
    for path in (backups / "old_a" / "NEWS_L2" / "index.faiss", backups / "old_b" / "rows.json"):
        os.chmod(path, stat.S_IREAD)

    assert _run(mod, backups, "--apply") == 0

    assert not (backups / "old_a").exists()
    assert not (backups / "old_b").exists()


def test_ac1_a_dir_that_cannot_be_deleted_does_not_stop_the_others(mod, backups, monkeypatch, capsys):
    real = shutil.rmtree

    def rmtree(path, *args, **kwargs):
        if Path(path).name == "edge_14d_plus1s":  # the first one in order
            raise PermissionError("locked by another process")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", rmtree)

    assert _run(mod, backups, "--apply") == 1

    assert (backups / "edge_14d_plus1s" / "rows.json").exists()
    for name in ("empty_old", "old_a", "old_b"):
        assert not (backups / name).exists()
    captured = capsys.readouterr()
    assert "locked by another process" in captured.out + captured.err
    assert "deleted edge_14d_plus1s" not in captured.out


@pytest.mark.skipif(os.name != "nt", reason="an open handle blocks a delete on Windows only")
def test_ac1_a_file_held_open_exits_1_and_the_rest_are_deleted(mod, backups, capsys):
    with open(backups / "edge_14d_plus1s" / "rows.json", "rb"):
        assert _run(mod, backups, "--apply") == 1

    assert (backups / "edge_14d_plus1s" / "rows.json").exists()
    for name in ("empty_old", "old_a", "old_b"):
        assert not (backups / name).exists()
    assert "deleted edge_14d_plus1s" not in capsys.readouterr().out


# ---------------------------------------------------------------- AC1: junctions


def test_ac1_a_top_level_junction_is_never_listed_followed_or_removed(mod, tmp_path, monkeypatch, capsys):
    real_now = int(time.time())
    root, outside = tmp_path / "backups", tmp_path / "outside"
    _file(outside / "keep.bin", 11, real_now)
    _file(root / "pg_dump" / "x.dump", 12, real_now)
    _file(root / "old_a" / "f.bin", 13, real_now)
    _junction(outside, root / "faiss_outside")
    _junction(root / "pg_dump", root / "faiss_pg_dump")
    monkeypatch.setattr(time, "time", lambda: float(real_now + 100 * DAY))  # the junctions are old too

    assert _run(mod, root) == 0
    out = capsys.readouterr().out
    assert "faiss_outside" not in out and "faiss_pg_dump" not in out

    assert _run(mod, root, "--apply") == 0

    assert not (root / "old_a").exists()
    assert os.path.lexists(root / "faiss_outside") and os.path.lexists(root / "faiss_pg_dump")
    assert (outside / "keep.bin").read_bytes() == b"x" * 11
    assert (root / "pg_dump" / "x.dump").read_bytes() == b"x" * 12


def test_ac1_a_nested_junction_adds_no_size_or_age_and_its_target_survives(mod, tmp_path, monkeypatch, capsys):
    real_now = int(time.time())
    later = real_now + 100 * DAY
    root, outside = tmp_path / "backups", tmp_path / "outside"
    _file(outside / "fresh.bin", 5000, later - DAY)  # one day old on the frozen clock
    _file(root / "old_n" / "NEWS_L2" / "index.faiss", 100, real_now - 30 * DAY)
    link = root / "old_n" / "NEWS_L2" / "link"
    _junction(outside, link)
    monkeypatch.setattr(time, "time", lambda: float(later))

    newest, size = mod.scan(root / "old_n")
    assert size == 100
    assert newest == pytest.approx(os.lstat(link).st_mtime, abs=2)  # the link's own mtime, not fresh.bin's
    assert _run(mod, root) == 0
    line = next(l for l in capsys.readouterr().out.splitlines() if l.startswith("old_n"))
    assert "100 bytes" in line

    assert _run(mod, root, "--apply") == 0

    assert not (root / "old_n").exists()
    assert (outside / "fresh.bin").stat().st_size == 5000


# ---------------------------------------------------------------- AC1: static


def _source():
    assert SCRIPT.exists(), f"{SCRIPT} is not built"
    return SCRIPT.read_text(encoding="utf-8")


def test_ac1_the_script_imports_only_the_standard_library():
    imported = set()
    for node in ast.walk(ast.parse(_source())):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= {"argparse", "os", "shutil", "stat", "sys", "time", "pathlib"}


def test_ac1_the_script_trips_no_repo_guard():
    source = _source()
    lock_tree = ast.parse((ROOT / "tests" / "unit" / "test_run_lock.py").read_text(encoding="utf-8"))
    markers = next(ast.literal_eval(n.value) for n in lock_tree.body if isinstance(n, ast.Assign)
                   and getattr(n.targets[0], "id", "") == "FAISS_WRITER_MARKERS")
    assert [m for m in markers if m in source] == []
    guard = _load_path("ops80_vector_guard", ROOT / "tests" / "unit" / "test_vector_writer_guard.py")
    assert guard.violations("scripts/prune_repair_backups.py", source) == []
    rules = _load_path("ops80_repo_rules", ROOT / "newscrawler" / "tools" / "repo_rules.py")
    assert rules.dotenv_violations(ROOT) == []


# ---------------------------------------------------------------- AC2


@pytest.mark.parametrize("service", ["postgres", "qdrant"])
def test_ac2_compose_rotates_the_container_log(service):
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))

    assert compose["services"][service].get("logging") == {
        "driver": "json-file",
        "options": {"max-size": "10m", "max-file": "3"},
    }
